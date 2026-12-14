"""Tests for miasma.sensors.as3935, running DFRobot's real driver against a model of the AS3935 behind the PCA9548."""

import time

from assertions import expect_error
from fake_as3935 import (
    AFE_GAIN,
    CALIBRATION_DONE,
    INTERRUPT,
    LIGHTNING_SETTINGS,
    MASK_DISTURBER,
    OSCILLATOR,
    SRCO_CALIBRATION,
    THRESHOLDS,
    TRCO_CALIBRATION,
    FakeAs3935,
)
from fake_clock import elapsed_us_with_sleep_ms_returning_early
from fake_i2c import FakeI2C, FakeMultiplexer
from missing_module import call_without_module

from miasma.multiplexer import AS3935_CHANNEL, Multiplexer, Route
from miasma.sensors.as3935 import (
    CALIBRATION_DISPLAY_MS,
    DEFAULT_TUNING_CAPACITANCE_PF,
    INTERRUPT_DISTURBER,
    INTERRUPT_LIGHTNING,
    INTERRUPT_NOISE_TOO_HIGH,
    LCO_STARTUP_MS,
    As3935,
    distance_km,
    strike_energy,
)
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError

# The wrapper's wait after PRESET_DEFAULT, for which the datasheet gives no figure.
PRESET_WAIT_MS = 3
INDOOR_AFE_GAIN = 0x24
OUTDOOR_AFE_GAIN = 0x1C


def make_sensor(indoor: bool = True) -> "tuple[FakeAs3935, FakeI2C, Multiplexer, As3935]":
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, As3935(Route(bus, multiplexer, AS3935_CHANNEL), indoor=indoor)


def test_distance_codes_are_kilometres_with_three_exceptions():
    assert distance_km(0x14) == 20
    assert distance_km(0x05) == 5
    assert distance_km(0x01) == 0
    assert distance_km(0x3F) is None
    assert distance_km(0x00) is None
    assert distance_km(0xC8) == 8


def test_strike_energy_joins_the_three_registers_into_21_bits():
    assert strike_energy(0x34, 0x12, 0xFF) == 0x1F1234


def test_construction_resets_tunes_powers_up_and_calibrates():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    chip.registers[THRESHOLDS] = 0x7F
    bus = FakeI2C(FakeMultiplexer(), chip)
    As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL))
    assert chip.registers[THRESHOLDS] == 0x22
    assert chip.registers[OSCILLATOR] == DEFAULT_TUNING_CAPACITANCE_PF // 8
    assert chip.registers[AFE_GAIN] == INDOOR_AFE_GAIN
    assert not chip.powered_down
    assert chip.calibrations == 1
    assert chip.registers[TRCO_CALIBRATION] == CALIBRATION_DONE
    assert chip.registers[SRCO_CALIBRATION] == CALIBRATION_DONE


def test_construction_can_set_the_outdoor_gain():
    chip, _, _, _ = make_sensor(indoor=False)
    assert chip.registers[AFE_GAIN] == OUTDOOR_AFE_GAIN


def test_poll_returns_none_when_nothing_happened():
    _, _, _, sensor = make_sensor()
    assert sensor.poll() is None


def test_poll_reports_a_strike_once_with_its_distance_and_energy():
    chip, _, _, sensor = make_sensor()
    chip.strike(0x0E, 0x01_2345)
    event = sensor.poll()
    assert event is not None
    assert event.kind == INTERRUPT_LIGHTNING
    assert event.lightning
    assert event.distance_km == 14
    assert event.distance_code == 0x0E
    assert not event.storm_overhead
    assert event.energy == 0x01_2345
    assert sensor.poll() is None


def test_a_storm_overhead_or_out_of_range_is_reported_as_such():
    chip, _, _, sensor = make_sensor()
    chip.strike(0x01, 500)
    overhead = sensor.poll()
    assert overhead is not None
    assert overhead.storm_overhead
    assert overhead.distance_km == 0
    chip.strike(0x3F, 500)
    distant = sensor.poll()
    assert distant is not None
    assert distant.distance_km is None
    assert not distant.storm_overhead


