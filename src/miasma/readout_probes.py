"""What each live readout row reads, how often, and how it reads as text.

Each sensor gets the read rate that its driver and its datasheet call for, not a common tick:

| Sensor    | Interval       | Why                                                                                    |
| --------- | -------------- | -------------------------------------------------------------------------------------- |
| ICP-10125 | 1 s            | The datasheet's current and noise figures assume one measurement a second.             |
| BME690    | 3 s            | Each read heats the gas plate for 100 ms at about 12 mA. Bosch's low-power mode: 3 s.  |
| SCD-41    | 5 s, periodic  | `start_periodic()` makes one measurement every 5 s, and a read takes the latest.       |
| LSM6DSOX  | 1 s            | The chip samples at 104 Hz by itself, so every read takes a fresh sample.              |
| LIS3MDL   | 1 s            | At least SAMPLE_PERIOD_MS, so a sample is always waiting and `read()` never blocks.    |
| PMSA003I  | 10 s           | A read can end in a NACK that holds SDA. Matches the check in the 2026-12-15 soak.     |
| AS7343    | 2 s            | Each read blocks the loop for about 175 ms, so 2 s keeps that under a tenth of it.     |
| DS3231    | 1 s, temp 64 s | The time shows seconds. The chip converts its temperature once every 64 s.             |
| AS3935    | 250 ms         | SparkFun allows 1 s for a strike. The rest of POLL_INTERVAL_MS is RUN_BUDGET_MS.       |

The SCD-41's first measurement comes 5 s after `start_periodic()`. Its row checks `ready()` again every
SCD41_NOT_READY_RETRY_MS while a measurement is late, and fails after SCD41_STALE_AFTER_MS without one. That catches
an SCD-41 that lost power: it answers, idle, but no measurement ever becomes ready, and building it again restarts
periodic measurement.

The AS3935 row keeps a tally of the events that `poll()` returns, because `poll()` almost always returns None. It
reads the storm distance every AS3935_DISTANCE_INTERVAL_MS, and from each lightning event as it arrives. Its probe
logs each event as it reads it, with the strike's energy and raw distance register, because the tally on the screen
starts again at every restart and says nothing about when an event came.

The PMSA003I refreshes its frame every 2.3 s in steady air, but room air changes over minutes, and each read of the
sensor risks a NACK that leaves SDA held, as `miasma.sensors.pmsa003i` explains. Its row marks the readings "settling"
for pmsa003i.WARM_UP_MS after it builds the sensor, because the data manual asks that long for the fan to spin up
after the sensor wakes. A row builds its sensor at start-up and again after a failure, and a failure may be the sensor
restarting. The PMSA003I's probe logs its own messages too, and adds a part of its own to the heartbeat.

The text is ASCII only: "C" for degrees Celsius, "uT" for microtesla, and "ug/m3" and "um" for the PMSA003I.
"""

import time

from micropython import const

from miasma.console import log
from miasma.live_readout import Probe, ReadoutRow, SensorRow
from miasma.multiplexer import (
    AS3935_CHANNEL,
    AS7343_CHANNEL,
    BME690_CHANNEL,
    DS3231_CHANNEL,
    ICP10125_CHANNEL,
    IMU_CHANNEL,
    PMSA003I_CHANNEL,
    SCD41_CHANNEL,
    Route,
)
from miasma.sensors import as3935, as7343, bme690, ds3231, icp10125, lis3mdl, lsm6dsox, pmsa003i, scd41

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Callable

    from miasma.bus import I2CBus
    from miasma.conditions import Conditions
    from miasma.multiplexer import Multiplexer

