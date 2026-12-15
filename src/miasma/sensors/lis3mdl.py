"""The LIS3MDL magnetometer on Adafruit's 9-DoF board, through jposada202020's micropython_lis3mdl driver.

The wrapper uses the driver for its identity check, then writes the configuration and reads the data through the
registers, because the driver gets these wrong:

- The driver reads the six output bytes from 0x28 without setting bit 7 of the register address, which the datasheet
  asks for before the chip steps through registers in one transfer (DS9463, section 5.1.1). The chip on the
  development Presto steps through them without it too, but the wrapper reads from 0xA8, as the datasheet asks.
- The driver's data rate setter writes one 6-bit field across the operating mode, the rate, and FAST_ODR, so every
  rate up to 80 Hz also puts the X and Y axes in low-power mode. Its names for the faster rates are mirrored:
  RATE_1000_HZ selects 155 Hz, RATE_155_HZ selects 1000 Hz, and RATE_300_HZ and RATE_560_HZ are swapped. Its data
  rate getter treats the field as an index into its 12 rate names, so it calls the power-on 10 Hz "RATE_155_HZ", and
  raises IndexError in any mode but low-power.
- The driver's operation mode getter raises IndexError while the chip is powered down, its state at power-on.
- The driver's `reset()` leaves the driver's scale factor at the range from before the reset.
- The driver leaves block data update off, and never waits for a new sample.

The wrapper runs the chip continuously at 10 Hz in ultra-high-performance mode, its lowest-noise mode, on all three
axes. `read()` returns the field in µT along the chip's X, Y, and Z axes, and never returns a sample twice. When no
sample has arrived since the last read, it waits for the next one, which a converting chip delivers within one sample
period, and reads it as soon as the chip flags it. It gives up after SAMPLE_TIMEOUT_MS. Block data update only keeps
each axis's two bytes together, so a sample that lands during a transfer can give it X and Y from one sample and Z from
the next (AN4602, section 3.2.3). A read that waits for the flag has 100 ms before the next sample. A read that finds a
sample waiting runs the risk, but its transfer of 9 bytes takes about 2 ms at 50 kHz.

`sleep()` powers the chip down, to about 1 µA. `wake()` writes the whole configuration again, so it also restores a
chip that lost power. Each `read()` first checks that the chip still holds the configuration, so a board that was
unplugged and plugged back in raises SensorReadError until `wake()`, where it would otherwise wait for a sample that
never comes.
"""

import struct
import time

from micropython import const

