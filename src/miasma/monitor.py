"""The conditions, their history, and the clock that places the history in time.

The history needs a time base. Until the DS3231 sets the Presto's clock, the history runs on seconds since Miasma
started, and nothing is saved, because those seconds mean nothing after a restart. When the DS3231's probe restores
the clock, `clock_restored()` switches the history to UTC seconds, empties it, and loads what was saved before the
restart, so the charts and the pressure trend survive a power cut. From then on `tick()` saves the history to the
microSD card each time a quarter hour closes, through a `HistoryStore`, which the application enables only once the card
has mounted. It never writes to the flash, which would hang the Presto while the display runs.

`bands` holds the boundaries between the verdicts' five levels, which the pages judge with. They are the sourced limits
in `miasma.verdicts` until the config file gives its own, and `apply_verdict_limits()` takes them from each new config.
"""

import time

from miasma.conditions import Conditions
from miasma.console import log
from miasma.history import History, HistoryStore
from miasma.verdicts import CO2_LIMITS_PPM, DEFAULT_BANDS, PARTICLES_LIMITS_UG_PER_M3, VerdictMemory, bands_from_config

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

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
    `card_log`, when given, learns when the clock is set, and `tick()` flushes it to the microSD card when it is due."""

    def __init__(
        self,
        store: "HistoryStore | None" = None,
        wall_clock: "Callable[[], int] | None" = None,
        report: "Callable[[str], object]" = log,
        card_log: "CardLog | None" = None,
    ):
        self.store = HistoryStore() if store is None else store
        self.card_log = card_log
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
        now_s = self.now_s()
        try:
            loaded = self.store.load(self.history, now_s)
        except (OSError, ValueError) as error:
            self.history.clear()
            self.report(f"history: could not load {self.store.path}: {type(error).__name__}: {error}")
            return
        if loaded:
            self.report(f"history: loaded {self.store.path}")

    def tick(self) -> bool:
        """Move the history on to now, then make at most one write to the card: save the history when a quarter hour
        has closed and the clock is set, or else flush the card log when it is due. A flush that waits behind a save
        runs at the next tick. Returns True when it wrote to the card, or tried to, so that the screen leaves its own
        work for its next idle call: one idle call has room for one write, as `miasma.ui` explains."""
        self.history.advance(self.now_s())
        if self.history.take_quarter_closed() and self.clock_set and self.store.enabled:
            self._save_history()
            return True
        if self.card_log is not None:
            return self.card_log.flush_if_due()
        return False

    def _save_history(self):
        """Save the history to the card, and report how long it took, or why it failed."""
        started_ms = time.ticks_ms()
        try:
            self.store.save(self.history)
        except (OSError, RuntimeError, ValueError) as error:
            self.report(f"history: could not save {self.store.path}: {type(error).__name__}: {error}")
            return
        self.report(f"history: saved {self.store.path} in {time.ticks_diff(time.ticks_ms(), started_ms)} ms")

    def apply_verdict_limits(self, verdict_limits: "VerdictLimits | None"):
        """Judge with the boundaries that the config file's `verdicts` gives, and with the sourced limits for any
        reading that it leaves out. A reading whose boundaries change forgets its last level, so that the new
        boundaries decide at once, and one line says what changed. It never raises: the network service calls it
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
            self.bands = wanted
            for line in lines:
                self.report(line)
        except Exception as error:  # noqa: BLE001 - nothing may escape into the network service's tick
            self.report(f"config: could not apply the verdict limits: {type(error).__name__}: {error}")

    def _record(self, quantity: str, value: float):
        self.history.add(quantity, value, self.now_s())