ICP10125_INTERVAL_MS = const(1000)
BME690_INTERVAL_MS = const(3000)
SCD41_INTERVAL_MS = const(5000)
SCD41_NOT_READY_RETRY_MS = const(1000)
SCD41_STALE_AFTER_MS = const(3 * SCD41_INTERVAL_MS)
LSM6DSOX_INTERVAL_MS = const(1000)
LIS3MDL_INTERVAL_MS = const(1000)
PMSA003I_INTERVAL_MS = const(10_000)
AS7343_INTERVAL_MS = const(2000)
DS3231_INTERVAL_MS = const(1000)
# const() takes only names that this module defines, so values built from another module's constants are plain.
DS3231_TEMPERATURE_INTERVAL_MS = ds3231.TEMPERATURE_CONVERSION_INTERVAL_S * 1000
AS3935_INTERVAL_MS = const(250)
# The longest that one row's run may take. The AS3935's probe runs before any other due row, so a poll waits behind
# one run at most, and this keeps the gap between two polls within as3935.POLL_INTERVAL_MS. It leaves room for a garbage
# collection, which in the soak test of 2026-12-16 added about 115 ms to whichever run set it off, on top of the
# slowest read, the AS7343's 191 ms.
RUN_BUDGET_MS = as3935.POLL_INTERVAL_MS - AS3935_INTERVAL_MS
AS3935_DISTANCE_INTERVAL_MS = const(10_000)

AS7343_CHANNELS_PER_LINE = const(3)
# Irradiance below this shows one decimal place, and above it none, so a line of three stays short.
AS7343_DECIMAL_LIMIT = const(100)


def icp10125_lines(reading: icp10125.Icp10125Reading) -> "list[str]":
    return [f"{reading.pressure_pa / 100:.2f} hPa  {reading.temperature_celsius:.1f} C"]


def bme690_lines(reading: bme690.Bme690Reading) -> "list[str]":
    gas_resistance_ohms = reading.gas_resistance_ohms
    if gas_resistance_ohms is not None:
        gas_line = f"gas {gas_resistance_ohms / 1000:.1f} kohm"
    elif not reading.heater_stable:
        gas_line = "gas: heater not stable"
    else:
        gas_line = "gas: not valid"
    return [
        f"{reading.temperature_celsius:.1f} C  {reading.relative_humidity_percent:.1f} %RH",
        f"{reading.pressure_pa / 100:.2f} hPa",
        gas_line,
    ]


def scd41_lines(reading: scd41.Scd41Reading) -> "list[str]":
    return [
        f"{reading.co2_ppm} ppm CO2",
        f"{reading.temperature_celsius:.1f} C  {reading.relative_humidity_percent:.1f} %RH",
    ]


def lsm6dsox_lines(reading: lsm6dsox.Lsm6dsoxReading) -> "list[str]":
    acceleration_x, acceleration_y, acceleration_z = reading.acceleration_m_per_s2
    rotation_x, rotation_y, rotation_z = reading.rotation_dps
    return [
        f"acc {acceleration_x:.2f} {acceleration_y:.2f} {acceleration_z:.2f} m/s2",
        f"gyro {rotation_x:.1f} {rotation_y:.1f} {rotation_z:.1f} dps",
        f"chip {reading.temperature_celsius:.1f} C",
    ]


def lis3mdl_lines(reading: lis3mdl.Lis3mdlReading) -> "list[str]":
    field_x, field_y, field_z = reading.field_microtesla
    return [f"x {field_x:.1f} y {field_y:.1f} z {field_z:.1f} uT"]


def pmsa003i_lines(reading: pmsa003i.Pmsa003iReading, settling_seconds_left: int) -> "list[str]":
    """The PM figures for room air, then two particle counts, or how many seconds the readings have left to settle."""
    pm_line = f"PM1 {reading.pm1_0_ug_per_m3}  PM2.5 {reading.pm2_5_ug_per_m3}  PM10 {reading.pm10_ug_per_m3} ug/m3"
    if settling_seconds_left > 0:
        return [pm_line, f"settling, {settling_seconds_left} s left"]
    return [
        pm_line,
        f">0.3um {reading.particles_over_0_3um_per_100ml}  >2.5um {reading.particles_over_2_5um_per_100ml} /0.1L",
    ]


def _irradiance_text(irradiance_mw_per_m2: float) -> str:
    if irradiance_mw_per_m2 < AS7343_DECIMAL_LIMIT:
        return f"{irradiance_mw_per_m2:.1f}"
    return f"{irradiance_mw_per_m2:.0f}"


