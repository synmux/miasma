"""The live readout's engine: one row per sensor, each read on its own schedule, and the loop that runs them.

`miasma.readout_probes` says what each sensor reads, how often, and how its row reads as text. This module turns that
into rows that the screen draws, and it never touches the display, so the logic tests run it on the fake clock.

A row moves through four states:

- STARTING until its first run.
- WAITING once its sensor is built, until the first reading. The SCD-41 waits 5 s here; most sensors pass straight
  through.
- LIVE while readings arrive. Its lines hold the latest one.
- FAILED when the sensor cannot be built or stops answering. Its one line holds the outcome, one of the sensor check's
  labels, and `message` holds the reason for the serial console.

A row that fails drops its sensor and builds it again RETRY_INTERVAL_MS later. That covers a board that was missing at
start-up and is plugged in later, a board that drops off the bus and comes back, and a chip that lost its settings in
a power cut. Building the wrapper again resets the chip and sends its configuration. A missing driver is not retried,
because the driver cannot appear without a restart.

Each row runs when it falls due. A run is one blocking operation at most, so `LiveReadout` picks the next row after
every run. Urgent rows go first, which keeps the AS3935's polls within one blocking read of their due time. Among the
rest, the row that fell due first goes first. A row schedules its next run from the start of the current one, so it
never runs more often than its interval.
"""

import time

from micropython import const

from miasma.sensor_check import DRIVER_MISSING, NOT_RESPONDING, outcome_for_error
from miasma.sensors.common import SensorError

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.multiplexer import Route
    from miasma.sensor_check import ModuleCheck

STARTING = "starting"
WAITING = "waiting"
LIVE = "live"
FAILED = "failed"
STATUSES = (STARTING, WAITING, LIVE, FAILED)

STARTING_TEXT = "starting"
WAITING_TEXT = "waiting for first reading"

# How long a failed row waits before it builds its sensor again, and how often a board without code is checked.
RETRY_INTERVAL_MS = const(10_000)
# The longest the loop sleeps at once, so that a loop with a duration ends on time even when no row is due.
LONGEST_IDLE_MS = const(1000)


class Probe:
    """What one row reads. Subclasses set the timing in the constructor and implement `open()` and `sample()`.

    `interval_ms` is the time from the start of one reading to the start of the next. `first_reading_delay_ms` is the
    wait between building the sensor and its first reading. When `sample()` has nothing new, the row asks again
    `not_ready_retry_ms` later, and fails once `stale_after_ms` has passed without a reading, unless that is None.
    An urgent probe runs before any other due row.
    """

    def __init__(
        self,
        name: str,
        interval_ms: int,
        line_count: int,
        first_reading_delay_ms: int = 0,
        not_ready_retry_ms: int = 0,
        stale_after_ms: "int | None" = None,
        urgent: bool = False,
    ):
        self.name = name
        self.interval_ms = interval_ms
        self.line_count = line_count
        self.first_reading_delay_ms = first_reading_delay_ms
        self.not_ready_retry_ms = not_ready_retry_ms
        self.stale_after_ms = stale_after_ms
        self.urgent = urgent

    def open(self, route: "Route"):
        """Build the sensor's wrapper on `route` and start it measuring. Raises SensorError if it cannot."""
        raise NotImplementedError

    def sample(self) -> "list[str] | None":
        """Read the sensor and return its row's lines, at most `line_count` of them, or None when it has nothing new.
        Raises SensorError if the read fails."""
        raise NotImplementedError

    def close(self):
        """Forget the sensor after a failure, so that the next `open()` builds it again."""
        raise NotImplementedError


class ReadoutRow:
    """What one row of the live readout shows, and when it next needs to run. Subclasses implement `run()`.

    `due_ms` is the `time.ticks_ms()` value at which the row next runs, or None if it never runs again.
    `needs_drawing` is True from a change in what the row shows until the screen calls `mark_drawn()`.
    """

    def __init__(self, name: str, line_count: int, urgent: bool = False):
        self.name = name
        self.line_count = line_count
        self.urgent = urgent
        self.status = STARTING
        self.lines = [STARTING_TEXT]
        self.message = ""
        self.due_ms = time.ticks_ms()
        self.needs_drawing = True
        self._announcement: "str | None" = None

    def run(self):
        raise NotImplementedError

    def mark_drawn(self):
        self.needs_drawing = False

    def take_announcement(self) -> "str | None":
        """Return what changed for the serial console, once, or None. A row announces each failure once, however often
        it retries, and announces when readings start again."""
        announcement = self._announcement
        self._announcement = None
        return announcement

    def _show(self, status: str, lines: "list[str]", message: str = ""):
        if status != self.status or (status == FAILED and lines != self.lines):
            if status == FAILED:
                self._announcement = f"{self.name}: {lines[0]}: {message}"
            elif status == LIVE:
                self._announcement = f"{self.name}: reading"
        if status != self.status or lines != self.lines:
            self.needs_drawing = True
        self.status = status
        self.lines = lines
        self.message = message

    def _run_again_after(self, delay_ms: "int | None", from_ms=None):
        """Fall due `delay_ms` after `from_ms`, a `time.ticks_ms()` value that defaults to now, or never if `delay_ms`
        is None."""
        if delay_ms is None:
            self.due_ms = None
        else:
            self.due_ms = time.ticks_add(time.ticks_ms() if from_ms is None else from_ms, delay_ms)


