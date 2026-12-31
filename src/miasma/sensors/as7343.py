"""The ams OSRAM AS7343 spectral sensor, read through its registers on the Qw/ST bus.

The wrapper does not use the firmware's `breakout_as7343` driver, because the driver can hang the app and can return
wrong data:

- `read()` waits for the FIFO in C with no timeout, and a failed register read returns an uninitialised value, so a
  sensor that drops off the bus can stop the app for good.
- `init()` leaves the chip measuring into its 128-entry FIFO, which keeps only the oldest entries when full. `read()`
  takes the oldest entries, so its data is stale, and after an overflow it can fall out of step between channels.
- `set_integration_time()` writes ASTEP high byte first, but the chip takes the low byte first, so the integration
  time comes out wrong. Asking for 50 ms gives about 56 ms.
- The binding drops ASTATUS, which carries the saturation flag.

Each `read()` follows the datasheet's order and the read path of Adafruit's library for this board. It powers the
chip on, writes the whole configuration, starts one auto-SMUX measurement, and waits for AVALID with a deadline. Then
it reads ASTATUS and the data registers in one transfer and powers the chip off. The chip sleeps at about 0.7 µA
between reads, so the wrapper has no sleep or wake. A measurement draws about 210 µA. Writing the configuration on
every read means a chip that lost power since the last read still gets it.

A measurement runs one cycle per six channels, and each cycle lasts one integration time plus a few milliseconds, so
the default 18 channels at 50 ms take about 160 ms. The auto-SMUX cycles also read the broadband VIS photodiodes,
which the wrapper does not report.

Normalisation follows ams. Basic counts are raw counts divided by gain and by integration time in milliseconds, so
they do not depend on the settings. The irradiance estimate scales basic counts by the datasheet's typical
responsivity, which ams measured at 1024× gain, 27.8 ms, and 155 mW/m² near each channel's peak. Parts vary from that
figure by about −25% to +35%, and the real gain differs from its nominal value by up to about 8%, so treat the
estimate as rough. For accurate figures, calibrate each sensor against a reference.

The datasheet says to discard saturated results, so a saturated reading keeps its raw counts and has no basic counts
or irradiance.
"""

import time

from micropython import const

