"""Tests for miasma.live_readout, running the live readout's loop on the fake clock against models of every board.

tests/fake_boards.py builds the full bus as wired. Each test runs the loop for a stretch of fake time, as the screen
does, and checks what each row shows, or when each row ran.
"""

import time

import machine
from fake_as3935 import FakeAs3935
from fake_boards import DRIVER_MODULES, SENSOR_NAMES, make_boards, without
from fake_boot_link import FakeBootLink, while_linked
from fake_bus_lines import BoardHoldingClock, BoardHoldingData, BoardStuckSending, BusLines
from fake_chip import outcome
from fake_ds3231 import FakeDs3231
from fake_i2c import FakeDevice, FakeI2C
from fake_lis3mdl import FakeLis3mdl
from fake_lsm6dsox import FakeLsm6dsox
from fake_pmsa003i import REAL_TORN_FRAMES, FakePmsa003i, Nack
from fake_scd41 import FakeScd41
from missing_module import call_without_module

from miasma.bus import BusGuard
from miasma.conditions import Conditions
from miasma.heap import (
    COLLECTION_GRACE_MS,
    COLLECTION_INTERVAL_MS,
    COLLECTION_NAME,
    COLLECTION_WINDOW_MS,
    CollectionSchedule,
)
from miasma.live_readout import (
    BACKGROUND_HOOK_NAME,
    FAILED,
    HEARTBEAT_INTERVAL_MS,
    IDLE_HOOK_INTERVAL_MS,
    LIVE,
    LONGEST_IDLE_MS,
    RETRY_INTERVAL_MS,
    STARTING,
    STARTING_TEXT,
    VALUES_INTERVAL_MS,
    WAITING,
    WAITING_TEXT,
    LiveReadout,
    Probe,
    ReadoutRow,
    SensorRow,
    run_live_readout,
)
from miasma.multiplexer import DS3231_CHANNEL, Multiplexer, Route
from miasma.readout_probes import SCD41_STALE_AFTER_MS, ClockSave, live_readout_rows
from miasma.sensor_check import DRIVER_MISSING, NOT_FOUND, NOT_RESPONDING
from miasma.sensors.as3935 import POLL_INTERVAL_MS
from miasma.sensors.common import SensorError, SensorNotFoundError
from miasma.sensors.ds3231 import Ds3231

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# Long enough for every sensor to open and read, the SCD-41's first periodic measurement included.
SETTLE_MS = 7_000
# By then every row has opened and taken its first reading, so the gaps between runs show the steady rates.
STEADY_AFTER_MS = 3_000


class ReadoutOnFakeBus:
    """The live readout's rows on a fake bus holding `boards`, with a record of every run and announcement."""

    def __init__(
        self,
        boards: "dict[str, FakeDevice]",
        lines: "BusLines | None" = None,
        conditions: "Conditions | None" = None,
        on_clock_set: "Callable[[], object] | None" = None,
        clock_save: "ClockSave | None" = None,
    ):
        """Pass `lines` to model the bus's wires. The readout then runs with a bus guard, as the application does.
        Pass `conditions` and `on_clock_set` to receive the probes' readings and the DS3231's clock, and `clock_save`
        to ask the DS3231's row to save the Presto's clock."""
        self.boards = boards
        self.lines = lines
        self.bus_reports = []
        self.heartbeats = []
        self.values = []
        # What the probes logged themselves, apart from the rows' announcements and the heartbeats.
        self.logged = []
        self.guard = None
        if lines is not None:
            lines.connect()
            self.guard = BusGuard(report=self.bus_reports.append)
        self.bus = FakeI2C(*boards.values(), lines=lines)
        self.multiplexer = Multiplexer(self.bus, guard=self.guard)
        self.readout = LiveReadout(
            live_readout_rows(self.bus, self.multiplexer, self.logged.append, conditions, on_clock_set, clock_save),
            self.guard,
        )
        self.started_ms = time.ticks_ms()
        self.run_starts_ms = {row.name: [] for row in self.readout.rows}
        self.announcements = {row.name: [] for row in self.readout.rows}
        for row in self.readout.rows:
            # Rows schedule each run from the start of the last, so the record keeps the starts.
            row.run = self._recording_run(row)

    def _recording_run(self, row: ReadoutRow):
        run = row.run
        run_starts_ms = self.run_starts_ms[row.name]

        def recording_run():
            run_starts_ms.append(time.ticks_diff(time.ticks_ms(), self.started_ms))
            run()

        return recording_run

    def run_for(self, duration_ms: int):
        run_live_readout(self.readout, self._record, duration_ms, self.heartbeats.append, self.values.append)

    def clear_reports(self) -> "list[str]":
        """What the guard reported about bus clears, without its announcements of calls into drivers that have no
        timeout."""
        return [report for report in self.bus_reports if "no-timeout call" not in report]

    def _record(self, row: ReadoutRow):
        announcement = row.take_announcement()
        if announcement is not None:
            self.announcements[row.name].append(announcement)

    def row(self, name: str) -> ReadoutRow:
        for row in self.readout.rows:
            if row.name == name:
                return row
        raise AssertionError(f"no row called {name}")

    def steady_gaps_ms(self, name: str) -> "list[int]":
        """The gaps between the starts of one row's runs, once every row has opened and read."""
        run_starts_ms = [start_ms for start_ms in self.run_starts_ms[name] if start_ms >= STEADY_AFTER_MS]
        return [later - earlier for earlier, later in zip(run_starts_ms, run_starts_ms[1:])]


def test_the_rows_cover_every_sensor_in_channel_order():
    readout = ReadoutOnFakeBus(make_boards()).readout
    assert tuple(row.name for row in readout.rows) == SENSOR_NAMES