def test_lightning_flagged_alongside_another_event_still_carries_its_data():
    chip, _, _, sensor = make_sensor()
    chip.strike(0x08, 900)
    chip.pending_interrupt = INTERRUPT_LIGHTNING | INTERRUPT_NOISE_TOO_HIGH
    event = sensor.poll()
    assert event is not None
    assert event.kind == INTERRUPT_LIGHTNING | INTERRUPT_NOISE_TOO_HIGH
    assert event.lightning
    assert event.energy == 900
    assert event.distance_km == 8


def test_poll_reports_disturbers_and_noise_without_lightning_data():
    chip, _, _, sensor = make_sensor()
    chip.disturb()
    disturber = sensor.poll()
    assert disturber is not None
    assert disturber.kind == INTERRUPT_DISTURBER
    assert not disturber.lightning
    assert disturber.energy is None
    assert disturber.distance_km is None
    chip.report_noise()
    noise = sensor.poll()
    assert noise is not None
    assert noise.kind == INTERRUPT_NOISE_TOO_HIGH


def test_an_undocumented_interrupt_code_is_reported_as_it_is():
    chip, _, _, sensor = make_sensor()
    chip.pending_interrupt = 0x02
    event = sensor.poll()
    assert event is not None
    assert event.kind == 0x02
    assert event.energy is None
    assert event.distance_code is None


def test_storm_distance_is_none_before_the_first_estimate():
    _, _, _, sensor = make_sensor()
    assert sensor.storm_distance_km() is None


def test_storm_distance_reads_the_current_estimate():
    chip, _, _, sensor = make_sensor()
    chip.strike(0x1B, 100)
    sensor.poll()
    assert sensor.storm_distance_km() == 27


def test_sleep_powers_down_and_wake_powers_up_and_recalibrates():
    chip, _, _, sensor = make_sensor()
    sensor.sleep()
    assert chip.powered_down
    sensor.wake()
    assert not chip.powered_down
    assert chip.calibrations == 2


def test_reads_are_refused_while_asleep():
    chip, _, _, sensor = make_sensor()
    sensor.sleep()
    reads_before = chip.register_reads
    expect_error(SensorReadError, sensor.poll)
    expect_error(SensorReadError, sensor.storm_distance_km)
    assert chip.register_reads == reads_before


def test_a_failed_calibration_stops_construction():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    chip.calibration_fails = True
    bus = FakeI2C(FakeMultiplexer(), chip)
    error = expect_error(SensorNotFoundError, lambda: As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL)))
    assert "calibration failed" in str(error)


def test_a_chip_that_rejects_every_write_is_not_built():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    chip.rejects_writes = True
    bus = FakeI2C(FakeMultiplexer(), chip)
    expect_error(SensorNotFoundError, lambda: As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL)))


def test_a_slow_calibration_is_waited_for():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    chip.calibration_lag_ms = 5
    bus = FakeI2C(FakeMultiplexer(), chip)
    As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL))
    assert chip.calibrations == 1


def test_a_calibration_that_never_finishes_stops_construction_in_bounded_time():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    chip.calibration_never_finishes = True
    bus = FakeI2C(FakeMultiplexer(), chip)
    started_ms = time.ticks_ms()
    error = expect_error(SensorNotFoundError, lambda: As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL)))
    assert "did not finish" in str(error)
    assert time.ticks_diff(time.ticks_ms(), started_ms) <= 100


def test_a_failed_calibration_on_wake_raises_sensor_read_error():
    chip, _, _, sensor = make_sensor()
    sensor.sleep()
    chip.calibration_fails = True
    expect_error(SensorReadError, sensor.wake)


