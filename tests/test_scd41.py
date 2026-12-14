"""Tests for miasma.sensors.scd41, against a model of the SCD-41 behind the PCA9548."""

from assertions import expect_error
from fake_clock import advance, elapsed_us_with_sleep_ms_returning_early
from fake_i2c import FakeI2C, FakeMultiplexer
from fake_scd41 import MEASURE_SINGLE_SHOT, POWER_DOWN, WAKE_UP, FakeScd41
from missing_module import call_without_module

from miasma.multiplexer import SCD41_CHANNEL, Multiplexer, Route
from miasma.sensors.common import DriverMissingError, SensorNotFoundError, SensorReadError
from miasma.sensors.scd41 import (
    MAX_ALTITUDE_M,
    MAX_AMBIENT_PRESSURE_HPA,
    MIN_AMBIENT_PRESSURE_HPA,
    POWER_DOWN_DURATION_MS,
    SINGLE_SHOT_DURATION_MS,
    WAKE_UP_DURATION_MS,
    Scd41,
    ambient_pressure_hpa,
)


def make_sensor() -> "tuple[FakeScd41, FakeI2C, Multiplexer, Scd41]":
    chip = FakeScd41(channel=SCD41_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    multiplexer = Multiplexer(bus)
    return chip, bus, multiplexer, Scd41(Route(bus, multiplexer, SCD41_CHANNEL))


def finish_a_kept_single_shot(chip: FakeScd41, sensor: Scd41):
    """Run the first single shot after waking, which the wrapper discards, so the next one is kept."""
    chip.measurement_queue.append((400.0, 30.0, 10.0))
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS)
    assert not sensor.ready()
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.ready()
    sensor.read()


def test_construction_wakes_a_sleeping_sensor_before_building_the_driver():
    chip = FakeScd41(channel=SCD41_CHANNEL)
    chip.asleep = True
    bus = FakeI2C(FakeMultiplexer(), chip)
    Scd41(Route(bus, Multiplexer(bus), SCD41_CHANNEL))
    assert chip.raw_commands[0] == WAKE_UP
    assert not chip.asleep


def test_construction_without_a_sensor_raises_sensor_not_found():
    bus = FakeI2C(FakeMultiplexer())
    error = expect_error(SensorNotFoundError, lambda: Scd41(Route(bus, Multiplexer(bus), SCD41_CHANNEL)))
    assert "SCD-41" in str(error)


def test_construction_without_the_driver_module_raises_driver_missing():
    bus = FakeI2C(FakeMultiplexer(), FakeScd41(channel=SCD41_CHANNEL))
    route = Route(bus, Multiplexer(bus), SCD41_CHANNEL)
    error = expect_error(DriverMissingError, lambda: call_without_module("breakout_scd41", lambda: Scd41(route)))
    assert "breakout_scd41" in str(error)


def test_periodic_measurement_reads_co2_temperature_and_humidity():
    _, _, _, sensor = make_sensor()
    sensor.start_periodic()
    assert not sensor.ready()
    advance(5000)
    assert sensor.ready()
    reading = sensor.read()
    assert reading.co2_ppm == 612
    assert isinstance(reading.co2_ppm, int)
    assert reading.temperature_celsius == 21.5
    assert reading.relative_humidity_percent == 45.25


def test_low_power_periodic_measurement_reports_every_30_seconds():
    _, _, _, sensor = make_sensor()
    sensor.start_low_power_periodic()
    advance(29_999)
    assert not sensor.ready()
    advance(1)
    assert sensor.ready()


def test_each_access_selects_the_sensor_channel_again():
    _, _, multiplexer, sensor = make_sensor()
    sensor.start_periodic()
    advance(5000)
    multiplexer.select(0)
    assert sensor.ready()
    multiplexer.select(0)
    assert sensor.read().co2_ppm == 612


def test_read_without_new_data_raises_sensor_read_error():
    _, _, _, sensor = make_sensor()
    sensor.start_periodic()
    error = expect_error(SensorReadError, sensor.read)
    assert "SCD-41" in str(error)


def test_single_shot_stays_off_the_bus_until_the_measurement_time_passes():
    chip, _, _, sensor = make_sensor()
    finish_a_kept_single_shot(chip, sensor)
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS - 1)
    assert not sensor.ready()  # The model refuses every command here, so touching the bus would raise.
    advance(1)
    assert sensor.ready()
    assert sensor.read().co2_ppm == 612


def test_first_single_shot_after_waking_is_discarded_and_repeated():
    chip, _, _, sensor = make_sensor()
    chip.measurement_queue.append((400.0, 30.0, 10.0))
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS)
    assert not sensor.ready()
    assert chip.measurements_read == 1
    assert chip.count_raw(MEASURE_SINGLE_SHOT) == 2
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.ready()
    reading = sensor.read()
    assert reading.co2_ppm == 612
    assert reading.temperature_celsius == 21.5