def test_every_row_starts_out_starting_and_needing_drawing():
    for row in ReadoutOnFakeBus(make_boards()).readout.rows:
        assert row.status == STARTING
        assert row.lines == [STARTING_TEXT]
        assert row.needs_drawing


def test_with_every_board_attached_every_sensor_goes_live():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    for name in SENSOR_NAMES:
        row = readout.row(name)
        assert row.status == LIVE, f"{name}: {row.status} {row.lines} {row.message}"
        assert 1 <= len(row.lines) <= row.line_count, f"{name}: {row.lines}"


def test_the_pmsa003i_marks_its_readings_settling_for_30_s_after_it_opens():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    row = readout.row("PMSA003I")
    assert row.status == LIVE
    assert row.lines[0] == "PM1 0  PM2.5 0  PM10 0 ug/m3", row.lines
    assert row.lines[1] in ("settling, 30 s left", "settling, 29 s left"), row.lines
    assert "PMSA003I on multiplexer channel 4: opened; readings settle for 30 s" in readout.logged, readout.logged
    readout.run_for(30_000 - SETTLE_MS + 1_000)
    assert row.lines == ["PM1 0  PM2.5 0  PM10 0 ug/m3", ">0.3um 29  >2.5um 0 /0.1L"]
    assert readout.logged.count("PMSA003I on multiplexer channel 4: settled") == 1, readout.logged
    assert row.failure_count == 0


def test_a_torn_frame_leaves_the_pmsa003i_row_live():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    particle_sensor = readout.boards["PMSA003I"]
    assert isinstance(particle_sensor, FakePmsa003i)
    particle_sensor.queue_reads(REAL_TORN_FRAMES[3], REAL_TORN_FRAMES[4])
    readout.announcements["PMSA003I"].clear()
    readout.run_for(RETRY_INTERVAL_MS)
    row = readout.row("PMSA003I")
    assert row.status == LIVE
    assert row.failure_count == 0
    assert readout.announcements["PMSA003I"] == []
    assert "PMSA003I on multiplexer channel 4: good frame on attempt 3 of 3" in readout.logged


def test_a_missing_pmsa003i_is_not_found():
    readout = ReadoutOnFakeBus(without(make_boards(), "PMSA003I"))
    readout.run_for(SETTLE_MS)
    assert readout.row("PMSA003I").lines == [NOT_FOUND]


def test_the_scd41_waits_for_its_first_periodic_measurement():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(2_000)
    row = readout.row("SCD-41")
    assert row.status == WAITING
    assert row.lines == [WAITING_TEXT]
    readout.run_for(5_000)
    assert row.status == LIVE
    assert row.lines[0] == "612 ppm CO2"


def test_each_missing_board_fails_only_its_own_row():
    for missing_name in SENSOR_NAMES:
        readout = ReadoutOnFakeBus(without(make_boards(), missing_name))
        readout.run_for(SETTLE_MS)
        missing_row = readout.row(missing_name)
        assert missing_row.status == FAILED, missing_name
        assert missing_row.lines == [NOT_FOUND], f"{missing_name}: {missing_row.lines}"
        for name in SENSOR_NAMES:
            if name != missing_name:
                row = readout.row(name)
                assert row.status == LIVE, f"{name} without the {missing_name}: {row.lines} {row.message}"


def test_without_the_multiplexer_every_row_fails_as_not_found():
    readout = ReadoutOnFakeBus(without(make_boards(), "PCA9548"))
    readout.run_for(SETTLE_MS)
    for name in SENSOR_NAMES:
        assert readout.row(name).lines == [NOT_FOUND], f"{name}: {readout.row(name).lines}"


def test_a_missing_driver_shows_no_driver_and_is_never_retried():
    # While call_without_module runs, no driver imports at all, so run only the row whose driver it hides.
    for sensor_name, driver_module in DRIVER_MODULES.items():
        row = ReadoutOnFakeBus(make_boards()).row(sensor_name)
        call_without_module(driver_module, row.run)
        assert row.status == FAILED, sensor_name
        assert row.lines == [DRIVER_MISSING], f"{sensor_name}: {row.lines}"
        assert driver_module in row.message
        assert row.due_ms is None


def test_a_board_that_drops_off_the_bus_turns_red_then_recovers_when_it_returns():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    gas_sensor = readout.boards["BME690"]
    readout.bus.devices.remove(gas_sensor)
    readout.run_for(4_000)
    row = readout.row("BME690")
    assert row.status == FAILED
    assert row.lines == [NOT_RESPONDING]
    readout.bus.devices.append(gas_sensor)
    readout.run_for(RETRY_INTERVAL_MS + 1_000)
    assert row.status == LIVE, f"{row.lines} {row.message}"


def test_a_chip_that_lost_its_settings_is_rebuilt():
    for name in ("LSM6DSOX", "LIS3MDL"):
        readout = ReadoutOnFakeBus(make_boards())
        readout.run_for(SETTLE_MS)
        chip = readout.boards[name]
        assert isinstance(chip, (FakeLsm6dsox, FakeLis3mdl))
        chip.power_cycle()
        readout.run_for(2_000)
        row = readout.row(name)
        assert row.status == FAILED, name
        assert row.lines == [NOT_RESPONDING]
        readout.run_for(RETRY_INTERVAL_MS + 1_000)
        assert row.status == LIVE, f"{name}: {row.lines} {row.message}"


def test_an_scd41_that_stops_measuring_goes_stale_then_restarts():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    sensor = readout.boards["SCD-41"]
    assert isinstance(sensor, FakeScd41)
    # A power cut leaves the SCD-41 idle. It still answers, but no measurement ever becomes ready.
    sensor.periodic_mode = None
    sensor.data_ready = False
    readout.run_for(SCD41_STALE_AFTER_MS + 1_000)
    row = readout.row("SCD-41")
    assert row.status == FAILED
    assert row.lines == [NOT_RESPONDING]
    assert "no new reading" in row.message
    readout.run_for(RETRY_INTERVAL_MS + 6_000)
    assert sensor.periodic_mode == "normal"
    assert row.status == LIVE, f"{row.lines} {row.message}"


