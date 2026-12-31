"""Tests for miasma.sensors.as7343, against a register-level model of the AS7343 behind the PCA9548."""

import time

from assertions import close_to, expect_error
from fake_as7343 import CFG0, CFG20, ENABLE, LED, PON, REG_BANK, SP_EN, WEN, FakeAs7343
from fake_i2c import FakeI2C, FakeMultiplexer

from miasma.multiplexer import AS7343_CHANNEL, Multiplexer, Route
from miasma.sensors.as7343 import (
    CHANNELS_BY_WAVELENGTH,
    DEFAULT_ASTEP,
    DEFAULT_ATIME,
    DEFAULT_GAIN,
    PEAK_RESPONSIVITY_COUNTS,
    TYPICAL_RESPONSIVITY_COUNTS,
    As7343,
    basic_counts,
    full_scale_count,
    integration_time_ms,
    irradiance_mw_per_m2,
    saturation_count,
)
from miasma.sensors.common import SensorNotFoundError, SensorReadError

DEFAULT_INTEGRATION_TIME_MS = 50.04


def make_sensor() -> "tuple[FakeAs7343, FakeI2C, Multiplexer, As7343]":
    chip = FakeAs7343(channel=AS7343_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, As7343(Route(bus, multiplexer, AS7343_CHANNEL))


def test_integration_time_and_full_scale_follow_the_datasheet():
    assert close_to(integration_time_ms(DEFAULT_ATIME, DEFAULT_ASTEP), DEFAULT_INTEGRATION_TIME_MS)
    assert close_to(integration_time_ms(0, 999), 2.78)
    assert full_scale_count(DEFAULT_ATIME, DEFAULT_ASTEP) == 18_000
    assert full_scale_count(255, 65_534) == 65_535


def test_basic_counts_remove_gain_and_integration_time():
    assert close_to(basic_counts(12_800, 256, 50.0), 1.0)


def test_irradiance_follows_each_bands_peak_responsivity():
    for channel_name, responsivity_counts in PEAK_RESPONSIVITY_COUNTS.items():
        reference_basic_counts = basic_counts(responsivity_counts, 1024, 27.8)
        assert close_to(irradiance_mw_per_m2(channel_name, reference_basic_counts), 155.0), channel_name


def test_peak_responsivity_follows_the_datasheets_curves_at_the_led_tables_overall_scale():
    visible = ("F1", "F2", "FZ", "F3", "F4", "F5", "FY", "FXL", "F6", "F7")
    led_total = sum(TYPICAL_RESPONSIVITY_COUNTS[name] for name in visible)
    peak_total = sum(PEAK_RESPONSIVITY_COUNTS[name] for name in visible)
    assert close_to(peak_total, led_total, 1e-3)
    for first, second in (("F1", "F2"), ("F2", "FZ"), ("FZ", "F3"), ("F3", "F4"), ("F6", "F7")):
        assert PEAK_RESPONSIVITY_COUNTS[first] < PEAK_RESPONSIVITY_COUNTS[second], (first, second)


def test_the_475_nm_band_no_longer_outweighs_its_neighbours():
    # Under the LED test table, F3's 770 counts made the same light read nearly three times brighter at 475 nm than
    # at 450 nm. Figure 11 puts F3's peak above FZ's.
    same_counts = 1.0
    assert irradiance_mw_per_m2("F3", same_counts) < irradiance_mw_per_m2("FZ", same_counts)


def test_channels_by_wavelength_lists_all_twelve_spectral_channels_once():
    assert len(CHANNELS_BY_WAVELENGTH) == 12
    assert sorted(CHANNELS_BY_WAVELENGTH) == sorted(TYPICAL_RESPONSIVITY_COUNTS)


def test_read_returns_every_spectral_channel_by_default():
    chip, _, _, sensor = make_sensor()
    reading = sensor.read()
    assert reading.raw_counts == chip.raw_counts
    assert reading.gain == DEFAULT_GAIN
    assert close_to(reading.integration_time_ms, DEFAULT_INTEGRATION_TIME_MS)
    assert not reading.saturated


def test_read_normalises_each_channel():
    chip, _, _, sensor = make_sensor()
    reading = sensor.read()
    basic = reading.basic_counts
    irradiance = reading.irradiance_mw_per_m2
    assert basic is not None
    assert irradiance is not None
    for channel_name, raw_count in chip.raw_counts.items():
        expected_basic = raw_count / (DEFAULT_GAIN * DEFAULT_INTEGRATION_TIME_MS)
        assert close_to(basic[channel_name], expected_basic), channel_name
        assert close_to(irradiance[channel_name], irradiance_mw_per_m2(channel_name, expected_basic)), channel_name


def test_six_and_twelve_channel_modes_report_only_what_they_measure():
    _, _, _, sensor = make_sensor()
    sensor.configure(channel_count=6)
    assert sorted(sensor.read().raw_counts) == ["FXL", "FY", "FZ", "NIR"]
    sensor.configure(channel_count=12)
    assert sorted(sensor.read().raw_counts) == ["F2", "F3", "F4", "F6", "FXL", "FY", "FZ", "NIR"]


def test_configure_reaches_the_chip_before_the_measurement_starts():
    chip, _, _, sensor = make_sensor()
    sensor.configure(gain=1024, atime=3, astep=0x1234, channel_count=12)
    reading = sensor.read()
    assert chip.measurement_configurations == [{"gain_code": 11, "atime": 3, "astep": 0x1234, "auto_smux": 2}]
    assert reading.gain == 1024
    assert close_to(reading.integration_time_ms, 4 * 0x1235 * 2.78 / 1000)


def test_the_default_configuration_is_written_on_every_read():
    chip, _, _, sensor = make_sensor()
    sensor.read()
    sensor.read()
    expected = {"gain_code": 9, "atime": DEFAULT_ATIME, "astep": DEFAULT_ASTEP, "auto_smux": 3}
    assert chip.measurement_configurations == [expected, expected]


def test_half_gain_is_available():
    chip, _, _, sensor = make_sensor()
    sensor.configure(gain=0.5)
    sensor.read()
    assert chip.measurement_configurations[-1]["gain_code"] == 0


def test_configure_rejects_settings_the_chip_cannot_take_and_keeps_the_last_good_ones():
    chip, _, _, sensor = make_sensor()
    sensor.configure(gain=64)
    expect_error(ValueError, lambda: sensor.configure(gain=3))
    expect_error(ValueError, lambda: sensor.configure(gain=4096))
    expect_error(ValueError, lambda: sensor.configure(atime=256))
    expect_error(ValueError, lambda: sensor.configure(atime=-1))
    expect_error(ValueError, lambda: sensor.configure(astep=65_535))
    expect_error(ValueError, lambda: sensor.configure(atime=0, astep=0))
    expect_error(ValueError, lambda: sensor.configure(astep=599.5))  # pyright: ignore[reportArgumentType] - on purpose
    expect_error(ValueError, lambda: sensor.configure(channel_count=8))
    sensor.read()
    assert chip.measurement_configurations[-1]["gain_code"] == 7


def test_construction_stops_a_measurement_left_running_and_turns_the_led_off():
    chip = FakeAs7343(channel=AS7343_CHANNEL)
    chip.registers[ENABLE] = PON | SP_EN | WEN
    chip.registers[LED] = 0x80 | 0x0A
    bus = FakeI2C(FakeMultiplexer(), chip)
    As7343(Route(bus, Multiplexer(bus), AS7343_CHANNEL))
    assert chip.registers[ENABLE] == 0
    assert not chip.led_on
    assert chip.registers[LED] == 0x0A


def test_the_sensor_sleeps_between_reads():
    chip, _, _, sensor = make_sensor()
    assert chip.asleep
    sensor.read()
    assert chip.asleep


def test_read_waits_for_every_auto_smux_cycle():
    chip, _, _, sensor = make_sensor()
    chip.cycle_overhead_ms = 40
    started_ms = time.ticks_ms()
    reading = sensor.read()
    assert reading.raw_counts == chip.raw_counts
    assert time.ticks_diff(time.ticks_ms(), started_ms) >= 3 * (DEFAULT_INTEGRATION_TIME_MS + 40)


def test_saturation_reported_by_the_chip_withholds_the_normalised_values():
    chip, _, _, sensor = make_sensor()
    chip.analog_saturation = True
    reading = sensor.read()
    assert reading.saturated
    assert reading.basic_counts is None
    assert reading.irradiance_mw_per_m2 is None
    assert reading.raw_counts == chip.raw_counts


def test_a_channel_at_full_scale_counts_as_saturated_without_the_chips_flag():
    chip, _, _, sensor = make_sensor()
    chip.flags_digital_saturation = False
    chip.raw_counts["NIR"] = 20_000
    reading = sensor.read()
    assert reading.raw_counts["NIR"] == 18_000
    assert reading.saturated
    assert reading.basic_counts is None


def test_a_channel_clipped_just_below_full_scale_counts_as_saturated():
    # On 2026-12-17 the real chip held four bands at one level, somewhere from 17,995 to 17,999 counts, through 28 logged
    # readings. It raised no flag, and Miasma took them for good ones.
    chip, _, _, sensor = make_sensor()
    chip.flags_digital_saturation = False
    for shortfall in (1, 5):
        chip.clips_below_full_scale_by = shortfall
        chip.raw_counts["FY"] = 20_000
        reading = sensor.read()
        assert reading.raw_counts["FY"] == 18_000 - shortfall
        assert reading.saturated
        assert reading.basic_counts is None
        assert reading.irradiance_mw_per_m2 is None


def test_a_bright_channel_below_the_clipping_level_is_a_good_reading():
    chip, _, _, sensor = make_sensor()
    chip.raw_counts["FY"] = 17_900
    reading = sensor.read()
    assert not reading.saturated
    assert reading.basic_counts is not None


def test_the_saturation_count_leaves_room_below_every_full_scale():
    assert saturation_count(DEFAULT_ATIME, DEFAULT_ASTEP) == 17_982
    assert saturation_count(255, 65_534) == 65_470
    assert saturation_count(0, 499) == 499


def test_a_measurement_that_never_finishes_raises_and_puts_the_sensor_to_sleep():
    chip, _, _, sensor = make_sensor()
    chip.stuck = True
    error = expect_error(SensorReadError, sensor.read)
    assert "AS7343" in str(error)
    assert chip.asleep


def test_a_failed_read_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    error = expect_error(SensorReadError, sensor.read)
    assert "AS7343" in str(error)


def test_read_recovers_when_register_bank_one_was_left_selected():
    chip, _, _, sensor = make_sensor()
    chip.registers[CFG0] |= REG_BANK
    assert sensor.read().raw_counts == chip.raw_counts


def test_construction_leaves_register_bank_zero_selected():
    chip, _, _, _ = make_sensor()
    assert chip.registers[CFG0] & REG_BANK == 0


def test_reads_keep_the_other_settings_that_share_a_register():
    chip, _, _, sensor = make_sensor()
    low_power = 0x20
    flicker_fifo_8_bit = 0x80
    chip.registers[CFG0] |= low_power
    chip.registers[CFG20] = flicker_fifo_8_bit
    sensor.read()
    assert chip.registers[CFG0] == low_power
    assert chip.registers[CFG20] == flicker_fifo_8_bit | (3 << 5)


def test_each_read_selects_the_sensor_channel_again():
    chip, _, multiplexer, sensor = make_sensor()
    multiplexer.select(4)
    assert sensor.read().raw_counts == chip.raw_counts


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: As7343(Route(bus, Multiplexer(bus), AS7343_CHANNEL)))
    assert "AS7343" in str(error)


def test_a_chip_with_another_part_id_is_not_taken_for_an_as7343():
    bus = FakeI2C(FakeMultiplexer(), FakeAs7343(channel=AS7343_CHANNEL, part_id=0x24))
    error = expect_error(SensorNotFoundError, lambda: As7343(Route(bus, Multiplexer(bus), AS7343_CHANNEL)))
    assert "0x24" in str(error)
