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
start-up and is plugged in later, a board that drops off the bus and comes back, and a chip that lost its settings in a
power cut. Building the wrapper again repeats the first build. Most builds reset the chip, send its configuration, or
both, but the AS7343's only stops the chip, and the DS3231's and the PMSA003I's only check that the board answers. A
missing driver is not retried, because the driver cannot appear without a restart.

Each row runs when it falls due. A run is one blocking operation at most, so `LiveReadout` picks the next row after
every run. Urgent rows go first, which keeps the AS3935's polls within one blocking read of their due time. Among the
rest, the row that fell due first goes first. A row schedules its next run from the start of the current one, so it
never runs more often than its interval.

The serial console gets three kinds of line. A row announces a change: its first reading, each failure, and its
recovery.
A failure that repeats the last one stays quiet while the build keeps failing. It comes again after a retry whose build
succeeds, as `ReadoutRow.take_announcement()` says. Every HEARTBEAT_INTERVAL_MS the readout also sums itself up in one
line, the heartbeat, so a log shows that Miasma was running and what each row was doing in the minute before anything
went wrong:

    heartbeat: ICP-10125 live 60/0, BME690 live 20/0, ...; PMSA003I: PM2.5 0 ug/m3, ...;
    bus SDA high, SCL high, freed 0, stuck 0; gc: 1 scheduled collection since the last heartbeat, ...;
    slowest run 143 ms by BME690; 4503456 bytes free after the last collection

Each row gives its state, or the outcome of its failure, then its counts of readings and failures since start-up.
A probe that keeps details of its own, as the PMSA003I's does, adds a part after the rows, named for its row. The bus
part comes from the BusGuard, and the `gc:` part and the free memory from the CollectionSchedule, which reads the
free memory soon after each collection, because the walk of the heap takes about 145 ms. The slowest run is the
longest single `run()` since the last heartbeat.

Every VALUES_INTERVAL_MS each row also logs what it shows, one line per row, so that a log holds the readings and not
only the counts:

    BME690 live: 21.4 C  41.2 %RH / 1012.63 hPa / gas 52.3 kohm
    AS7343 failed: not found
"""

import time

from micropython import const

from miasma.boot_link import feed, monitor_started, out_of_time
from miasma.heap import COLLECTION_NAME
from miasma.sensor_check import DRIVER_MISSING, NOT_RESPONDING, outcome_for_error
from miasma.sensors.common import SensorError

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.bus import BusGuard
    from miasma.heap import CollectionSchedule
    from miasma.multiplexer import Route

STARTING = "starting"
WAITING = "waiting"
LIVE = "live"
FAILED = "failed"
STATUSES = (STARTING, WAITING, LIVE, FAILED)

STARTING_TEXT = "starting"
WAITING_TEXT = "waiting for first reading"

# How long a failed row waits before it builds its sensor again.
RETRY_INTERVAL_MS = const(10_000)
# The longest the loop sleeps at once, so that a loop with a duration ends on time even when no row is due.
LONGEST_IDLE_MS = const(1000)
# How often the readout sums itself up on the serial console.
HEARTBEAT_INTERVAL_MS = const(60_000)
# How often every row logs what it shows.
VALUES_INTERVAL_MS = const(30_000)
# How often the loop calls its idle hook while no row is due: the touch panel's poll interval in miasma.screen.
IDLE_HOOK_INTERVAL_MS = const(20)
# The name that the heartbeat gives the idle hook when it was the slowest thing to run.
IDLE_HOOK_NAME = "screen"
# The name that the heartbeat gives the background hook, the network service, when it was the slowest.
BACKGROUND_HOOK_NAME = "network"


class Probe:
    """What one row reads. Subclasses set the timing and implement `open()`, `sample()`, and `close()`.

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

    def take_heartbeat_detail(self) -> "str | None":
        """Return this probe's own part of the heartbeat, or None if it has none, and start afresh any figure that
        covers the time since the last heartbeat."""
        return None