def test_each_sensor_is_read_at_its_own_rate():
    # The SCD-41 and the AS3935 have tests of their own below.
    duration_ms = 30_000
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(duration_ms)
    for row in readout.readout.rows:
        if not isinstance(row, SensorRow) or row.name in ("SCD-41", "AS3935"):
            continue
        interval_ms = row.probe.interval_ms
        gaps_ms = readout.steady_gaps_ms(row.name)
        # One run per interval in the steady stretch, less one for the run that straddles its start.
        assert len(gaps_ms) >= (duration_ms - STEADY_AFTER_MS) // interval_ms - 1, f"{row.name}: {gaps_ms}"
        for gap_ms in gaps_ms:
            assert interval_ms <= gap_ms <= interval_ms + POLL_INTERVAL_MS, f"{row.name}: {gaps_ms}"


def test_the_scd41_is_read_once_per_periodic_measurement():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(31_000)
    sensor = readout.boards["SCD-41"]
    assert isinstance(sensor, FakeScd41)
    assert 5 <= sensor.measurements_read <= 6, sensor.measurements_read


def test_the_as3935_is_polled_at_least_every_poll_interval():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(30_000)
    gaps_ms = readout.steady_gaps_ms("AS3935")
    assert len(gaps_ms) > 50
    assert max(gaps_ms) <= POLL_INTERVAL_MS, gaps_ms


def test_an_as3935_strike_shows_on_its_row():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(2_000)
    lightning_sensor = readout.boards["AS3935"]
    assert isinstance(lightning_sensor, FakeAs3935)
    lightning_sensor.strike(12, 5000)
    readout.run_for(1_000)
    lines = readout.row("AS3935").lines
    assert lines[0] == "storm 12 km  strikes 1", lines
    assert lines[2] == "last 12 km, energy 5000", lines


def test_each_as3935_strike_and_noise_event_goes_to_the_log_but_disturbers_only_as_a_count():
    # syn asked on 2026-12-18 for disturbers only as a count in the heartbeat: near a computer the chip reports one
    # every 250 ms or so, and a line for each drowned the log and the MQTT logs topic.
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(2_000)
    lightning_sensor = readout.boards["AS3935"]
    assert isinstance(lightning_sensor, FakeAs3935)
    readout.logged.clear()
    lightning_sensor.strike(12, 5000)
    readout.run_for(1_000)
    for _ in range(3):
        lightning_sensor.disturb()
        readout.run_for(1_000)
    lightning_sensor.report_noise()
    readout.run_for(1_000)
    events = [message for message in readout.logged if message.startswith("AS3935 event: ")]
    assert events == [
        "AS3935 event: lightning, code 0x08, energy 5000, distance code 0x0c, 12 km",
        "AS3935 event: noise too high, code 0x01",
    ], readout.logged
    assert readout.row("AS3935").lines[1] == "disturbers 3  noise 1", "the row still counts every disturber"


def test_the_heartbeat_counts_the_as3935_disturbers_since_the_last_one():
    readout = ReadoutOnFakeBus(make_boards())
    lightning_sensor = readout.boards["AS3935"]
    assert isinstance(lightning_sensor, FakeAs3935)
    readout.run_for(2_000)
    for _ in range(4):
        lightning_sensor.disturb()
        readout.run_for(1_000)
    heartbeat = readout.readout.take_heartbeat()
    assert "; AS3935: 4 disturbers since the last heartbeat;" in heartbeat, heartbeat
    lightning_sensor.disturb()
    readout.run_for(1_000)
    heartbeat = readout.readout.take_heartbeat()
    assert "; AS3935: 1 disturber since the last heartbeat;" in heartbeat, heartbeat
    heartbeat = readout.readout.take_heartbeat()
    assert "; AS3935: 0 disturbers since the last heartbeat;" in heartbeat, heartbeat


def test_a_row_needs_drawing_only_when_its_text_changes():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    for row in readout.readout.rows:
        row.mark_drawn()
    readout.run_for(2_000)
    lightning_row = readout.row("AS3935")
    assert not lightning_row.needs_drawing
    lightning_sensor = readout.boards["AS3935"]
    assert isinstance(lightning_sensor, FakeAs3935)
    lightning_sensor.disturb()
    readout.run_for(1_000)
    assert lightning_row.needs_drawing
    assert lightning_row.lines[1] == "disturbers 1  noise 0"


def test_the_ds3231_row_shows_an_unset_clock_without_failing():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    row = readout.row("DS3231")
    assert row.status == LIVE
    assert row.lines[0] == "clock not set"


def test_the_ds3231_row_shows_the_time_once_the_clock_is_set():
    readout = ReadoutOnFakeBus(make_boards())
    Ds3231(Route(readout.bus, readout.multiplexer, DS3231_CHANNEL)).set_time((2026, 12, 14, 23, 59, 59))
    readout.run_for(SETTLE_MS)
    assert readout.row("DS3231").lines[0] == "2026-12-14 23:59:59 UTC"


def test_the_ds3231_reads_its_temperature_once_per_conversion():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    row = readout.row("DS3231")
    assert row.lines[1] == "chip 0.00 C"
    clock = readout.boards["DS3231"]
    assert isinstance(clock, FakeDs3231)
    clock.set_temperature(30.0)
    readout.run_for(10_000)
    assert row.lines[1] == "chip 0.00 C"
    readout.run_for(64_000)
    assert row.lines[1] == "chip 30.00 C"