def as7343_lines(reading: as7343.As7343Reading) -> "list[str]":
    """A heading, then the irradiance of each channel that the reading has, three to a line by peak wavelength. A
    saturated reading has no irradiance, so its one line says so."""
    irradiance = reading.irradiance_mw_per_m2
    if irradiance is None:
        return [f"saturated at gain {reading.gain}"]
    entries = [
        f"{as7343.CHANNEL_PEAK_WAVELENGTHS_NM[channel_name]} {_irradiance_text(irradiance[channel_name])}"
        for channel_name in as7343.CHANNELS_BY_WAVELENGTH
        if channel_name in irradiance
    ]
    lines = ["mW/m2 at peak nm"]
    for first_index in range(0, len(entries), AS7343_CHANNELS_PER_LINE):
        lines.append("  ".join(entries[first_index : first_index + AS7343_CHANNELS_PER_LINE]))
    return lines


def ds3231_lines(datetime_tuple: "tuple[int, ...] | None", temperature_celsius: float) -> "list[str]":
    if datetime_tuple is None:
        time_line = "clock not set"
    else:
        year, month, day, hour, minute, second = datetime_tuple[:6]
        time_line = f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}:{second:02d} UTC"
    return [time_line, f"chip {temperature_celsius:.2f} C"]


class As3935Tally:
    """The AS3935's events since the readout started, and the latest strike."""

    def __init__(self):
        self.strikes = 0
        self.disturbers = 0
        self.noise = 0
        self.other = 0
        self.last_strike: "as3935.As3935Event | None" = None

    def count(self, event: as3935.As3935Event):
        """Count `event`. Lightning flagged alongside another bit counts as a strike, and a code the datasheet does not
        describe counts as other."""
        if event.lightning:
            self.strikes += 1
            self.last_strike = event
        elif event.kind == as3935.INTERRUPT_DISTURBER:
            self.disturbers += 1
        elif event.kind == as3935.INTERRUPT_NOISE_TOO_HIGH:
            self.noise += 1
        else:
            self.other += 1


def _distance_text(distance_km: "int | None", no_distance_text: str) -> str:
    """A distance as as3935.distance_km() gives it: `no_distance_text` for None, "overhead" for 0, or the km."""
    if distance_km is None:
        return no_distance_text
    if distance_km == 0:
        return "overhead"
    return f"{distance_km} km"


def as3935_lines(tally: As3935Tally, storm_distance_km: "int | None") -> "list[str]":
    """The storm distance and the strike count, the other events, then the latest strike. A distance of None means
    out of range or no estimate, and 0 means overhead."""
    other_events = f"disturbers {tally.disturbers}  noise {tally.noise}"
    if tally.other:
        other_events += f"  other {tally.other}"
    last_strike = tally.last_strike
    if last_strike is None:
        strike_line = "no strikes yet"
    else:
        strike_line = f"last {_distance_text(last_strike.distance_km, 'strike')}, energy {last_strike.energy}"
    return [f"storm {_distance_text(storm_distance_km, 'none')}  strikes {tally.strikes}", other_events, strike_line]


def as3935_event_text(event: as3935.As3935Event) -> str:
    """One AS3935 event for the serial console: its kind and the interrupt register's code, and for lightning the
    energy, the raw distance register, and what that register means."""
    code_text = f"code 0x{event.kind:02x}"
    if event.lightning:
        distance_code = event.distance_code
        distance_code_text = "none" if distance_code is None else f"0x{distance_code:02x}"
        distance_text = _distance_text(event.distance_km, "no distance")
        return f"lightning, {code_text}, energy {event.energy}, distance code {distance_code_text}, {distance_text}"
    if event.kind == as3935.INTERRUPT_DISTURBER:
        return f"disturber, {code_text}"
    if event.kind == as3935.INTERRUPT_NOISE_TOO_HIGH:
        return f"noise too high, {code_text}"
    return f"code not in the datasheet, {code_text}"


