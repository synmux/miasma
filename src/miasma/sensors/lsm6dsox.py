"""The LSM6DSOX accelerometer and gyroscope on Adafruit's 9-DoF board, through micropython-lib's lsm6dsox driver.

The wrapper uses the driver for its identity check and its soft reset, then writes the configuration and reads the
data through the registers, because the driver gets these wrong or leaves them out:

- The driver turns gyroscope counts into degrees per second by dividing by 32768 / full scale, but ST gives 70 mdps per
  count at ±2000 dps, and the same ratio at every range (DS12814, Table 2). Its rotation reads 12.8% low at every
  range. The wrapper uses ST's figures, for the accelerometer too, where the driver is right to within 0.06%.
- The driver's data rate keys 1.6, 3.33, and 6.66 write the codes for 1.66 kHz, 3.33 kHz, and 6.66 kHz, and its 888
  is 833 Hz. The wrapper takes 12.5 Hz to 833 Hz and writes the codes itself.
- The driver leaves block data update off, so a read that is not timed to the data-ready flags can take the low byte
  of one sample and the high byte of the next. ST recommends it on for such reads (AN5272, section 4.4).
- The driver returns as soon as it turns the sensors on, but AN5272 gives the gyroscope 70 ms to start from power-down
  and then up to three samples to discard. The wrapper waits for those after construction and after `wake()`, about
  100 ms at 104 Hz. The accelerometer settles sooner.
- The driver has no sleep and does not read the temperature.

`read()` returns acceleration in m/s², rotation in degrees per second, and the chip's temperature in °C, all from one
transfer. The temperature sensor's offset can be as much as ±15 °C, so it shows changes, not the room temperature.

`sleep()` powers both sensors down, to about 3 µA. `wake()` writes the whole configuration again, so it also restores a
chip that lost power. Each `read()` first checks that the chip still holds the configuration, so a board that was
unplugged and plugged back in raises SensorReadError until `wake()`, where it would otherwise return zeros.
"""

import math
import struct
import time

from micropython import const

from miasma.sensors.common import SensorReadError, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from lsm6dsox import LSM6DSOX

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "LSM6DSOX"
LSM6DSOX_ADDRESS = const(0x6A)
# The board's address pin, pulled high, moves the chip to 0x6B.
LSM6DSOX_ADDRESSES = (0x6A, 0x6B)
STANDARD_GRAVITY_M_PER_S2 = 9.80665
# ST's typical sensitivity at each full scale (DS12814, Table 2), in milli-g or millidegrees per second per count.
ACCELERATION_SENSITIVITY_MG = {2: 0.061, 4: 0.122, 8: 0.244, 16: 0.488}
ROTATION_SENSITIVITY_MDPS = {250: 8.75, 500: 17.5, 1000: 35.0, 2000: 70.0}
ACCELERATION_RANGES_G = (2, 4, 8, 16)
ROTATION_RANGES_DPS = (250, 500, 1000, 2000)
# The rates in the order of their codes, so a rate's index plus one is the code the chip takes.
DATA_RATES_HZ = (12.5, 26, 52, 104, 208, 416, 833)
DEFAULT_ACCELERATION_RANGE_G = const(4)
DEFAULT_ROTATION_RANGE_DPS = const(2000)
DEFAULT_DATA_RATE_HZ = const(104)
TEMPERATURE_COUNTS_PER_CELSIUS = const(256)
TEMPERATURE_ZERO_CELSIUS = const(25)
TEMPERATURE_OFFSET_CELSIUS = const(15)
GYROSCOPE_TURN_ON_MS = const(70)
SETTLING_SAMPLES = const(3)

