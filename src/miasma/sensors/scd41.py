"""The Sensirion SCD-41 CO2 sensor at 0x62, through the firmware's `breakout_scd41` driver.

The driver already reports CO2 in ppm, temperature in °C, and relative humidity in %, so `read()` only packs those
into an `Scd41Reading`. The wrapper adds what the driver lacks: single-shot measurement, power-down, and wake-up, sent
as raw commands on the shared bus.

The SCD-41 measures in one of three ways:

- `start_periodic()`: a measurement every 5 s, at about 15 mA.
- `start_low_power_periodic()`: one every 30 s, at about 3.2 mA.
- `start_single_shot()`: one measurement on demand, ready 5 s later. Between shots the sensor idles at about 0.2 mA,
  or sleeps after `sleep()`.

Poll `ready()`, then call `read()`. Neither blocks. After `start_single_shot()`, `ready()` stays off the bus for the
full 5000 ms, because the datasheet tells the host to wait that long before the next command.

Sensirion says to discard the first single-shot reading after a power cycle, and it counts `power_down` and `wake_up`
as one. The wrapper does this itself. After construction or `wake()`, the first single shot that finishes is read and
thrown away, and `ready()` starts a second one and returns False until that finishes, so that first result takes
10 s instead of 5 s.

Settings live in the sensor's RAM. A power cycle loses them, and so does building an `Scd41`, whose driver reloads the
saved settings from EEPROM. Sensirion lists `power_down` and `wake_up` as one way to power-cycle the sensor, without
saying whether settings survive them, so send the ambient pressure, altitude, and temperature offset again after
`wake()` as a precaution.

The wrapper keeps the sensor's mode rules itself, instead of trusting the sensor to refuse a command:

- During periodic measurement, only `ready()`, `read()`, `stop_periodic()`, `set_ambient_pressure()`, `wake()`,
  and `sleep()`, which stops the measurement first, go ahead.
- During the 5 s of a single shot, only `ready()` and `read()` go ahead, and they stay off the bus.

A refused command sends nothing and raises SensorReadError.
"""

import time

from micropython import const

from miasma.sensors.common import SensorReadError, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from breakout_scd41 import BreakoutSCD41

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "SCD-41"
SCD41_ADDRESS = const(0x62)

SINGLE_SHOT_DURATION_MS = const(5000)
WAKE_UP_DURATION_MS = const(30)
POWER_DOWN_DURATION_MS = const(1)

MIN_AMBIENT_PRESSURE_HPA = const(700)
MAX_AMBIENT_PRESSURE_HPA = const(1200)
MAX_ALTITUDE_M = const(3000)
MAX_CO2_PPM = const(40_000)

# Raw SCD4x commands that the driver does not expose, as the two big-endian bytes the sensor expects.
_WAKE_UP_COMMAND = b"\x36\xf6"
_POWER_DOWN_COMMAND = b"\x36\xe0"
_MEASURE_SINGLE_SHOT_COMMAND = b"\x21\x9d"


class Scd41Reading:
    """One SCD-41 measurement: CO2 in ppm, temperature in °C, and relative humidity in %."""

    def __init__(self, co2_ppm: int, temperature_celsius: float, relative_humidity_percent: float):
        self.co2_ppm = co2_ppm
        self.temperature_celsius = temperature_celsius
        self.relative_humidity_percent = relative_humidity_percent


def ambient_pressure_hpa(pressure_pa: float) -> int:
    """Convert `pressure_pa`, in pascals, to the whole hectopascals that the SCD-41 takes, rounding half up.

    Raises ValueError outside the sensor's 700 to 1200 hPa range.
    """
    pressure_hpa = int(pressure_pa / 100 + 0.5)
    if not MIN_AMBIENT_PRESSURE_HPA <= pressure_hpa <= MAX_AMBIENT_PRESSURE_HPA:
        raise ValueError(
            f"the SCD-41 takes {MIN_AMBIENT_PRESSURE_HPA} to {MAX_AMBIENT_PRESSURE_HPA} hPa, not {pressure_pa} Pa"
        )
    return pressure_hpa


def _build_driver(i2c: "I2CBus") -> "BreakoutSCD41":
    from breakout_scd41 import BreakoutSCD41

    return BreakoutSCD41(i2c)


