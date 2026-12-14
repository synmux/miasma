"""Tests for miasma.sensors.lis3mdl, running jposada202020's driver against a model of the LIS3MDL."""

import time

from assertions import close_to, expect_error
from fake_clock import with_sleep_ms_returning_early
from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer
from fake_lis3mdl import CTRL_REG1, CTRL_REG2, CTRL_REG3, CTRL_REG4, CTRL_REG5, FakeLis3mdl
from fake_lsm6dsox import FakeLsm6dsox
from micropython_lis3mdl.lis3mdl import LIS3MDL
from missing_module import call_without_module

from miasma.multiplexer import IMU_CHANNEL, Multiplexer, Route
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError
from miasma.sensors.lis3mdl import CONVERSION_MS, SAMPLE_TIMEOUT_MS, Lis3mdl, field_microtesla
from miasma.sensors.lsm6dsox import Lsm6dsox

# One sample period at the wrapper's 10 Hz.
SAMPLE_PERIOD_MS = 100


def make_route(*chips) -> "tuple[FakeI2C, FakeMultiplexer, Multiplexer, Route]":
    multiplexer_chip = FakeMultiplexer()
    bus = FakeI2C(multiplexer_chip, *chips)
    multiplexer = Multiplexer(bus)
    return bus, multiplexer_chip, multiplexer, Route(bus, multiplexer, IMU_CHANNEL)


def make_magnetometer(**settings) -> "tuple[FakeLis3mdl, FakeI2C, Multiplexer, Lis3mdl]":
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    bus, _, multiplexer, route = make_route(chip)
    return chip, bus, multiplexer, Lis3mdl(route, **settings)


def control_registers(chip: FakeLis3mdl) -> "tuple[int, ...]":
    return tuple(chip.registers[register] for register in (CTRL_REG1, CTRL_REG2, CTRL_REG3, CTRL_REG4, CTRL_REG5))


def test_field_follows_st_sensitivity_at_every_range():
    assert field_microtesla(6842, 4) == 100.0
    assert field_microtesla(-3421, 8) == -100.0
    assert field_microtesla(2281, 12) == 100.0
    assert field_microtesla(1711, 16) == 100.0
    assert close_to(field_microtesla(500, 4), 7.307804735)


def test_construction_writes_ultra_high_performance_at_10_hz_with_block_data_update():
    chip, _, _, magnetometer = make_magnetometer()
    assert control_registers(chip) == (0x70, 0x00, 0x00, 0x0C, 0x40)
    assert (magnetometer.address, magnetometer.range_gauss) == (0x1C, 4)


def test_each_range_reaches_the_chip():
    for range_gauss, range_setting in ((8, 0x20), (12, 0x40), (16, 0x60)):
        chip, _, _, magnetometer = make_magnetometer(range_gauss=range_gauss)
        assert chip.registers[CTRL_REG2] == range_setting
        assert magnetometer.range_gauss == range_gauss


def test_construction_returns_once_a_sample_at_the_new_settings_has_arrived():
    # ±16 gauss, so a sample at the ±4 gauss that the driver starts the chip at cannot pass for one at the new range.
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    chip.field_microtesla = (100.0, -200.0, 300.0)
    _, _, _, route = make_route(chip)
    started_ms = time.ticks_ms()
    magnetometer = Lis3mdl(route, range_gauss=16)
    assert time.ticks_diff(time.ticks_ms(), started_ms) < 20
    started_ms = time.ticks_ms()
    assert magnetometer.read().field_microtesla == (100.0, -200.0, 300.0)
    assert time.ticks_diff(time.ticks_ms(), started_ms) == 0


def test_read_converts_every_axis_at_the_configured_range():
    chip, _, _, magnetometer = make_magnetometer(range_gauss=16)
    chip.field_microtesla = (300.0, -1600.0, 0.0)
    time.sleep_ms(SAMPLE_PERIOD_MS)
    assert magnetometer.read().field_microtesla == (300.0, -1600.0, 0.0)


def test_read_waits_for_a_sample_it_has_not_returned_before():
    chip, _, _, magnetometer = make_magnetometer()
    chip.field_microtesla = (100.0, 0.0, 0.0)
    assert magnetometer.read().field_microtesla == (0.0, 0.0, 0.0)
    started_ms = time.ticks_ms()
    assert magnetometer.read().field_microtesla == (100.0, 0.0, 0.0)
    assert 0 < time.ticks_diff(time.ticks_ms(), started_ms) <= SAMPLE_PERIOD_MS