class ReadingProbe(Probe):
    """A sensor whose wrapper measures on demand: `open_sensor(route)` builds it, `read(sensor)` takes a reading,
    `lines(reading)` turns it into the row's lines, and `publish(reading)`, when given, passes it on to the conditions."""

    def __init__(
        self,
        name: str,
        interval_ms: int,
        line_count: int,
        open_sensor: "Callable[[Route], Any]",
        read: "Callable[[Any], Any]",
        lines: "Callable[[Any], list[str]]",
        publish: "Callable[[Any], object] | None" = None,
    ):
        super().__init__(name, interval_ms, line_count)
        self.open_sensor = open_sensor
        self.read = read
        self.lines = lines
        self.publish = publish
        self.sensor = None

    def open(self, route: Route):
        self.sensor = self.open_sensor(route)

    def sample(self) -> "list[str] | None":
        reading = self.read(self.sensor)
        if self.publish is not None:
            self.publish(reading)
        return self.lines(reading)

    def close(self):
        self.sensor = None


class Pmsa003iProbe(Probe):
    """The PMSA003I, read every PMSA003I_INTERVAL_MS, with its readings marked "settling" for pmsa003i.WARM_UP_MS after
    each build. `report` gets the wrapper's failed attempts and the start and end of each settling time, and
    `publish(reading, settling_seconds_left)`, when given, gets each reading. Its diagnostics last across builds, so the
    heartbeat's counts run from start-up."""

    def __init__(
        self,
        report: "Callable[[str], object]" = log,
        publish: "Callable[[pmsa003i.Pmsa003iReading, int], object] | None" = None,
    ):
        super().__init__(pmsa003i.SENSOR_NAME, PMSA003I_INTERVAL_MS, 2)
        self.report = report
        self.publish = publish
        self.diagnostics = pmsa003i.Pmsa003iDiagnostics(report)
        self.sensor: "pmsa003i.Pmsa003i | None" = None
        self._settled_at_ms = None

    def open(self, route: Route):
        self.sensor = pmsa003i.Pmsa003i(route, self.diagnostics)
        self._settled_at_ms = time.ticks_add(time.ticks_ms(), pmsa003i.WARM_UP_MS)
        self.report(f"{self.name} on {route}: opened; readings settle for {pmsa003i.WARM_UP_MS // 1000} s")

    def sample(self) -> "list[str] | None":
        sensor = self.sensor
        if sensor is None:
            return None
        reading = sensor.read()
        settling_seconds_left = self._settling_seconds_left(sensor)
        if self.publish is not None:
            self.publish(reading, settling_seconds_left)
        return pmsa003i_lines(reading, settling_seconds_left)

    def _settling_seconds_left(self, sensor: pmsa003i.Pmsa003i) -> int:
        """Whole seconds, rounded up, until the readings have settled, or 0 once they have. Logs the moment they do."""
        settled_at_ms = self._settled_at_ms
        if settled_at_ms is None:
            return 0
        remaining_ms = time.ticks_diff(settled_at_ms, time.ticks_ms())
        if remaining_ms > 0:
            return (remaining_ms + 999) // 1000
        self._settled_at_ms = None
        self.report(f"{self.name} on {sensor.route}: settled")
        return 0

    def close(self):
        self.sensor = None

    def take_heartbeat_detail(self) -> "str | None":
        return self.diagnostics.take_summary()


class Scd41Probe(Probe):
    """The SCD-41 in periodic measurement, read when each measurement is ready. `publish(reading)`, when given, gets
    each reading."""

    def __init__(self, publish: "Callable[[scd41.Scd41Reading], object] | None" = None):
        super().__init__(
            scd41.SENSOR_NAME,
            SCD41_INTERVAL_MS,
            2,
            first_reading_delay_ms=scd41.SINGLE_SHOT_DURATION_MS,
            not_ready_retry_ms=SCD41_NOT_READY_RETRY_MS,
            stale_after_ms=SCD41_STALE_AFTER_MS,
        )
        self.publish = publish
        self.sensor: "scd41.Scd41 | None" = None

    def open(self, route: Route):
        sensor = scd41.Scd41(route)
        sensor.start_periodic()
        self.sensor = sensor

    def sample(self) -> "list[str] | None":
        sensor = self.sensor
        if sensor is None or not sensor.ready():
            return None
        reading = sensor.read()
        if self.publish is not None:
            self.publish(reading)
        return scd41_lines(reading)

    def close(self):
        self.sensor = None


