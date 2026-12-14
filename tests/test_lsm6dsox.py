"""Tests for miasma.sensors.lsm6dsox, running micropython-lib's real driver against a model of the LSM6DSOX."""

import time

from assertions import close_to, expect_error
from fake_clock import elapsed_us_with_sleep_ms_returning_early
from fake_i2c import FakeI2C, FakeMultiplexer
from fake_lsm6dsox import BDU, CTRL1_XL, CTRL2_G, CTRL3_C, CTRL8_XL, IF_INC, FakeLsm6dsox
from lsm6dsox import LSM6DSOX
from missing_module import call_without_module

from miasma.multiplexer import IMU_CHANNEL, Multiplexer, Route
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError
from miasma.sensors.lsm6dsox import (
    Lsm6dsox,
    acceleration_m_per_s2,
    rotation_dps,
    settling_time_ms,
    temperature_celsius,
)

STANDARD_GRAVITY = 9.80665


def expected_m_per_s2(counts: int, milli_g_per_count: float) -> float:
    return counts * milli_g_per_count / 1000 * STANDARD_GRAVITY


def make_imu(**settings) -> "tuple[FakeLsm6dsox, FakeI2C, Multiplexer, Lsm6dsox]":
    chip = FakeLsm6dsox(channel=IMU_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Lsm6dsox(Route(bus, multiplexer, IMU_CHANNEL), **settings)


def test_acceleration_follows_st_sensitivity_at_every_range():
    assert close_to(acceleration_m_per_s2(1, 2), expected_m_per_s2(1, 0.061))
    assert close_to(acceleration_m_per_s2(8197, 4), expected_m_per_s2(8197, 0.122))
    assert close_to(acceleration_m_per_s2(-4098, 8), expected_m_per_s2(-4098, 0.244))
    assert close_to(acceleration_m_per_s2(-32768, 16), expected_m_per_s2(-32768, 0.488))


def test_rotation_follows_st_sensitivity_not_full_scale_over_32768():
    assert close_to(rotation_dps(1000, 2000), 70.0)
    assert close_to(rotation_dps(-4, 250), -0.035)
    assert close_to(rotation_dps(32767, 500), 573.4225)
    assert close_to(rotation_dps(100, 1000), 3.5)


def test_temperature_counts_256_per_degree_from_25_degrees():
    assert temperature_celsius(0) == 25.0
    assert temperature_celsius(256) == 26.0
    assert temperature_celsius(-1280) == 20.0
    assert temperature_celsius(64) == 25.25


def test_settling_time_covers_the_gyroscope_start_and_three_samples():
    assert settling_time_ms(104) == 99
    assert settling_time_ms(12.5) == 310
    assert settling_time_ms(26) == 186
    assert settling_time_ms(833) == 74


def test_construction_writes_the_default_configuration():
    chip, _, _, imu = make_imu()
    assert chip.registers[CTRL1_XL] == 0x4A
    assert chip.registers[CTRL2_G] == 0x4C
    assert chip.registers[CTRL3_C] == BDU | IF_INC
    assert chip.registers[CTRL8_XL] == 0x09
    assert (imu.address, imu.acceleration_range_g, imu.rotation_range_dps, imu.data_rate_hz) == (0x6A, 4, 2000, 104)


def test_other_ranges_and_rates_reach_the_chip():
    chip, _, _, _ = make_imu(acceleration_range_g=16, rotation_range_dps=250, data_rate_hz=12.5)
    assert chip.registers[CTRL1_XL] == 0x16
    assert chip.registers[CTRL2_G] == 0x10
    chip, _, _, _ = make_imu(acceleration_range_g=2, rotation_range_dps=500, data_rate_hz=52)
    assert chip.registers[CTRL1_XL] == 0x32
    assert chip.registers[CTRL2_G] == 0x34
    chip, _, _, _ = make_imu(acceleration_range_g=8, rotation_range_dps=1000, data_rate_hz=833)
    assert chip.registers[CTRL1_XL] == 0x7E
    assert chip.registers[CTRL2_G] == 0x78


def test_construction_waits_for_the_sensors_to_settle():
    started_ms = time.ticks_ms()
    _, _, _, imu = make_imu(data_rate_hz=26)
    assert time.ticks_diff(time.ticks_ms(), started_ms) >= settling_time_ms(26)
    imu.read()


def test_read_converts_every_axis_and_the_temperature_from_one_sample():
    chip, _, _, imu = make_imu()
    chip.set_counts(temperature=-1280, rotation=(1000, -2000, 3000), acceleration=(8197, -16394, 4098))
    reading = imu.read()
    assert len(reading.rotation_dps) == 3
    assert all(close_to(actual, expected) for actual, expected in zip(reading.rotation_dps, (70.0, -140.0, 210.0)))
    expected_acceleration = [expected_m_per_s2(counts, 0.122) for counts in (8197, -16394, 4098)]
    assert len(reading.acceleration_m_per_s2) == 3
    assert all(
        close_to(actual, expected) for actual, expected in zip(reading.acceleration_m_per_s2, expected_acceleration)
    )
    assert reading.temperature_celsius == 20.0


def test_read_scales_by_the_configured_full_scales():
    chip, _, _, imu = make_imu(acceleration_range_g=16, rotation_range_dps=250)
    chip.set_counts(rotation=(-4, 0, 0), acceleration=(2049, 0, 0))
    reading = imu.read()
    assert close_to(reading.rotation_dps[0], -0.035)
    assert close_to(reading.acceleration_m_per_s2[0], expected_m_per_s2(2049, 0.488))


def test_the_driver_reads_rotation_12_8_percent_low_where_the_wrapper_does_not():
    chip = FakeLsm6dsox(channel=IMU_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    Route(bus, multiplexer, IMU_CHANNEL).select()
    driver = LSM6DSOX(bus)
    time.sleep_ms(settling_time_ms(104))
    chip.set_counts(rotation=(1000, 0, 0), acceleration=(8197, 0, 0))
    assert close_to(driver.gyro()[0], 1000 * 2000 / 32768)
    assert close_to(driver.gyro()[0] / rotation_dps(1000, 2000), 0.8719, 1e-4)
    assert close_to(driver.accel()[0] * STANDARD_GRAVITY, acceleration_m_per_s2(8197, 4), 1e-3)


def test_sleep_powers_both_sensors_down_and_keeps_their_ranges():
    chip, _, _, imu = make_imu()
    imu.sleep()
    assert chip.registers[CTRL1_XL] == 0x0A
    assert chip.registers[CTRL2_G] == 0x0C
    error = expect_error(SensorReadError, imu.read)
    assert "asleep" in str(error)


def test_wake_restores_the_configuration_and_waits_for_the_sensors_to_settle():
    chip, _, _, imu = make_imu()
    chip.set_counts(rotation=(1000, 0, 0))
    imu.sleep()
    started_ms = time.ticks_ms()
    imu.wake()
    assert time.ticks_diff(time.ticks_ms(), started_ms) >= settling_time_ms(104)
    assert (chip.registers[CTRL1_XL], chip.registers[CTRL2_G], chip.registers[CTRL3_C]) == (0x4A, 0x4C, BDU | IF_INC)
    assert close_to(imu.read().rotation_dps[0], 70.0)


def test_a_chip_that_lost_its_settings_raises_until_wake():
    chip, _, _, imu = make_imu()
    chip.power_cycle()
    error = expect_error(SensorReadError, imu.read)
    assert "settings" in str(error)
    imu.wake()
    assert chip.registers[CTRL8_XL] == 0x09
    imu.read()
    chip.registers[CTRL3_C] = IF_INC
    expect_error(SensorReadError, imu.read)


def test_invalid_settings_raise_value_error_before_touching_the_bus():
    chip = FakeLsm6dsox(channel=IMU_CHANNEL)
    multiplexer_chip = FakeMultiplexer()
    bus = FakeI2C(multiplexer_chip, chip)
    route = Route(bus, Multiplexer(bus), IMU_CHANNEL)
    mask_writes_before = len(multiplexer_chip.mask_writes)
    for construct in (
        lambda: Lsm6dsox(route, address=0x6C),
        lambda: Lsm6dsox(route, acceleration_range_g=3),
        lambda: Lsm6dsox(route, rotation_range_dps=125),
        lambda: Lsm6dsox(route, data_rate_hz=1.6),
        lambda: Lsm6dsox(route, data_rate_hz=6.66),
        lambda: Lsm6dsox(route, data_rate_hz=888),
        lambda: Lsm6dsox(route, data_rate_hz=0),
    ):
        expect_error(ValueError, construct)
    error = expect_error(ValueError, lambda: Lsm6dsox(route, data_rate_hz=1.6))
    assert "data rate" in str(error)
    assert chip.writes == []
    assert len(multiplexer_chip.mask_writes) == mask_writes_before


def test_the_alternate_address_works():
    chip = FakeLsm6dsox(address=0x6B, channel=IMU_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    route = Route(bus, Multiplexer(bus), IMU_CHANNEL)
    expect_error(SensorNotFoundError, lambda: Lsm6dsox(route))
    imu = Lsm6dsox(route, address=0x6B)
    chip.set_counts(temperature=256)
    assert imu.read().temperature_celsius == 26.0


def test_construction_without_a_chip_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Lsm6dsox(Route(bus, Multiplexer(bus), IMU_CHANNEL)))
    assert "LSM6DSOX" in str(error)


def test_another_chip_at_the_address_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer(), FakeLsm6dsox(channel=IMU_CHANNEL, identity=0x69))
    expect_error(SensorNotFoundError, lambda: Lsm6dsox(Route(bus, Multiplexer(bus), IMU_CHANNEL)))


def test_a_reset_that_never_finishes_raises_sensor_not_found():
    chip = FakeLsm6dsox(channel=IMU_CHANNEL)
    chip.reset_sticks = True
    bus = FakeI2C(FakeMultiplexer(), chip)
    error = expect_error(SensorNotFoundError, lambda: Lsm6dsox(Route(bus, Multiplexer(bus), IMU_CHANNEL)))
    assert "reset" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeLsm6dsox(channel=IMU_CHANNEL))
    route = Route(bus, Multiplexer(bus), IMU_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("lsm6dsox", lambda: Lsm6dsox(route)))
    assert "lsm6dsox" in str(error)


def test_a_bus_failure_raises_sensor_read_error():
    chip, bus, _, imu = make_imu()
    bus.devices.remove(chip)
    expect_error(SensorReadError, imu.read)
    expect_error(SensorReadError, imu.sleep)
    expect_error(SensorReadError, imu.wake)


def test_each_read_selects_the_imu_channel_again():
    chip, _, multiplexer, imu = make_imu()
    chip.set_counts(temperature=512)
    multiplexer.select(0)
    assert imu.read().temperature_celsius == 27.0


def test_wake_waits_the_whole_settling_time_even_when_sleep_ms_returns_early():
    _, _, _, imu = make_imu()
    imu.sleep()
    elapsed_us = elapsed_us_with_sleep_ms_returning_early(imu.wake)
    assert elapsed_us >= settling_time_ms(imu.data_rate_hz) * 1000
