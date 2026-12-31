"""The room's latest conditions: each quantity from the best sensor that has a fresh reading of it, and the events that
the screens turn into notices.

The live readout's probes publish every reading here as it arrives, beside the text of their rows, and the pages read
it. Three sensors measure temperature and two measure pressure and humidity, so each quantity names its sources in
order of preference:

| Quantity    | Unit  | Sources, best first          | Why that order                                                       |
| ----------- | ----- | ---------------------------- | -------------------------------------------------------------------- |
| pressure    | hPa   | ICP-10125, BME690            | The ICP-10125 is the barometer, to ±1 hPa absolute and 1 Pa of noise. |
| temperature | °C    | BME690, SCD-41, ICP-10125    | The BME690 reads the air; the others report it for compensation.      |
| humidity    | %RH   | BME690, SCD-41               | The same.                                                            |
| co2         | ppm   | SCD-41                       |                                                                      |
| particles   | ug/m3 | PMSA003I (PM2.5)             | The atmospheric PM2.5, the figure for room air.                      |
| gas         | kohm  | BME690                       | The gas plate's resistance, when the reading is valid.               |

A source's reading is fresh for STALE_AFTER_MS after it arrives, about three or four of its read intervals and never
under 10 s. A quantity takes the first
source in its list with a fresh reading, and otherwise the newest reading of any source, which then shows as stale. A
reading older than MISSING_AFTER_MS is gone, so a sensor that stops answering turns its tile to `--` two minutes later.

Each value from the best source also goes to `record(quantity, value)`, which the application points at the history,
so the history of one quantity never mixes two sensors while both work. The PMSA003I's readings stay out of it while
the sensor settles, for 30 s after it starts.

The AS7343's reading keeps the colour of the light beside it, worked out once as the reading arrives, because finding
the temperature is slow. It takes `light_matrix`, which the application loads at start-up, and enough light to judge. The
colour is the mean over the last LIGHT_AVERAGE_MS, so it holds still while the readings wobble and takes that long to
reach a new light's colour.

Nothing here touches the bus or the display. The logic tests feed it readings built by hand on the fake clock.
"""

import time

from micropython import const

from miasma.light import is_dark
from miasma.light_matrix import chromaticity_from_reading, light_colour
from miasma.sensors import as3935, bme690, icp10125, pmsa003i, scd41

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.light_matrix import LightColour
    from miasma.sensors.as7343 import As7343Reading

SOURCES = {
    "pressure": (icp10125.SENSOR_NAME, bme690.SENSOR_NAME),
    "temperature": (bme690.SENSOR_NAME, scd41.SENSOR_NAME, icp10125.SENSOR_NAME),
    "humidity": (bme690.SENSOR_NAME, scd41.SENSOR_NAME),
    "co2": (scd41.SENSOR_NAME,),
    "particles": (pmsa003i.SENSOR_NAME,),
    "gas": (bme690.SENSOR_NAME,),
}

# About three or four read intervals of each source, as `miasma.readout_probes` sets them, and never under 10 s.
STALE_AFTER_MS = {
    icp10125.SENSOR_NAME: 10_000,
    bme690.SENSOR_NAME: 15_000,
    scd41.SENSOR_NAME: 20_000,
    pmsa003i.SENSOR_NAME: 40_000,
}
LIGHT_STALE_AFTER_MS = const(10_000)
# The light's colour is the mean over this long, about 15 readings. Single readings of steady daylight on 2026-12-31 ran
# from 5003 K to 5111 K, so the hundreds that the screens show flickered, and syn chose a steady number over a quick one.
LIGHT_AVERAGE_MS = const(30_000)
MISSING_AFTER_MS = const(120_000)

# The most disturber times kept, for the interference notice. A sensor right against the Presto saw about 4.5 a second, so this keeps the notice's
# count honest up to its threshold without letting the list grow.
DISTURBER_MEMORY_COUNT = const(200)

LIGHT = "light"


class Latest:
    """A quantity's latest value: the value, the sensor it came from, its age in ms, and whether it is stale."""

    def __init__(self, value: float, source: str, age_ms: int, stale: bool):
        self.value = value
        self.source = source
        self.age_ms = age_ms
        self.stale = stale