from miasma.sensors.common import (
    check_settings,
    ensure_awake,
    open_on_route,
    read_register,
    run_on_route,
    write_register,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from micropython_lis3mdl.lis3mdl import LIS3MDL

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "LIS3MDL"
LIS3MDL_ADDRESS = const(0x1C)
# The board's address pin, pulled high, moves the chip to 0x1E.
LIS3MDL_ADDRESSES = (0x1C, 0x1E)
FIELD_RANGES_GAUSS = (4, 8, 12, 16)
DEFAULT_FIELD_RANGE_GAUSS = const(4)
# ST's typical sensitivity at each full scale (DS9463, Table 3), in counts per gauss.
COUNTS_PER_GAUSS = {4: 6842, 8: 3421, 12: 2281, 16: 1711}
MICROTESLA_PER_GAUSS = const(100)
DATA_RATE_HZ = const(10)
SAMPLE_PERIOD_MS = const(100)
# From the wake command to the first sample in ultra-high-performance mode, 6.65 ms (AN4602, Table 8), rounded up.
TURN_ON_MS = const(7)
# One conversion in ultra-high-performance mode, 6.4 ms (AN4602, Table 9), rounded up. No mode converts for longer.
CONVERSION_MS = const(7)
# The longest the wrapper waits for a sample: the turn-on time and two sample periods.
SAMPLE_TIMEOUT_MS = const(TURN_ON_MS + 2 * SAMPLE_PERIOD_MS)

_CTRL_REG1 = const(0x20)
_CTRL_REG2 = const(0x21)
_CTRL_REG3 = const(0x22)
_CTRL_REG4 = const(0x23)
_CTRL_REG5 = const(0x24)
_STATUS_REG = const(0x27)
_OUT_X_L = const(0x28)
# Bit 7 of the register address makes the chip step through the registers in a multibyte transfer, as DS9463 asks.
_AUTO_INCREMENT = const(0x80)
# STATUS_REG's flag for a new sample on all three axes. Reading OUT_X_H clears it (AN4602, section 3.2.1).
_ZYXDA = const(0x08)
# CTRL_REG1: ultra-high-performance mode on the X and Y axes (OM = 11) at 10 Hz (DO = 100), temperature sensor off.
_CTRL_REG1_SETTING = const(0x70)
# CTRL_REG2 holds the full-scale code in bits 5 and 6.
_RANGE_SHIFT = const(5)
# CTRL_REG3: MD = 00 converts continuously, and MD = 11 powers the chip down.
_CONTINUOUS = const(0x00)
_POWER_DOWN = const(0x03)
# CTRL_REG4: ultra-high-performance mode on the Z axis (OMZ = 11), with the low byte of each value first.
_CTRL_REG4_SETTING = const(0x0C)
# CTRL_REG5: block data update.
_CTRL_REG5_SETTING = const(0x40)
_SAMPLE_FORMAT = "<3h"
_SAMPLE_LENGTH = const(6)
_POLL_INTERVAL_MS = const(1)


def field_microtesla(counts: int, range_gauss: int) -> float:
    """Convert a magnetometer count at a full scale of ±`range_gauss` gauss to µT."""
    return counts / COUNTS_PER_GAUSS[range_gauss] * MICROTESLA_PER_GAUSS


class Lis3mdlReading:
    """One LIS3MDL sample. `field_microtesla` is (x, y, z) along the chip's axes."""

    def __init__(self, field_microtesla: "tuple[float, float, float]"):
        self.field_microtesla = field_microtesla


def _build_driver(i2c: "I2CBus", address: int) -> "LIS3MDL":
    from micropython_lis3mdl.lis3mdl import LIS3MDL

    return LIS3MDL(i2c, address=address)


class Lis3mdl:
    """A LIS3MDL on `route` at `address`, measuring at a full scale of ±`range_gauss` gauss.

    `range_gauss` is one of FIELD_RANGES_GAUSS. The Earth's field, about 25 µT to 65 µT, fits the default ±4 gauss,
    which is ±400 µT. Raises ValueError for anything else before it touches the bus. Construction writes the
    configuration and waits for the first sample, about 14 ms. It raises SensorNotFoundError, or DriverMissingError, if
    any step fails.
    """

    def __init__(self, route: "Route", address: int = LIS3MDL_ADDRESS, range_gauss: int = DEFAULT_FIELD_RANGE_GAUSS):
        if address not in LIS3MDL_ADDRESSES:
            raise ValueError(f"the LIS3MDL answers at 0x1c or 0x1e, not 0x{address:02x}")
        if range_gauss not in FIELD_RANGES_GAUSS:
            raise ValueError(f"the full-scale range is one of {FIELD_RANGES_GAUSS} gauss, not {range_gauss}")
        self.route = route
        self.address = address
        self.range_gauss = range_gauss
        # CTRL_REG1 to CTRL_REG5 as they stand while the chip converts.
        self._settings = bytes(
            (
                _CTRL_REG1_SETTING,
                FIELD_RANGES_GAUSS.index(range_gauss) << _RANGE_SHIFT,
                _CONTINUOUS,
                _CTRL_REG4_SETTING,
                _CTRL_REG5_SETTING,
            )
        )
        self._asleep = False
        self._driver = open_on_route(route, SENSOR_NAME, self._open)

    def _open(self) -> "LIS3MDL":
        driver = _build_driver(self.route.i2c, self.address)
        self._configure()
        return driver

    def _configure(self):
        """Power the chip down, write the whole configuration, start the chip, and wait for its first sample.

        The driver's constructor leaves the chip converting at its power-on settings, and a conversion under way when
        the chip powers down may still finish, because the datasheet does not say. So this waits out one conversion
        and reads the output registers, clearing ZYXDA, before it starts the chip. The first sample it then flags is at
        the new settings, and this leaves it unread for the next `read()`.
        """
        i2c = self.route.i2c
        write_register(i2c, self.address, _CTRL_REG3, _POWER_DOWN)
        time.sleep_us(CONVERSION_MS * 1000)
        control_1, control_2, _, control_4, control_5 = self._settings
        write_register(i2c, self.address, _CTRL_REG1, control_1)
        write_register(i2c, self.address, _CTRL_REG2, control_2)
        write_register(i2c, self.address, _CTRL_REG4, control_4)
        write_register(i2c, self.address, _CTRL_REG5, control_5)
        i2c.readfrom_mem(self.address, _OUT_X_L | _AUTO_INCREMENT, _SAMPLE_LENGTH)
        write_register(i2c, self.address, _CTRL_REG3, _CONTINUOUS)
        self._wait_for_sample()

    def _wait_for_sample(self):
        """Wait until ZYXDA flags a sample that nothing has read. Raises RuntimeError after SAMPLE_TIMEOUT_MS."""
        i2c = self.route.i2c
        deadline_ms = time.ticks_add(time.ticks_ms(), SAMPLE_TIMEOUT_MS)
        while not read_register(i2c, self.address, _STATUS_REG) & _ZYXDA:
            if time.ticks_diff(time.ticks_ms(), deadline_ms) >= 0:
                raise RuntimeError(f"no sample within {SAMPLE_TIMEOUT_MS} ms")
            time.sleep_ms(_POLL_INTERVAL_MS)

    def read(self) -> Lis3mdlReading:
        """Return a sample that no read has returned. When none has arrived since the last read, wait for the next one,
        up to SAMPLE_TIMEOUT_MS.

        Raises SensorReadError if the bus fails, the chip is asleep, no sample arrives, or the chip no longer holds the
        configuration, as after a power cut; `wake()` restores it.
        """
        ensure_awake(self.route, SENSOR_NAME, self._asleep, "a read")
        x_counts, y_counts, z_counts = run_on_route(self.route, SENSOR_NAME, "reading", self._read_sample)
        range_gauss = self.range_gauss
        return Lis3mdlReading(
            (
                field_microtesla(x_counts, range_gauss),
                field_microtesla(y_counts, range_gauss),
                field_microtesla(z_counts, range_gauss),
            )
        )

    def _read_sample(self) -> "tuple[int, int, int]":
        i2c = self.route.i2c
        check_settings(i2c, self.address, _CTRL_REG1 | _AUTO_INCREMENT, self._settings)
        self._wait_for_sample()
        return struct.unpack(_SAMPLE_FORMAT, i2c.readfrom_mem(self.address, _OUT_X_L | _AUTO_INCREMENT, _SAMPLE_LENGTH))

    def sleep(self):
        """Power the chip down, to about 1 µA, keeping its settings. Reads raise SensorReadError until `wake()`."""

        def power_down():
            write_register(self.route.i2c, self.address, _CTRL_REG3, _POWER_DOWN)

        run_on_route(self.route, SENSOR_NAME, "powering down", power_down)
        self._asleep = True

    def wake(self):
        """Write the whole configuration again and wait for the first sample, about 14 ms. This also restores a chip
        that lost power."""
        run_on_route(self.route, SENSOR_NAME, "waking", self._configure)
        self._asleep = False