def test_a_failure_is_announced_once_while_the_build_keeps_failing():
    readout = ReadoutOnFakeBus(without(make_boards(), "BME690"))
    readout.run_for(3 * RETRY_INTERVAL_MS)
    announcements = readout.announcements["BME690"]
    assert len(announcements) == 1, announcements
    assert announcements[0].startswith(f"BME690: {NOT_FOUND}: ")


def test_a_recovery_is_announced():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    gas_sensor = readout.boards["BME690"]
    readout.bus.devices.remove(gas_sensor)
    readout.run_for(4_000)
    readout.bus.devices.append(gas_sensor)
    readout.run_for(RETRY_INTERVAL_MS + 1_000)
    assert readout.announcements["BME690"] == [
        "BME690: reading",
        readout.announcements["BME690"][1],
        "BME690: reading",
    ]
    assert readout.announcements["BME690"][1].startswith(f"BME690: {NOT_RESPONDING}: ")


def test_the_loop_runs_for_the_duration_it_is_given():
    readout = ReadoutOnFakeBus(make_boards())
    started_ms = time.ticks_ms()
    readout.run_for(5_000)
    elapsed_ms = time.ticks_diff(time.ticks_ms(), started_ms)
    assert 5_000 <= elapsed_ms < 5_000 + POLL_INTERVAL_MS, elapsed_ms


def test_the_loop_feeds_the_watchdog():
    readout = ReadoutOnFakeBus(make_boards())
    while_linked(FakeBootLink(), lambda: readout.run_for(60_000))


def test_the_loop_tells_the_boot_stage_that_the_monitor_has_started():
    """A release on trial could never be confirmed otherwise."""
    readout = ReadoutOnFakeBus(make_boards())
    link = FakeBootLink()
    while_linked(link, lambda: readout.run_for(1_000))
    assert link.monitor_starts == 1


def test_the_loop_calls_time_up_once_the_trial_has_run_out_and_before_anything_else_runs():
    calls = []

    class RecordedRow(ScriptedRow):
        def run(self):
            calls.append("row")
            super().run()

    row = RecordedRow("a row", 30_000)
    readout = LiveReadout([row])
    link = FakeBootLink(standing="trial")

    def background():
        calls.append("background")
        if len(calls) == 3:
            link.out_of_time = True
            row.due_ms = time.ticks_ms()

    def time_up():
        calls.append("time up")
        link.restart()

    def loop():
        run_live_readout(readout, lambda row: None, duration_ms=60_000, background=background, time_up=time_up)

    assert while_linked(link, lambda: outcome(loop)) == "reset"
    assert calls == ["background", "background", "background", "time up"], calls


class ScriptedRow(ReadoutRow):
    """A row that falls due `due_in_ms` from now, which may be in the past, and never again once it runs."""

    def __init__(self, name: str, due_in_ms: int, urgent: bool = False):
        super().__init__(name, 1, urgent)
        self.due_ms = time.ticks_add(time.ticks_ms(), due_in_ms)

    def run(self):
        self.due_ms = None


def next_due_name(readout: LiveReadout) -> "str | None":
    row = readout.next_due_row()
    return None if row is None else row.name


def test_an_urgent_row_runs_before_rows_that_fell_due_earlier():
    readout = LiveReadout([ScriptedRow("overdue", -300), ScriptedRow("urgent", -10, urgent=True)])
    assert next_due_name(readout) == "urgent"


def test_rows_that_are_not_urgent_run_in_the_order_they_fell_due_then_in_screen_order():
    readout = LiveReadout([ScriptedRow("later", -10), ScriptedRow("earlier", -300), ScriptedRow("tied", -300)])
    assert next_due_name(readout) == "earlier"


def test_an_urgent_row_that_is_not_due_yet_waits():
    readout = LiveReadout([ScriptedRow("overdue", -300), ScriptedRow("urgent", 10, urgent=True)])
    assert next_due_name(readout) == "overdue"


def test_no_row_runs_before_it_is_due():
    readout = LiveReadout([ScriptedRow("future", 50)])
    assert readout.next_due_row() is None
    assert readout.ms_until_next_due() == 50


def test_with_no_row_due_ever_the_loop_sleeps_for_the_longest_idle_time():
    finished = ScriptedRow("finished", 0)
    finished.run()
    readout = LiveReadout([finished, ScriptedRow("far off", 60_000)])
    assert readout.next_due_row() is None
    assert readout.ms_until_next_due() == LONGEST_IDLE_MS


def readout_on_wires() -> "tuple[ReadoutOnFakeBus, FakePmsa003i]":
    """Every board as wired, with wires and a guard, and the PMSA003I's model, which can leave a wire held after a NACK.
    Every row is live on return."""
    lines = BusLines()
    readout = ReadoutOnFakeBus(make_boards(lines), lines)
    readout.run_for(SETTLE_MS)
    for name in SENSOR_NAMES:
        assert readout.row(name).status == LIVE, f"{name}: {readout.row(name).message}"
    for announcements in readout.announcements.values():
        announcements.clear()
    particle_sensor = readout.boards["PMSA003I"]
    assert isinstance(particle_sensor, FakePmsa003i)
    return readout, particle_sensor