class ClockSave:
    """A request to copy the Presto's clock into the DS3231 at its row's next run. Network time makes one each time it
    sets the clock, as `miasma.network_time` describes, so that the DS3231 keeps the right time across a power cut."""

    def __init__(self):
        self.pending = False

    def request(self):
        self.pending = True


class Ds3231Probe(Probe):
    """The DS3231's time every second, and its temperature once per conversion. Each build copies the DS3231's time
    into the Presto's clock, unless the oscillator stop flag is set, and then calls `on_clock_set()`, when given.

    While `clock_save` holds a request, the next run copies the Presto's clock into the DS3231 instead, and a build
    does that in place of the copy the other way, so that the DS3231's older time never replaces network time."""

    def __init__(
        self,
        on_clock_set: "Callable[[], object] | None" = None,
        clock_save: "ClockSave | None" = None,
        report: "Callable[[str], object]" = log,
    ):
        super().__init__(ds3231.SENSOR_NAME, DS3231_INTERVAL_MS, 2)
        self.on_clock_set = on_clock_set
        self.clock_save = clock_save
        self.report = report
        self.sensor: "ds3231.Ds3231 | None" = None
        self._temperature_celsius = 0.0
        self._temperature_read_ms = None

    def open(self, route: Route):
        sensor = ds3231.Ds3231(route)
        if self._save_requested():
            self._save(sensor)
            self.sensor = sensor
            self._temperature_read_ms = None
            return
        clock_set = sensor.restore_system_clock()
        self.sensor = sensor
        self._temperature_read_ms = None
        if clock_set and self.on_clock_set is not None:
            self.on_clock_set()

    def sample(self) -> "list[str] | None":
        sensor = self.sensor
        if sensor is None:
            return None
        if self._save_requested():
            self._save(sensor)
        datetime_tuple = sensor.read_time()
        now_ms = time.ticks_ms()
        last_read_ms = self._temperature_read_ms
        if last_read_ms is None or time.ticks_diff(now_ms, last_read_ms) >= DS3231_TEMPERATURE_INTERVAL_MS:
            self._temperature_celsius = sensor.temperature_celsius()
            self._temperature_read_ms = now_ms
        return ds3231_lines(datetime_tuple, self._temperature_celsius)

    def close(self):
        self.sensor = None

    def _save_requested(self) -> bool:
        return self.clock_save is not None and self.clock_save.pending

    def _save(self, sensor: "ds3231.Ds3231"):
        sensor.save_system_clock()
        if self.clock_save is not None:
            self.clock_save.pending = False
        self.report(f"{ds3231.SENSOR_NAME}: set from network time")


class As3935Probe(Probe):
    """The AS3935, polled for events, with the storm distance read on a slower timer. Each strike, noise report or
    unknown event goes to `report` as it is read, and every event to `publish_event(event)` when given, and each storm
    distance to `publish_distance(km)`.

    A disturber goes to no line of its own. Near a computer the chip reports one every 250 ms or so, and on 2026-12-18
    syn asked for them only as a count in the heartbeat, which `take_heartbeat_detail()` gives for the time since the
    last heartbeat. The row and the conditions still count every one."""

    def __init__(
        self,
        report: "Callable[[str], object]" = log,
        publish_event: "Callable[[as3935.As3935Event], object] | None" = None,
        publish_distance: "Callable[[int | None], object] | None" = None,
    ):
        super().__init__(as3935.SENSOR_NAME, AS3935_INTERVAL_MS, 3, urgent=True)
        self.report = report
        self.publish_event = publish_event
        self.publish_distance = publish_distance
        self.sensor: "as3935.As3935 | None" = None
        self.tally = As3935Tally()
        self._storm_distance_km: "int | None" = None
        self._distance_read_ms = None
        self._disturbers_since_heartbeat = 0

    def take_heartbeat_detail(self) -> str:
        count = self._disturbers_since_heartbeat
        self._disturbers_since_heartbeat = 0
        return f"{count} {'disturber' if count == 1 else 'disturbers'} since the last heartbeat"

    def open(self, route: Route):
        self.sensor = as3935.As3935(route)
        self._distance_read_ms = None

    def sample(self) -> "list[str] | None":
        sensor = self.sensor
        if sensor is None:
            return None
        event = sensor.poll()
        now_ms = time.ticks_ms()
        if event is not None:
            self.tally.count(event)
            if event.kind == as3935.INTERRUPT_DISTURBER:
                self._disturbers_since_heartbeat += 1
            else:
                self.report(f"{self.name} event: {as3935_event_text(event)}")
            if self.publish_event is not None:
                self.publish_event(event)
            if event.lightning:
                self._storm_distance_km = event.distance_km
                self._distance_read_ms = now_ms
        last_read_ms = self._distance_read_ms
        if last_read_ms is None or time.ticks_diff(now_ms, last_read_ms) >= AS3935_DISTANCE_INTERVAL_MS:
            self._storm_distance_km = sensor.storm_distance_km()
            self._distance_read_ms = now_ms
            if self.publish_distance is not None:
                self.publish_distance(self._storm_distance_km)
        return as3935_lines(self.tally, self._storm_distance_km)

    def close(self):
        self.sensor = None


