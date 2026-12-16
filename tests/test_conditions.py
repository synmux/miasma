"""Tests for miasma.conditions: the latest reading of each quantity, from the best sensor that has a fresh one."""

import fake_clock

from miasma.conditions import MISSING_AFTER_MS, SOURCES, STALE_AFTER_MS, Conditions
from miasma.sensors import as3935, as7343, bme690, icp10125, pmsa003i, scd41


def icp10125_reading(pressure_pa: float = 101_325.0, temperature_celsius: float = 20.0) -> icp10125.Icp10125Reading:
    return icp10125.Icp10125Reading(pressure_pa, temperature_celsius)


def bme690_reading(
    temperature_celsius: float = 21.0,
    pressure_pa: float = 101_300.0,
    relative_humidity_percent: float = 45.0,
    gas_resistance_ohms: "float | None" = 50_000.0,
) -> bme690.Bme690Reading:
    return bme690.Bme690Reading(
        temperature_celsius,
        pressure_pa,
        relative_humidity_percent,
        gas_resistance_ohms,
        gas_resistance_ohms is not None,
        gas_resistance_ohms is not None,
    )


def pmsa003i_reading(pm2_5: int) -> pmsa003i.Pmsa003iReading:
    """A reading whose atmospheric PM2.5, the fifth data word, is `pm2_5`, and every other word 0."""
    return pmsa003i.Pmsa003iReading((0, 0, 0, 0, pm2_5, 0, 0, 0, 0, 0, 0, 0, 0))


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
