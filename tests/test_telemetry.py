"""Tests for miasma.telemetry: the readings that go to the MQTT telemetry topic, as compact JSON."""

import json

import fake_clock
from sample_light import ONE_BAND_EACH, reading_at, reading_of_colour
from sample_readings import bme690_reading, icp10125_reading, pmsa003i_reading

from miasma import VERSION
from miasma.conditions import LIGHT_AVERAGE_MS, SOURCES, Conditions
from miasma.device_identity import DeviceIdentity
from miasma.local_time import epoch_from_civil
from miasma.sensors import as3935, as7343, bme690, icp10125, pmsa003i
from miasma.telemetry import telemetry_document, telemetry_payload

NOW_S = epoch_from_civil(2026, 12, 17, 20, 30, 0)
DEVICE = DeviceIdentity("4f1c2a7be90abb01")


def as7343_reading(irradiance: "dict[str, float] | None", saturated: bool = False) -> as7343.As7343Reading:
    channels = irradiance or dict.fromkeys(as7343.CHANNEL_PEAK_WAVELENGTHS_NM, 0.0)
    raw = dict.fromkeys(channels, 100)
    return as7343.As7343Reading(raw, None if saturated else dict(channels), irradiance, saturated, 64.0, 27.8)


def test_an_empty_room_reports_every_quantity_as_null():
    document = telemetry_document(Conditions(), DEVICE, uptime_s=12, epoch_s=None)
    assert document["device"] == "0abb01"
    assert document["version"] == VERSION
    assert document["uptime_s"] == 12
    assert document["time"] is None
    assert sorted(document["quantities"]) == sorted(SOURCES)
    assert all(value is None for value in document["quantities"].values())
    assert document["light"] is None
    assert document["lightning"]["last_strike"] is None


def test_each_quantity_carries_the_value_shown_and_every_sources_reading():
    conditions = Conditions()
    conditions.note_icp10125(icp10125_reading(pressure_pa=101_234.56, temperature_celsius=19.456))
    fake_clock.advance(2_000)
    conditions.note_bme690(bme690_reading(temperature_celsius=21.234, gas_resistance_ohms=52_346.0))
    document = telemetry_document(conditions, DEVICE, uptime_s=100, epoch_s=NOW_S)
    assert document["time"] == "2026-12-17T20:30:00Z"
    temperature = document["quantities"]["temperature"]
    assert temperature["value"] == 21.23
    assert temperature["unit"] == "\u00b0C"
    assert temperature["source"] == bme690.SENSOR_NAME
    assert temperature["stale"] is False
    assert temperature["age_s"] == 0
    assert temperature["sources"] == {
        bme690.SENSOR_NAME: {"value": 21.23, "age_s": 0},
        icp10125.SENSOR_NAME: {"value": 19.46, "age_s": 2},
    }
    assert document["quantities"]["pressure"]["source"] == icp10125.SENSOR_NAME
    assert document["quantities"]["pressure"]["value"] == 1012.35
    assert document["quantities"]["gas"]["value"] == 52.35
    assert document["quantities"]["co2"] is None


def test_the_release_and_the_presto_are_named_so_that_two_can_share_a_topic():
    release = {"sequence": 1_798_761_600, "standing": "trial"}
    document = telemetry_document(Conditions(), DEVICE, 0, NOW_S, release=release)
    assert document["release"] == release
    assert document["id"] == "0abb01"
    assert document["device"] == "0abb01", "the identifier stands in for the name until the config file gives one"
    document = telemetry_document(Conditions(), DEVICE, 0, NOW_S)
    assert document["release"] is None
    device = DeviceIdentity("4f1c2a7be90abb01", report=lambda line: None)
    device.apply_names({"0abb01": "bench"})
    document = telemetry_document(Conditions(), device, 0, NOW_S)
    assert (document["device"], document["id"]) == ("bench", "0abb01")


def test_counts_are_whole_numbers():
    conditions = Conditions()
    conditions.note_pmsa003i(pmsa003i_reading(7), settling_seconds_left=0)
    particles = telemetry_document(conditions, DEVICE, 0, NOW_S)["quantities"]["particles"]
    assert particles["value"] == 7
    assert isinstance(particles["value"], int)
    assert particles["sources"][pmsa003i.SENSOR_NAME]["value"] == 7


def test_values_that_json_cannot_hold_become_null():
    conditions = Conditions()
    conditions.note_bme690(bme690_reading(temperature_celsius=float("nan"), relative_humidity_percent=float("inf")))
    payload = telemetry_payload(conditions, DEVICE, 0, NOW_S)
    document = json.loads(payload)
    assert document["quantities"]["temperature"]["value"] is None
    assert document["quantities"]["humidity"]["value"] is None
    assert b"nan" not in payload and b"inf" not in payload


def test_the_light_reports_the_visible_total_and_the_blue_share():
    conditions = Conditions()
    irradiance = dict.fromkeys(as7343.CHANNEL_PEAK_WAVELENGTHS_NM, 10.0)
    conditions.note_as7343(as7343_reading(irradiance))
    light = telemetry_document(conditions, DEVICE, 0, NOW_S)["light"]
    assert light["saturated"] is False
    assert light["visible_mw_per_m2"] == 100.0
    assert light["blue_share"] == 0.2
    assert light["irradiance_mw_per_m2"]["F1"] == 10.0
    conditions.note_as7343(as7343_reading(None, saturated=True))
    light = telemetry_document(conditions, DEVICE, 0, NOW_S)["light"]
    assert light["saturated"] is True
    assert light["visible_mw_per_m2"] is None
    assert light["irradiance_mw_per_m2"] is None


def test_the_light_reports_its_colour_temperature():
    conditions = Conditions()
    conditions.note_as7343(reading_at(2700))
    light = telemetry_document(conditions, DEVICE, 0, NOW_S)["light"]
    assert (light["colour_temperature_k"], light["duv"]) == (None, None)
    conditions.light_matrix = ONE_BAND_EACH
    conditions.note_as7343(reading_at(2700))
    light = telemetry_document(conditions, DEVICE, 0, NOW_S)["light"]
    assert isinstance(light["colour_temperature_k"], int) and abs(light["colour_temperature_k"] - 2700) < 10
    assert abs(light["duv"]) < 0.001
    fake_clock.advance(LIGHT_AVERAGE_MS)
    conditions.note_as7343(reading_of_colour(0.30, 0.60))
    light = telemetry_document(conditions, DEVICE, 0, NOW_S)["light"]
    assert light["colour_temperature_k"] is None and light["duv"] > 0.05


def test_lightning_reports_the_last_strike_and_the_disturbers():
    conditions = Conditions()
    conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_DISTURBER))
    conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_LIGHTNING, distance_code=12, energy=34_567))
    conditions.note_storm_distance(12)
    fake_clock.advance(5_000)
    lightning = telemetry_document(conditions, DEVICE, 0, NOW_S)["lightning"]
    assert lightning["storm_distance_km"] == 12
    assert lightning["disturbers_last_minute"] == 1
    assert lightning["last_strike"] == {"distance_km": 12, "energy": 34_567, "overhead": False, "age_s": 5}


def test_the_payload_is_compact_json_text():
    conditions = Conditions()
    conditions.note_icp10125(icp10125_reading())
    payload = telemetry_payload(conditions, DEVICE, 3, NOW_S)
    assert isinstance(payload, bytes)
    assert b": " not in payload and b", " not in payload
    assert json.loads(payload)["quantities"]["pressure"]["value"] == 1013.25