def test_a_pmsa003i_nack_that_leaves_sda_held_is_cleared_and_every_row_stays_live():
    # What the development Presto saw 4 times in 600 fast reads on 2026-12-15, and the first step of that night's
    # stuck bus: an EIO from the PMSA003I, with SDA held afterwards.
    readout, particle_sensor = readout_on_wires()
    particle_sensor.queue_reads(Nack(BoardStuckSending([0, 0, 0, 0, 0, 0])))
    readout.run_for(3 * RETRY_INTERVAL_MS)
    for name in SENSOR_NAMES:
        assert readout.row(name).status == LIVE, f"{name}: {readout.row(name).message}"
        assert readout.row(name).failure_count == 0, name
    assert readout.announcements["PMSA003I"] == [], readout.announcements
    assert len(readout.clear_reports()) == 1, readout.clear_reports()
    report = readout.clear_reports()[0]
    assert report.startswith("bus: clear after a failed operation: was SDA low, SCL high; 6 clock pulses; ")
    assert "now SDA high, SCL high: freed" in report
    assert report.endswith("PMSA003I reading a frame on multiplexer channel 4: failed: [Errno 5] EIO")
    assert "PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: no answer ([Errno 5] EIO)" in readout.logged
    assert "PMSA003I on multiplexer channel 4: good frame on attempt 2 of 3" in readout.logged
    assert "; PMSA003I: PM2.5 0 ug/m3, error code 0x00, torn 0, no answer 1, recovered 1, " in (
        readout.readout.take_heartbeat()
    )


def test_a_bus_that_no_clear_can_free_fails_every_row_reaches_no_firmware_driver_and_recovers_when_it_lets_go():
    # The same night, if the board held SCL, or held SDA for good. Pimoroni's C drivers must not run meanwhile: the
    # fake bindings raise FirmwareDriverHangError on a stuck bus, which would end this test.
    for holder, levels in ((BoardHoldingClock(), "SDA high, SCL low"), (BoardHoldingData(), "SDA low, SCL high")):
        readout, particle_sensor = readout_on_wires()
        reads_before = particle_sensor.reads
        particle_sensor.queue_reads(Nack(holder))
        readout.run_for(3 * RETRY_INTERVAL_MS)
        for name in SENSOR_NAMES:
            row = readout.row(name)
            assert row.status == FAILED, f"{name} with {levels}: {row.status}"
            assert row.failure_count >= 1, name
            assert levels in row.message, f"{name}: {row.message}"
        # One report for the whole episode, naming the wire and the operation that came before.
        assert len(readout.clear_reports()) == 1, readout.clear_reports()
        assert f"now {levels}: still stuck" in readout.clear_reports()[0]
        assert readout.clear_reports()[0].endswith(
            "PMSA003I reading a frame on multiplexer channel 4: failed: [Errno 5] EIO"
        )
        # The PMSA003I's read gave up as soon as the guard refused its second attempt, and no read reached it after.
        assert particle_sensor.reads == reads_before + 1, particle_sensor.reads - reads_before
        # No driver without a timeout was called, or even announced, while the bus was stuck.
        announced_before = len(readout.bus_reports) - 1
        assert readout.guard is not None
        assert readout.guard.stuck_count > 1

        readout.run_for(2 * RETRY_INTERVAL_MS)
        assert len(readout.bus_reports) - 1 == announced_before, readout.bus_reports[-3:]
        assert readout.lines is not None
        readout.lines.boards.remove(holder)
        readout.run_for(RETRY_INTERVAL_MS + SETTLE_MS)
        for name in SENSOR_NAMES:
            assert readout.row(name).status == LIVE, f"{name} after {levels}: {readout.row(name).message}"
        assert readout.clear_reports()[1].startswith("bus: idle again without a clear, after ")


def test_a_row_counts_its_readings_and_its_failures():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    row = readout.row("BME690")
    readings_before = row.success_count
    assert readings_before >= 1
    assert row.failure_count == 0
    gas_sensor = readout.boards["BME690"]
    readout.bus.devices.remove(gas_sensor)
    readout.run_for(2 * RETRY_INTERVAL_MS + 4_000)
    assert row.success_count == readings_before
    # The read that found the board gone, then two attempts to build it again.
    assert row.failure_count == 3, row.failure_count


class ScriptedProbe(Probe):
    """A probe whose `open()` raises the next of `errors` each time, and the last one for ever after."""

    def __init__(self, errors: "list[SensorError]"):
        super().__init__("BME690", 1000, 1)
        self.errors = errors

    def open(self, route: Route):
        raise self.errors.pop(0) if len(self.errors) > 1 else self.errors[0]

    def sample(self) -> "list[str] | None":
        raise AssertionError("a probe that never opens is never sampled")

    def close(self):
        pass


def test_a_failed_build_is_announced_again_only_when_its_reason_changes():
    timed_out = "BME690 not found on multiplexer channel 1: [Errno 110] ETIMEDOUT"
    no_answer = "BME690 not found on multiplexer channel 1: [Errno 5] EIO"
    errors: "list[SensorError]" = [
        SensorNotFoundError(message) for message in (no_answer, no_answer, timed_out, timed_out)
    ]
    row = SensorRow(ScriptedProbe(errors), Route(FakeI2C()))
    announcements = []
    for _ in range(4):
        row.run()
        announcements.append(row.take_announcement())
    assert announcements == [f"BME690: not found: {no_answer}", None, f"BME690: not found: {timed_out}", None]


def test_the_heartbeat_sums_up_every_row_and_the_bus():
    readout = ReadoutOnFakeBus(make_boards(), BusLines())
    readout.run_for(HEARTBEAT_INTERVAL_MS - 1)
    assert readout.heartbeats == []
    readout = ReadoutOnFakeBus(make_boards(), BusLines())
    readout.run_for(HEARTBEAT_INTERVAL_MS)
    assert len(readout.heartbeats) == 1, readout.heartbeats
    heartbeat = readout.heartbeats[0]
    parts = heartbeat.split("; ")
    assert parts[0].startswith("heartbeat: ICP-10125 live "), heartbeat
    rows_text = parts[0][len("heartbeat: ") :].split(", ")
    assert len(rows_text) == len(SENSOR_NAMES)
    for name, row_text in zip(SENSOR_NAMES, rows_text):
        row = readout.row(name)
        assert row_text == f"{name} live {row.success_count}/{row.failure_count}", row_text
        assert row.success_count >= 6, row_text
    # The PMSA003I's own part. The fake takes the Presto's 6.31 ms for each 32-byte read at 50 kHz.
    assert parts[1] == (
        "PMSA003I: PM2.5 0 ug/m3, error code 0x00, torn 0, no answer 0, recovered 0, slowest read 6310 us"
    ), heartbeat
    # The AS3935's own part: its disturbers since the last heartbeat, which get no lines of their own.
    assert parts[2] == "AS3935: 0 disturbers since the last heartbeat", heartbeat
    assert parts[3] == "bus SDA high, SCL high, freed 0, stuck 0", heartbeat
    # The AS7343's read is the longest operation in the steady state, at one integration time for each six channels.
    slowest_text, slowest_name = parts[4].split(" ms by ")
    assert slowest_name == "AS7343", heartbeat
    assert 100 < int(slowest_text[len("slowest run ") :]) < 250, heartbeat
    # Only a collection schedule measures the free memory, and this readout has none.
    assert len(parts) == 5, heartbeat


