"""Tests for miasma.sensor_check, running every check against models of the boards on a fake bus.

tests/fake_boards.py builds the full bus as wired. Each test builds it, takes boards away or breaks one, and runs the
checks in screen order, as the sensor check screen does.
"""

from fake_as7343 import FakeAs7343
from fake_boards import DRIVER_MODULES, SCREEN_ORDER, SENSOR_NAMES, make_boards, without
from fake_bus_lines import BoardHoldingClock, BoardHoldingData, BoardStuckSending, BusLines
from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer
from fake_pmsa003i import REAL_TORN_FRAMES, FakePmsa003i
from missing_module import call_without_module

from miasma.bus import BusGuard
from miasma.multiplexer import BME690_CHANNEL, Multiplexer, Route
from miasma.sensor_check import (
    DRIVER_MISSING,
    NOT_FOUND,
    NOT_RESPONDING,
    OUTCOMES,
    PASSED,
    CheckResult,
    SensorCheck,
    outcome_for_error,
    sensor_checks,
)
from miasma.sensors.common import DriverMissingError, SensorError, SensorNotFoundError, SensorReadError


def run_checks(boards: "dict[str, FakeDevice]", logged: "list[str] | None" = None) -> "dict[str, CheckResult]":
    """Put `boards` on a fake bus, run every check in screen order, and return the results by name. What the checks
    log goes into `logged`, if given."""
    bus = FakeI2C(*boards.values())
    report = (lambda message: None) if logged is None else logged.append
    results = {}
    for check in sensor_checks(bus, Multiplexer(bus), report):
        result = check.run()
        assert result.name == check.name
        results[check.name] = result
    return results


def test_the_checks_cover_the_multiplexer_and_every_sensor_in_channel_order():
    bus = FakeI2C()
    assert tuple(check.name for check in sensor_checks(bus, Multiplexer(bus))) == SCREEN_ORDER


def test_with_every_board_attached_every_module_passes():
    results = run_checks(make_boards())
    for name in SCREEN_ORDER:
        assert results[name].outcome == PASSED, f"{name}: {results[name].message}"
        assert results[name].passed


def test_the_pmsa003i_check_reads_two_whole_frames_and_logs_the_version():
    boards = make_boards()
    particle_sensor = boards["PMSA003I"]
    assert isinstance(particle_sensor, FakePmsa003i)
    logged = []
    result = run_checks(boards, logged)["PMSA003I"]
    assert result.outcome == PASSED, result.message
    assert particle_sensor.read_lengths == [32, 32]
    assert logged == ["PMSA003I on multiplexer channel 4: version 0x97, error code 0x00"]


def test_a_torn_frame_does_not_fail_the_pmsa003i_check():
    boards = make_boards()
    particle_sensor = boards["PMSA003I"]
    assert isinstance(particle_sensor, FakePmsa003i)
    particle_sensor.queue_reads(REAL_TORN_FRAMES[0], REAL_TORN_FRAMES[1])
    assert run_checks(boards)["PMSA003I"].outcome == PASSED


def test_a_pmsa003i_that_sends_only_torn_frames_is_not_found():
    boards = make_boards()
    particle_sensor = boards["PMSA003I"]
    assert isinstance(particle_sensor, FakePmsa003i)
    particle_sensor.queue_reads(*REAL_TORN_FRAMES[:3])
    result = run_checks(boards)["PMSA003I"]
    assert result.outcome == NOT_FOUND
    assert result.message.endswith("no good frame in 3 attempts; the last: torn frame"), result.message


def test_a_missing_pmsa003i_is_not_found():
    result = run_checks(without(make_boards(), "PMSA003I"))["PMSA003I"]
    assert result.outcome == NOT_FOUND
    assert not result.passed


def test_each_missing_board_fails_only_its_own_check():
    for missing_name in SENSOR_NAMES:
        results = run_checks(without(make_boards(), missing_name))
        assert results[missing_name].outcome == NOT_FOUND, missing_name
        for name in SENSOR_NAMES:
            if name != missing_name:
                assert results[name].outcome == PASSED, f"{name} without the {missing_name}: {results[name].message}"


def test_without_the_multiplexer_every_check_fails_as_not_found():
    results = run_checks(without(make_boards(), "PCA9548"))
    for name in SCREEN_ORDER:
        assert results[name].outcome == NOT_FOUND, f"{name}: {results[name].message}"


def test_an_empty_bus_fails_every_check_as_not_found():
    results = run_checks({})
    for name in SCREEN_ORDER:
        assert results[name].outcome == NOT_FOUND, f"{name}: {results[name].message}"


def run_one_check(boards: "dict[str, FakeDevice]", name: str) -> CheckResult:
    """Put `boards` on a fake bus and run only the check called `name`."""
    bus = FakeI2C(*boards.values())
    for check in sensor_checks(bus, Multiplexer(bus), lambda message: None):
        if check.name == name:
            return check.run()
    raise AssertionError(f"no check called {name}")


def test_a_missing_driver_reports_no_driver():
    # While call_without_module runs, no driver imports at all, so run only the check whose driver it hides. The
    # missing-board test shows that one failed check leaves the others alone.
    for sensor_name, driver_module in DRIVER_MODULES.items():
        result = call_without_module(driver_module, lambda name=sensor_name: run_one_check(make_boards(), name))
        assert result.outcome == DRIVER_MISSING, f"{sensor_name}: {result.message}"
        assert not result.passed
        assert driver_module in result.message


