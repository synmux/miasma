"""The conditions, their history, and the clock that places the history in time.

The history needs a time base. Until the DS3231 sets the Presto's clock, the history runs on seconds since Miasma
started, and nothing is saved, because those seconds mean nothing after a restart. When the DS3231's probe restores
the clock, `clock_restored()` switches the history to UTC seconds, empties it, and loads what was saved before the
restart, so the charts and the pressure trend survive a power cut. From then on `tick()` saves the history to the
microSD card each time a quarter hour closes, through a `HistoryStore`, which is enabled only while a card is mounted.
It never writes to the flash, which would hang the Presto while the display runs.

Cards come and go. `tick()` gives a `CardKeeper` its turn first, which mounts a card that turns up late or comes back.
A card that turns up after the clock is set may hold the day before the restart, so `tick()` reads it before anything is
saved there, and fills only the gaps in the running history. A card that comes back is not read, because what is in RAM
is newer. Either way the history is then saved at once.

`bands` holds the boundaries between the verdicts' five levels, which the pages judge with, and the readings that never
decide the overall verdict. They are the sourced limits and the defaults in `miasma.verdicts` until the config file
gives its own, and `apply_verdict_limits()` takes them from each new config.
"""

import time

from miasma.conditions import Conditions
from miasma.console import log
from miasma.history import History, HistoryStore
from miasma.layout import ALL_VERDICT_QUANTITIES
from miasma.storage import start_sd_card_job
from miasma.verdicts import (
    CO2_LIMITS_PPM,
    DEFAULT_BANDS,
    LABELS,
    PARTICLES_LIMITS_UG_PER_M3,
    VerdictMemory,
    bands_from_config,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from miasma.card_keeper import CardKeeper
    from miasma.card_log import CardLog
    from miasma.remote_config import VerdictLimits


def _number_text(value: float) -> str:
    """A boundary as the config file would write it: `1000` and not `1000.0`, and `7.5` as it is."""
    return str(int(value)) if value == int(value) else str(value)


def _limits_text(limits: "tuple[tuple[str, float], ...]") -> str:
    return ", ".join(_number_text(upper) for _level, upper in limits)


def _ranges_text(ranges: "tuple[tuple[str, tuple[float, float]], ...]") -> str:
    return ", ".join(f"{_number_text(ends[0])}-{_number_text(ends[1])}" for _level, ends in ranges)


def _optional_limits_line(quantity: str, limits_text: "str | None", unit: str) -> str:
    """The log line for a reading that has a level only while the file gives its limits. `limits_text` is None once the
    file no longer does."""
    if limits_text is None:
        return f"config: {quantity} limits removed; {quantity} has no level again"
    return f"config: {quantity} limits {limits_text} {unit}, as the config file asks"


def _limits_line(
    label: str, limits: "tuple[tuple[str, float], ...]", default: "tuple[tuple[str, float], ...]", unit: str
):
    """The log line for a reading whose limits have changed to `limits`, which are the `default` when the file no
    longer gives its own."""
    if limits == default:
        return f"config: {label} limits back to the default, {_limits_text(limits)} {unit}"
    return f"config: {label} limits {_limits_text(limits)} {unit}, as the config file asks"


class Monitor:
    """The conditions and their history. `wall_clock()` returns UTC seconds once the clock is set, and defaults to
    `time.time()`. `report` gets the history's loads, saves and failures, and what a config file's verdict limits change.
    `card_log`, when given, learns when the clock is set, and `tick()` flushes it to the microSD card when it is due.
    `card`, when given, decides from then on whether the store and the card log have a card."""

    def __init__(
        self,
        store: "HistoryStore | None" = None,
        wall_clock: "Callable[[], int] | None" = None,
        report: "Callable[[str], object]" = log,
        card_log: "CardLog | None" = None,
        card: "CardKeeper | None" = None,
    ):
        self.store = HistoryStore() if store is None else store
        self.card_log = card_log
        self.card = card
        self.wall_clock = time.time if wall_clock is None else wall_clock
        self.report = report
        self.history = History()
        self.conditions = Conditions(record=self._record)
        self.verdict_memory = VerdictMemory()
        self.bands = DEFAULT_BANDS
        self.clock_set = False
        self._uptime_s = 0
        self._uptime_counted_ms = time.ticks_ms()
        self._uptime_remainder_ms = 0
        # Whether the history from before the restart is still unread, because no card gave it. Each card that mounts
        # from then on gets one try, `_load_due`.
        self._unread = False
        self._load_due = False
        # What else waits for an idle call of its own: filling in what a late card held, and saving.
        self._late_history: "History | None" = None
        self._save_due = False
        # A save under way, and how long its steps have taken together and the longest of them.
        self._save_steps: "Generator[bool, None, None] | None" = None
        self._save_ms = 0
        self._longest_step_ms = 0

    def now_s(self) -> int:
        """UTC seconds once the clock is set, and seconds since start-up until then."""
        if self.clock_set:
            return int(self.wall_clock())
        now_ms = time.ticks_ms()
        elapsed_ms = time.ticks_diff(now_ms, self._uptime_counted_ms) + self._uptime_remainder_ms
        self._uptime_counted_ms = now_ms
        whole_seconds, self._uptime_remainder_ms = divmod(elapsed_ms, 1000)
        self._uptime_s += whole_seconds
        return self._uptime_s

    def clock_restored(self):
        """Switch the history to UTC, start it afresh, and load what was saved before the restart, if anything."""
        if self.clock_set:
            return
        self.clock_set = True
        if self.card_log is not None:
            self.card_log.clock_set = True
        self.history.clear()
        self._unread = not self._load(self.history)

    def _load(self, history: History) -> bool:
        """Load what the card holds into `history`, and report it. Returns False when there was no card that could be
        read, so that the next one is worth a try, and True when there is nothing more to get."""
        if not self.store.enabled:
            return False
        # The first load runs in the build of the DS3231's row, outside the idle calls that the card's keeper counts as
        # jobs.
        start_sd_card_job()
        try:
            loaded = self.store.load(history, self.now_s())
        except (OSError, ValueError) as error:
            history.clear()
            self.report(f"history: could not load {self.store.path}: {type(error).__name__}: {error}")
            return not isinstance(error, OSError)
        if loaded:
            self.report(f"history: loaded {self.store.path}")
        return True

    def _follow_card(self) -> bool:
        """Give the card's keeper its turn, and tell the history's store and the card log whether there is a card.
        Returns True when the keeper went to the slot."""
        if self.card is None:
            return False
        went_to_slot = self.card.tick()
        if self.card.mounted and not self.store.enabled:
            # Whatever this card holds is older than what is in RAM. Before the clock is set there is nothing to save.
            self._save_due = self.clock_set
            self._load_due = self._unread
        if not self.card.mounted:
            # The next card gets a save of its own, from the beginning.
            self._save_steps = None
        self.store.enabled = self.card.mounted
        if self.card_log is not None:
            self.card_log.enabled = self.card.mounted
        return went_to_slot

    def _load_late(self) -> bool:
        """Read the history from before the restart off a card that turned up after the clock was set, and at the next
        call fill the gaps in the running history from it. Each is a job for an idle call of its own. Returns True when
        it did either."""
        if self._late_history is not None:
            self.history.fill_gaps_from(self._late_history, self.now_s())
            self._late_history = None
            return True
        if not self._load_due:
            return False
        # One try for each card. A damaged file system can refuse the file while the card works, and trying again would
        # then hold up every save and flush.
        self._load_due = False
        late_history = History()
        self._unread = not self._load(late_history)
        if late_history.started:
            self._late_history = late_history
        return True

    def tick(self) -> bool:
        """Move the history on to now, then do at most one job with the card. In order: a step of the card's keeper
        towards mounting one; the history from before the restart, off a card that came late; one step of a save, when a
        quarter hour has closed or a card has come back; and a flush of the card log when it is due. Nothing but the
        keeper and the log needs to run before the clock is set. Returns True when it took one of these steps, so that
        the screen leaves its own work for its next idle call: one idle call has room for one such job, as `miasma.ui`
        explains."""
        self.history.advance(self.now_s())
        if self.history.take_quarter_closed() and self.clock_set:
            self._save_due = True
        if self._follow_card():
            return True
        if self.clock_set and self.store.enabled:
            if self._load_late():
                return True
            if self._save_due and self._save_steps is None:
                self._save_due = False
                self._save_steps = self.store.save_steps(self.history)
                self._save_ms = 0
                self._longest_step_ms = 0
            if self._save_steps is not None:
                self._save_history(self._save_steps)
                return True
        if self.card_log is not None:
            return self.card_log.flush_if_due()
        return False

    def _save_history(self, steps: "Generator[bool, None, None]"):
        """Take the next step of a save. At the end, report how long the steps took, or why one failed."""
        began_ms = time.ticks_ms()
        finished = False
        try:
            on_card = next(steps)
        except StopIteration:
            finished = on_card = True
        except (OSError, RuntimeError, ValueError) as error:
            self._save_steps = None
            self.report(f"history: could not save {self.store.path}: {type(error).__name__}: {error}")
            return
        step_ms = time.ticks_diff(time.ticks_ms(), began_ms)
        self._save_ms += step_ms
        self._longest_step_ms = max(self._longest_step_ms, step_ms)
        if on_card:
            # Reading the card now could find what this run has just written, and count its readings twice.
            self._unread = False
        if finished:
            self._save_steps = None
            self.report(
                f"history: saved {self.store.path} in {self._save_ms} ms, "
                f"with {self._longest_step_ms} ms for the longest step"
            )

    def apply_verdict_limits(self, verdict_limits: "VerdictLimits | None"):
        """Judge with the boundaries that the config file's `verdicts` gives, and with the sourced limits for any
        reading that it leaves out. A reading whose boundaries change forgets its last level, so that the new
        boundaries decide at once, and one line says what changed. Another says when a reading starts or stops counting
        towards the overall verdict, which leaves its last level alone. It never raises: the network service calls it
        outside the operation's error handler, where a fault would count as a network fault and the poller, which
        already holds this config, would never offer it again. A failure leaves the old bands and logs why."""
        try:
            wanted = bands_from_config(verdict_limits)
            before = self.bands
            lines = []
            if wanted.co2 != before.co2:
                self.verdict_memory.forget("co2")
                lines.append(_limits_line("CO2", wanted.co2, CO2_LIMITS_PPM, "ppm"))
            if wanted.particles != before.particles:
                self.verdict_memory.forget("particles")
                lines.append(_limits_line("PM2.5", wanted.particles, PARTICLES_LIMITS_UG_PER_M3, "ug/m3"))
            if wanted.gas_kohm != before.gas_kohm:
                self.verdict_memory.forget("gas")
                gas_text = None if wanted.gas_kohm is None else _limits_text(wanted.gas_kohm)
                lines.append(_optional_limits_line("gas", gas_text, "kohm"))
            if wanted.light_kelvin != before.light_kelvin:
                self.verdict_memory.forget("light")
                self.verdict_memory.forget("light page")
                if wanted.light_kelvin is None:
                    lines.append("config: light limits removed; the blue share judges the light again")
                else:
                    lines.append(f"config: light limits {_limits_text(wanted.light_kelvin)} K, as the config file asks")
            if wanted.humidity_percent != before.humidity_percent:
                self.verdict_memory.forget("humidity dry")
                self.verdict_memory.forget("humidity damp")
                humidity_text = None if wanted.humidity_percent is None else _ranges_text(wanted.humidity_percent)
                lines.append(_optional_limits_line("humidity", humidity_text, "%RH"))
            if wanted.pressure_hpa != before.pressure_hpa:
                self.verdict_memory.forget("pressure")
                pressure_text = None if wanted.pressure_hpa is None else _limits_text(wanted.pressure_hpa)
                lines.append(_optional_limits_line("pressure", pressure_text, "hPa"))
            for quantity in ALL_VERDICT_QUANTITIES:
                if (quantity in wanted.tile_only) != (quantity in before.tile_only):
                    change = "no longer" if quantity in wanted.tile_only else "now"
                    lines.append(f"config: {LABELS[quantity]} {change} counts towards the overall verdict")
            self.bands = wanted
            for line in lines:
                self.report(line)
        except Exception as error:  # noqa: BLE001 - nothing may escape into the network service's tick
            self.report(f"config: could not apply the verdict limits: {type(error).__name__}: {error}")

    def _record(self, quantity: str, value: float):
        self.history.add(quantity, value, self.now_s())