def test_the_heartbeat_repeats_every_interval_and_leaves_the_bus_out_without_a_guard():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(3 * HEARTBEAT_INTERVAL_MS)
    assert len(readout.heartbeats) == 3
    for heartbeat in readout.heartbeats:
        assert "bus " not in heartbeat, heartbeat
    # The AS3935 is polled every 250 ms, and a poll now and then waits behind another row's read.
    polls = [int(heartbeat.split(", AS3935 live ")[1].split("/")[0]) for heartbeat in readout.heartbeats]
    assert 230 <= polls[0] <= 240, polls
    assert 3 * 230 <= polls[2] <= 3 * 240, polls
    assert polls[0] < polls[1] < polls[2], polls


def test_each_heartbeat_starts_its_slowest_run_afresh():
    # Without a collection schedule, the slowest run ends the heartbeat.
    readout = ReadoutOnFakeBus(make_boards()).readout
    assert readout.take_heartbeat().endswith("; no run")
    readout.note_run(readout.rows[0], 12)
    readout.note_run(readout.rows[1], 143)
    readout.note_run(readout.rows[2], 7)
    assert readout.take_heartbeat().endswith("; slowest run 143 ms by BME690")
    readout.note_run(readout.rows[2], 7)
    assert readout.take_heartbeat().endswith("; slowest run 7 ms by SCD-41")
    assert readout.take_heartbeat().endswith("; no run")


def test_the_heartbeat_names_a_failed_row_by_its_outcome():
    readout = ReadoutOnFakeBus(without(make_boards(), "AS7343"))
    readout.run_for(HEARTBEAT_INTERVAL_MS)
    assert ", AS7343 not found 0/6, " in readout.heartbeats[0], readout.heartbeats[0]


def test_every_row_logs_what_it_shows_every_values_interval():
    readout = ReadoutOnFakeBus(without(make_boards(), "AS7343"))
    readout.run_for(VALUES_INTERVAL_MS - 1)
    assert readout.values == []
    # Each run_for() starts the loop, and its timers, afresh.
    readout = ReadoutOnFakeBus(without(make_boards(), "AS7343"))
    readout.run_for(2 * VALUES_INTERVAL_MS)
    assert len(readout.values) == 2 * len(SENSOR_NAMES), readout.values
    latest_values = readout.values[len(SENSOR_NAMES) :]
    for name, values in zip(SENSOR_NAMES, latest_values):
        row = readout.row(name)
        assert values == f"{name} {row.status}: {' / '.join(row.lines)}", values
    assert latest_values[1].startswith("BME690 live: "), latest_values
    assert latest_values[6] == "AS7343 failed: not found", latest_values
    assert latest_values[8] == "AS3935 live: storm none  strikes 0 / disturbers 0  noise 0 / no strikes yet", (
        latest_values
    )


def test_the_values_interval_is_half_the_heartbeat_interval():
    assert VALUES_INTERVAL_MS * 2 == HEARTBEAT_INTERVAL_MS


def test_no_heartbeat_is_built_when_nobody_takes_it():
    readout = ReadoutOnFakeBus(make_boards())
    run_live_readout(readout.readout, lambda row: None, HEARTBEAT_INTERVAL_MS + 1_000)
    assert readout.heartbeats == []


def test_every_probe_publishes_its_readings_to_the_conditions():
    conditions = Conditions()
    readout = ReadoutOnFakeBus(make_boards(), conditions=conditions)
    readout.run_for(SETTLE_MS)
    for quantity in ("pressure", "temperature", "humidity", "co2", "particles"):
        assert conditions.latest(quantity) is not None, quantity
    pressure = conditions.latest("pressure")
    assert pressure is not None and pressure.source == "ICP-10125"
    assert conditions.particles_settling_seconds() > 0
    assert conditions.latest_light() is not None


def test_the_ds3231_sets_the_presto_clock_when_its_time_is_good():
    boards = make_boards()
    clock_board = boards["DS3231"]
    assert isinstance(clock_board, FakeDs3231)
    clock_board.registers[0x0F] = 0x08
    clock_board.set_time_registers(bytes((0x05, 0x32, 0x14, 0x03, 0x16, 0x12, 0x26)))
    clock_set_calls = []
    readout = ReadoutOnFakeBus(boards, on_clock_set=lambda: clock_set_calls.append(True))
    readout.run_for(SETTLE_MS)
    assert clock_set_calls == [True]
    assert machine.RTC().datetime()[:3] == (2026, 12, 16)


def test_a_ds3231_whose_oscillator_stopped_leaves_the_clock_alone():
    clock_set_calls = []
    readout = ReadoutOnFakeBus(make_boards(), on_clock_set=lambda: clock_set_calls.append(True))
    readout.run_for(SETTLE_MS)
    assert clock_set_calls == []


