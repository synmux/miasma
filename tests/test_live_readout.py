"""Tests for miasma.live_readout, running the live readout's loop on the fake clock against models of every board.

tests/fake_boards.py builds the full bus as wired. Each test runs the loop for a stretch of fake time, as the screen
does, and checks what each row shows, or when each row ran.
"""

import time

from fake_as3935 import FakeAs3935
from fake_boards import DRIVER_MODULES, NAMES_WITH_CODE, SENSOR_NAMES, make_boards, without
from fake_ds3231 import FakeDs3231
from fake_i2c import FakeDevice, FakeI2C
from fake_lis3mdl import FakeLis3mdl
from fake_lsm6dsox import FakeLsm6dsox
from fake_scd41 import FakeScd41
from missing_module import call_without_module

from miasma.live_readout import (
    FAILED,
    LIVE,
    LONGEST_IDLE_MS,
    RETRY_INTERVAL_MS,
    STARTING,
    STARTING_TEXT,
    WAITING,
    WAITING_TEXT,
    LiveReadout,
    ReadoutRow,
    SensorRow,
    run_live_readout,
)
from miasma.multiplexer import DS3231_CHANNEL, Multiplexer, Route
from miasma.readout_probes import SCD41_STALE_AFTER_MS, live_readout_rows
from miasma.sensor_check import DRIVER_MISSING, NO_CODE, NOT_FOUND, NOT_RESPONDING
from miasma.sensors.as3935 import POLL_INTERVAL_MS
from miasma.sensors.ds3231 import Ds3231

# Long enough for every sensor to open and read, the SCD-41's first periodic measurement included.
SETTLE_MS = 7_000
# By then every row has opened and taken its first reading, so the gaps between runs show the steady rates.
STEADY_AFTER_MS = 3_000


class ReadoutOnFakeBus:
    """The live readout's rows on a fake bus holding `boards`, with a record of every run and announcement."""

    def __init__(self, boards: "dict[str, FakeDevice]"):
        self.boards = boards
        self.bus = FakeI2C(*boards.values())
        self.multiplexer = Multiplexer(self.bus)
        self.readout = LiveReadout(live_readout_rows(self.bus, self.multiplexer))
        self.started_ms = time.ticks_ms()
        self.run_starts_ms = {row.name: [] for row in self.readout.rows}
        self.announcements = {row.name: [] for row in self.readout.rows}
        for row in self.readout.rows:
            # Rows schedule each run from the start of the last, so the record keeps the starts. setattr, because the
            # type checker refuses an assignment to a method.
            row.run = self._recording_run(row)

    def _recording_run(self, row: ReadoutRow):
        run = row.run
        run_starts_ms = self.run_starts_ms[row.name]

        def recording_run():
            run_starts_ms.append(time.ticks_diff(time.ticks_ms(), self.started_ms))
            run()

        return recording_run

    def run_for(self, duration_ms: int):
        run_live_readout(self.readout, self._record, duration_ms)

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


def test_with_every_board_attached_every_sensor_with_code_goes_live():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    for name in NAMES_WITH_CODE:
        row = readout.row(name)
        assert row.status == LIVE, f"{name}: {row.status} {row.lines} {row.message}"
        assert 1 <= len(row.lines) <= row.line_count, f"{name}: {row.lines}"


def test_the_pmsa003i_shows_no_code_yet_as_a_failure():
    readout = ReadoutOnFakeBus(make_boards())
    readout.run_for(SETTLE_MS)
    row = readout.row("PMSA003I")
    assert row.status == FAILED
    assert row.lines == [NO_CODE]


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
        for name in NAMES_WITH_CODE:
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
    # The SCD-41 and the AS3935 have tests of their own below, and the PMSA003I has no sensor to read.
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


def test_a_failure_is_announced_once_however_often_the_row_retries():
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