class SensorRow(ReadoutRow):
    """A row that reads a sensor through `probe` on `route`."""

    def __init__(self, probe: Probe, route: "Route"):
        super().__init__(probe.name, probe.line_count, probe.urgent)
        self.probe = probe
        self.route = route
        self._open = False
        self._last_reading_ms = 0

    def run(self):
        if self._open:
            self._sample()
        else:
            self._open_sensor()

    def _open_sensor(self):
        try:
            self.probe.open(self.route)
        except SensorError as error:
            outcome = outcome_for_error(error)
            self._fail(outcome, str(error), None if outcome == DRIVER_MISSING else RETRY_INTERVAL_MS)
            return
        self._open = True
        self._last_reading_ms = time.ticks_ms()
        self._show(WAITING, [WAITING_TEXT])
        self._run_again_after(self.probe.first_reading_delay_ms)

    def _sample(self):
        started_ms = time.ticks_ms()
        try:
            lines = self.probe.sample()
        except SensorError as error:
            self._fail(NOT_RESPONDING, str(error), RETRY_INTERVAL_MS)
            return
        if lines is None:
            stale_after_ms = self.probe.stale_after_ms
            if stale_after_ms is not None and time.ticks_diff(started_ms, self._last_reading_ms) >= stale_after_ms:
                self._fail(
                    NOT_RESPONDING,
                    f"{self.name} on {self.route} gave no new reading for {stale_after_ms // 1000} s",
                    RETRY_INTERVAL_MS,
                )
                return
            self._run_again_after(self.probe.not_ready_retry_ms, started_ms)
            return
        self._last_reading_ms = started_ms
        self._show(LIVE, lines)
        self._run_again_after(self.probe.interval_ms, started_ms)

    def _fail(self, outcome: str, message: str, retry_ms: "int | None"):
        self.probe.close()
        self._open = False
        self._show(FAILED, [outcome], message)
        self._run_again_after(retry_ms)


class CheckRow(ReadoutRow):
    """A row for a board that Miasma has no wrapper for yet. It runs the board's sensor check every RETRY_INTERVAL_MS
    and shows the outcome, which is FAILED unless the check passes."""

    def __init__(self, check: "ModuleCheck"):
        super().__init__(check.name, 1)
        self.check = check

    def run(self):
        result = self.check.run()
        self._show(LIVE if result.passed else FAILED, [result.outcome], result.message)
        self._run_again_after(RETRY_INTERVAL_MS)


class LiveReadout:
    """The rows of the live readout, in screen order, and the choice of which one runs next."""

    def __init__(self, rows: "list[ReadoutRow]"):
        self.rows = rows

    def next_due_row(self) -> "ReadoutRow | None":
        """Return the row that should run now, or None if none is due. An urgent row goes before any other, and
        otherwise the row that fell due first, then the one higher on the screen."""
        now_ms = time.ticks_ms()
        chosen = None
        for row in self.rows:
            due_ms = row.due_ms
            if due_ms is None or time.ticks_diff(due_ms, now_ms) > 0:
                continue
            if chosen is None or _runs_before(row, chosen):
                chosen = row
        return chosen

    def ms_until_next_due(self) -> int:
        """Return how long until a row falls due, at most LONGEST_IDLE_MS."""
        now_ms = time.ticks_ms()
        soonest_ms = LONGEST_IDLE_MS
        for row in self.rows:
            if row.due_ms is not None:
                soonest_ms = min(soonest_ms, max(0, time.ticks_diff(row.due_ms, now_ms)))
        return soonest_ms


def _runs_before(row: ReadoutRow, chosen: ReadoutRow) -> bool:
    """Whether `row` should run before `chosen`, given that both are due."""
    if row.urgent != chosen.urgent:
        return row.urgent
    due_ms = row.due_ms
    chosen_due_ms = chosen.due_ms
    return due_ms is not None and chosen_due_ms is not None and time.ticks_diff(due_ms, chosen_due_ms) < 0


def run_live_readout(
    readout: LiveReadout, after_run: "Callable[[ReadoutRow], object]", duration_ms: "int | None" = None
):
    """Run each row as it falls due, and call `after_run(row)` after every run, so that the screen can draw a row
    whose text changed. Sleep while no row is due. Runs forever when `duration_ms` is None, and otherwise returns once
    that long has passed."""
    started_ms = time.ticks_ms()
    while True:
        elapsed_ms = time.ticks_diff(time.ticks_ms(), started_ms)
        if duration_ms is not None and elapsed_ms >= duration_ms:
            return
        row = readout.next_due_row()
        if row is not None:
            row.run()
            after_run(row)
            continue
        idle_ms = readout.ms_until_next_due()
        if duration_ms is not None:
            idle_ms = min(idle_ms, duration_ms - elapsed_ms)
        time.sleep_ms(idle_ms)