def test_later_single_shots_are_kept():
    chip, _, _, sensor = make_sensor()
    finish_a_kept_single_shot(chip, sensor)
    shots_before = chip.count_raw(MEASURE_SINGLE_SHOT)
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.ready()
    assert chip.count_raw(MEASURE_SINGLE_SHOT) == shots_before + 1


def test_read_before_a_single_shot_is_ready_raises_without_returning_the_discarded_data():
    chip, _, _, sensor = make_sensor()
    chip.measurement_queue.append((400.0, 30.0, 10.0))
    sensor.start_single_shot()
    expect_error(SensorReadError, sensor.read)
    advance(SINGLE_SHOT_DURATION_MS)
    expect_error(SensorReadError, sensor.read)
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.read().co2_ppm == 612


def test_a_warm_up_shot_with_zero_co2_is_still_discarded():
    chip, _, _, sensor = make_sensor()
    chip.measurement_queue.append((0.0, 30.0, 10.0))
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS)
    assert not sensor.ready()
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.read().co2_ppm == 612


def test_sleep_powers_the_sensor_down_and_wake_brings_it_back():
    chip, _, _, sensor = make_sensor()
    sensor.sleep()
    assert chip.asleep
    assert chip.count_raw(POWER_DOWN) == 1
    expect_error(SensorReadError, sensor.ready)
    sensor.wake()
    assert not chip.asleep
    assert not sensor.ready()


def test_sleep_stops_periodic_measurement_first():
    chip, _, _, sensor = make_sensor()
    sensor.start_low_power_periodic()
    sensor.sleep()
    assert chip.periodic_mode is None
    assert chip.asleep


def test_waking_means_the_next_single_shot_is_discarded_again():
    chip, _, _, sensor = make_sensor()
    finish_a_kept_single_shot(chip, sensor)
    sensor.sleep()
    sensor.wake()
    chip.measurement_queue.append((400.0, 30.0, 10.0))
    sensor.start_single_shot()
    advance(SINGLE_SHOT_DURATION_MS)
    assert not sensor.ready()
    advance(SINGLE_SHOT_DURATION_MS)
    assert sensor.read().co2_ppm == 612


def test_wake_without_a_sensor_raises_sensor_read_error():
    chip, bus, _, sensor = make_sensor()
    sensor.sleep()
    bus.devices.remove(chip)
    error = expect_error(SensorReadError, sensor.wake)
    assert "SCD-41" in str(error)


def test_ambient_pressure_converts_pascals_to_whole_hectopascals():
    assert ambient_pressure_hpa(101_325) == 1013
    assert ambient_pressure_hpa(101_349.9) == 1013
    assert ambient_pressure_hpa(101_350) == 1014
    assert ambient_pressure_hpa(MIN_AMBIENT_PRESSURE_HPA * 100) == MIN_AMBIENT_PRESSURE_HPA
    assert ambient_pressure_hpa(MAX_AMBIENT_PRESSURE_HPA * 100) == MAX_AMBIENT_PRESSURE_HPA


def test_ambient_pressure_outside_the_sensor_range_raises_value_error():
    expect_error(ValueError, lambda: ambient_pressure_hpa(MIN_AMBIENT_PRESSURE_HPA * 100 - 51))
    expect_error(ValueError, lambda: ambient_pressure_hpa(MAX_AMBIENT_PRESSURE_HPA * 100 + 50))


def test_set_ambient_pressure_works_during_periodic_measurement():
    chip, _, _, sensor = make_sensor()
    sensor.start_periodic()
    sensor.set_ambient_pressure(98_760)
    assert chip.ambient_pressure_hpa == 988


def test_set_ambient_pressure_treats_an_impossible_pressure_as_bad_data():
    chip, _, _, sensor = make_sensor()
    error = expect_error(SensorReadError, lambda: sensor.set_ambient_pressure(50_000))
    assert "SCD-41" in str(error)
    assert chip.ambient_pressure_hpa == 1013


def test_set_altitude_accepts_0_to_3000_metres():
    chip, _, _, sensor = make_sensor()
    sensor.set_altitude(120)
    assert chip.altitude == 120
    sensor.set_altitude(250.0)
    assert chip.altitude == 250
    expect_error(ValueError, lambda: sensor.set_altitude(-1))
    expect_error(ValueError, lambda: sensor.set_altitude(MAX_ALTITUDE_M + 1))