class RepeatingRow(ReadoutRow):
    """A row that runs every `interval_ms` and takes `duration_ms` of fake time each run."""

    def __init__(self, name: str, interval_ms: int, duration_ms: int):
        super().__init__(name, 1)
        self.interval_ms = interval_ms
        self.duration_ms = duration_ms

    def run(self):
        started_ms = time.ticks_ms()
        time.sleep_ms(self.duration_ms)
        self.due_ms = time.ticks_add(started_ms, self.interval_ms)


def test_the_idle_hook_runs_between_rows_at_its_interval():
    readout = LiveReadout([RepeatingRow("slow", 500, 100)])
    idle_starts_ms = []
    started_ms = time.ticks_ms()

    def idle():
        idle_starts_ms.append(time.ticks_diff(time.ticks_ms(), started_ms))

    run_live_readout(readout, lambda row: None, 2_000, idle=idle)
    gaps_ms = [later - earlier for earlier, later in zip(idle_starts_ms, idle_starts_ms[1:])]
    assert max(gaps_ms) <= IDLE_HOOK_INTERVAL_MS + 100, gaps_ms
    assert min(gaps_ms) > 0, gaps_ms
    assert len(idle_starts_ms) >= 2_000 // (IDLE_HOOK_INTERVAL_MS + 100)


def test_the_idle_hook_never_runs_while_a_row_is_due():
    readout = LiveReadout([RepeatingRow("busy", 30, 10)])
    due_rows_at_idle = []

    def idle():
        due_rows_at_idle.append(readout.next_due_row())

    run_live_readout(readout, lambda row: None, 1_000, idle=idle)
    assert due_rows_at_idle
    assert all(row is None for row in due_rows_at_idle)


def test_a_slow_idle_hook_counts_towards_the_slowest_run():
    readout = LiveReadout([RepeatingRow("quick", 1_000, 1)])

    def idle():
        time.sleep_ms(150)

    run_live_readout(readout, lambda row: None, 1_000, idle=idle)
    assert "slowest run 150 ms by screen" in readout.take_heartbeat()


def test_the_background_hook_runs_between_rows_at_the_idle_interval_without_an_idle_hook():
    readout = LiveReadout([RepeatingRow("slow", 500, 100)])
    starts_ms = []
    due_rows = []
    started_ms = time.ticks_ms()

    def background():
        starts_ms.append(time.ticks_diff(time.ticks_ms(), started_ms))
        due_rows.append(readout.next_due_row())

    run_live_readout(readout, lambda row: None, 2_000, background=background)
    gaps_ms = [later - earlier for earlier, later in zip(starts_ms, starts_ms[1:])]
    assert max(gaps_ms) <= IDLE_HOOK_INTERVAL_MS + 100, gaps_ms
    assert all(row is None for row in due_rows)


def test_the_background_hook_follows_the_idle_hook_unless_a_row_fell_due():
    readout = LiveReadout([RepeatingRow("quick", 200, 1)])
    calls = []

    def idle():
        calls.append("idle")
        time.sleep_ms(30)

    def background():
        calls.append("background")
        assert readout.next_due_row() is None

    run_live_readout(readout, lambda row: None, 1_000, idle=idle, background=background)
    assert "background" in calls
    for index, call in enumerate(calls):
        if call == "background":
            assert calls[index - 1] == "idle", calls[: index + 1]


def test_a_slow_background_hook_counts_under_its_own_name():
    readout = LiveReadout([RepeatingRow("quick", 1_000, 1)])

    def idle():
        time.sleep_ms(5)

    def background():
        time.sleep_ms(620)

    run_live_readout(readout, lambda row: None, 2_000, idle=idle, background=background)
    assert f"slowest run 620 ms by {BACKGROUND_HOOK_NAME}" in readout.take_heartbeat()


class RecordingStep:
    """A stand-in for `gc.collect()` or `gc.mem_free()` that takes `duration_ms` of fake time, returns `result`, and
    records when it ran and how long the loop had before the next row fell due."""

    def __init__(self, readout_holder: "list[LiveReadout]", duration_ms: int, result: int = 0):
        self.readout_holder = readout_holder
        self.duration_ms = duration_ms
        self.result = result
        self.started_ms = []
        self.finished_ms = []
        self.quiet_ms = []
        self.due_rows = []

    def __call__(self) -> int:
        readout = self.readout_holder[0]
        self.started_ms.append(time.ticks_ms())
        self.quiet_ms.append(readout.ms_until_next_due())
        self.due_rows.append(readout.next_due_row())
        time.sleep_ms(self.duration_ms)
        self.finished_ms.append(time.ticks_ms())
        return self.result


def readout_with_collection(
    rows: "list[ReadoutRow]", duration_ms: int = 150, free_bytes: int = 4_503_456
) -> "tuple[LiveReadout, RecordingStep, RecordingStep]":
    """Return a readout of `rows` with a collection schedule, whose interval starts now, and the schedule's recording
    collector and free-memory reader, which take `duration_ms` and 140 ms and find `free_bytes` free."""
    holder = []
    collector = RecordingStep(holder, duration_ms)
    measurer = RecordingStep(holder, 140, free_bytes)
    readout = LiveReadout(rows, collection=CollectionSchedule(collect=collector, mem_free=measurer))
    holder.append(readout)
    return readout, collector, measurer


