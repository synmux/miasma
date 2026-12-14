"""Tests for miasma.sensors.ds3231, running Peter Hinch's real driver against a model of the DS3231 on its channel."""

import machine
from assertions import expect_error
from fake_ds3231 import ENABLE_32KHZ, HOURS, MONTH, OSCILLATOR_STOP_FLAG, SECONDS, STATUS, WEEKDAY, FakeDs3231
from fake_i2c import FakeI2C, FakeMultiplexer
from missing_module import call_without_module

from miasma.multiplexer import DS3231_CHANNEL, Multiplexer, Route
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError
from miasma.sensors.ds3231 import Ds3231, day_of_week, day_of_year, days_in_month, to_bcd

# 2026-12-14 is a Monday, the 348th day of its year.
MONDAY_EVENING = (2026, 12, 14, 18, 30, 15)
MONDAY_EVENING_LOCALTIME = (2026, 12, 14, 18, 30, 15, 0, 348)
MONDAY_EVENING_REGISTERS = bytes((0x15, 0x30, 0x18, 0x01, 0x14, 0x12, 0x26))
RP2_START = (2021, 1, 1, 4, 0, 0, 0, 0)


def make_clock() -> "tuple[FakeDs3231, FakeI2C, Multiplexer, Ds3231]":
    chip = FakeDs3231(channel=DS3231_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Ds3231(Route(bus, multiplexer, DS3231_CHANNEL))


def test_to_bcd_packs_two_decimal_digits():
    assert to_bcd(59) == 0x59
    assert to_bcd(0) == 0x00
    assert to_bcd(7) == 0x07
    expect_error(ValueError, lambda: to_bcd(100))


def test_calendar_helpers_follow_the_gregorian_rules():
    assert day_of_week(2000, 1, 1) == 5
    assert day_of_week(2026, 12, 14) == 0
    assert day_of_week(2099, 12, 31) == 3
    assert day_of_year(2024, 3, 1) == 61
    assert day_of_year(2026, 3, 1) == 60
    assert day_of_year(2026, 12, 14) == 348
    assert days_in_month(2024, 2) == 29
    assert days_in_month(2026, 2) == 28
    assert days_in_month(2000, 2) == 29
    assert days_in_month(2100, 2) == 28
    assert days_in_month(2026, 4) == 30


def test_a_clock_whose_oscillator_stopped_reports_no_time():
    _, _, _, clock = make_clock()
    assert clock.read_time() is None


def test_set_time_writes_every_register_in_one_transfer_and_clears_the_stop_flag():
    chip, _, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    assert [write for write in chip.writes if write[0] == SECONDS] == [(SECONDS, MONDAY_EVENING_REGISTERS)]
    assert not chip.registers[STATUS] & OSCILLATOR_STOP_FLAG


def test_read_time_returns_a_localtime_tuple():
    _, _, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    assert clock.read_time() == MONDAY_EVENING_LOCALTIME


def test_set_time_takes_a_localtime_tuple_and_ignores_its_weekday_and_yearday():
    chip, _, _, clock = make_clock()
    clock.set_time((2026, 12, 14, 18, 30, 15, 6, 1))
    assert chip.registers[WEEKDAY] == 0x01
    assert clock.read_time() == MONDAY_EVENING_LOCALTIME


def test_read_time_works_out_the_weekday_from_the_date():
    chip, _, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    chip.registers[WEEKDAY] = 0x02
    assert clock.read_time() == MONDAY_EVENING_LOCALTIME


def test_set_time_rejects_times_the_clock_cannot_hold():
    chip, _, _, clock = make_clock()
    writes_before = len(chip.writes)
    for impossible in (
        (1999, 12, 31, 23, 59, 59),
        (2100, 1, 1, 0, 0, 0),
        (2026, 13, 1, 0, 0, 0),
        (2026, 2, 29, 0, 0, 0),
        (2026, 12, 0, 0, 0, 0),
        (2026, 12, 14, 24, 0, 0),
        (2026, 12, 14, 18, 60, 0),
        (2026, 12, 14, 18, 30, 60),
        (2026, 12, 14, 18, 30, 15.5),
    ):
        expect_error(ValueError, lambda impossible=impossible: clock.set_time(impossible))
    error = expect_error(ValueError, lambda: clock.set_time((2100, 1, 1, 0, 0, 0)))
    assert "year 2100" in str(error)
    assert len(chip.writes) == writes_before


def test_set_time_raises_when_the_oscillator_will_not_run():
    chip, _, _, clock = make_clock()
    chip.oscillator_stopped = True
    error = expect_error(SensorReadError, lambda: clock.set_time(MONDAY_EVENING))
    assert "oscillator" in str(error)


def test_a_clock_left_in_12_hour_mode_raises():
    chip, _, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    chip.registers[HOURS] = 0x40 | 0x20 | 0x06
    error = expect_error(SensorReadError, clock.read_time)
    assert "12-hour" in str(error)


def test_impossible_register_contents_raise():
    chip, _, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    chip.registers[MONTH] = 0x13
    expect_error(SensorReadError, clock.read_time)
    chip.set_time_registers(bytes((0x00, 0x00, 0x00, 0x01, 0x30, 0x02, 0x26)))
    error = expect_error(SensorReadError, clock.read_time)
    assert "day 30" in str(error)


def test_temperature_comes_from_the_driver_in_quarter_degrees():
    chip, _, _, clock = make_clock()
    chip.set_temperature(25.25)
    assert clock.temperature_celsius() == 25.25
    chip.set_temperature(-10.75)
    assert clock.temperature_celsius() == -10.75


def test_restore_system_clock_copies_a_valid_time():
    _, _, _, clock = make_clock()
    machine.RTC().datetime(RP2_START)
    clock.set_time(MONDAY_EVENING)
    assert clock.restore_system_clock()
    assert machine.RTC().datetime() == (2026, 12, 14, 0, 18, 30, 15, 0)


def test_restore_system_clock_leaves_the_system_clock_alone_when_the_time_is_invalid():
    _, _, _, clock = make_clock()
    machine.RTC().datetime(RP2_START)
    assert not clock.restore_system_clock()
    assert machine.RTC().datetime() == RP2_START


def test_save_system_clock_writes_the_system_time_to_the_clock():
    _, _, _, clock = make_clock()
    machine.RTC().datetime((2026, 12, 14, 0, 18, 30, 15, 0))
    clock.save_system_clock()
    assert clock.read_time() == MONDAY_EVENING_LOCALTIME


def test_the_32khz_output_switches_without_touching_the_stop_flag():
    chip, _, _, clock = make_clock()
    clock.set_32khz_output(False)
    assert not chip.registers[STATUS] & ENABLE_32KHZ
    assert chip.registers[STATUS] & OSCILLATOR_STOP_FLAG
    clock.set_time(MONDAY_EVENING)
    clock.set_32khz_output(True)
    assert chip.registers[STATUS] & ENABLE_32KHZ
    assert not chip.registers[STATUS] & OSCILLATOR_STOP_FLAG


def test_construction_without_a_clock_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Ds3231(Route(bus, Multiplexer(bus), DS3231_CHANNEL)))
    assert "DS3231" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeDs3231(channel=DS3231_CHANNEL))
    route = Route(bus, Multiplexer(bus), DS3231_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("ds3231_gen", lambda: Ds3231(route)))
    assert "ds3231_gen" in str(error)


def test_a_bus_failure_while_reading_raises_sensor_read_error():
    chip, bus, _, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    bus.devices.remove(chip)
    expect_error(SensorReadError, clock.read_time)
    expect_error(SensorReadError, clock.temperature_celsius)


def test_each_read_selects_the_clock_channel_again():
    _, _, multiplexer, clock = make_clock()
    clock.set_time(MONDAY_EVENING)
    multiplexer.select(0)
    assert clock.read_time() == MONDAY_EVENING_LOCALTIME
