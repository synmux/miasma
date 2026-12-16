"""Tests for miasma.readout_probes: the text each live readout row shows, and the read rate each sensor gets.

The formatting functions take wrapper readings built by hand, so these tests need no bus. tests/test_live_readout.py
runs the probes against the fake boards.
"""

from miasma.readout_probes import (
    AS3935_INTERVAL_MS,
    BME690_INTERVAL_MS,
    DS3231_TEMPERATURE_INTERVAL_MS,
    LIS3MDL_INTERVAL_MS,
    PMSA003I_INTERVAL_MS,
    RUN_BUDGET_MS,
    SCD41_INTERVAL_MS,
    SCD41_STALE_AFTER_MS,
    As3935Tally,
    as3935_event_text,
    as3935_lines,
    as7343_lines,
    bme690_lines,
    ds3231_lines,
    icp10125_lines,
    lis3mdl_lines,
    lsm6dsox_lines,
    pmsa003i_lines,
    scd41_lines,
)
from miasma.sensors.as3935 import (
    INTERRUPT_DISTURBER,
    INTERRUPT_LIGHTNING,
    INTERRUPT_NOISE_TOO_HIGH,
    POLL_INTERVAL_MS,
    As3935Event,
)
from miasma.sensors.as7343 import CHANNELS_BY_WAVELENGTH, As7343Reading
from miasma.sensors.bme690 import Bme690Reading
from miasma.sensors.ds3231 import TEMPERATURE_CONVERSION_INTERVAL_S
from miasma.sensors.icp10125 import Icp10125Reading
from miasma.sensors.lis3mdl import SAMPLE_PERIOD_MS, Lis3mdlReading
from miasma.sensors.lsm6dsox import Lsm6dsoxReading
from miasma.sensors.pmsa003i import Pmsa003iReading
from miasma.sensors.scd41 import Scd41Reading

# The AS7343's spectral channels, as its auto-SMUX reads them into the data registers.
AS7343_CHANNEL_NAMES = ("FZ", "FY", "FXL", "NIR", "F2", "F3", "F4", "F6", "F1", "F7", "F8", "F5")


def test_the_icp10125_line_shows_hectopascals_and_degrees():
    assert icp10125_lines(Icp10125Reading(101_325.0, 21.53)) == ["1013.25 hPa  21.5 C"]


def test_the_bme690_lines_show_every_measurement_with_the_gas_in_kilohms():
    reading = Bme690Reading(23.5, 100_950.0, 41.7, 152_300.0, True, True)
    assert bme690_lines(reading) == ["23.5 C  41.7 %RH", "1009.50 hPa", "gas 152.3 kohm"]


def test_the_bme690_says_why_it_has_no_gas_resistance():
    unstable = Bme690Reading(23.5, 100_950.0, 41.7, None, True, False)
    assert bme690_lines(unstable)[2] == "gas: heater not stable"
    invalid = Bme690Reading(23.5, 100_950.0, 41.7, None, False, True)
    assert bme690_lines(invalid)[2] == "gas: not valid"


def test_the_scd41_lines_show_co2_then_temperature_and_humidity():
    assert scd41_lines(Scd41Reading(612, 21.5, 45.2)) == ["612 ppm CO2", "21.5 C  45.2 %RH"]


def test_the_lsm6dsox_lines_show_acceleration_rotation_and_the_chip_temperature():
    reading = Lsm6dsoxReading((0.12, -0.03, 9.81), (0.1, -0.2, 0.0), 23.4)
    assert lsm6dsox_lines(reading) == ["acc 0.12 -0.03 9.81 m/s2", "gyro 0.1 -0.2 0.0 dps", "chip 23.4 C"]


def test_the_lis3mdl_line_shows_the_field_on_each_axis_in_microtesla():
    assert lis3mdl_lines(Lis3mdlReading((12.3, -4.5, -40.1))) == ["x 12.3 y -4.5 z -40.1 uT"]


# PM CF=1 12, 275, 330; PM atmospheric 10, 260, 310; particles 4321, 1234, 345, 67, 8, 1; version 0x97.
PMSA003I_READING = Pmsa003iReading((12, 275, 330, 10, 260, 310, 4321, 1234, 345, 67, 8, 1, 0x9700))


