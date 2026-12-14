"""The TDK InvenSense ICP-10125 barometric pressure sensor at 0x63, read through its own commands.

The wrapper follows datasheet DS-000329 and TDK's own driver instead of the firmware's `breakout_icp10125`.
Pimoroni's driver, in pimoroni-pico v1.29.0 and on main as of December 2026, gets three things wrong:

- It builds the raw pressure from P_MMSB, P_MLSB, and P_LLSB, the byte that the datasheet says to discard, and drops
  P_LMSB. The development Presto's sensor sent 0x00 for P_LLSB in every frame, so there the driver read pressure up to
  255 counts, about 1.4 Pa, low, in steps of that size. A sensor that sent anything else in P_LLSB would read high by
  up to 65,280 counts, several hPa.
- It reads the four calibration words as unsigned, where the datasheet says signed. Any sensor with a negative word
  would read far out. The development Presto's sensor has none.
- It ignores bus errors, so a sensor that stops answering leaves it decoding stale memory.

Construction soft-resets the sensor, checks its product code, and reads its calibration words. Each `read()` sends a
measurement command, waits out the mode's conversion time, then reads temperature and pressure, checking all three
CRCs. The sensor refuses every transfer while it measures, so a read that comes too early fails instead of returning
old data.

Each measurement wakes the sensor, and it returns to idle at about 1 µA afterwards, so it has no sleep or wake. The
four modes trade time and current for noise (datasheet DS-000329, at 1 Hz):

| Mode              | Conversion time | Current | Pressure noise |
| ----------------- | --------------- | ------- | -------------- |
| `LOW_POWER`       | 1.8 ms          | 1.3 µA  | 3.2 Pa RMS     |
| `NORMAL`          | 6.3 ms          | 2.6 µA  | 1.6 Pa RMS     |
| `LOW_NOISE`       | 23.8 ms         | 5.2 µA  | 0.8 Pa RMS     |
| `ULTRA_LOW_NOISE` | 94.5 ms         | 10.4 µA | 0.4 Pa RMS     |

`read()` blocks for the mode's conversion time, from 1.8 ms to 94.5 ms.

Every wait uses `time.sleep_us()`, because the Presto's `time.sleep_ms(n)` can return just over n − 1 ms after the
call. On 2026-12-14 a `sleep_ms(2)` wait made the development Presto's sensor, which needs 1.4 to 1.6 ms in
`LOW_POWER` mode, refuse 6 reads in 500. tests/fakes/time.py explains why `sleep_ms()` returns early.
"""

import time

from micropython import const

from miasma.sensors.common import SensorNotFoundError, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "ICP-10125"
ICP10125_ADDRESS = const(0x63)
# Bits 5 to 0 of the ID word. The datasheet leaves bits 15 to 6 unspecified, and they vary between sensors.
ICP10125_PRODUCT_CODE = const(0x08)

# The measurement commands that send temperature first, then pressure.
LOW_POWER = const(0x609C)
NORMAL = const(0x6825)
LOW_NOISE = const(0x70DF)
ULTRA_LOW_NOISE = const(0x7866)
MEASUREMENT_MODES = (LOW_POWER, NORMAL, LOW_NOISE, ULTRA_LOW_NOISE)
# The datasheet's maximum conversion time for each mode, in microseconds.
CONVERSION_TIME_US = {LOW_POWER: 1800, NORMAL: 6300, LOW_NOISE: 23800, ULTRA_LOW_NOISE: 94500}

_SOFT_RESET = const(0x805D)
_READ_ID = const(0xEFC8)
_SET_CALIBRATION_POINTER = const(0xC595)
_READ_NEXT_CALIBRATION_WORD = const(0xC7F7)
_CALIBRATION_ADDRESS = b"\x00\x66"
_CALIBRATION_WORD_COUNT = const(4)
_PRODUCT_CODE_MASK = const(0x3F)
_SOFT_RESET_US = const(170)
_LONGEST_CONVERSION_US = const(94500)
_MEASUREMENT_REPLY_LENGTH = const(9)
_WORD_REPLY_LENGTH = const(3)

_CRC_POLYNOMIAL = const(0x31)
_CRC_INITIAL_VALUE = const(0xFF)

# The constants of the datasheet's conversion (DS-000329, sections 5.11 and 5.12).
_CALIBRATION_PRESSURES_PA = (45000.0, 80000.0, 105000.0)
_LOOKUP_LOWER = 3.5 * (1 << 20)
_LOOKUP_UPPER = 11.5 * (1 << 20)
_QUADRATIC_FACTOR = 1 / 16777216.0
_OFFSET_FACTOR = 2048.0
_RAW_TEMPERATURE_MIDPOINT = const(32768)


class Icp10125Reading:
    """One ICP-10125 measurement: pressure in pascals and temperature in °C."""

    def __init__(self, pressure_pa: float, temperature_celsius: float):
        self.pressure_pa = pressure_pa
        self.temperature_celsius = temperature_celsius


def crc8(data: bytes) -> int:
    """The CRC-8 that the ICP-10125 sends after every 16-bit word: polynomial 0x31, initial value 0xFF, no
    reflection, and no final XOR (DS-000329, section 5.8)."""
    checksum = _CRC_INITIAL_VALUE
    for byte in data:
        checksum ^= byte
        for _ in range(8):
            shifted = (checksum << 1) & 0xFF
            checksum = shifted ^ _CRC_POLYNOMIAL if checksum & 0x80 else shifted
    return checksum


def temperature_celsius(raw_temperature: int) -> float:
    """Convert the sensor's 16-bit temperature to °C. The sensor linearises it itself."""
    return -45.0 + 175.0 / 65536.0 * raw_temperature