def test_a_board_that_answers_but_cannot_measure_does_not_respond():
    boards = make_boards()
    spectral_sensor = boards["AS7343"]
    assert isinstance(spectral_sensor, FakeAs7343)
    spectral_sensor.stuck = True
    result = run_checks(boards)["AS7343"]
    assert result.outcome == NOT_RESPONDING
    assert not result.passed
    assert "no result" in result.message


def test_a_failed_check_names_where_it_looked():
    results = run_checks(without(make_boards(), "BME690"))
    assert f"multiplexer channel {BME690_CHANNEL}" in results["BME690"].message
    assert "0x70" in run_checks({})["PCA9548"].message


def test_only_a_pass_counts_as_passed():
    for outcome in OUTCOMES:
        assert CheckResult("BME690", outcome, "").passed == (outcome == PASSED)


def test_a_sensor_whose_construction_fails_part_way_does_not_respond():
    """No wrapper raises SensorReadError from its constructor today, but run() must still return a result if one does,
    because a SensorError escaping a check would stop the application at start-up."""

    def open_failing_sensor(route: Route) -> object:
        raise SensorReadError(f"the sensor on {route} stopped answering while it was set up")

    def exercise(sensor: object):
        raise AssertionError("a sensor that failed to build must not be exercised")

    bus = FakeI2C(FakeMultiplexer())
    result = SensorCheck("BME690", Route(bus, Multiplexer(bus), BME690_CHANNEL), open_failing_sensor, exercise).run()
    assert result.outcome == NOT_RESPONDING
    assert "stopped answering" in result.message


def test_each_sensor_error_maps_to_the_outcome_its_row_shows():
    assert outcome_for_error(DriverMissingError("no module named 'breakout_scd41'")) == DRIVER_MISSING
    assert outcome_for_error(SensorNotFoundError("nothing answered")) == NOT_FOUND
    assert outcome_for_error(SensorReadError("the read failed")) == NOT_RESPONDING
    assert outcome_for_error(SensorError("something else failed")) == NOT_RESPONDING


def run_checks_on_wires(holder, with_guard: bool = True, clear_at_start_up: bool = True) -> "dict[str, CheckResult]":
    """Run every check, in screen order, on a full bus whose wires `holder` holds, as after the reset button was
    pressed on 2026-12-15. With a guard, start as the application does, with one bus clear."""
    lines = BusLines(holder)
    lines.connect()
    bus = FakeI2C(*make_boards().values(), lines=lines)
    guard = BusGuard(report=lambda message: None) if with_guard else None
    if guard is not None and clear_at_start_up:
        guard.clear("at start-up")
    results = {}
    for check in sensor_checks(bus, Multiplexer(bus, guard=guard), lambda message: None):
        results[check.name] = check.run()
    return results


def test_a_bus_stuck_at_start_up_fails_every_check_and_reaches_no_firmware_driver():
    # The BME690 and the SCD-41 use Pimoroni's C drivers, which never return on a stuck bus. The fake bindings raise
    # FirmwareDriverHangError there, which no check catches, so this test fails if a check lets one start.
    for holder, levels in ((BoardHoldingClock(), "SDA high, SCL low"), (BoardHoldingData(), "SDA low, SCL high")):
        results = run_checks_on_wires(holder)
        for name in SCREEN_ORDER:
            assert results[name].outcome == NOT_FOUND, f"{name} with {levels}: {results[name].outcome}"
            assert levels in results[name].message, f"{name}: {results[name].message}"


def test_a_stuck_bus_reaches_no_firmware_driver_even_without_a_guard():
    for holder in (BoardHoldingClock(), BoardHoldingData()):
        results = run_checks_on_wires(holder, with_guard=False)
        for name in SCREEN_ORDER:
            assert results[name].outcome == NOT_FOUND, f"{name}: {results[name].outcome}"
        assert "ETIMEDOUT" in results["BME690"].message, results["BME690"].message


def test_a_board_cut_off_mid_byte_by_a_reset_is_freed_at_start_up_and_every_module_passes():
    results = run_checks_on_wires(BoardStuckSending([0, 0, 0, 0, 0]))
    for name in SCREEN_ORDER:
        assert results[name].outcome == PASSED, f"{name}: {results[name].message}"


def test_the_first_check_frees_a_bus_that_nothing_cleared_at_start_up():
    results = run_checks_on_wires(BoardStuckSending([0, 0, 0, 0, 0]), clear_at_start_up=False)
    for name in SCREEN_ORDER:
        assert results[name].outcome == PASSED, f"{name}: {results[name].message}"


def test_only_the_drivers_without_a_timeout_announce_their_calls():
    # The BME690 and the SCD-41 use Pimoroni's C drivers. If the bus sticks inside one, the driver never returns, and
    # its announcement is then the last line in the log.
    lines = BusLines()
    lines.connect()
    reports = []
    guard = BusGuard(report=reports.append)
    guard.clear("at start-up")
    bus = FakeI2C(*make_boards().values(), lines=lines)
    for check in sensor_checks(bus, Multiplexer(bus, guard=guard), lambda message: None):
        assert check.run().outcome == PASSED, check.name
    announced = [report[len("bus: no-timeout call: ") :] for report in reports if "no-timeout call" in report]
    assert announced == [
        "BME690 opening on multiplexer channel 1",
        "BME690 reading on multiplexer channel 1",
        "SCD-41 opening on multiplexer channel 2",
        "SCD-41 reading the temperature offset on multiplexer channel 2",
    ], announced


def test_a_missing_multiplexer_says_why_it_was_not_found():
    results = run_checks(without(make_boards(), "PCA9548"))
    assert results["PCA9548"].outcome == NOT_FOUND
    assert "EIO" in results["PCA9548"].message, results["PCA9548"].message