def test_a_read_raises_when_no_new_sample_arrives():
    chip, _, _, magnetometer = make_magnetometer()
    chip.stalled = True
    magnetometer.read()
    started_ms = time.ticks_ms()
    error = expect_error(SensorReadError, magnetometer.read)
    assert "no sample" in str(error)
    assert time.ticks_diff(time.ticks_ms(), started_ms) >= SAMPLE_TIMEOUT_MS


def test_construction_discards_a_sample_left_from_before():
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    chip.leave_stale_sample((1000, 2000, 3000))
    chip.field_microtesla = (100.0, -50.0, 200.0)
    _, _, _, route = make_route(chip)
    assert Lis3mdl(route).read().field_microtesla == (100.0, -50.0, 200.0)


def test_a_conversion_under_way_at_power_down_does_not_reach_a_read():
    chip, bus, multiplexer, _ = make_magnetometer(range_gauss=4)
    chip.field_microtesla = (100.0, 0.0, 0.0)
    # Stop the clock 1 to 2 ms before the next ±4 gauss sample lands, while the chip is converting it.
    time.sleep_ms(int(chip.ms_until_next_sample()) - 1)
    magnetometer = Lis3mdl(Route(bus, multiplexer, IMU_CHANNEL), range_gauss=16)
    assert magnetometer.read().field_microtesla == (100.0, 0.0, 0.0)


def test_sleep_powers_the_chip_down_and_keeps_its_settings():
    chip, _, _, magnetometer = make_magnetometer(range_gauss=8)
    magnetometer.sleep()
    assert control_registers(chip) == (0x70, 0x20, 0x03, 0x0C, 0x40)
    error = expect_error(SensorReadError, magnetometer.read)
    assert "asleep" in str(error)


def test_wake_starts_the_chip_and_waits_for_a_fresh_sample():
    chip, _, _, magnetometer = make_magnetometer()
    magnetometer.sleep()
    chip.field_microtesla = (-100.0, 50.0, 0.0)
    magnetometer.wake()
    assert control_registers(chip) == (0x70, 0x00, 0x00, 0x0C, 0x40)
    assert magnetometer.read().field_microtesla == (-100.0, 50.0, 0.0)


def test_a_chip_that_never_converts_raises_after_the_timeout():
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    chip.stalled = True
    _, _, _, route = make_route(chip)
    started_ms = time.ticks_ms()
    error = expect_error(SensorNotFoundError, lambda: Lis3mdl(route))
    assert "no sample" in str(error)
    assert time.ticks_diff(time.ticks_ms(), started_ms) >= SAMPLE_TIMEOUT_MS
    chip.stalled = False
    magnetometer = Lis3mdl(route)
    magnetometer.sleep()
    chip.stalled = True
    error = expect_error(SensorReadError, magnetometer.wake)
    assert "no sample" in str(error)
    expect_error(SensorReadError, magnetometer.read)


def test_a_chip_that_lost_its_settings_raises_until_wake():
    chip, _, _, magnetometer = make_magnetometer(range_gauss=12)
    chip.power_cycle()
    error = expect_error(SensorReadError, magnetometer.read)
    assert "settings" in str(error)
    chip.field_microtesla = (0.0, 0.0, 200.0)
    magnetometer.wake()
    assert control_registers(chip) == (0x70, 0x40, 0x00, 0x0C, 0x40)
    assert magnetometer.read().field_microtesla == (0.0, 0.0, 200.0)
    chip.registers[CTRL_REG5] = 0x00
    expect_error(SensorReadError, magnetometer.read)


def test_invalid_settings_raise_value_error_before_touching_the_bus():
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    _, multiplexer_chip, _, route = make_route(chip)
    mask_writes_before = len(multiplexer_chip.mask_writes)
    for construct in (
        lambda: Lis3mdl(route, address=0x1D),
        lambda: Lis3mdl(route, range_gauss=2),
        lambda: Lis3mdl(route, range_gauss=10),
    ):
        expect_error(ValueError, construct)
    error = expect_error(ValueError, lambda: Lis3mdl(route, range_gauss=10))
    assert "range" in str(error)
    assert chip.writes == []
    assert len(multiplexer_chip.mask_writes) == mask_writes_before


