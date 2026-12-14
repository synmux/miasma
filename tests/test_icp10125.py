"""Tests for miasma.sensors.icp10125, against a model of the ICP-10125's commands behind the PCA9548.

The expected pressures come from the conversion code in TDK InvenSense datasheet DS-000329, section 5.12, run under
CPython on the same inputs. They are not computed from the wrapper.
"""

import time

import fake_clock
from assertions import close_to, expect_error
from fake_i2c import FakeI2C, FakeMultiplexer
from fake_icp10125 import (
    OTHER_SENSOR_ID_REPLY,
    READ_CALIBRATION,
    READ_ID,
    REAL_CALIBRATION_REPLIES,
    REAL_MEASUREMENT_REPLY,
    SET_CALIBRATION_POINTER,
    SOFT_RESET,
    SYNTHETIC_CALIBRATION_REPLIES,
    SYNTHETIC_MEASUREMENT_REPLY,
    WRONG_PRODUCT_ID_REPLY,
    FakeIcp10125,
    flip_bit,
)
from missing_module import call_without_module

from miasma.multiplexer import ICP10125_CHANNEL, Multiplexer, Route
from miasma.sensors.common import SensorNotFoundError, SensorReadError
from miasma.sensors.icp10125 import (
    CONVERSION_TIME_US,
    ICP10125_PRODUCT_CODE,
    LOW_NOISE,
    LOW_POWER,
    MEASUREMENT_MODES,
    NORMAL,
    ULTRA_LOW_NOISE,
    Icp10125,
    crc8,
    pressure_pa,
    temperature_celsius,
)

# The datasheet's sample inputs (section 5.13) and the result of its conversion code for them.
DATASHEET_CALIBRATION = (1000, 2000, 3000, 4000)
DATASHEET_RAW_PRESSURE = 8_000_000
DATASHEET_RAW_TEMPERATURE = 32_000
DATASHEET_PRESSURE_PA = 78_650.67171829578
DATASHEET_TEMPERATURE_CELSIUS = 40.44921875

# The datasheet's conversion of the real and synthetic replies in fake_icp10125.
REAL_PRESSURE_PA = 100_145.14025028396
REAL_TEMPERATURE_CELSIUS = 28.387527465820312
# What the firmware's breakout_icp10125 makes of the same real reply: it drops P_LMSB, 0xf8 there.
FIRMWARE_DECODE_OF_REAL_PRESSURE_PA = 100_143.80526598857
SYNTHETIC_PRESSURE_PA = 94_904.5619345161
SYNTHETIC_TEMPERATURE_CELSIUS = 24.998931884765625

TIGHT_TOLERANCE = 1e-9


def make_sensor(mode: int = NORMAL, **chip_settings) -> "tuple[FakeIcp10125, FakeI2C, Multiplexer, Icp10125]":
    chip = FakeIcp10125(channel=ICP10125_CHANNEL, **chip_settings)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Icp10125(Route(bus, multiplexer, ICP10125_CHANNEL), mode)


def make_route(chip: FakeIcp10125) -> Route:
    bus = FakeI2C(FakeMultiplexer(), chip)
    return Route(bus, Multiplexer(bus), ICP10125_CHANNEL)


def expect_not_found(chip: FakeIcp10125) -> Exception:
    return expect_error(SensorNotFoundError, lambda: Icp10125(make_route(chip)))


def test_crc8_matches_the_datasheet_examples():
    assert crc8(b"\x00") == 0xAC
    assert crc8(b"\xbe\xef") == 0x92
    # The CRC of the calibration address, which the datasheet's OTP read-out sends as 0x00669C.
    assert crc8(b"\x00\x66") == 0x9C


def test_temperature_conversion_matches_the_datasheet():
    assert temperature_celsius(DATASHEET_RAW_TEMPERATURE) == DATASHEET_TEMPERATURE_CELSIUS
    assert temperature_celsius(0) == -45.0