class ReadoutRow:
    """What one row of the live readout shows, and when it next needs to run. Subclasses implement `run()`.

    `due_ms` is the `time.ticks_ms()` value at which the row next runs, or None if it never runs again.
    `needs_drawing` is True from a change in what the row shows until the screen calls `mark_drawn()`.
    `success_count` counts the runs that got a reading, and `failure_count` the runs that failed, since start-up.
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
        self.success_count = 0
        self.failure_count = 0
        self._announcement: "str | None" = None

    def run(self):
        raise NotImplementedError

    def mark_drawn(self):
        self.needs_drawing = False

    def take_announcement(self) -> "str | None":
        """Return what changed for the serial console, once, or None. A row announces a failure once for as long as it
        stays failed with the same outcome and reason. A retry whose build succeeds ends that, so a sensor that builds
        and then fails the same way again announces at every retry. A row also announces when readings start again."""
        announcement = self._announcement
        self._announcement = None
        return announcement

    def summary(self) -> str:
        """Return the row's part of the heartbeat: its name, its state or the outcome of its failure, and its counts
        of readings and failures, as in "BME690 live 20/0"."""
        state = self.lines[0] if self.status == FAILED else self.status
        return f"{self.name} {state} {self.success_count}/{self.failure_count}"

    def take_heartbeat_detail(self) -> "str | None":
        """Return the row's own part of the heartbeat, which follows the summaries of every row, or None if it has none."""
        return None

    def values_text(self) -> str:
        """Return what the row shows, for the serial console: its name, its state, and its lines joined by " / ", as
        in "AS7343 failed: not found"."""
        return f"{self.name} {self.status}: {' / '.join(self.lines)}"

    def _show(self, status: str, lines: "list[str]", message: str = ""):
        if status != self.status or (status == FAILED and (lines != self.lines or message != self.message)):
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

    def take_heartbeat_detail(self) -> "str | None":
        return self.probe.take_heartbeat_detail()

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
        self.success_count += 1
        self._show(LIVE, lines)
        self._run_again_after(self.probe.interval_ms, started_ms)

    def _fail(self, outcome: str, message: str, retry_ms: "int | None"):
        self.probe.close()
        self._open = False
        self.failure_count += 1
        self._show(FAILED, [outcome], message)
        self._run_again_after(retry_ms)


class LiveReadout:
    """The rows of the live readout, in screen order, and the choice of which one runs next.

    `guard` is the bus's BusGuard, whose view of the wires goes into the heartbeat, or None to leave that part out.
    """

    def __init__(
        self,
        rows: "list[ReadoutRow]",
        guard: "BusGuard | None" = None,
        collection: "CollectionSchedule | None" = None,
    ):
        self.rows = rows
        self.guard = guard
        self.collection = collection
        self._slowest_run_ms = 0
        self._slowest_row_name: "str | None" = None

    @property
    def free_bytes(self) -> "int | None":
        """The free memory that the collection schedule read soon after its last collection, or None before then or
        without a schedule. The engineering screen shows it."""
        return None if self.collection is None else self.collection.free_bytes

    def note_run(self, row: ReadoutRow, duration_ms: int):
        """Record how long a run of `row` took, for the heartbeat. `run_live_readout` calls this after every run."""
        self.note_activity(row.name, duration_ms)

    def note_activity(self, name: str, duration_ms: int):
        """Record how long something called `name` held the loop, for the heartbeat's slowest run."""
        if self._slowest_row_name is None or duration_ms > self._slowest_run_ms:
            self._slowest_run_ms = duration_ms
            self._slowest_row_name = name

    def take_heartbeat(self) -> str:
        """Return one line that sums up every row, any row's own details, the bus, the collections, the slowest run
        since the last heartbeat, and the free memory after the last collection, then start looking for the slowest run
        afresh. It never reads the free memory itself, which walks the whole heap."""
        parts = ["heartbeat: " + ", ".join([row.summary() for row in self.rows])]
        for row in self.rows:
            detail = row.take_heartbeat_detail()
            if detail is not None:
                parts.append(f"{row.name}: {detail}")
        if self.guard is not None:
            parts.append(self.guard.status_text())
        if self.collection is not None:
            parts.append(f"{COLLECTION_NAME}: {self.collection.take_heartbeat_detail()}")
        if self._slowest_row_name is None:
            parts.append("no run")
        else:
            parts.append(f"slowest run {self._slowest_run_ms} ms by {self._slowest_row_name}")
        if self.collection is not None:
            parts.append(self.collection.memory_text())
        self._slowest_run_ms = 0
        self._slowest_row_name = None
        return "; ".join(parts)

    def take_values(self) -> "list[str]":
        """Return one line for each row, in screen order, with what the row shows."""
        return [row.values_text() for row in self.rows]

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


class _PeriodicReport:
    """Something that run_live_readout sends every `interval_ms`, counted from `started_ms`, by calling `send()`.
    `started_ms` and `now_ms` are `time.ticks_ms()` values."""

    def __init__(self, interval_ms: int, started_ms, send: "Callable[[], object]"):
        self.interval_ms = interval_ms
        self.send = send
        self.due_ms = time.ticks_add(started_ms, interval_ms)

    def send_if_due(self, now_ms):
        if time.ticks_diff(now_ms, self.due_ms) >= 0:
            self.send()
            self.due_ms = time.ticks_add(self.due_ms, self.interval_ms)

    def ms_until_due(self, now_ms) -> int:
        return max(0, time.ticks_diff(self.due_ms, now_ms))