class Conditions:
    """The latest value of each quantity, per source, with the time it arrived. `record(quantity, value)` gets every
    value that comes from the best source at the time, for the history."""

    def __init__(self, record: "Callable[[str, float], object] | None" = None):
        self._record = record
        # {quantity: {source: (value, received_ms)}}, where received_ms is a `time.ticks_ms()` value.
        self._values: "dict[str, dict[str, tuple]]" = {quantity: {} for quantity in SOURCES}
        self._changes: "set[str]" = set()
        # The `time.ticks_ms()` value of each quantity's first reading since start-up.
        self._first_received_ms = {}
        self._particles_settled_at_ms = None
        self._light: "As7343Reading | None" = None
        self._light_received_ms = 0
        self._light_colour: "LightColour | None" = None
        # (received_ms, x, y) for each reading of the last LIGHT_AVERAGE_MS whose light had a chromaticity.
        self._chromaticities: "list[tuple]" = []
        # What `miasma.light_matrix` loaded, or None, which leaves the light without a colour.
        self.light_matrix: "dict | None" = None
        self._strike: "as3935.As3935Event | None" = None
        self._strike_received_ms = 0
        self._disturber_times_ms = []
        self._storm_distance_km: "int | None" = None

    # Readings in

    def note(self, quantity: str, source: str, value: float, record: bool = True):
        """Keep `value` as `source`'s latest reading of `quantity`, and pass it to the history when it comes from the
        best source and `record` is True."""
        now_ms = time.ticks_ms()
        self._values[quantity][source] = (value, now_ms)
        if quantity not in self._first_received_ms:
            self._first_received_ms[quantity] = now_ms
        self._changes.add(quantity)
        if record and self._record is not None and self._best_source(quantity, now_ms) == source:
            self._record(quantity, value)

    def note_icp10125(self, reading: icp10125.Icp10125Reading):
        self.note("pressure", icp10125.SENSOR_NAME, reading.pressure_pa / 100)
        self.note("temperature", icp10125.SENSOR_NAME, reading.temperature_celsius)

    def note_bme690(self, reading: bme690.Bme690Reading):
        self.note("temperature", bme690.SENSOR_NAME, reading.temperature_celsius)
        self.note("humidity", bme690.SENSOR_NAME, reading.relative_humidity_percent)
        self.note("pressure", bme690.SENSOR_NAME, reading.pressure_pa / 100)
        if reading.gas_resistance_ohms is not None:
            self.note("gas", bme690.SENSOR_NAME, reading.gas_resistance_ohms / 1000)

    def note_scd41(self, reading: scd41.Scd41Reading):
        self.note("co2", scd41.SENSOR_NAME, reading.co2_ppm)
        self.note("temperature", scd41.SENSOR_NAME, reading.temperature_celsius)
        self.note("humidity", scd41.SENSOR_NAME, reading.relative_humidity_percent)

    def note_pmsa003i(self, reading: pmsa003i.Pmsa003iReading, settling_seconds_left: int):
        """Keep the atmospheric PM2.5, and how long the sensor has left to settle. A settling value stays out of the
        history."""
        if settling_seconds_left > 0:
            self._particles_settled_at_ms = time.ticks_add(time.ticks_ms(), settling_seconds_left * 1000)
        else:
            self._particles_settled_at_ms = None
        self.note("particles", pmsa003i.SENSOR_NAME, reading.pm2_5_ug_per_m3, record=settling_seconds_left <= 0)

    def note_as7343(self, reading: "As7343Reading"):
        """Keep the reading, and the mean colour of the light over the last LIGHT_AVERAGE_MS. A reading that is dark or
        saturated has no colour, whatever the ones before it had."""
        now_ms = time.ticks_ms()
        self._light = reading
        self._light_received_ms = now_ms
        self._light_colour = self._mean_light_colour(reading, now_ms)
        self._changes.add(LIGHT)

    def _mean_light_colour(self, reading: "As7343Reading", now_ms) -> "LightColour | None":
        # An age below 0 comes from a sample older than half of `time.ticks_ms()`'s range, after a long time without
        # the sensor.
        self._chromaticities = [
            sample for sample in self._chromaticities if 0 <= time.ticks_diff(now_ms, sample[0]) < LIGHT_AVERAGE_MS
        ]
        if self.light_matrix is None or is_dark(reading.irradiance_mw_per_m2):
            return None
        chromaticity = chromaticity_from_reading(reading, self.light_matrix)
        if chromaticity is None:
            return None
        self._chromaticities.append((now_ms, chromaticity[0], chromaticity[1]))
        count = len(self._chromaticities)
        return light_colour(
            sum(sample[1] for sample in self._chromaticities) / count,
            sum(sample[2] for sample in self._chromaticities) / count,
        )

    def note_as3935_event(self, event: as3935.As3935Event):
        now_ms = time.ticks_ms()
        if event.lightning:
            self._strike = event
            self._strike_received_ms = now_ms
            self._changes.add("lightning")
        elif event.kind == as3935.INTERRUPT_DISTURBER:
            self._disturber_times_ms.append(now_ms)
            if len(self._disturber_times_ms) > DISTURBER_MEMORY_COUNT:
                del self._disturber_times_ms[0]
            self._changes.add("lightning")

    def note_storm_distance(self, distance_km: "int | None"):
        self._storm_distance_km = distance_km

    # Conditions out

    def latest(self, quantity: str) -> "Latest | None":
        """The value to show for `quantity`: the best fresh source's, else the newest of any, else None when every
        reading is older than MISSING_AFTER_MS."""
        now_ms = time.ticks_ms()
        best_source = self._best_source(quantity, now_ms)
        sources = self._values[quantity]
        if best_source is not None:
            value, received_ms = sources[best_source]
            return Latest(value, best_source, time.ticks_diff(now_ms, received_ms), False)
        newest_source = None
        newest_age_ms = 0
        for source, (_, received_ms) in sources.items():
            age_ms = time.ticks_diff(now_ms, received_ms)
            if age_ms <= MISSING_AFTER_MS and (newest_source is None or age_ms < newest_age_ms):
                newest_source = source
                newest_age_ms = age_ms
        if newest_source is None:
            return None
        return Latest(sources[newest_source][0], newest_source, newest_age_ms, True)

    def source_readings(self, quantity: str) -> "list[tuple[str, float, int]]":
        """Every source's latest reading of `quantity` as (source, value, age in ms), best source first, leaving out
        readings older than MISSING_AFTER_MS. The telemetry sends them all, beside the value that the screen shows."""
        now_ms = time.ticks_ms()
        readings = []
        for source in SOURCES[quantity]:
            entry = self._values[quantity].get(source)
            if entry is None:
                continue
            age_ms = time.ticks_diff(now_ms, entry[1])
            if age_ms <= MISSING_AFTER_MS:
                readings.append((source, entry[0], age_ms))
        return readings

    def latest_value(self, quantity: str) -> "float | None":
        latest = self.latest(quantity)
        return None if latest is None else latest.value

    def first_reading_age_ms(self, quantity: str) -> "int | None":
        """How long ago the first reading of `quantity` since start-up arrived, or None before any has."""
        first_ms = self._first_received_ms.get(quantity)
        if first_ms is None:
            return None
        return time.ticks_diff(time.ticks_ms(), first_ms)

    def particles_settling_seconds(self) -> int:
        """Whole seconds, rounded up, until the PMSA003I's readings settle, or 0 once they have."""
        settled_at_ms = self._particles_settled_at_ms
        if settled_at_ms is None:
            return 0
        remaining_ms = time.ticks_diff(settled_at_ms, time.ticks_ms())
        return max(0, (remaining_ms + 999) // 1000)

    def latest_light(self) -> "As7343Reading | None":
        """The latest AS7343 reading, or None when there has been none for MISSING_AFTER_MS."""
        if self._light is None or time.ticks_diff(time.ticks_ms(), self._light_received_ms) > MISSING_AFTER_MS:
            return None
        return self._light

    def latest_light_colour(self) -> "LightColour | None":
        """The mean colour of the light over the last LIGHT_AVERAGE_MS, or None when the latest AS7343 reading is
        missing, saturated or dark, or Miasma has no matrix."""
        return None if self.latest_light() is None else self._light_colour

    def light_is_stale(self) -> bool:
        return time.ticks_diff(time.ticks_ms(), self._light_received_ms) > LIGHT_STALE_AFTER_MS

    def latest_strike(self) -> "as3935.As3935Event | None":
        return self._strike

    def latest_strike_age_ms(self) -> "int | None":
        if self._strike is None:
            return None
        return time.ticks_diff(time.ticks_ms(), self._strike_received_ms)

    def storm_distance_km(self) -> "int | None":
        return self._storm_distance_km

    def disturbers_within(self, window_ms: int) -> int:
        """How many disturbers the AS3935 reported in the last `window_ms`, up to DISTURBER_MEMORY_COUNT."""
        now_ms = time.ticks_ms()
        return sum(1 for seen_ms in self._disturber_times_ms if time.ticks_diff(now_ms, seen_ms) <= window_ms)

    def take_changes(self) -> "set[str]":
        """The quantities that changed since the last call, plus `light` and `lightning` for those readings."""
        changes = self._changes
        self._changes = set()
        return changes

    def _best_source(self, quantity: str, now_ms) -> "str | None":
        sources = self._values[quantity]
        for source in SOURCES[quantity]:
            entry = sources.get(source)
            if entry is not None and time.ticks_diff(now_ms, entry[1]) <= STALE_AFTER_MS[source]:
                return source
        return None