_CTRL1_XL = const(0x10)
_CTRL2_G = const(0x11)
_CTRL3_C = const(0x12)
_CTRL8_XL = const(0x17)
_OUT_TEMP_L = const(0x20)
_LPF2_XL_EN = const(0x02)
_IF_INC = const(0x04)
_BDU = const(0x40)
# CTRL8_XL as the driver writes it: fast settling for the accelerometer's filters, and the low-pass filter for 6D.
_CTRL8_XL_SETTING = const(0x09)
# CTRL1_XL and CTRL2_G keep the full scale, and LPF2, in their low four bits. The high four are the data rate.
_RANGE_BITS = const(0x0F)
# The full-scale codes in CTRL1_XL and CTRL2_G. The accelerometer's codes do not follow the order of the ranges.
_ACCELERATION_RANGE_CODES = {2: 0, 16: 1, 4: 2, 8: 3}
_ROTATION_RANGE_CODES = {250: 0, 500: 1, 1000: 2, 2000: 3}
# The temperature, the gyroscope's X, Y, and Z, then the accelerometer's X, Y, and Z, from OUT_TEMP_L on.
_SAMPLE_FORMAT = "<7h"
_SAMPLE_LENGTH = const(14)
# CTRL1_XL, CTRL2_G, and CTRL3_C, which `read()` checks.
_CONFIGURATION_LENGTH = const(3)


def acceleration_m_per_s2(counts: int, range_g: int) -> float:
    """Convert an accelerometer count at a full scale of ±`range_g` to m/s²."""
    return counts * ACCELERATION_SENSITIVITY_MG[range_g] / 1000 * STANDARD_GRAVITY_M_PER_S2


def rotation_dps(counts: int, range_dps: int) -> float:
    """Convert a gyroscope count at a full scale of ±`range_dps` to degrees per second."""
    return counts * ROTATION_SENSITIVITY_MDPS[range_dps] / 1000


def temperature_celsius(counts: int) -> float:
    """Convert a temperature count to °C: 256 counts per degree, with 0 at 25 °C."""
    return TEMPERATURE_ZERO_CELSIUS + counts / TEMPERATURE_COUNTS_PER_CELSIUS


def settling_time_ms(data_rate_hz: float) -> int:
    """Return the milliseconds from power-down to settled data at `data_rate_hz`: the gyroscope's 70 ms start, then
    three samples (AN5272, Tables 18 and 19). AN5272 asks for only two samples at 12.5 Hz, so this waits one sample
    longer there."""
    return GYROSCOPE_TURN_ON_MS + math.ceil(SETTLING_SAMPLES * 1000 / data_rate_hz)


class Lsm6dsoxReading:
    """One LSM6DSOX sample. `acceleration_m_per_s2` and `rotation_dps` are (x, y, z) along the chip's axes, and
    `temperature_celsius` is the chip's own temperature."""

    def __init__(
        self,
        acceleration_m_per_s2: "tuple[float, float, float]",
        rotation_dps: "tuple[float, float, float]",
        temperature_celsius: float,
    ):
        self.acceleration_m_per_s2 = acceleration_m_per_s2
        self.rotation_dps = rotation_dps
        self.temperature_celsius = temperature_celsius


def _build_driver(i2c: "I2CBus", address: int) -> "LSM6DSOX":
    from lsm6dsox import LSM6DSOX

    return LSM6DSOX(i2c, address=address)


