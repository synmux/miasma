"""Tests for miasma.conditions: the latest reading of each quantity, from the best sensor that has a fresh one."""

import fake_clock
from sample_light import ONE_BAND_EACH, reading_at, saturated_reading
from sample_readings import bme690_reading, icp10125_reading, pmsa003i_reading

from miasma.conditions import LIGHT_AVERAGE_MS, MISSING_AFTER_MS, SOURCES, STALE_AFTER_MS, Conditions
from miasma.readout_probes import AS7343_INTERVAL_MS
from miasma.sensors import as3935, as7343, bme690, icp10125, scd41


class Recorder:
    def __init__(self):
        self.values = []

    def record(self, quantity: str, value: float):
        self.values.append((quantity, value))


def test_nothing_is_known_at_the_start():
    conditions = Conditions()
    for quantity in SOURCES:
        assert conditions.latest(quantity) is None


def test_a_reading_gives_each_quantity_in_display_units():
    conditions = Conditions()
    conditions.note_bme690(bme690_reading())
    assert conditions.latest_value("temperature") == 21.0
    assert conditions.latest_value("humidity") == 45.0
    assert conditions.latest_value("pressure") == 1013.0
    assert conditions.latest_value("gas") == 50.0


def test_the_preferred_sensor_wins_while_its_reading_is_fresh():
    conditions = Conditions()
    conditions.note_bme690(bme690_reading(pressure_pa=101_300.0))
    conditions.note_icp10125(icp10125_reading(pressure_pa=101_325.0))
    assert conditions.latest_value("pressure") == 1013.25
    conditions.note_bme690(bme690_reading(pressure_pa=101_300.0))
    latest = conditions.latest("pressure")
    assert latest is not None and latest.value == 1013.25
    assert latest.source == icp10125.SENSOR_NAME


def test_a_fallback_takes_over_once_the_preferred_reading_goes_stale():
    conditions = Conditions()
    conditions.note_icp10125(icp10125_reading(pressure_pa=101_325.0))
    fake_clock.advance(STALE_AFTER_MS[icp10125.SENSOR_NAME] + 1)
    conditions.note_bme690(bme690_reading(pressure_pa=101_300.0))
    assert conditions.latest_value("pressure") == 1013.0


def test_a_stale_reading_still_shows_but_says_so():
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(700, 22.0, 40.0))
    fresh = conditions.latest("co2")
    assert fresh is not None and not fresh.stale
    fake_clock.advance(STALE_AFTER_MS[scd41.SENSOR_NAME] + 1)
    latest = conditions.latest("co2")
    assert latest is not None and latest.value == 700
    assert latest.stale


def test_a_reading_older_than_the_missing_limit_is_gone():
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(700, 22.0, 40.0))
    fake_clock.advance(MISSING_AFTER_MS + 1)
    assert conditions.latest("co2") is None


def test_only_the_best_sources_values_reach_the_history():
    recorder = Recorder()
    conditions = Conditions(record=recorder.record)
    conditions.note_icp10125(icp10125_reading(pressure_pa=101_325.0, temperature_celsius=19.0))
    conditions.note_bme690(bme690_reading(temperature_celsius=21.0, pressure_pa=101_300.0))
    assert ("pressure", 1013.25) in recorder.values
    assert ("pressure", 1013.0) not in recorder.values
    assert ("temperature", 19.0) in recorder.values
    assert ("temperature", 21.0) in recorder.values


def test_a_missing_gas_reading_leaves_the_last_one_in_place():
    conditions = Conditions()
    conditions.note_bme690(bme690_reading(gas_resistance_ohms=40_000.0))
    conditions.note_bme690(bme690_reading(gas_resistance_ohms=None))
    assert conditions.latest_value("gas") == 40.0


def test_particles_settle_and_settling_values_skip_the_history():
    recorder = Recorder()
    conditions = Conditions(record=recorder.record)
    conditions.note_pmsa003i(pmsa003i_reading(7), 23)
    assert conditions.particles_settling_seconds() == 23
    fake_clock.advance(3_000)
    assert conditions.particles_settling_seconds() == 20
    assert recorder.values == []
    conditions.note_pmsa003i(pmsa003i_reading(8), 0)
    assert conditions.particles_settling_seconds() == 0
    assert recorder.values == [("particles", 8)]


def test_changes_name_each_quantity_once_until_taken():
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(700, 22.0, 40.0))
    changes = conditions.take_changes()
    assert "co2" in changes
    assert "temperature" in changes
    assert conditions.take_changes() == set()


def test_the_light_has_a_colour_only_with_a_matrix_and_enough_light():
    conditions = Conditions()
    conditions.note_as7343(reading_at(2700))
    assert conditions.latest_light_colour() is None, "no matrix yet"
    conditions.light_matrix = ONE_BAND_EACH
    conditions.note_as7343(reading_at(2700))
    colour = conditions.latest_light_colour()
    assert colour is not None and colour.kelvin is not None and abs(colour.kelvin - 2700) < 10
    conditions.note_as7343(reading_at(2700, total=10.0))
    assert conditions.latest_light_colour() is None, "too dark for a colour"
    conditions.note_as7343(saturated_reading())
    assert conditions.latest_light_colour() is None, "saturated"


