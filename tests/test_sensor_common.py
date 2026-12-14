"""Tests for miasma.sensors.common: opening a driver on a route, and turning bus failures into sensor errors."""

from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer

from miasma.multiplexer import Multiplexer, Route
from miasma.sensors.common import (
    DriverMissingError,
    SensorError,
    SensorNotFoundError,
    SensorReadError,
    check_settings,
    ensure_awake,
    open_on_route,
    read_register,
    run_on_route,
    write_register,
)

SENSOR_ADDRESS = 0x62
SENSOR_CHANNEL = 3


def make_route() -> "tuple[FakeI2C, Route]":
    bus = FakeI2C(FakeMultiplexer(), FakeDevice(SENSOR_ADDRESS, channel=SENSOR_CHANNEL))
    return bus, Route(bus, Multiplexer(bus), SENSOR_CHANNEL)


def raise_error(error: Exception):
    raise error


def test_open_on_route_selects_the_channel_before_building_the_driver():
    bus, route = make_route()
    driver = open_on_route(route, "SCD-41", lambda: bus.scan())
    assert SENSOR_ADDRESS in driver


def test_open_on_route_reports_a_bus_error_as_sensor_not_found():
    _, route = make_route()
    for driver_error in (OSError(5), RuntimeError("BreakoutSCD41: breakout not found when initialising")):
        try:
            open_on_route(route, "SCD-41", lambda error=driver_error: raise_error(error))
        except SensorNotFoundError as error:
            assert "SCD-41" in str(error)
            assert "multiplexer channel 3" in str(error)
            continue
        raise AssertionError(f"{driver_error!r} did not become SensorNotFoundError")


def test_open_on_route_reports_a_missing_driver_module_separately():
    _, route = make_route()
    try:
        open_on_route(route, "DS3231", lambda: raise_error(ImportError("no module named 'ds3231_gen'")))
    except DriverMissingError as error:
        assert isinstance(error, SensorNotFoundError)
        assert "ds3231_gen" in str(error)
        return
    raise AssertionError("a missing driver module did not become DriverMissingError")


def test_run_on_route_selects_the_channel_before_each_operation():
    bus, route = make_route()
    assert SENSOR_ADDRESS in run_on_route(route, "SCD-41", "reading", lambda: bus.scan())


def test_run_on_route_reports_a_bus_error_as_a_read_error():
    _, route = make_route()
    for driver_error in (OSError(5), RuntimeError("SCD41: Reading failed.")):
        try:
            run_on_route(route, "SCD-41", "reading", lambda error=driver_error: raise_error(error))
        except SensorReadError as error:
            assert isinstance(error, SensorError)
            assert "SCD-41" in str(error)
            assert "reading" in str(error)
            continue
        raise AssertionError(f"{driver_error!r} did not become SensorReadError")


def test_run_on_route_reports_a_multiplexer_failure_as_a_read_error():
    bus = FakeI2C(FakeMultiplexer())
    route = Route(bus, Multiplexer(bus), SENSOR_CHANNEL)
    bus.devices.clear()
    try:
        run_on_route(route, "SCD-41", "reading", lambda: None)
    except SensorReadError:
        return
    raise AssertionError("a vanished multiplexer did not become SensorReadError")


def test_run_on_route_lets_programming_errors_through():
    _, route = make_route()
    try:
        run_on_route(route, "SCD-41", "setting the offset", lambda: raise_error(ValueError("offset out of range")))
    except ValueError:
        return
    raise AssertionError("a ValueError was swallowed or converted")


def test_write_register_and_read_register_move_one_byte():
    device = FakeDevice(SENSOR_ADDRESS)
    bus = FakeI2C(device)
    write_register(bus, SENSOR_ADDRESS, 0x10, 0xAB)
    assert device.writes == [(0x10, b"\xab")]
    assert read_register(bus, SENSOR_ADDRESS, 0x10) == 0xAB
    device.registers[0x11] = 0x07
    assert read_register(bus, SENSOR_ADDRESS, 0x11) == 0x07


def test_ensure_awake_raises_only_while_asleep():
    _, route = make_route()
    ensure_awake(route, "LSM6DSOX", False, "a read")
    try:
        ensure_awake(route, "LSM6DSOX", True, "a read")
    except SensorReadError as error:
        assert "LSM6DSOX" in str(error)
        assert "refused a read while asleep" in str(error)
        assert "wake()" in str(error)
        return
    raise AssertionError("an asleep sensor did not raise SensorReadError")


def test_check_settings_accepts_matching_settings_and_raises_on_any_difference():
    device = FakeDevice(SENSOR_ADDRESS)
    bus = FakeI2C(device)
    device.write_registers(0x10, b"\x4a\x4c\x44")
    check_settings(bus, SENSOR_ADDRESS, 0x10, b"\x4a\x4c\x44")
    device.registers[0x12] = 0x04
    try:
        check_settings(bus, SENSOR_ADDRESS, 0x10, b"\x4a\x4c\x44")
    except RuntimeError as error:
        assert "settings" in str(error)
        return
    raise AssertionError("a changed setting did not raise RuntimeError")