def test_a_write_the_driver_swallows_is_caught_by_reading_it_back():
    chip, _, _, sensor = make_sensor()
    chip.rejects_writes = True
    error = expect_error(SensorReadError, lambda: sensor.set_noise_floor(5))
    assert "noise floor" in str(error)


def test_settings_reach_their_bits():
    chip, _, _, sensor = make_sensor()
    sensor.set_noise_floor(5)
    sensor.set_watchdog_threshold(9)
    assert chip.registers[THRESHOLDS] == 0x59
    sensor.set_minimum_strikes(9)
    sensor.set_spike_rejection(11)
    assert chip.registers[LIGHTNING_SETTINGS] & 0x3F == 0x2B
    sensor.set_disturber_detection(False)
    assert chip.registers[INTERRUPT] & MASK_DISTURBER
    sensor.set_disturber_detection(True)
    assert not chip.registers[INTERRUPT] & MASK_DISTURBER
    sensor.set_indoor(False)
    assert chip.registers[AFE_GAIN] == OUTDOOR_AFE_GAIN


def test_settings_reject_values_the_chip_cannot_take():
    chip, _, _, sensor = make_sensor()
    expect_error(ValueError, lambda: sensor.set_noise_floor(8))
    expect_error(ValueError, lambda: sensor.set_watchdog_threshold(16))
    expect_error(ValueError, lambda: sensor.set_spike_rejection(-1))
    expect_error(ValueError, lambda: sensor.set_minimum_strikes(3))
    expect_error(ValueError, lambda: sensor.set_tuning_capacitance(100))
    expect_error(ValueError, lambda: sensor.set_tuning_capacitance(128))
    assert chip.registers[THRESHOLDS] == 0x22


def test_changing_the_tuning_capacitance_recalibrates():
    chip, _, _, sensor = make_sensor()
    sensor.set_tuning_capacitance(40)
    assert chip.registers[OSCILLATOR] & 0x0F == 5
    assert chip.calibrations == 2


def test_clear_statistics_toggles_the_bit_and_leaves_it_high():
    chip, _, _, sensor = make_sensor()
    sensor.clear_statistics()
    assert chip.statistics_clears == 1
    assert chip.registers[LIGHTNING_SETTINGS] & 0x40


def test_construction_rejects_an_address_the_board_cannot_have():
    bus = FakeI2C(FakeMultiplexer(), FakeAs3935(channel=AS3935_CHANNEL))
    expect_error(ValueError, lambda: As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL), address=0x04))


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: As3935(Route(bus, Multiplexer(bus), AS3935_CHANNEL)))
    assert "AS3935" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeAs3935(channel=AS3935_CHANNEL))
    route = Route(bus, Multiplexer(bus), AS3935_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("DFRobot_AS3935_Lib", lambda: As3935(route)))
    assert "DFRobot_AS3935_Lib" in str(error)


def test_a_bus_failure_while_polling_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    expect_error(SensorReadError, sensor.poll)


def test_each_poll_selects_the_sensor_channel_again():
    chip, _, multiplexer, sensor = make_sensor()
    multiplexer.select(0)
    chip.strike(0x0A, 7)
    event = sensor.poll()
    assert event is not None
    assert event.distance_km == 10


def test_construction_and_wake_wait_their_whole_times_even_when_sleep_ms_returns_early():
    chip = FakeAs3935(channel=AS3935_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    route = Route(bus, Multiplexer(bus), AS3935_CHANNEL)
    sensors = []
    elapsed_us = elapsed_us_with_sleep_ms_returning_early(lambda: sensors.append(As3935(route)))
    assert elapsed_us >= (PRESET_WAIT_MS + LCO_STARTUP_MS + CALIBRATION_DISPLAY_MS) * 1000
    sensor = sensors[0]
    sensor.sleep()
    assert elapsed_us_with_sleep_ms_returning_early(sensor.wake) >= (LCO_STARTUP_MS + CALIBRATION_DISPLAY_MS) * 1000
