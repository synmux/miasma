"""The readings that go to the MQTT telemetry topic, as compact JSON.

A message goes out every TELEMETRY_INTERVAL_MS, unless the config file's `mqtt.telemetry.interval_s` says otherwise.

One message holds everything that `miasma.conditions` knows: for each quantity, the value the screen shows, its
source, age and staleness, and every source's own reading beside it; the AS7343's light; and the AS3935's lightning.
A quantity with no reading within the last two minutes is null. Values are rounded to what each sensor resolves, and
a value that JSON cannot hold, such as NaN, becomes null. MicroPython's `json.dumps()` would write `nan`, which no
JSON reader accepts.

An example, shortened to two quantities:

    {"device":"bench","id":"0abb01","version":"0.1.0","release":{"sequence":1798761600,"standing":"confirmed",
     "last_run":"restarted","last_install":null,"last_crash":null,"update_problem":null,"waiting":null,
     "rejected":null},"time":"2026-12-17T20:30:00Z","uptime_s":312,
     "quantities":{"temperature":{"value":21.23,"unit":"°C","source":"BME690","age_s":1,"stale":false,
     "sources":{"BME690":{"value":21.23,"age_s":1},"SCD-41":{"value":22.1,"age_s":3}}},"co2":null},
     "particles_settling_s":0,"light":null,
     "lightning":{"storm_distance_km":null,"disturbers_last_minute":0,"last_strike":null}}

`device` and `id` tell two Prestos on one topic apart: the name that the config file gives this one, and its
identifier, as `miasma.device_identity` describes. Until the file has loaded, both hold the identifier. `release` is null without a boot stage, as under `just run`, and
`miasma.release_report` explains its fields. `time` is null until the DS3231 has set the clock.
"""

import json
import math

from micropython import const

from miasma import VERSION
from miasma.conditions import SOURCES
from miasma.light import blue_share, visible_irradiance
from miasma.local_time import utc_stamp
from miasma.views import UNITS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.conditions import Conditions
    from miasma.device_identity import DeviceIdentity

TELEMETRY_INTERVAL_MS = const(30_000)
# Decimal places in the telemetry, about each sensor's resolution. 0 sends a whole number.
TELEMETRY_DECIMALS = {"pressure": 2, "temperature": 2, "humidity": 1, "co2": 0, "particles": 0, "gas": 2}
LIGHT_DECIMALS = const(3)
DUV_DECIMALS = const(4)
DISTURBER_WINDOW_MS = const(60_000)


def _number(value: "float | None", decimals: int) -> "float | int | None":
    """`value` rounded to `decimals` places, a whole number when `decimals` is 0, or None when JSON cannot hold it."""
    if value is None or not math.isfinite(value):
        return None
    if decimals == 0:
        return round(value)
    return round(value, decimals)


def _quantity(conditions: "Conditions", quantity: str) -> "dict | None":
    latest = conditions.latest(quantity)
    if latest is None:
        return None
    decimals = TELEMETRY_DECIMALS[quantity]
    return {
        "value": _number(latest.value, decimals),
        "unit": UNITS[quantity],
        "source": latest.source,
        "age_s": latest.age_ms // 1000,
        "stale": latest.stale,
        "sources": {
            source: {"value": _number(value, decimals), "age_s": age_ms // 1000}
            for source, value, age_ms in conditions.source_readings(quantity)
        },
    }


def _light(conditions: "Conditions") -> "dict | None":
    reading = conditions.latest_light()
    if reading is None:
        return None
    irradiance = reading.irradiance_mw_per_m2
    colour = conditions.latest_light_colour()
    return {
        "saturated": reading.saturated,
        "stale": conditions.light_is_stale(),
        "visible_mw_per_m2": _number(visible_irradiance(irradiance), LIGHT_DECIMALS),
        "blue_share": _number(blue_share(irradiance), LIGHT_DECIMALS + 1),
        "colour_temperature_k": None if colour is None else _number(colour.kelvin, 0),
        "duv": None if colour is None else _number(colour.duv, DUV_DECIMALS),
        "irradiance_mw_per_m2": None
        if irradiance is None
        else {channel: _number(value, LIGHT_DECIMALS) for channel, value in irradiance.items()},
        "gain": reading.gain,
        "integration_time_ms": _number(reading.integration_time_ms, 2),
    }


def _lightning(conditions: "Conditions") -> dict:
    strike = conditions.latest_strike()
    strike_age_ms = conditions.latest_strike_age_ms()
    last_strike = None
    if strike is not None and strike_age_ms is not None:
        last_strike = {
            "distance_km": strike.distance_km,
            "energy": strike.energy,
            "overhead": strike.storm_overhead,
            "age_s": strike_age_ms // 1000,
        }
    return {
        "storm_distance_km": conditions.storm_distance_km(),
        "disturbers_last_minute": conditions.disturbers_within(DISTURBER_WINDOW_MS),
        "last_strike": last_strike,
    }


def telemetry_document(
    conditions: "Conditions",
    device: "DeviceIdentity",
    uptime_s: int,
    epoch_s: "int | None",
    release: "dict | None" = None,
) -> dict:
    """Everything that the telemetry message holds. `device` is this Presto. `epoch_s` is UTC seconds, or None until
    the clock is set. `release` is `miasma.release_report`'s."""
    return {
        "device": device.name,
        "id": device.identifier,
        "version": VERSION,
        "release": release,
        "time": None if epoch_s is None else utc_stamp(epoch_s),
        "uptime_s": uptime_s,
        "quantities": {quantity: _quantity(conditions, quantity) for quantity in SOURCES},
        "particles_settling_s": conditions.particles_settling_seconds(),
        "light": _light(conditions),
        "lightning": _lightning(conditions),
    }


def telemetry_payload(
    conditions: "Conditions",
    device: "DeviceIdentity",
    uptime_s: int,
    epoch_s: "int | None",
    release: "dict | None" = None,
) -> bytes:
    """The telemetry message's bytes: `telemetry_document()` as compact JSON in UTF-8."""
    document = telemetry_document(conditions, device, uptime_s, epoch_s, release)
    return json.dumps(document, separators=(",", ":")).encode()