def lit_conditions() -> Conditions:
    conditions = Conditions()
    conditions.light_matrix = ONE_BAND_EACH
    return conditions


def kelvins_as_the_light_is_read(conditions: Conditions, kelvins: "list[int]") -> "list[float]":
    """The temperature that `conditions` gives after each reading, one read interval apart."""
    found = []
    for kelvin in kelvins:
        fake_clock.advance(AS7343_INTERVAL_MS)
        conditions.note_as7343(reading_at(kelvin))
        colour = conditions.latest_light_colour()
        assert colour is not None and colour.kelvin is not None
        found.append(colour.kelvin)
    return found


def test_the_lights_colour_is_steady_while_its_readings_wobble():
    readings_in_window = LIGHT_AVERAGE_MS // AS7343_INTERVAL_MS
    kelvins = kelvins_as_the_light_is_read(lit_conditions(), [4900, 5100] * readings_in_window)
    settled = kelvins[readings_in_window:]
    assert all(4980 < kelvin < 5020 for kelvin in settled), (min(settled), max(settled))


def test_a_new_light_takes_the_whole_window_to_replace_the_old_one():
    readings_in_window = LIGHT_AVERAGE_MS // AS7343_INTERVAL_MS
    conditions = lit_conditions()
    kelvins_as_the_light_is_read(conditions, [2700] * readings_in_window)
    kelvins = kelvins_as_the_light_is_read(conditions, [5000] * readings_in_window)
    assert 2700 < kelvins[0] < 2900, kelvins[0]
    assert all(earlier < later for earlier, later in zip(kelvins, kelvins[1:])), kelvins
    assert kelvins[-2] < 4950 and abs(kelvins[-1] - 5000) < 10, kelvins[-2:]


def test_light_from_before_the_window_does_not_count():
    conditions = lit_conditions()
    kelvins_as_the_light_is_read(conditions, [2700, 2700])
    # The lamp goes off for the length of the window, and a cooler one comes on.
    for _ in range(LIGHT_AVERAGE_MS // AS7343_INTERVAL_MS):
        fake_clock.advance(AS7343_INTERVAL_MS)
        conditions.note_as7343(reading_at(2700, total=10.0))
        assert conditions.latest_light_colour() is None
    assert abs(kelvins_as_the_light_is_read(conditions, [5000])[0] - 5000) < 10


def test_the_lights_colour_goes_when_its_reading_does():
    conditions = Conditions()
    conditions.light_matrix = ONE_BAND_EACH
    conditions.note_as7343(reading_at(4000))
    fake_clock.advance(MISSING_AFTER_MS + 1)
    assert conditions.latest_light_colour() is None


def test_light_keeps_the_latest_spectral_reading():
    conditions = Conditions()
    reading = as7343.As7343Reading({"F1": 1}, {"F1": 1.0}, {"F1": 2.0}, False, as7343.DEFAULT_GAIN, 100.0)
    conditions.note_as7343(reading)
    assert conditions.latest_light() is reading
    assert "light" in conditions.take_changes()
    fake_clock.advance(MISSING_AFTER_MS + 1)
    assert conditions.latest_light() is None


def test_strikes_and_disturbers_are_counted_over_their_windows():
    conditions = Conditions()
    strike = as3935.As3935Event(as3935.INTERRUPT_LIGHTNING, 0x0C, False, 54321)
    conditions.note_as3935_event(strike)
    disturber = as3935.As3935Event(as3935.INTERRUPT_DISTURBER)
    for _ in range(5):
        conditions.note_as3935_event(disturber)
    assert conditions.latest_strike() is strike
    assert conditions.disturbers_within(60_000) == 5
    fake_clock.advance(61_000)
    assert conditions.disturbers_within(60_000) == 0
    assert conditions.latest_strike_age_ms() == 61_000


def test_source_readings_list_every_sensor_with_a_reading_in_preference_order():
    conditions = Conditions()
    assert conditions.source_readings("temperature") == []
    conditions.note_icp10125(icp10125_reading(temperature_celsius=19.5))
    fake_clock.advance(1_000)
    conditions.note_bme690(bme690_reading(temperature_celsius=21.0))
    readings = conditions.source_readings("temperature")
    assert [(source, value) for source, value, _ in readings] == [
        (bme690.SENSOR_NAME, 21.0),
        (icp10125.SENSOR_NAME, 19.5),
    ]
    assert [age_ms for _, _, age_ms in readings] == [0, 1_000]


def test_source_readings_leave_out_a_reading_older_than_the_missing_limit():
    conditions = Conditions()
    conditions.note_icp10125(icp10125_reading())
    fake_clock.advance(MISSING_AFTER_MS + 1)
    conditions.note_bme690(bme690_reading())
    assert [source for source, _, _ in conditions.source_readings("pressure")] == [bme690.SENSOR_NAME]
