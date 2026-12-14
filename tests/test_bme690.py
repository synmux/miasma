"""Tests for miasma.sensors.bme690, against a model of the BME690 behind multiplexer channel 0."""

from assertions import expect_error
from fake_bme690 import FakeBme690
from fake_i2c import FakeI2C, FakeMultiplexer
from missing_module import call_without_module

from miasma.multiplexer import BME690_CHANNEL, Multiplexer, Route
from miasma.sensors.bme690 import (
    BME690_ALTERNATE_ADDRESS,
    DEFAULT_HEATER_DURATION_MS,
    DEFAULT_HEATER_TEMPERATURE_C,
    FILTER_COEFF_3,
    FILTER_COEFF_OFF,
    MAX_HEATER_DURATION_MS,
    MAX_HEATER_TEMPERATURE_C,
    OVERSAMPLING_1X,
    OVERSAMPLING_2X,
    OVERSAMPLING_4X,
    OVERSAMPLING_16X,
    STANDBY_TIME_OFF,
    Bme690,
)
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError


def make_sensor() -> "tuple[FakeBme690, FakeI2C, Multiplexer, Bme690]":
    chip = FakeBme690(channel=BME690_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Bme690(Route(bus, multiplexer, BME690_CHANNEL))


def test_read_returns_temperature_pressure_humidity_and_gas_resistance():
    _, _, _, sensor = make_sensor()
    reading = sensor.read()
    assert reading.temperature_celsius == 23.5
    assert reading.pressure_pa == 100_950.0
    assert reading.relative_humidity_percent == 41.75
    assert reading.gas_resistance_ohms == 152_300.0
    assert reading.gas_valid
    assert reading.heater_stable


def test_gas_resistance_is_none_when_the_gas_measurement_is_invalid():
    chip, _, _, sensor = make_sensor()
    chip.gas_valid = False
    reading = sensor.read()
    assert reading.gas_resistance_ohms is None
    assert not reading.gas_valid
    assert reading.temperature_celsius == 23.5


def test_gas_resistance_is_none_when_the_heater_did_not_reach_its_target():
    chip, _, _, sensor = make_sensor()
    chip.heater_stable = False
    reading = sensor.read()
    assert reading.gas_resistance_ohms is None
    assert not reading.heater_stable


def test_read_heats_to_300_c_for_100_ms_by_default():
    chip, _, _, sensor = make_sensor()
    sensor.read()
    assert chip.heater_requests == [(DEFAULT_HEATER_TEMPERATURE_C, DEFAULT_HEATER_DURATION_MS)]
    assert (DEFAULT_HEATER_TEMPERATURE_C, DEFAULT_HEATER_DURATION_MS) == (300, 100)


def test_set_heater_changes_the_next_read_and_sends_whole_numbers():
    chip, _, _, sensor = make_sensor()
    sensor.set_heater(320.4, 150.0)
    sensor.read()
    assert chip.heater_requests == [(320, 150)]


def test_set_heater_rejects_settings_the_sensor_cannot_take():
    _, _, _, sensor = make_sensor()
    expect_error(ValueError, lambda: sensor.set_heater(0.5, 100))
    expect_error(ValueError, lambda: sensor.set_heater(MAX_HEATER_TEMPERATURE_C + 1, 100))
    expect_error(ValueError, lambda: sensor.set_heater(300, 0))
    expect_error(ValueError, lambda: sensor.set_heater(300, MAX_HEATER_DURATION_MS + 1))
    sensor.set_heater(MAX_HEATER_TEMPERATURE_C, MAX_HEATER_DURATION_MS)


def test_a_rejected_heater_setting_leaves_the_previous_one():
    chip, _, _, sensor = make_sensor()
    expect_error(ValueError, lambda: sensor.set_heater(500, 100))
    sensor.read()
    assert chip.heater_requests == [(300, 100)]


def test_configure_with_no_arguments_restores_the_drivers_start_up_configuration():
    chip, _, _, sensor = make_sensor()
    start_up_configuration = dict(chip.configuration)
    sensor.configure()
    assert chip.configuration == start_up_configuration
    assert chip.configuration == {
        "filter": FILTER_COEFF_OFF,
        "standby_time": STANDBY_TIME_OFF,
        "os_humidity": OVERSAMPLING_16X,
        "os_pressure": OVERSAMPLING_1X,
        "os_temp": OVERSAMPLING_2X,
    }


def test_configure_sends_every_setting_so_the_bindings_defaults_never_apply():
    chip, _, _, sensor = make_sensor()
    sensor.configure(pressure_oversampling=OVERSAMPLING_4X, filter_coefficient=FILTER_COEFF_3)
    assert chip.configuration == {
        "filter": FILTER_COEFF_3,
        "standby_time": STANDBY_TIME_OFF,
        "os_humidity": OVERSAMPLING_16X,
        "os_pressure": OVERSAMPLING_4X,
        "os_temp": OVERSAMPLING_2X,
    }


def test_configure_rejects_unknown_settings_and_skipped_measurements():
    chip, _, _, sensor = make_sensor()
    before = dict(chip.configuration)
    expect_error(ValueError, lambda: sensor.configure(temperature_oversampling=0))
    expect_error(ValueError, lambda: sensor.configure(humidity_oversampling=6))
    expect_error(ValueError, lambda: sensor.configure(filter_coefficient=8))
    assert chip.configuration == before


def test_read_duration_follows_boschs_formula():
    _, _, _, sensor = make_sensor()
    assert sensor.read_duration_ms() == 142.59
    sensor.configure(temperature_oversampling=OVERSAMPLING_16X, pressure_oversampling=OVERSAMPLING_16X)
    sensor.set_heater(300, 20)
    assert sensor.read_duration_ms() == (20_000 + 48 * 1963 + 477 * 9 + 1000) / 1000


def test_a_failed_read_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    error = expect_error(SensorReadError, sensor.read)
    assert "BME690" in str(error)


def test_configure_cannot_detect_a_missing_sensor_but_the_next_read_does():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    sensor.configure()
    expect_error(SensorReadError, sensor.read)


def test_each_read_selects_the_sensor_channel_again():
    _, _, multiplexer, sensor = make_sensor()
    multiplexer.select(4)
    assert sensor.read().pressure_pa == 100_950.0


def test_the_alternate_address_works():
    chip = FakeBme690(BME690_ALTERNATE_ADDRESS, channel=BME690_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    sensor = Bme690(Route(bus, Multiplexer(bus), BME690_CHANNEL), BME690_ALTERNATE_ADDRESS)
    assert sensor.read().temperature_celsius == 23.5


def test_an_address_the_bme690_cannot_have_raises_value_error():
    bus = FakeI2C(FakeMultiplexer(), FakeBme690(channel=BME690_CHANNEL))
    expect_error(ValueError, lambda: Bme690(Route(bus, Multiplexer(bus), BME690_CHANNEL), 0x50))


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Bme690(Route(bus, Multiplexer(bus), BME690_CHANNEL)))
    assert "BME690" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeBme690(channel=BME690_CHANNEL))
    route = Route(bus, Multiplexer(bus), BME690_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("breakout_bme69x", lambda: Bme690(route)))
    assert "breakout_bme69x" in str(error)