def test_pressure_conversion_matches_the_datasheet_sample_code():
    result = pressure_pa(DATASHEET_RAW_PRESSURE, DATASHEET_RAW_TEMPERATURE, DATASHEET_CALIBRATION)
    assert close_to(result, DATASHEET_PRESSURE_PA, TIGHT_TOLERANCE), result


def test_read_converts_a_real_reply_as_the_datasheet_does():
    _, _, _, sensor = make_sensor()
    reading = sensor.read()
    assert close_to(reading.pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE), reading.pressure_pa
    assert reading.temperature_celsius == REAL_TEMPERATURE_CELSIUS
    # The firmware driver's decode is about 1.3 Pa lower for this reply, so the test tells the two apart.
    assert not close_to(reading.pressure_pa, FIRMWARE_DECODE_OF_REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_read_takes_p_lmsb_and_ignores_p_llsb():
    _, _, _, sensor = make_sensor(
        calibration_replies=SYNTHETIC_CALIBRATION_REPLIES, measurement_reply=SYNTHETIC_MEASUREMENT_REPLY
    )
    reading = sensor.read()
    assert close_to(reading.pressure_pa, SYNTHETIC_PRESSURE_PA, TIGHT_TOLERANCE), reading.pressure_pa
    assert reading.temperature_celsius == SYNTHETIC_TEMPERATURE_CELSIUS


def test_calibration_words_are_signed():
    _, _, _, sensor = make_sensor(calibration_replies=SYNTHETIC_CALIBRATION_REPLIES)
    assert sensor.calibration_constants == (-1234, 2345, -3456, 4567)
    _, _, _, real_sensor = make_sensor()
    assert real_sensor.calibration_constants == (191, 314, 448, 3825)


def test_construction_resets_identifies_and_reads_the_calibration():
    chip, _, _, _ = make_sensor()
    assert chip.commands == [SOFT_RESET, READ_ID, SET_CALIBRATION_POINTER] + [READ_CALIBRATION] * 4


def test_the_unspecified_upper_bits_of_the_id_do_not_matter():
    assert ICP10125_PRODUCT_CODE == 0x08
    _, _, _, sensor = make_sensor(id_reply=OTHER_SENSOR_ID_REPLY)
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_another_product_code_raises_sensor_not_found():
    error = expect_not_found(FakeIcp10125(channel=ICP10125_CHANNEL, id_reply=WRONG_PRODUCT_ID_REPLY))
    assert "ICP-10125" in str(error)
    assert "0x09" in str(error)


def test_a_corrupt_id_raises_sensor_not_found():
    for byte_index in range(3):
        chip = FakeIcp10125(channel=ICP10125_CHANNEL, id_reply=flip_bit(OTHER_SENSOR_ID_REPLY, byte_index))
        assert "CRC" in str(expect_not_found(chip)), byte_index


def test_each_corrupt_calibration_word_raises_sensor_not_found():
    for word_index in range(4):
        for byte_index in range(3):
            replies = [
                flip_bit(reply, byte_index) if reply_index == word_index else reply
                for reply_index, reply in enumerate(REAL_CALIBRATION_REPLIES)
            ]
            chip = FakeIcp10125(channel=ICP10125_CHANNEL, calibration_replies=tuple(replies))
            assert "CRC" in str(expect_not_found(chip)), (word_index, byte_index)


def test_each_corrupt_word_of_a_reading_raises_sensor_read_error():
    chip, _, _, sensor = make_sensor()
    for byte_index in range(len(REAL_MEASUREMENT_REPLY)):
        chip.measurement_reply = flip_bit(REAL_MEASUREMENT_REPLY, byte_index)
        error = expect_error(SensorReadError, sensor.read)
        assert "ICP-10125" in str(error)
        assert "CRC" in str(error), byte_index
    chip.measurement_reply = REAL_MEASUREMENT_REPLY
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_each_mode_sends_its_own_command_and_waits_its_conversion_time():
    assert MEASUREMENT_MODES == (LOW_POWER, NORMAL, LOW_NOISE, ULTRA_LOW_NOISE)
    assert CONVERSION_TIME_US == {LOW_POWER: 1800, NORMAL: 6300, LOW_NOISE: 23800, ULTRA_LOW_NOISE: 94500}
    for mode in MEASUREMENT_MODES:
        chip, _, _, sensor = make_sensor(mode)
        chip.commands.clear()
        started_us = time.ticks_us()
        sensor.read()
        assert chip.commands == [mode]
        # The fake NACKs until the datasheet's maximum conversion time has passed, so a shorter wait fails the read.
        assert time.ticks_diff(time.ticks_us(), started_us) == CONVERSION_TIME_US[mode]


def test_read_uses_normal_mode_by_default():
    chip, _, _, sensor = make_sensor()
    chip.commands.clear()
    sensor.read()
    assert chip.commands == [NORMAL]
    assert sensor.mode == NORMAL


def test_set_mode_changes_the_next_measurement():
    chip, _, _, sensor = make_sensor()
    chip.commands.clear()
    sensor.set_mode(ULTRA_LOW_NOISE)
    sensor.read()
    assert chip.commands == [ULTRA_LOW_NOISE]
    assert sensor.mode == ULTRA_LOW_NOISE


def test_an_unknown_mode_raises_value_error():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    route = make_route(chip)
    expect_error(ValueError, lambda: Icp10125(route, 0x1234))
    assert chip.commands == []
    sensor = Icp10125(route)
    expect_error(ValueError, lambda: sensor.set_mode(0x1234))
    assert sensor.mode == NORMAL


def test_construction_waits_out_a_measurement_already_running():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    chip.keep_busy_for(94_500)
    sensor = Icp10125(make_route(chip))
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_construction_survives_sleep_ms_returning_early():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    sensor = fake_clock.with_sleep_ms_returning_early(lambda: Icp10125(make_route(chip)))
    assert sensor.calibration_constants == (191, 314, 448, 3825)


def test_construction_waits_out_a_running_measurement_even_when_sleep_ms_returns_early():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)

    def construct_while_measuring() -> Icp10125:
        chip.keep_busy_for(94_500)
        return Icp10125(make_route(chip))

    sensor = fake_clock.with_sleep_ms_returning_early(construct_while_measuring)
    assert sensor.calibration_constants == (191, 314, 448, 3825)


