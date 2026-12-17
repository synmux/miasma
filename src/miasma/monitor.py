"""The conditions, their history, and the clock that places the history in time.

The history needs a time base. Until the DS3231 sets the Presto's clock, the history runs on seconds since Miasma
started, and nothing is saved, because those seconds mean nothing after a restart. When the DS3231's probe restores
the clock, `clock_restored()` switches the history to UTC seconds, empties it, and loads what was saved before the
restart, so the charts and the pressure trend survive a power cut. From then on `tick()` saves the history to the
microSD card each time a quarter hour closes, through a `HistoryStore`, which the application enables only once the card
has mounted. It never writes to the flash, which would hang the Presto while the display runs.
"""

import time

from miasma.conditions import Conditions
from miasma.console import log
from miasma.history import History, HistoryStore
from miasma.verdicts import VerdictMemory

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.card_log import CardLog


class Monitor:
    """The conditions and their history. `wall_clock()` returns UTC seconds once the clock is set, and defaults to
    `time.time()`. `report` gets the history's loads, saves and failures. `card_log`, when given, learns when the clock
    is set, and `tick()` flushes it to the microSD card when it is due."""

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
        """Move the history on to now, and save it when a quarter hour has closed and the clock is set. Returns True
        when it saved."""
        self.history.advance(self.now_s())
        if self.card_log is not None:
            self.card_log.flush_if_due()
        if not self.history.take_quarter_closed() or not self.clock_set or not self.store.enabled:
            return False
        started_ms = time.ticks_ms()
        try:
            self.store.save(self.history)
        except (OSError, RuntimeError, ValueError) as error:
            self.report(f"history: could not save {self.store.path}: {type(error).__name__}: {error}")
            return False
        self.report(f"history: saved {self.store.path} in {time.ticks_diff(time.ticks_ms(), started_ms)} ms")
        return True

    def _record(self, quantity: str, value: float):
        self.history.add(quantity, value, self.now_s())