def live_readout_rows(
    i2c: "I2CBus",
    multiplexer: "Multiplexer",
    report: "Callable[[str], object]" = log,
    conditions: "Conditions | None" = None,
    on_clock_set: "Callable[[], object] | None" = None,
    clock_save: "ClockSave | None" = None,
) -> "list[ReadoutRow]":
    """Return the live readout's rows in screen order: each sensor behind the PCA9548, in channel order. Nothing
    touches the bus until a row runs. The PMSA003I's and the AS3935's probes send their own messages to `report`.
    With `conditions`, every probe publishes its readings there too. `on_clock_set()` runs each time the DS3231's row
    copies a good time into the Presto's clock, and `clock_save` carries network time's requests the other way."""

    def channel(channel_number: int) -> Route:
        return Route(i2c, multiplexer, channel_number)

    publish = conditions is not None
    return [
        SensorRow(
            ReadingProbe(
                icp10125.SENSOR_NAME,
                ICP10125_INTERVAL_MS,
                1,
                icp10125.Icp10125,
                _read_sensor,
                icp10125_lines,
                conditions.note_icp10125 if publish else None,
            ),
            channel(ICP10125_CHANNEL),
        ),
        SensorRow(
            ReadingProbe(
                bme690.SENSOR_NAME,
                BME690_INTERVAL_MS,
                3,
                bme690.Bme690,
                _read_sensor,
                bme690_lines,
                conditions.note_bme690 if publish else None,
            ),
            channel(BME690_CHANNEL),
        ),
        SensorRow(Scd41Probe(conditions.note_scd41 if publish else None), channel(SCD41_CHANNEL)),
        SensorRow(
            ReadingProbe(
                lsm6dsox.SENSOR_NAME, LSM6DSOX_INTERVAL_MS, 3, lsm6dsox.Lsm6dsox, _read_sensor, lsm6dsox_lines
            ),
            channel(IMU_CHANNEL),
        ),
        SensorRow(
            ReadingProbe(lis3mdl.SENSOR_NAME, LIS3MDL_INTERVAL_MS, 1, lis3mdl.Lis3mdl, _read_sensor, lis3mdl_lines),
            channel(IMU_CHANNEL),
        ),
        SensorRow(Pmsa003iProbe(report, conditions.note_pmsa003i if publish else None), channel(PMSA003I_CHANNEL)),
        SensorRow(
            ReadingProbe(
                as7343.SENSOR_NAME,
                AS7343_INTERVAL_MS,
                5,
                as7343.As7343,
                _read_sensor,
                as7343_lines,
                conditions.note_as7343 if publish else None,
            ),
            channel(AS7343_CHANNEL),
        ),
        SensorRow(Ds3231Probe(on_clock_set, clock_save, report), channel(DS3231_CHANNEL)),
        SensorRow(
            As3935Probe(
                report,
                conditions.note_as3935_event if publish else None,
                conditions.note_storm_distance if publish else None,
            ),
            channel(AS3935_CHANNEL),
        ),
    ]


def _read_sensor(sensor: "Any") -> "Any":
    """Take one reading from a wrapper that measures on demand."""
    return sensor.read()