def test_the_loop_collects_and_measures_once_an_interval_in_quiet_stretches_and_delays_no_row():
    poll = RepeatingRow("poll", 250, 10)
    poll_starts_ms = []
    original_run = poll.run

    def recorded_run():
        poll_starts_ms.append(time.ticks_ms())
        original_run()

    poll.run = recorded_run
    started_ms = time.ticks_ms()
    readout, collector, measurer = readout_with_collection([poll])
    run_live_readout(readout, lambda row: None, 3 * COLLECTION_INTERVAL_MS + 30_000)
    assert len(collector.started_ms) == 3, collector.started_ms
    for start_ms, quiet_ms, due_row in zip(collector.started_ms, collector.quiet_ms, collector.due_rows):
        assert time.ticks_diff(start_ms, started_ms) >= COLLECTION_INTERVAL_MS
        assert quiet_ms >= COLLECTION_WINDOW_MS, collector.quiet_ms
        assert due_row is None
    assert len(measurer.started_ms) == 3, measurer.started_ms
    for collected_ms, measured_ms, quiet_ms, due_row in zip(
        collector.finished_ms, measurer.started_ms, measurer.quiet_ms, measurer.due_rows
    ):
        assert time.ticks_diff(measured_ms, collected_ms) > 0
        assert quiet_ms >= COLLECTION_WINDOW_MS, measurer.quiet_ms
        assert due_row is None
    gaps_ms = [time.ticks_diff(later, earlier) for earlier, later in zip(poll_starts_ms, poll_starts_ms[1:])]
    assert max(gaps_ms) == 250, max(gaps_ms)


def test_a_collection_that_finds_no_quiet_stretch_runs_after_its_grace_while_no_row_is_due():
    started_ms = time.ticks_ms()
    readout, collector, _ = readout_with_collection([RepeatingRow("busy", 100, 10)])
    run_live_readout(readout, lambda row: None, COLLECTION_INTERVAL_MS + COLLECTION_GRACE_MS + 1_000)
    assert len(collector.started_ms) == 1, collector.started_ms
    assert time.ticks_diff(collector.started_ms[0], started_ms) >= COLLECTION_INTERVAL_MS + COLLECTION_GRACE_MS
    assert collector.quiet_ms[0] < COLLECTION_WINDOW_MS
    assert collector.due_rows[0] is None


def test_the_heartbeat_counts_the_scheduled_collections_and_can_name_one_the_slowest_run():
    readout, _, _ = readout_with_collection([RepeatingRow("poll", 250, 10)], duration_ms=160)
    run_live_readout(readout, lambda row: None, COLLECTION_INTERVAL_MS + 1_000)
    heartbeat = readout.take_heartbeat()
    assert (
        f"; {COLLECTION_NAME}: 1 scheduled collection since the last heartbeat, longest 160 ms, waited up to "
        in heartbeat
    )
    assert f"; slowest run 160 ms by {COLLECTION_NAME}; " in heartbeat


def test_the_heartbeat_gives_the_free_memory_measured_after_the_last_collection():
    readout, _, _ = readout_with_collection([RepeatingRow("poll", 250, 10)], free_bytes=4_503_456)
    assert readout.free_bytes is None
    assert readout.take_heartbeat().endswith("; free memory not measured yet")
    run_live_readout(readout, lambda row: None, COLLECTION_INTERVAL_MS + 1_000)
    assert readout.free_bytes == 4_503_456
    last_part = readout.take_heartbeat().split("; ")[-1]
    assert last_part.startswith("4503456 bytes free "), last_part
    assert last_part.endswith(" ms after the last collection"), last_part


def test_without_a_collection_schedule_the_heartbeat_has_no_collection_or_memory_part():
    readout = LiveReadout([RepeatingRow("poll", 250, 10)])
    run_live_readout(readout, lambda row: None, COLLECTION_INTERVAL_MS + 1_000)
    heartbeat = readout.take_heartbeat()
    assert f"; {COLLECTION_NAME}: " not in heartbeat
    assert "free" not in heartbeat, heartbeat
    assert readout.free_bytes is None


def ds3231_time_registers(clock_board: FakeDs3231) -> bytes:
    return bytes(clock_board.registers[0x00:0x07])


def test_a_clock_save_copies_the_presto_clock_into_the_ds3231_at_its_rows_next_run():
    boards = make_boards()
    clock_board = boards["DS3231"]
    assert isinstance(clock_board, FakeDs3231)
    clock_board.registers[0x0F] = 0x08
    clock_board.set_time_registers(bytes((0x05, 0x32, 0x14, 0x03, 0x16, 0x12, 0x26)))
    clock_save = ClockSave()
    readout = ReadoutOnFakeBus(boards, clock_save=clock_save)
    readout.run_for(SETTLE_MS)
    # Network time has set the Presto's clock to 21:30:00 on Thursday 2026-12-17, and asks for a save.
    machine.RTC().datetime((2026, 12, 17, 3, 21, 30, 0, 0))
    clock_save.request()
    readout.run_for(2_000)
    assert not clock_save.pending
    assert ds3231_time_registers(clock_board) == bytes((0x00, 0x30, 0x21, 0x04, 0x17, 0x12, 0x26))
    assert clock_board.registers[0x0F] & 0x80 == 0, "the oscillator stop flag is clear"
    assert any("DS3231" in line and "network time" in line for line in readout.logged), readout.logged


def test_a_save_that_is_waiting_when_the_ds3231_is_built_saves_rather_than_restores():
    boards = make_boards()
    clock_board = boards["DS3231"]
    assert isinstance(clock_board, FakeDs3231)
    clock_board.registers[0x0F] = 0x08
    clock_board.set_time_registers(bytes((0x05, 0x32, 0x14, 0x03, 0x16, 0x12, 0x26)))
    machine.RTC().datetime((2026, 12, 17, 3, 21, 30, 0, 0))
    clock_save = ClockSave()
    clock_save.request()
    clock_set_calls = []
    readout = ReadoutOnFakeBus(boards, on_clock_set=lambda: clock_set_calls.append(True), clock_save=clock_save)
    readout.run_for(SETTLE_MS)
    assert machine.RTC().datetime()[:3] == (2026, 12, 17), "the DS3231's older time never replaced network time"
    assert ds3231_time_registers(clock_board)[4:] == bytes((0x17, 0x12, 0x26))
    assert not clock_save.pending
    assert clock_set_calls == []