def test_the_pmsa003i_lines_show_the_atmospheric_pm_figures_then_two_particle_counts():
    assert pmsa003i_lines(PMSA003I_READING, 0) == [
        "PM1 10  PM2.5 260  PM10 310 ug/m3",
        ">0.3um 4321  >2.5um 67 /0.1L",
    ]


def test_the_pmsa003i_says_how_long_its_readings_have_left_to_settle():
    assert pmsa003i_lines(PMSA003I_READING, 30) == ["PM1 10  PM2.5 260  PM10 310 ug/m3", "settling, 30 s left"]
    assert pmsa003i_lines(PMSA003I_READING, 1)[1] == "settling, 1 s left"


def as7343_reading(irradiance_by_channel: "dict[str, float]") -> As7343Reading:
    raw_counts = {name: 1000 for name in irradiance_by_channel}
    return As7343Reading(raw_counts, dict(irradiance_by_channel), irradiance_by_channel, False, 256, 50.04)


def test_the_as7343_lines_list_every_channel_by_peak_wavelength_three_to_a_line():
    irradiance = {name: float(index + 1) for index, name in enumerate(CHANNELS_BY_WAVELENGTH)}
    assert as7343_lines(as7343_reading(irradiance)) == [
        "mW/m2 at peak nm",
        "405 1.0  425 2.0  450 3.0",
        "475 4.0  515 5.0  550 6.0",
        "555 7.0  600 8.0  640 9.0",
        "690 10.0  745 11.0  855 12.0",
    ]


def test_the_as7343_drops_the_decimal_from_large_values():
    irradiance = {name: 1234.56 for name in CHANNELS_BY_WAVELENGTH}
    assert as7343_lines(as7343_reading(irradiance))[1] == "405 1235  425 1235  450 1235"


def test_the_as7343_lists_only_the_channels_a_reading_has():
    six_channels = {name: 2.0 for name in AS7343_CHANNEL_NAMES[:4]}
    assert as7343_lines(as7343_reading(six_channels)) == ["mW/m2 at peak nm", "450 2.0  555 2.0  600 2.0", "855 2.0"]


def test_a_saturated_as7343_reading_says_so_instead_of_showing_irradiance():
    saturated = As7343Reading({name: 18000 for name in AS7343_CHANNEL_NAMES}, None, None, True, 256, 50.04)
    assert as7343_lines(saturated) == ["saturated at gain 256"]


def test_the_ds3231_lines_show_the_utc_time_and_the_chip_temperature():
    assert ds3231_lines((2026, 12, 4, 9, 5, 7, 4, 338), 21.25) == ["2026-12-04 09:05:07 UTC", "chip 21.25 C"]


def test_the_ds3231_says_when_its_clock_has_not_been_set():
    assert ds3231_lines(None, 21.25) == ["clock not set", "chip 21.25 C"]


def test_the_as3935_tally_counts_each_kind_of_event():
    tally = As3935Tally()
    for kind in (INTERRUPT_DISTURBER, INTERRUPT_DISTURBER, INTERRUPT_NOISE_TOO_HIGH, 0x02):
        tally.count(As3935Event(kind))
    assert (tally.strikes, tally.disturbers, tally.noise, tally.other) == (0, 2, 1, 1)
    assert tally.last_strike is None


def test_the_as3935_tally_counts_lightning_flagged_with_noise_as_a_strike():
    tally = As3935Tally()
    strike = As3935Event(INTERRUPT_LIGHTNING | INTERRUPT_NOISE_TOO_HIGH, distance_code=12, energy=5000)
    tally.count(strike)
    assert (tally.strikes, tally.noise) == (1, 0)
    assert tally.last_strike is strike


def test_the_as3935_event_text_gives_a_strike_its_code_energy_and_raw_distance():
    assert as3935_event_text(As3935Event(INTERRUPT_LIGHTNING, distance_code=0x0C, energy=427882)) == (
        "lightning, code 0x08, energy 427882, distance code 0x0c, 12 km"
    )
    overhead = As3935Event(INTERRUPT_LIGHTNING, distance_code=0x01, storm_overhead=True, energy=7)
    assert as3935_event_text(overhead) == "lightning, code 0x08, energy 7, distance code 0x01, overhead"
    out_of_range = As3935Event(INTERRUPT_LIGHTNING | INTERRUPT_NOISE_TOO_HIGH, distance_code=0x3F, energy=9)
    assert as3935_event_text(out_of_range) == "lightning, code 0x09, energy 9, distance code 0x3f, no distance"