from miasma.sensors.common import (
    SensorNotFoundError,
    SensorReadError,
    open_on_route,
    read_register,
    run_on_route,
    write_register,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "AS7343"
AS7343_ADDRESS = const(0x39)
AS7343_PART_ID = const(0x81)

# Gains in the order of their AGAIN codes, so a gain's index is the code the chip takes.
GAINS = (0.5, 1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048)
CHANNEL_COUNTS = (6, 12, 18)
DEFAULT_GAIN = 256
DEFAULT_ATIME = const(29)
DEFAULT_ASTEP = const(599)
DEFAULT_CHANNEL_COUNT = const(18)
MAX_ATIME = const(255)
MAX_ASTEP = const(65534)
MAX_COUNT = const(65535)
READ_TIMEOUT_MARGIN_MS = const(1000)

CHANNEL_PEAK_WAVELENGTHS_NM = {
    "F1": 405,
    "F2": 425,
    "FZ": 450,
    "F3": 475,
    "F4": 515,
    "F5": 550,
    "FY": 555,
    "FXL": 600,
    "F6": 640,
    "F7": 690,
    "F8": 745,
    "NIR": 855,
}
CHANNELS_BY_WAVELENGTH = ("F1", "F2", "FZ", "F3", "F4", "F5", "FY", "FXL", "F6", "F7", "F8", "NIR")

# Typical irradiance responsivity in raw counts, from the datasheet's optical characteristics (Figure 8). ams measures
# each band with two LEDs either side of its peak, never at it, so these figures understate a narrow band's response at
# its own peak: F3's 770 counts, from LEDs at 448 nm and 500 nm, made 475 nm read about three times too bright. Miasma
# estimates irradiance from PEAK_RESPONSIVITY_COUNTS instead, and keeps these for their overall scale.
TYPICAL_RESPONSIVITY_COUNTS = {
    "F1": 5749,
    "F2": 1756,
    "FZ": 2169,
    "F3": 770,
    "F4": 3141,
    "F5": 1574,
    "FY": 3747,
    "FXL": 4776,
    "F6": 3336,
    "F7": 5435,
    "F8": 864,
    "NIR": 10581,
}
# Each band's peak spectral responsivity, scaled to silicon's, read by eye from the datasheet's Figure 11 (DS001046
# v6-00), to about 0.01. On 2026-12-17, under one tunable LED lamp at its warmest and its coolest, these made the
# spectrum follow the light, red-led when warm and blue-led when cool, where the LED table pinned 475 nm at the top.
CURVE_PEAK_RESPONSIVITY = {
    "F1": 0.19,
    "F2": 0.265,
    "FZ": 0.36,
    "F3": 0.415,
    "F4": 0.52,
    "F5": 0.56,
    "FY": 0.595,
    "FXL": 0.655,
    "F6": 0.69,
    "F7": 0.80,
    "F8": 0.70,
    "NIR": 0.40,
}
_VISIBLE_CHANNELS = ("F1", "F2", "FZ", "F3", "F4", "F5", "FY", "FXL", "F6", "F7")
# The curves give each band's shape, and the LED table the overall scale: the counts that a band would read at its peak,
# scaled so that the visible bands add up to the same total as the LED table's.
_PEAK_SCALE = sum(TYPICAL_RESPONSIVITY_COUNTS[name] for name in _VISIBLE_CHANNELS) / sum(
    CURVE_PEAK_RESPONSIVITY[name] for name in _VISIBLE_CHANNELS
)
PEAK_RESPONSIVITY_COUNTS = {name: peak * _PEAK_SCALE for name, peak in CURVE_PEAK_RESPONSIVITY.items()}
RESPONSIVITY_GAIN = const(1024)
RESPONSIVITY_INTEGRATION_TIME_MS = 27.8
RESPONSIVITY_IRRADIANCE_MW_PER_M2 = const(155)

# The spectral channels that each auto-SMUX cycle reads into its first four data registers.
_CYCLE_CHANNELS = (("FZ", "FY", "FXL", "NIR"), ("F2", "F3", "F4", "F6"), ("F1", "F7", "F8", "F5"))
_REGISTERS_PER_CYCLE = const(6)
_AUTO_SMUX_SETTINGS = {6: 0, 12: 2, 18: 3}

_ID = const(0x5A)
_ENABLE = const(0x80)
_ATIME = const(0x81)
_STATUS2 = const(0x90)
_ASTATUS = const(0x94)
_CFG0 = const(0xBF)
_CFG1 = const(0xC6)
_LED = const(0xCD)
_ASTEP = const(0xD4)
_CFG20 = const(0xD6)

_PON = const(0x01)
_SP_EN = const(0x02)
_REG_BANK = const(0x10)
_AVALID = const(0x40)
_ASAT = const(0x80)
_LED_ACT = const(0x80)
_AUTO_SMUX_MASK = const(0x60)
_AUTO_SMUX_SHIFT = const(5)

# ASTATUS, then two bytes for each of the 18 data registers.
_RESULT_LENGTH = const(37)
_POLL_INTERVAL_MS = const(2)


def integration_time_ms(atime: int, astep: int) -> float:
    """Return the integration time for ATIME and ASTEP: (ATIME + 1) × (ASTEP + 1) × 2.78 µs, in milliseconds."""
    return (atime + 1) * (astep + 1) * 278 / 100_000


def full_scale_count(atime: int, astep: int) -> int:
    """Return the highest raw count for ATIME and ASTEP: (ATIME + 1) × (ASTEP + 1), at most 65535."""
    return min((atime + 1) * (astep + 1), MAX_COUNT)


def saturation_count(atime: int, astep: int) -> int:
    """Return the lowest raw count that Miasma takes as clipped: 0.1% below full scale, and never less than one count
    below it. On 2026-12-17 the chip held four bands from 17,995 to 17,999 of 18,000 counts, with ASAT clear.
    """
    full_scale = full_scale_count(atime, astep)
    return full_scale - max(1, full_scale // 1000)


def basic_counts(raw_count: float, gain: float, integration_time: float) -> float:
    """Return ams's basic counts: `raw_count` divided by `gain` and by `integration_time` in milliseconds."""
    return raw_count / (gain * integration_time)


def irradiance_mw_per_m2(channel_name: str, basic_count: float) -> float:
    """Estimate a channel's irradiance in mW/m² from its basic counts, by its peak responsivity
    (PEAK_RESPONSIVITY_COUNTS). The estimate assumes light spread evenly across the band, so a spiky LED spectrum moves
    it, and the datasheet allows each part's responsivity to vary by about a quarter either way."""
    reference_basic_counts = basic_counts(
        PEAK_RESPONSIVITY_COUNTS[channel_name], RESPONSIVITY_GAIN, RESPONSIVITY_INTEGRATION_TIME_MS
    )
    return basic_count * RESPONSIVITY_IRRADIANCE_MW_PER_M2 / reference_basic_counts


class As7343Reading:
    """One AS7343 measurement, keyed by channel name. It has only the channels that the channel count measures.

    `basic_counts` and `irradiance_mw_per_m2` are None when `saturated` is True. Lower the gain or the integration
    time and read again.
    """

    def __init__(
        self,
        raw_counts: "dict[str, int]",
        basic_counts: "dict[str, float] | None",
        irradiance_mw_per_m2: "dict[str, float] | None",
        saturated: bool,
        gain: float,
        integration_time_ms: float,
    ):
        self.raw_counts = raw_counts
        self.basic_counts = basic_counts
        self.irradiance_mw_per_m2 = irradiance_mw_per_m2
        self.saturated = saturated
        self.gain = gain
        self.integration_time_ms = integration_time_ms


def _select_register_bank(i2c: "I2CBus", bank_one: bool):
    configuration = read_register(i2c, AS7343_ADDRESS, _CFG0) & ~_REG_BANK
    write_register(i2c, AS7343_ADDRESS, _CFG0, configuration | _REG_BANK if bank_one else configuration)


class As7343:
    """An AS7343 on `route`. Raises SensorNotFoundError if it cannot be reached or another chip answers at 0x39."""

    def __init__(self, route: "Route"):
        self.route = route
        self._gain = DEFAULT_GAIN
        self._atime = DEFAULT_ATIME
        self._astep = DEFAULT_ASTEP
        self._channel_count = DEFAULT_CHANNEL_COUNT
        open_on_route(route, SENSOR_NAME, self._identify_and_sleep)

    def _identify_and_sleep(self):
        i2c = self.route.i2c
        _select_register_bank(i2c, True)
        part_id = read_register(i2c, AS7343_ADDRESS, _ID)
        _select_register_bank(i2c, False)
        if part_id != AS7343_PART_ID:
            raise SensorNotFoundError(
                f"{SENSOR_NAME} not found on {self.route}: the chip at 0x{AS7343_ADDRESS:02x} reports part ID "
                f"0x{part_id:02x}, not 0x{AS7343_PART_ID:02x}"
            )
        # Stop any measurement that the firmware driver or an earlier run left going, then turn the LED off.
        write_register(i2c, AS7343_ADDRESS, _ENABLE, 0)
        write_register(i2c, AS7343_ADDRESS, _LED, read_register(i2c, AS7343_ADDRESS, _LED) & ~_LED_ACT)

    def configure(
        self,
        gain: float = DEFAULT_GAIN,
        atime: int = DEFAULT_ATIME,
        astep: int = DEFAULT_ASTEP,
        channel_count: int = DEFAULT_CHANNEL_COUNT,
    ):
        """Set the gain, the integration time, and how many channels to read, for every following `read()`.

        `gain` is one of GAINS. The integration time is (atime + 1) × (astep + 1) × 2.78 µs, with `atime` from 0 to
        255 and `astep` from 0 to 65534, not both 0. `channel_count` is 6, 12, or 18. Raises ValueError for anything
        else and keeps the previous settings. The chip gets the settings at the next `read()`.
        """
        if gain not in GAINS:
            raise ValueError(f"the AS7343 gain is one of {GAINS}, not {gain}")
        if not isinstance(atime, int) or not 0 <= atime <= MAX_ATIME:
            raise ValueError(f"ATIME is a whole number from 0 to {MAX_ATIME}, not {atime}")
        if not isinstance(astep, int) or not 0 <= astep <= MAX_ASTEP:
            raise ValueError(f"ASTEP is a whole number from 0 to {MAX_ASTEP}, not {astep}")
        if atime == 0 and astep == 0:
            raise ValueError("ATIME and ASTEP must not both be 0")
        if channel_count not in CHANNEL_COUNTS:
            raise ValueError(f"the AS7343 reads 6, 12, or 18 channels, not {channel_count}")
        self._gain = gain
        self._atime = atime
        self._astep = astep
        self._channel_count = channel_count

    def read(self) -> As7343Reading:
        """Run one measurement and return it. Blocks for one integration time, plus overhead, per six channels.

        Raises SensorReadError if the bus fails or no result arrives within READ_TIMEOUT_MARGIN_MS of the expected
        time.
        """
        gain = self._gain
        atime = self._atime
        astep = self._astep
        cycle_count = self._channel_count // _REGISTERS_PER_CYCLE
        result = run_on_route(
            self.route, SENSOR_NAME, "measuring", lambda: self._measure(gain, atime, astep, cycle_count)
        )
        raw_counts = {}
        for cycle_index in range(cycle_count):
            for position, channel_name in enumerate(_CYCLE_CHANNELS[cycle_index]):
                offset = 1 + 2 * (_REGISTERS_PER_CYCLE * cycle_index + position)
                raw_counts[channel_name] = result[offset] | (result[offset + 1] << 8)
        clipped_from = saturation_count(atime, astep)
        saturated = bool(result[0] & _ASAT) or any(count >= clipped_from for count in raw_counts.values())
        integration_time = integration_time_ms(atime, astep)
        if saturated:
            return As7343Reading(raw_counts, None, None, True, gain, integration_time)
        normalised = {name: basic_counts(count, gain, integration_time) for name, count in raw_counts.items()}
        irradiance = {name: irradiance_mw_per_m2(name, value) for name, value in normalised.items()}
        return As7343Reading(raw_counts, normalised, irradiance, False, gain, integration_time)

    def _measure(self, gain: float, atime: int, astep: int, cycle_count: int) -> bytes:
        i2c = self.route.i2c
        try:
            result = self._run_measurement(i2c, gain, atime, astep, cycle_count)
        except Exception:
            self._try_to_sleep(i2c)
            raise
        write_register(i2c, AS7343_ADDRESS, _ENABLE, 0)
        return result

    def _run_measurement(self, i2c: "I2CBus", gain: float, atime: int, astep: int, cycle_count: int) -> bytes:
        _select_register_bank(i2c, False)
        write_register(i2c, AS7343_ADDRESS, _ENABLE, _PON)
        write_register(i2c, AS7343_ADDRESS, _CFG1, GAINS.index(gain))
        write_register(i2c, AS7343_ADDRESS, _ATIME, atime)
        i2c.writeto_mem(AS7343_ADDRESS, _ASTEP, bytes([astep & 0xFF, astep >> 8]))
        auto_smux = _AUTO_SMUX_SETTINGS[cycle_count * _REGISTERS_PER_CYCLE] << _AUTO_SMUX_SHIFT
        write_register(
            i2c, AS7343_ADDRESS, _CFG20, (read_register(i2c, AS7343_ADDRESS, _CFG20) & ~_AUTO_SMUX_MASK) | auto_smux
        )
        write_register(i2c, AS7343_ADDRESS, _ENABLE, _PON | _SP_EN)
        started_ms = time.ticks_ms()
        expected_ms = cycle_count * integration_time_ms(atime, astep)
        timeout_ms = int(expected_ms) + READ_TIMEOUT_MARGIN_MS
        time.sleep_ms(int(expected_ms) + 1)
        while not read_register(i2c, AS7343_ADDRESS, _STATUS2) & _AVALID:
            if time.ticks_diff(time.ticks_ms(), started_ms) > timeout_ms:
                raise SensorReadError(
                    f"{SENSOR_NAME} failed while measuring on {self.route}: no result after {timeout_ms} ms"
                )
            time.sleep_ms(_POLL_INTERVAL_MS)
        return i2c.readfrom_mem(AS7343_ADDRESS, _ASTATUS, _RESULT_LENGTH)

    def _try_to_sleep(self, i2c: "I2CBus"):
        """Power the chip off after a failed measurement, so it does not keep measuring. The bus may be the reason
        the measurement failed, so a second bus error here is expected, and the caller raises the first one."""
        try:
            write_register(i2c, AS7343_ADDRESS, _ENABLE, 0)
        except OSError:
            pass
