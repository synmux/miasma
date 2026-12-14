"""Tests for miasma.sensor_check, running every check against models of the boards on a fake bus.

tests/fake_boards.py builds the full bus as wired. Each test builds it, takes boards away or breaks one, and runs the
checks in screen order, as the sensor check screen does.
"""

from fake_as7343 import FakeAs7343
from fake_boards import DRIVER_MODULES, NAMES_WITH_CODE, SCREEN_ORDER, SENSOR_NAMES, make_boards, without
from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer
from missing_module import call_without_module

from miasma.multiplexer import BME690_CHANNEL, Multiplexer, Route
from miasma.sensor_check import (
    DRIVER_MISSING,
    NO_CODE,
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


def run_checks(boards: "dict[str, FakeDevice]") -> "dict[str, CheckResult]":
    """Put `boards` on a fake bus, run every check in screen order, and return the results by name."""
    bus = FakeI2C(*boards.values())
    results = {}
    for check in sensor_checks(bus, Multiplexer(bus)):
        result = check.run()
        assert result.name == check.name
        results[check.name] = result
    return results


def test_the_checks_cover_the_multiplexer_and_every_sensor_in_channel_order():
    bus = FakeI2C()
    assert tuple(check.name for check in sensor_checks(bus, Multiplexer(bus))) == SCREEN_ORDER


def test_with_every_board_attached_every_module_with_code_passes():
    results = run_checks(make_boards())
    for name in ("PCA9548",) + NAMES_WITH_CODE:
        assert results[name].outcome == PASSED, f"{name}: {results[name].message}"
        assert results[name].passed


def test_the_pmsa003i_never_passes_while_miasma_has_no_code_for_it():
    result = run_checks(make_boards())["PMSA003I"]
    assert result.outcome == NO_CODE
    assert not result.passed
    assert "0x12" in result.message


def test_a_missing_pmsa003i_is_not_found():
    result = run_checks(without(make_boards(), "PMSA003I"))["PMSA003I"]
    assert result.outcome == NOT_FOUND
    assert not result.passed


def test_each_missing_board_fails_only_its_own_check():
    for missing_name in SENSOR_NAMES:
        results = run_checks(without(make_boards(), missing_name))
        assert results[missing_name].outcome == NOT_FOUND, missing_name
        for name in NAMES_WITH_CODE:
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
    for check in sensor_checks(bus, Multiplexer(bus)):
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