def test_the_as3935_event_text_names_every_other_code():
    assert as3935_event_text(As3935Event(INTERRUPT_DISTURBER)) == "disturber, code 0x04"
    assert as3935_event_text(As3935Event(INTERRUPT_NOISE_TOO_HIGH)) == "noise too high, code 0x01"
    assert as3935_event_text(As3935Event(0x02)) == "code not in the datasheet, code 0x02"


def test_the_as3935_lines_before_any_event():
    assert as3935_lines(As3935Tally(), None) == ["storm none  strikes 0", "disturbers 0  noise 0", "no strikes yet"]


def test_the_as3935_lines_after_a_strike():
    tally = As3935Tally()
    tally.count(As3935Event(INTERRUPT_LIGHTNING, distance_code=12, energy=5000))
    tally.count(As3935Event(0x02))
    assert as3935_lines(tally, 12) == [
        "storm 12 km  strikes 1",
        "disturbers 0  noise 0  other 1",
        "last 12 km, energy 5000",
    ]


def test_the_as3935_lines_for_a_storm_overhead_and_a_strike_without_a_distance():
    tally = As3935Tally()
    tally.count(As3935Event(INTERRUPT_LIGHTNING, distance_code=0x01, storm_overhead=True, energy=7))
    assert as3935_lines(tally, 0)[0] == "storm overhead  strikes 1"
    assert as3935_lines(tally, 0)[2] == "last overhead, energy 7"
    tally.count(As3935Event(INTERRUPT_LIGHTNING, distance_code=0x3F, energy=9))
    assert as3935_lines(tally, None)[2] == "last strike, energy 9"


# In the soak test of 2026-12-16 the slowest run without a garbage collection took 191 ms, and a collection added about
# 115 ms to whichever run set it off.
SLOWEST_RUN_WITHOUT_COLLECTION_MS = 191
GARBAGE_COLLECTION_MS = 115
# SparkFun's library gives the host about 1 s to read a lightning event.
LIGHTNING_EVENT_WAITS_MS = 1000


def test_a_poll_that_waits_behind_the_longest_run_still_comes_within_the_poll_interval():
    assert AS3935_INTERVAL_MS + RUN_BUDGET_MS <= POLL_INTERVAL_MS


def test_the_run_budget_leaves_room_for_a_garbage_collection_on_top_of_the_slowest_run():
    assert SLOWEST_RUN_WITHOUT_COLLECTION_MS + GARBAGE_COLLECTION_MS <= RUN_BUDGET_MS


def test_the_as3935_is_polled_well_inside_the_time_an_event_waits():
    assert POLL_INTERVAL_MS <= LIGHTNING_EVENT_WAITS_MS - 300


def test_the_lis3mdl_interval_always_finds_a_sample_waiting():
    assert LIS3MDL_INTERVAL_MS >= SAMPLE_PERIOD_MS


def test_the_scd41_is_read_at_its_periodic_rate_and_goes_stale_after_three_missed_readings():
    assert SCD41_INTERVAL_MS == 5000
    assert SCD41_STALE_AFTER_MS == 3 * SCD41_INTERVAL_MS


def test_the_bme690_heats_its_gas_plate_no_more_often_than_bosch_low_power_mode():
    assert BME690_INTERVAL_MS >= 3000


def test_the_pmsa003i_is_read_no_more_often_than_the_check_that_ran_in_the_first_soak():
    # The sensor refreshes its frame every 2.3 s, but every read risks a NACK that leaves SDA held, and room air
    # changes over minutes. 10 s matches the one-byte check of 2026-12-15, so the next soak compares with that one.
    assert PMSA003I_INTERVAL_MS == 10_000


def test_the_ds3231_temperature_is_read_once_per_conversion():
    assert DS3231_TEMPERATURE_INTERVAL_MS == TEMPERATURE_CONVERSION_INTERVAL_S * 1000