class Scd41:
    """An SCD-41 on `route`. Raises SensorNotFoundError, or DriverMissingError, if it cannot be reached.

    Construction wakes the sensor, in case an earlier run left it asleep, and stops any periodic measurement. It
    blocks for about 560 ms while the driver waits for the sensor.
    """

    def __init__(self, route: "Route"):
        self.route = route
        self._measuring_periodically = False
        self._single_shot_started_ms = None
        self._discard_next_single_shot = True
        open_on_route(route, SENSOR_NAME, self._send_wake_up)
        time.sleep_us(WAKE_UP_DURATION_MS * 1000)
        # Every call into the firmware driver is untimed: it has no timeout, so the route announces it first.
        self._driver = open_on_route(route, SENSOR_NAME, lambda: _build_driver(route.i2c), untimed=True)

    def _send(self, command: bytes):
        self.route.i2c.writeto(SCD41_ADDRESS, command)

    def _send_wake_up(self):
        try:
            self._send(_WAKE_UP_COMMAND)
        except OSError:
            pass  # The SCD4x never acknowledges wake_up. Anything else waiting for it fails on the next command.

    def _run(self, action: str, operation, untimed: bool = True):
        """Run `operation` on the route. Most operations call the firmware driver, which has no timeout, so the route
        announces them first. Pass `untimed=False` for one that only sends a command through `machine.I2C`."""
        return run_on_route(self.route, SENSOR_NAME, action, operation, untimed)

    def _refuse_during_single_shot(self, action: str):
        if self._single_shot_running():
            raise SensorReadError(
                f"{SENSOR_NAME} on {self.route} refused {action} during a single-shot measurement, which takes 5 s"
            )

    def _refuse_unless_idle(self, action: str):
        self._refuse_during_single_shot(action)
        if self._measuring_periodically:
            raise SensorReadError(
                f"{SENSOR_NAME} on {self.route} refused {action} during periodic measurement; call stop_periodic() first"
            )

    def start_periodic(self):
        """Start a measurement every 5 s. The first is ready 5 s after this call."""
        self._refuse_unless_idle("starting periodic measurement")
        self._run("starting periodic measurement", self._driver.start)
        self._measuring_periodically = True

    def start_low_power_periodic(self):
        """Start a measurement every 30 s. The first is ready 30 s after this call."""
        self._refuse_unless_idle("starting low-power periodic measurement")
        self._run("starting low-power periodic measurement", self._driver.start_low_power)
        self._measuring_periodically = True

    def stop_periodic(self):
        """Stop periodic measurement, so that the sensor accepts settings again. Blocks for 500 ms."""
        self._refuse_during_single_shot("stopping periodic measurement")
        self._run("stopping periodic measurement", self._driver.stop)
        self._measuring_periodically = False

    def start_single_shot(self):
        """Start one measurement, ready 5 s later. The sensor must be idle, not measuring periodically."""
        self._refuse_unless_idle("starting a single-shot measurement")
        self._run("starting a single-shot measurement", lambda: self._send(_MEASURE_SINGLE_SHOT_COMMAND), untimed=False)
        self._single_shot_started_ms = time.ticks_ms()

    def _single_shot_running(self) -> bool:
        started_ms = self._single_shot_started_ms
        return started_ms is not None and time.ticks_diff(time.ticks_ms(), started_ms) < SINGLE_SHOT_DURATION_MS

    def _discard_measurement(self):
        try:
            self._driver.measure()
        except RuntimeError:
            pass  # The driver raises on a CO2 value of 0, which a warm-up shot may hold. It is thrown away regardless.

    def ready(self) -> bool:
        """Return True when a new measurement is waiting for `read()`.

        During a single shot it returns False without touching the bus until 5 s have passed. When the first single
        shot after waking finishes, it discards that measurement, starts another, and returns False.
        """
        if self._single_shot_running():
            return False
        data_ready = self._run("checking for a new measurement", self._driver.ready)
        if data_ready and self._single_shot_started_ms is not None:
            self._single_shot_started_ms = None
            if self._discard_next_single_shot:
                self._discard_next_single_shot = False
                self._run("discarding the first measurement after waking", self._discard_measurement)
                self.start_single_shot()
                return False
        return data_ready

    def read(self) -> Scd41Reading:
        """Read the waiting measurement. Raises SensorReadError if there is none."""
        if self._single_shot_started_ms is not None and not self.ready():
            raise SensorReadError(f"{SENSOR_NAME} on {self.route} has not finished its single-shot measurement")
        co2_ppm, temperature_celsius, relative_humidity_percent = self._run(
            "reading a measurement", self._driver.measure
        )
        return Scd41Reading(int(co2_ppm), temperature_celsius, relative_humidity_percent)

    def sleep(self):
        """Power the sensor down, stopping periodic measurement first if this wrapper started it.

        A single shot must have finished first. Sleeping disables automatic self-calibration, so a sensor that sleeps
        between shots needs `force_recalibration()` from time to time instead.
        """
        self._refuse_during_single_shot("powering down")
        if self._measuring_periodically:
            self.stop_periodic()
        self._run("powering down", lambda: self._send(_POWER_DOWN_COMMAND), untimed=False)
        time.sleep_us(POWER_DOWN_DURATION_MS * 1000)
        self._single_shot_started_ms = None

    def wake(self):
        """Wake the sensor from `sleep()`, then check that it answers. Blocks for about 31 ms, or about 41 ms on a
        guarded route, whose guard waits 5 ms after announcing each of its two calls.

        Raises SensorReadError if the sensor does not answer. The next single shot is discarded, as `ready()`
        describes. Send the settings again afterwards, as the module notes explain.
        """
        self._refuse_during_single_shot("waking up")
        self._run("waking up", self._send_wake_up)
        time.sleep_us(WAKE_UP_DURATION_MS * 1000)
        self._run("waking up", self._driver.ready)
        self._discard_next_single_shot = True

    def set_ambient_pressure(self, pressure_pa: float):
        """Compensate the CO2 reading for `pressure_pa`, in pascals, from 70 000 to 120 000 Pa.

        This overrides `set_altitude()`, and it also works during periodic measurement. The pressure usually comes from
        another sensor, so a value outside that range counts as bad data and raises SensorReadError, not ValueError.
        """
        self._refuse_during_single_shot("setting the ambient pressure")
        try:
            pressure_hpa = ambient_pressure_hpa(pressure_pa)
        except ValueError as error:
            raise SensorReadError(f"{SENSOR_NAME} on {self.route} refused an ambient pressure: {error}") from None
        self._run("setting the ambient pressure", lambda: self._driver.set_ambient_pressure(pressure_hpa))

    def set_altitude(self, altitude_m: float):
        """Compensate the CO2 reading for an altitude of `altitude_m` metres above sea level, from 0 to 3000 m.

        Raises ValueError outside that range.
        """
        if not 0 <= altitude_m <= MAX_ALTITUDE_M:
            raise ValueError(f"the SCD-41 takes an altitude of 0 to {MAX_ALTITUDE_M} m, not {altitude_m} m")
        self._refuse_unless_idle("setting the altitude")
        whole_metres = int(altitude_m)
        self._run("setting the altitude", lambda: self._driver.set_sensor_altitude(whole_metres))

    def set_temperature_offset(self, offset_celsius: float):
        """Set how far the sensor's own heat raises its temperature reading, in °C. The default is 4 °C.

        This corrects temperature and humidity, not CO2. Sensirion recommends 0 to 20 °C, and the driver raises
        ValueError outside 0 to 175 °C.
        """
        self._refuse_unless_idle("setting the temperature offset")
        self._run("setting the temperature offset", lambda: self._driver.set_temperature_offset(offset_celsius))

    def temperature_offset(self) -> float:
        """Return the temperature offset in °C."""
        self._refuse_unless_idle("reading the temperature offset")
        return self._run("reading the temperature offset", self._driver.get_temperature_offset)

    def set_automatic_self_calibration(self, enabled: "bool | int"):
        """Turn automatic self-calibration on or off by truth value. It is on by default, and it assumes the sensor sees
        fresh air (about 400 ppm) at least once a week."""
        self._refuse_unless_idle("setting automatic self-calibration")
        enabled_flag = bool(enabled)  # The driver turns it on only for True itself, so 1 would turn it off.
        self._run(
            "setting automatic self-calibration", lambda: self._driver.set_automatic_self_calibration(enabled_flag)
        )

    def automatic_self_calibration(self) -> bool:
        """Return whether automatic self-calibration is on."""
        self._refuse_unless_idle("reading automatic self-calibration")
        return self._run("reading automatic self-calibration", self._driver.get_automatic_self_calibration)

    def force_recalibration(self, target_co2_ppm: float) -> int:
        """Recalibrate so that the current air reads `target_co2_ppm`, and return the correction in ppm.

        Run periodic measurement for at least 3 minutes in steady air with a known CO2 level, then call
        `stop_periodic()`, then this. It blocks for 400 ms. Raises ValueError for a target outside 0 to 40 000 ppm,
        and SensorReadError if the sensor reports that the recalibration failed.
        """
        if not 0 <= target_co2_ppm <= MAX_CO2_PPM:
            raise ValueError(f"the SCD-41 reports 0 to {MAX_CO2_PPM} ppm, so it cannot target {target_co2_ppm} ppm")
        self._refuse_unless_idle("forcing a recalibration")
        whole_ppm = int(target_co2_ppm)
        correction_ppm = self._run(
            "forcing a recalibration", lambda: self._driver.perform_forced_recalibration(whole_ppm)
        )
        if correction_ppm is None:
            raise SensorReadError(
                f"{SENSOR_NAME} failed while forcing a recalibration on {self.route}: the sensor rejected it"
            )
        return correction_ppm