def test_temperature_offset_round_trips_and_rejects_out_of_range_values():
    _, _, _, sensor = make_sensor()
    sensor.set_temperature_offset(5.5)
    assert sensor.temperature_offset() == 5.5
    expect_error(ValueError, lambda: sensor.set_temperature_offset(-1.0))


def test_settings_during_periodic_measurement_raise_sensor_read_error():
    _, _, _, sensor = make_sensor()
    sensor.start_periodic()
    expect_error(SensorReadError, lambda: sensor.set_temperature_offset(5.0))


def test_automatic_self_calibration_round_trips():
    chip, _, _, sensor = make_sensor()
    sensor.set_automatic_self_calibration(False)
    assert not chip.automatic_self_calibration
    assert not sensor.automatic_self_calibration()


def test_automatic_self_calibration_accepts_any_truthy_value():
    chip, _, _, sensor = make_sensor()
    sensor.set_automatic_self_calibration(0)
    assert not chip.automatic_self_calibration
    sensor.set_automatic_self_calibration(1)
    assert chip.automatic_self_calibration


def test_forced_recalibration_returns_the_correction_in_ppm():
    _, _, _, sensor = make_sensor()
    assert sensor.force_recalibration(420) == -12
    assert sensor.force_recalibration(420.0) == -12


def test_forced_recalibration_that_the_sensor_rejects_raises_sensor_read_error():
    chip, _, _, sensor = make_sensor()
    chip.reject_forced_recalibration()
    error = expect_error(SensorReadError, lambda: sensor.force_recalibration(420))
    assert "recalibration" in str(error)


def test_forced_recalibration_target_outside_the_output_range_raises_value_error():
    _, _, _, sensor = make_sensor()
    expect_error(ValueError, lambda: sensor.force_recalibration(-1))
    expect_error(ValueError, lambda: sensor.force_recalibration(40_001))


def make_permissive_sensor() -> "tuple[FakeScd41, Scd41]":
    """A sensor whose chip accepts every command at any time, so only the wrapper can refuse one."""
    chip, _, _, sensor = make_sensor()
    chip.enforces_modes = False
    return chip, sensor


def test_wrapper_refuses_idle_only_commands_during_periodic_measurement():
    chip, sensor = make_permissive_sensor()
    sensor.start_periodic()
    idle_only_operations = (
        lambda: sensor.set_temperature_offset(5.0),
        sensor.temperature_offset,
        lambda: sensor.set_altitude(10),
        lambda: sensor.set_automatic_self_calibration(False),
        sensor.automatic_self_calibration,
        lambda: sensor.force_recalibration(420),
        sensor.start_single_shot,
        sensor.start_periodic,
        sensor.start_low_power_periodic,
    )
    for operation in idle_only_operations:
        error = expect_error(SensorReadError, operation)
        assert "periodic" in str(error)
    assert chip.temperature_offset == 4.0
    assert chip.altitude == 0
    assert chip.automatic_self_calibration
    assert chip.count_raw(MEASURE_SINGLE_SHOT) == 0
    assert chip.periodic_mode == "normal"


def test_wrapper_refuses_every_command_while_a_single_shot_runs():
    chip, sensor = make_permissive_sensor()
    sensor.start_single_shot()
    busy_operations = (
        sensor.sleep,
        sensor.stop_periodic,
        sensor.start_single_shot,
        sensor.start_periodic,
        lambda: sensor.set_ambient_pressure(98_760),
        lambda: sensor.set_temperature_offset(5.0),
    )
    for operation in busy_operations:
        error = expect_error(SensorReadError, operation)
        assert "single-shot" in str(error)
    assert not chip.asleep
    assert chip.ambient_pressure_hpa == 1013
    assert chip.count_raw(MEASURE_SINGLE_SHOT) == 1
    assert chip.periodic_mode is None


def test_construction_waits_the_whole_wake_up_time_even_when_sleep_ms_returns_early():
    chip = FakeScd41(channel=SCD41_CHANNEL)
    bus = FakeI2C(FakeMultiplexer(), chip)
    route = Route(bus, Multiplexer(bus), SCD41_CHANNEL)
    elapsed_us = elapsed_us_with_sleep_ms_returning_early(lambda: Scd41(route))
    assert elapsed_us >= WAKE_UP_DURATION_MS * 1000


def test_sleep_and_wake_wait_their_whole_times_even_when_sleep_ms_returns_early():
    _, _, _, sensor = make_sensor()
    assert elapsed_us_with_sleep_ms_returning_early(sensor.sleep) >= POWER_DOWN_DURATION_MS * 1000
    assert elapsed_us_with_sleep_ms_returning_early(sensor.wake) >= WAKE_UP_DURATION_MS * 1000