class Lsm6dsox:
    """An LSM6DSOX on `route` at `address`, measuring at `data_rate_hz` with the given full scales.

    `acceleration_range_g` is one of ACCELERATION_RANGES_G, `rotation_range_dps` one of ROTATION_RANGES_DPS, and
    `data_rate_hz` one of DATA_RATES_HZ, for both sensors. Raises ValueError for anything else before it touches the
    bus. Construction resets the chip, writes the configuration, and waits for the sensors to settle. It raises
    SensorNotFoundError, or DriverMissingError, if any step fails.
    """

    def __init__(
        self,
        route: "Route",
        address: int = LSM6DSOX_ADDRESS,
        acceleration_range_g: int = DEFAULT_ACCELERATION_RANGE_G,
        rotation_range_dps: int = DEFAULT_ROTATION_RANGE_DPS,
        data_rate_hz: float = DEFAULT_DATA_RATE_HZ,
    ):
        if address not in LSM6DSOX_ADDRESSES:
            raise ValueError(f"the LSM6DSOX answers at 0x6a or 0x6b, not 0x{address:02x}")
        if acceleration_range_g not in ACCELERATION_RANGES_G:
            raise ValueError(
                f"the accelerometer's full scale is one of {ACCELERATION_RANGES_G} g, not {acceleration_range_g}"
            )
        if rotation_range_dps not in ROTATION_RANGES_DPS:
            raise ValueError(
                f"the gyroscope's full scale is one of {ROTATION_RANGES_DPS} dps, not {rotation_range_dps}"
            )
        if data_rate_hz not in DATA_RATES_HZ:
            raise ValueError(f"the data rate is one of {DATA_RATES_HZ} Hz, not {data_rate_hz}")
        self.route = route
        self.address = address
        self.acceleration_range_g = acceleration_range_g
        self.rotation_range_dps = rotation_range_dps
        self.data_rate_hz = data_rate_hz
        rate_code = DATA_RATES_HZ.index(data_rate_hz) + 1
        self._configuration = bytes(
            (
                (rate_code << 4) | (_ACCELERATION_RANGE_CODES[acceleration_range_g] << 2) | _LPF2_XL_EN,
                (rate_code << 4) | (_ROTATION_RANGE_CODES[rotation_range_dps] << 2),
                _BDU | _IF_INC,
            )
        )
        self._asleep = False
        self._driver = open_on_route(route, SENSOR_NAME, self._open)

    def _open(self) -> "LSM6DSOX":
        driver = _build_driver(self.route.i2c, self.address)
        self._configure()
        return driver

    def _write_register(self, register: int, value: int):
        self.route.i2c.writeto_mem(self.address, register, bytes((value,)))

    def _configure(self):
        """Write the whole configuration, turning the sensors on last, and wait for them to settle."""
        accelerometer, gyroscope, control = self._configuration
        self._write_register(_CTRL3_C, control)
        self._write_register(_CTRL8_XL, _CTRL8_XL_SETTING)
        self._write_register(_CTRL1_XL, accelerometer)
        self._write_register(_CTRL2_G, gyroscope)
        time.sleep_ms(settling_time_ms(self.data_rate_hz))

    def read(self) -> Lsm6dsoxReading:
        """Return the latest sample. Raises SensorReadError if the bus fails, the chip is asleep, or the chip no longer
        holds the configuration, as after a power cut; `wake()` restores it."""
        if self._asleep:
            raise SensorReadError(f"{SENSOR_NAME} on {self.route} refused a read while asleep; call wake() first")
        temperature, rotation_x, rotation_y, rotation_z, acceleration_x, acceleration_y, acceleration_z = run_on_route(
            self.route, SENSOR_NAME, "reading", self._read_sample
        )
        acceleration_range = self.acceleration_range_g
        rotation_range = self.rotation_range_dps
        return Lsm6dsoxReading(
            (
                acceleration_m_per_s2(acceleration_x, acceleration_range),
                acceleration_m_per_s2(acceleration_y, acceleration_range),
                acceleration_m_per_s2(acceleration_z, acceleration_range),
            ),
            (
                rotation_dps(rotation_x, rotation_range),
                rotation_dps(rotation_y, rotation_range),
                rotation_dps(rotation_z, rotation_range),
            ),
            temperature_celsius(temperature),
        )

    def _read_sample(self) -> "tuple[int, int, int, int, int, int, int]":
        i2c = self.route.i2c
        if i2c.readfrom_mem(self.address, _CTRL1_XL, _CONFIGURATION_LENGTH) != self._configuration:
            raise RuntimeError(
                "the chip no longer holds its settings, as after a power cut; call wake() to restore them"
            )
        return struct.unpack(_SAMPLE_FORMAT, i2c.readfrom_mem(self.address, _OUT_TEMP_L, _SAMPLE_LENGTH))

    def sleep(self):
        """Power both sensors down, to about 3 µA, keeping their full scales. Reads raise SensorReadError until
        `wake()`."""
        accelerometer, gyroscope, _ = self._configuration

        def power_down():
            self._write_register(_CTRL1_XL, accelerometer & _RANGE_BITS)
            self._write_register(_CTRL2_G, gyroscope & _RANGE_BITS)

        run_on_route(self.route, SENSOR_NAME, "powering down", power_down)
        self._asleep = True

    def wake(self):
        """Write the whole configuration again and wait for the sensors to settle, which takes `settling_time_ms()`.
        This also restores a chip that lost power."""
        run_on_route(self.route, SENSOR_NAME, "waking", self._configure)
        self._asleep = False
