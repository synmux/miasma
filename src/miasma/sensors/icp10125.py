"""The TDK InvenSense ICP-10125 barometric pressure sensor at 0x63, through the firmware's `breakout_icp10125` driver.

The driver reads the sensor's factory calibration constants and converts each measurement to pascals and °C itself,
so the wrapper converts nothing. It checks the driver's CRC status, raising SensorReadError on a failure, and it
holds the measurement mode.

Known defect: pimoroni-pico's driver assembles the raw pressure from the wrong bytes, in v1.29.0 and on main as of
December 2026. The datasheet builds it as `P_MMSB << 16 | P_MLSB << 8 | P_LMSB`. The driver drops P_LMSB and ORs
P_LLSB, the noisiest byte, into bits 8 to 15, so the pressure reads high by up to about 4.7 hPa, by an amount that
changes from one reading to the next. That is several times the sensor's ±1 hPa absolute accuracy and every mode's
noise. The temperature is unaffected.

Each measurement wakes the sensor, and it returns to idle at about 1 µA afterwards, so it has no sleep or wake. The
four modes trade time and current for noise (datasheet DS-000329, at 1 Hz):

| Mode              | Conversion time | Current | Pressure noise |
| ----------------- | --------------- | ------- | -------------- |
| `LOW_POWER`       | 1.8 ms          | 1.3 µA  | 3.2 Pa RMS     |
| `NORMAL`          | 6.3 ms          | 2.6 µA  | 1.6 Pa RMS     |
| `LOW_NOISE`       | 23.8 ms         | 5.2 µA  | 0.8 Pa RMS     |
| `ULTRA_LOW_NOISE` | 94.5 ms         | 10.4 µA | 0.4 Pa RMS     |

`read()` blocks while the driver waits out the conversion time, from 2 ms to 95 ms.
"""

from micropython import const

from miasma.sensors.common import SensorReadError, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from breakout_icp10125 import BreakoutICP10125

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "ICP-10125"
ICP10125_ADDRESS = const(0x63)

# The driver's measurement commands, each of which measures temperature first and then pressure.
LOW_POWER = const(0x609C)
NORMAL = const(0x6825)
LOW_NOISE = const(0x70DF)
ULTRA_LOW_NOISE = const(0x7866)
MEASUREMENT_MODES = (LOW_POWER, NORMAL, LOW_NOISE, ULTRA_LOW_NOISE)

STATUS_OK = const(0)


class Icp10125Reading:
    """One ICP-10125 measurement: pressure in pascals and temperature in °C."""

    def __init__(self, pressure_pa: float, temperature_celsius: float):
        self.pressure_pa = pressure_pa
        self.temperature_celsius = temperature_celsius


def _check_mode(mode: int):
    if mode not in MEASUREMENT_MODES:
        raise ValueError(f"0x{mode:04x} is not an ICP-10125 mode; use LOW_POWER, NORMAL, LOW_NOISE, or ULTRA_LOW_NOISE")


def _build_driver(i2c: "I2CBus") -> "BreakoutICP10125":
    from breakout_icp10125 import BreakoutICP10125

    # The stub asks for a PimoroniI2C, but the binding converts a machine.I2C into one.
    return BreakoutICP10125(i2c)  # pyright: ignore[reportArgumentType]


class Icp10125:
    """An ICP-10125 on `route`, measuring in `mode`. Raises SensorNotFoundError, or DriverMissingError, if it cannot
    be reached, and ValueError for an unknown mode.

    Construction soft-resets the sensor and reads its calibration constants.
    """

    def __init__(self, route: "Route", mode: int = NORMAL):
        _check_mode(mode)
        self.route = route
        self._mode = mode
        self._driver = open_on_route(route, SENSOR_NAME, lambda: _build_driver(route.i2c))

    @property
    def mode(self) -> int:
        """The measurement mode that `read()` uses."""
        return self._mode

    def set_mode(self, mode: int):
        """Measure in `mode` from now on. Raises ValueError for an unknown mode."""
        _check_mode(mode)
        self._mode = mode

    def read(self) -> Icp10125Reading:
        """Measure once and return the result. Blocks for the mode's conversion time.

        Raises SensorReadError if the reply fails its CRC check, which is also what a sensor that has stopped answering
        produces, because the driver ignores bus errors.
        """
        mode = self._mode
        temperature_celsius, pressure_pa, status = run_on_route(
            self.route, SENSOR_NAME, "measuring", lambda: self._driver.measure(mode)
        )
        if status != STATUS_OK:
            raise SensorReadError(
                f"{SENSOR_NAME} on {self.route} sent a reading that failed its CRC check; it may have stopped answering"
            )
        return Icp10125Reading(pressure_pa, temperature_celsius)
