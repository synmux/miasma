"""Tests for miasma.sensors.icp10125, against a model of the ICP-10125 behind multiplexer channel 1."""

from assertions import expect_error
from fake_i2c import FakeI2C, FakeMultiplexer
from fake_icp10125 import FakeIcp10125
from missing_module import call_without_module

from miasma.multiplexer import ICP10125_CHANNEL, Multiplexer, Route
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError
from miasma.sensors.icp10125 import (
    LOW_NOISE,
    LOW_POWER,
    MEASUREMENT_MODES,
    NORMAL,
    ULTRA_LOW_NOISE,
    Icp10125,
)


def make_sensor(mode: int = NORMAL) -> "tuple[FakeIcp10125, FakeI2C, Multiplexer, Icp10125]":
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Icp10125(Route(bus, multiplexer, ICP10125_CHANNEL), mode)


def test_read_returns_pressure_in_pascals_and_temperature_in_celsius():
    _, _, _, sensor = make_sensor()
    reading = sensor.read()
    assert reading.pressure_pa == 100_812.5
    assert reading.temperature_celsius == 22.25


def test_read_uses_normal_mode_by_default():
    chip, _, _, sensor = make_sensor()
    sensor.read()
    assert chip.commands == [NORMAL]
    assert sensor.mode == NORMAL


def test_each_mode_sends_its_own_measurement_command():
    assert MEASUREMENT_MODES == (LOW_POWER, NORMAL, LOW_NOISE, ULTRA_LOW_NOISE)
    for mode in MEASUREMENT_MODES:
        chip, _, _, sensor = make_sensor(mode)
        sensor.read()
        assert chip.commands == [mode]


def test_set_mode_changes_the_next_measurement():
    chip, _, _, sensor = make_sensor()
    sensor.set_mode(ULTRA_LOW_NOISE)
    sensor.read()
    assert chip.commands == [ULTRA_LOW_NOISE]
    assert sensor.mode == ULTRA_LOW_NOISE


def test_an_unknown_mode_raises_value_error():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    route = Route(bus, Multiplexer(bus), ICP10125_CHANNEL)
    expect_error(ValueError, lambda: Icp10125(route, 0x1234))
    sensor = Icp10125(route)
    expect_error(ValueError, lambda: sensor.set_mode(0x1234))
    assert sensor.mode == NORMAL


def test_a_failed_crc_raises_sensor_read_error():
    chip, _, _, sensor = make_sensor()
    chip.corrupt_next_reading = True
    error = expect_error(SensorReadError, sensor.read)
    assert "ICP-10125" in str(error)
    assert "CRC" in str(error)
    assert sensor.read().pressure_pa == 100_812.5


def test_a_sensor_that_stops_answering_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    expect_error(SensorReadError, sensor.read)


def test_each_read_selects_the_sensor_channel_again():
    _, _, multiplexer, sensor = make_sensor()
    multiplexer.select(0)
    assert sensor.read().pressure_pa == 100_812.5


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Icp10125(Route(bus, Multiplexer(bus), ICP10125_CHANNEL)))
    assert "ICP-10125" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeIcp10125(channel=ICP10125_CHANNEL))
    route = Route(bus, Multiplexer(bus), ICP10125_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("breakout_icp10125", lambda: Icp10125(route)))
    assert "breakout_icp10125" in str(error)