def pressure_pa(raw_pressure: int, raw_temperature: int, calibration_constants: "tuple[int, ...]") -> float:
    """Convert the sensor's 24-bit pressure to pascals, compensating for temperature with the sensor's four calibration
    words, as the datasheet's sample code does.

    The calibration words and the temperature give the raw values that the sensor would report at three reference
    pressures. Fitting `pressure = offset + scale / (count_offset + raw_pressure)` through those three points gives the
    pressure at `raw_pressure`.
    """
    first_word, second_word, third_word, fourth_word = calibration_constants
    temperature_offset = float(raw_temperature - _RAW_TEMPERATURE_MIDPOINT)
    quadratic_term = temperature_offset * temperature_offset * _QUADRATIC_FACTOR
    low_lookup = _LOOKUP_LOWER + first_word * quadratic_term
    middle_lookup = _OFFSET_FACTOR * fourth_word + second_word * quadratic_term
    high_lookup = _LOOKUP_UPPER + third_word * quadratic_term
    low_pa, middle_pa, high_pa = _CALIBRATION_PRESSURES_PA

    count_offset = (
        low_lookup * middle_lookup * (low_pa - middle_pa)
        + middle_lookup * high_lookup * (middle_pa - high_pa)
        + high_lookup * low_lookup * (high_pa - low_pa)
    ) / (high_lookup * (low_pa - middle_pa) + low_lookup * (middle_pa - high_pa) + middle_lookup * (high_pa - low_pa))
    offset_pa = (low_pa * low_lookup - middle_pa * middle_lookup - (middle_pa - low_pa) * count_offset) / (
        low_lookup - middle_lookup
    )
    scale = (low_pa - offset_pa) * (low_lookup + count_offset)
    return offset_pa + scale / (count_offset + raw_pressure)


def _check_mode(mode: int):
    if mode not in MEASUREMENT_MODES:
        raise ValueError(f"0x{mode:04x} is not an ICP-10125 mode; use LOW_POWER, NORMAL, LOW_NOISE, or ULTRA_LOW_NOISE")


def _signed_word(word: int) -> int:
    return word - 0x10000 if word & 0x8000 else word


def _send_command(i2c: "I2CBus", command: int, parameters: bytes = b""):
    i2c.writeto(ICP10125_ADDRESS, bytes((command >> 8, command & 0xFF)) + parameters)


def _read_words(i2c: "I2CBus", length: int) -> "list[int]":
    """Read `length` bytes of 16-bit words, each followed by its CRC, and return the words. Raises RuntimeError if
    any CRC fails, which `open_on_route` and `run_on_route` turn into a SensorError."""
    reply = i2c.readfrom(ICP10125_ADDRESS, length)
    words = []
    for offset in range(0, length, _WORD_REPLY_LENGTH):
        if crc8(reply[offset : offset + 2]) != reply[offset + 2]:
            raise RuntimeError("a reply from the sensor failed its CRC check")
        words.append(reply[offset] << 8 | reply[offset + 1])
    return words


class Icp10125:
    """An ICP-10125 on `route`, measuring in `mode`. Raises SensorNotFoundError if it cannot be reached, if another
    chip answers at 0x63, or if a reply during start-up fails its CRC check, and ValueError for an unknown mode.

    `calibration_constants` holds the sensor's four calibration words, as signed integers.
    """

    def __init__(self, route: "Route", mode: int = NORMAL):
        _check_mode(mode)
        self.route = route
        self._mode = mode
        self.calibration_constants = open_on_route(route, SENSOR_NAME, self._start)

    def _start(self) -> "tuple[int, ...]":
        i2c = self.route.i2c
        try:
            _send_command(i2c, _SOFT_RESET)
        except OSError:
            # The sensor ignores every command while it measures, as after a restart in the middle of a measurement.
            time.sleep_us(_LONGEST_CONVERSION_US)
            _send_command(i2c, _SOFT_RESET)
        time.sleep_us(_SOFT_RESET_US)

        _send_command(i2c, _READ_ID)
        product_code = _read_words(i2c, _WORD_REPLY_LENGTH)[0] & _PRODUCT_CODE_MASK
        if product_code != ICP10125_PRODUCT_CODE:
            raise SensorNotFoundError(
                f"{SENSOR_NAME} not found on {self.route}: the chip at 0x{ICP10125_ADDRESS:02x} reports product code "
                f"0x{product_code:02x}, not 0x{ICP10125_PRODUCT_CODE:02x}"
            )

        _send_command(i2c, _SET_CALIBRATION_POINTER, _CALIBRATION_ADDRESS + bytes((crc8(_CALIBRATION_ADDRESS),)))
        calibration_constants = []
        for _ in range(_CALIBRATION_WORD_COUNT):
            _send_command(i2c, _READ_NEXT_CALIBRATION_WORD)
            calibration_constants.append(_signed_word(_read_words(i2c, _WORD_REPLY_LENGTH)[0]))
        return tuple(calibration_constants)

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

        Raises SensorReadError if the bus fails, the sensor refuses the transfer, or a reply fails its CRC check.
        """
        return run_on_route(self.route, SENSOR_NAME, "measuring", self._measure)

    def _measure(self) -> Icp10125Reading:
        i2c = self.route.i2c
        mode = self._mode
        _send_command(i2c, mode)
        time.sleep_us(CONVERSION_TIME_US[mode])
        raw_temperature, pressure_high_word, pressure_low_word = _read_words(i2c, _MEASUREMENT_REPLY_LENGTH)
        # The low word holds P_LMSB then P_LLSB, and the datasheet says to discard P_LLSB.
        raw_pressure = pressure_high_word << 8 | pressure_low_word >> 8
        return Icp10125Reading(
            pressure_pa(raw_pressure, raw_temperature, self.calibration_constants), temperature_celsius(raw_temperature)
        )