def run_live_readout(
    readout: LiveReadout,
    after_run: "Callable[[ReadoutRow], object]",
    duration_ms: "int | None" = None,
    heartbeat: "Callable[[str], object] | None" = None,
    values: "Callable[[str], object] | None" = None,
    idle: "Callable[[], object] | None" = None,
    background: "Callable[[], object] | None" = None,
    time_up: "Callable[[], object] | None" = None,
):
    """Run each row as it falls due, and call `after_run(row)` after every run, so that the screen can draw a row
    whose text changed. Sleep while no row is due. Runs forever when `duration_ms` is None, and otherwise returns once
    that long has passed.

    Every HEARTBEAT_INTERVAL_MS, call `heartbeat` with `readout.take_heartbeat()`, unless `heartbeat` is None. Every
    VALUES_INTERVAL_MS, call `values` with each line of `readout.take_values()`, unless `values` is None.

    With `idle`, the loop calls `idle()` only while no row is due, and at least every IDLE_HOOK_INTERVAL_MS while none
    is. The screens poll the touch panel and draw there. Like a row's run, one call of `idle()` delays a row that falls
    due during it, so it must stay within RUN_BUDGET_MS, and the heartbeat counts it, as IDLE_HOOK_NAME, when it is the
    slowest run.

    With `background`, the loop calls `background()` on the same terms, after `idle()` when no row fell due during
    it. The network service runs there, and the heartbeat counts it as BACKGROUND_HOOK_NAME. One of its steps can take
    one step of a TLS handshake, up to about 890 ms. syn accepted a stall of about 2 s every 10 minutes on 2026-12-17.

    Every turn of the loop feeds the boot stage's watchdog, so a turn that never ends resets the Presto. The ten minutes
    that a release on trial has to run for begin here. Once its time on trial has run out, the loop calls `time_up()`,
    between two runs, when no transfer to a sensor or the card is under way. That has to restart the Presto.
    """
    monitor_started()
    started_ms = time.ticks_ms()
    reports = []
    if heartbeat is not None:
        send_heartbeat = heartbeat

        def take_and_send_heartbeat():
            send_heartbeat(readout.take_heartbeat())

        reports.append(_PeriodicReport(HEARTBEAT_INTERVAL_MS, started_ms, take_and_send_heartbeat))
    if values is not None:
        send_values = values

        def take_and_send_values():
            for line in readout.take_values():
                send_values(line)

        reports.append(_PeriodicReport(VALUES_INTERVAL_MS, started_ms, take_and_send_values))
    while True:
        feed()
        if time_up is not None and out_of_time():
            time_up()
        now_ms = time.ticks_ms()
        for report in reports:
            report.send_if_due(now_ms)
        elapsed_ms = time.ticks_diff(now_ms, started_ms)
        if duration_ms is not None and elapsed_ms >= duration_ms:
            return
        row = readout.next_due_row()
        if row is not None:
            run_started_ms = time.ticks_ms()
            row.run()
            readout.note_run(row, time.ticks_diff(time.ticks_ms(), run_started_ms))
            after_run(row)
            continue
        if idle is not None:
            idle_started_ms = time.ticks_ms()
            idle()
            readout.note_activity(IDLE_HOOK_NAME, time.ticks_diff(time.ticks_ms(), idle_started_ms))
            if readout.next_due_row() is not None:
                continue
        if background is not None:
            background_started_ms = time.ticks_ms()
            background()
            readout.note_activity(BACKGROUND_HOOK_NAME, time.ticks_diff(time.ticks_ms(), background_started_ms))
            if readout.next_due_row() is not None:
                continue
        collection = readout.collection
        if collection is not None:
            step_ms = collection.run_due_step(readout.ms_until_next_due())
            if step_ms is not None:
                readout.note_activity(COLLECTION_NAME, step_ms)
                continue
        idle_ms = readout.ms_until_next_due()
        if idle is not None or background is not None:
            idle_ms = min(idle_ms, IDLE_HOOK_INTERVAL_MS)
        if duration_ms is not None:
            idle_ms = min(idle_ms, duration_ms - elapsed_ms)
        for report in reports:
            idle_ms = min(idle_ms, report.ms_until_due(now_ms))
        time.sleep_ms(idle_ms)