def test_the_alternate_address_works():
    chip = FakeLis3mdl(address=0x1E, channel=IMU_CHANNEL)
    _, _, _, route = make_route(chip)
    expect_error(SensorNotFoundError, lambda: Lis3mdl(route))
    magnetometer = Lis3mdl(route, address=0x1E)
    chip.field_microtesla = (0.0, 100.0, 0.0)
    time.sleep_ms(SAMPLE_PERIOD_MS)
    assert magnetometer.read().field_microtesla == (0.0, 100.0, 0.0)


def test_construction_without_a_chip_raises_sensor_not_found():
    _, _, _, route = make_route()
    error = expect_error(SensorNotFoundError, lambda: Lis3mdl(route))
    assert "LIS3MDL" in str(error)


def test_another_chip_at_the_address_raises_sensor_not_found():
    _, _, _, route = make_route(FakeLis3mdl(channel=IMU_CHANNEL, identity=0x33))
    expect_error(SensorNotFoundError, lambda: Lis3mdl(route))


def test_construction_without_the_driver_package_raises_driver_missing():
    _, _, _, route = make_route(FakeLis3mdl(channel=IMU_CHANNEL))
    error = expect_error(DriverMissingError, lambda: call_without_module("micropython_lis3mdl", lambda: Lis3mdl(route)))
    assert "micropython_lis3mdl" in str(error)


def test_a_bus_failure_raises_sensor_read_error():
    chip, bus, _, magnetometer = make_magnetometer()
    bus.devices.remove(chip)
    expect_error(SensorReadError, magnetometer.read)
    expect_error(SensorReadError, magnetometer.sleep)
    expect_error(SensorReadError, magnetometer.wake)


def test_each_read_selects_the_imu_channel_again():
    chip, _, multiplexer, magnetometer = make_magnetometer()
    chip.field_microtesla = (0.0, 0.0, -100.0)
    time.sleep_ms(SAMPLE_PERIOD_MS)
    multiplexer.select(0)
    assert magnetometer.read().field_microtesla == (0.0, 0.0, -100.0)


def test_the_magnetometer_and_the_imu_share_the_channel():
    magnetometer_chip = FakeLis3mdl(channel=IMU_CHANNEL)
    imu_chip = FakeLsm6dsox(channel=IMU_CHANNEL)
    _, _, _, route = make_route(magnetometer_chip, imu_chip)
    magnetometer_chip.field_microtesla = (100.0, 0.0, 0.0)
    magnetometer = Lis3mdl(route)
    imu = Lsm6dsox(route)
    imu_chip.set_counts(temperature=256)
    assert magnetometer.read().field_microtesla == (100.0, 0.0, 0.0)
    assert imu.read().temperature_celsius == 26.0
    magnetometer.sleep()
    assert imu.read().temperature_celsius == 26.0


def test_the_driver_misreads_its_own_settings():
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    _, _, _, route = make_route(chip)
    route.select()
    driver = LIS3MDL(route.i2c)
    # The constructor starts continuous conversion at the power-on settings: low-power mode at 10 Hz.
    assert (chip.registers[CTRL_REG1], chip.registers[CTRL_REG3]) == (0x10, 0x00)
    assert driver.data_rate == "RATE_155_HZ"
    magnetometer = Lis3mdl(route)
    route.select()
    expect_error(IndexError, lambda: driver.data_rate)
    magnetometer.sleep()
    route.select()
    expect_error(IndexError, lambda: driver.operation_mode)


class TimedBus(FakeI2C):
    """A fake bus that records when each register write happens, on the fake clock, in µs."""

    def __init__(self, *devices: FakeDevice):
        super().__init__(*devices)
        self.timed_writes = []

    def writeto_mem(self, address: int, register: int, buffer: bytes, addrsize: int = 8):
        self.timed_writes.append((time.ticks_diff(time.ticks_us(), 0), register, bytes(buffer)))
        return super().writeto_mem(address, register, buffer, addrsize)


def test_wake_waits_out_a_whole_conversion_after_powering_down_even_when_sleep_ms_returns_early():
    chip = FakeLis3mdl(channel=IMU_CHANNEL)
    bus = TimedBus(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    magnetometer = Lis3mdl(Route(bus, multiplexer, IMU_CHANNEL))
    magnetometer.sleep()
    bus.timed_writes.clear()
    with_sleep_ms_returning_early(magnetometer.wake)
    power_down_index = bus.timed_writes.index(
        next(write for write in bus.timed_writes if write[1:] == (CTRL_REG3, b"\x03"))
    )
    power_down_us = bus.timed_writes[power_down_index][0]
    next_write_us = bus.timed_writes[power_down_index + 1][0]
    assert next_write_us - power_down_us >= CONVERSION_MS * 1000
