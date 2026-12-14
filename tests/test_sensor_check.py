"""Tests for miasma.sensor_check, running every check against models of the boards on a fake bus.

The full bus matches the wiring: the PCA9548 on the hub, and one board per multiplexer channel, with the 9-DoF board's
two chips sharing IMU_CHANNEL. Each test builds it, takes boards away or breaks one, and runs the checks in screen
order, as the sensor check screen does.
"""

from fake_as3935 import FakeAs3935
from fake_as7343 import FakeAs7343
from fake_bme690 import FakeBme690
from fake_ds3231 import FakeDs3231
from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer
from fake_icp10125 import FakeIcp10125
from fake_lis3mdl import FakeLis3mdl
from fake_lsm6dsox import FakeLsm6dsox
from fake_scd41 import FakeScd41
from missing_module import call_without_module

from miasma.multiplexer import (
    AS3935_CHANNEL,
    AS7343_CHANNEL,
    BME690_CHANNEL,
    DS3231_CHANNEL,
    ICP10125_CHANNEL,
    IMU_CHANNEL,
    PMSA003I_CHANNEL,
    SCD41_CHANNEL,
    Multiplexer,
    Route,
)
from miasma.sensor_check import (
    DRIVER_MISSING,
    NO_CODE,
    NOT_FOUND,
    NOT_RESPONDING,
    OUTCOMES,
    PASSED,
    PMSA003I_ADDRESS,
    CheckResult,
    SensorCheck,
    sensor_checks,
)
from miasma.sensors.common import SensorReadError

SCREEN_ORDER = (
    "PCA9548",
    "ICP-10125",
    "BME690",
    "SCD-41",
    "LSM6DSOX",
    "LIS3MDL",
    "PMSA003I",
    "AS7343",
    "DS3231",
    "AS3935",
)
SENSOR_NAMES = SCREEN_ORDER[1:]
NAMES_WITH_CODE = tuple(name for name in SENSOR_NAMES if name != "PMSA003I")

# The driver module each wrapper imports when it builds its sensor. The ICP-10125 and AS7343 wrappers need none.
DRIVER_MODULES = {
    "BME690": "breakout_bme69x",
    "SCD-41": "breakout_scd41",
    "LSM6DSOX": "lsm6dsox",
    "LIS3MDL": "micropython_lis3mdl",
    "DS3231": "ds3231_gen",
    "AS3935": "DFRobot_AS3935_Lib",
}


def make_boards() -> "dict[str, FakeDevice]":
    """Every board on the bill of materials that sits on the Qw/ST bus, keyed by the name its row shows. The
    PMSA003I needs no model yet, because its check only looks for an answer at its address."""
    return {
        "PCA9548": FakeMultiplexer(),
        "ICP-10125": FakeIcp10125(channel=ICP10125_CHANNEL),
        "BME690": FakeBme690(channel=BME690_CHANNEL),
        "SCD-41": FakeScd41(channel=SCD41_CHANNEL),
        "LSM6DSOX": FakeLsm6dsox(channel=IMU_CHANNEL),
        "LIS3MDL": FakeLis3mdl(channel=IMU_CHANNEL),
        "PMSA003I": FakeDevice(PMSA003I_ADDRESS, channel=PMSA003I_CHANNEL),
        "AS7343": FakeAs7343(channel=AS7343_CHANNEL),
        "DS3231": FakeDs3231(channel=DS3231_CHANNEL),
        "AS3935": FakeAs3935(channel=AS3935_CHANNEL),
    }


def run_checks(boards: "dict[str, FakeDevice]") -> "dict[str, CheckResult]":
    """Put `boards` on a fake bus, run every check in screen order, and return the results by name."""
    bus = FakeI2C(*boards.values())
    results = {}
    for check in sensor_checks(bus, Multiplexer(bus)):
        result = check.run()
        assert result.name == check.name
        results[check.name] = result
    return results


def without(boards: "dict[str, FakeDevice]", *names: str) -> "dict[str, FakeDevice]":
    return {name: board for name, board in boards.items() if name not in names}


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