def test_every_mode_reads_even_when_sleep_ms_returns_early():
    for mode in MEASUREMENT_MODES:
        _, _, _, sensor = make_sensor(mode)
        reading = fake_clock.with_sleep_ms_returning_early(sensor.read)
        assert close_to(reading.pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE), mode


def test_construction_gives_up_on_a_chip_that_stays_busy():
    chip = FakeIcp10125(channel=ICP10125_CHANNEL)
    chip.keep_busy_for(1_000_000)
    expect_not_found(chip)


def test_a_sensor_that_stops_answering_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    bus.devices.remove(chip)
    error = expect_error(SensorReadError, sensor.read)
    assert "ICP-10125" in str(error)


def test_a_read_that_the_chip_refuses_raises_sensor_read_error():
    chip, _, _, sensor = make_sensor()
    chip.keep_busy_for(1_000_000)
    expect_error(SensorReadError, sensor.read)
    fake_clock.advance(1000)
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_each_read_selects_the_sensor_channel_again():
    _, _, multiplexer, sensor = make_sensor()
    multiplexer.select(0)
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Icp10125(Route(bus, Multiplexer(bus), ICP10125_CHANNEL)))
    assert "ICP-10125" in str(error)


def test_the_firmware_driver_is_not_needed():
    route = make_route(FakeIcp10125(channel=ICP10125_CHANNEL))
    sensor = call_without_module("breakout_icp10125", lambda: Icp10125(route))
    assert close_to(sensor.read().pressure_pa, REAL_PRESSURE_PA, TIGHT_TOLERANCE)
