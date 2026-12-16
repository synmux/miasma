"""The ScioSense AS3935 lightning sensor on DFRobot's Gravity SEN0290 board, through DFRobot's MicroPython driver.

The board's IRQ line is not on its Gravity connector, so the wrapper polls the interrupt register. `poll()` returns
the latest event, or None. The datasheet says only that reading the register drops the IRQ line, but the read also
clears the event, as muman.ch and BiffoBear's CircuitPython driver report. On the development Presto on 2026-12-15, a
second read 3 ms after one that returned a disturber came back empty 69 times in 70. TODO: confirm that a read clears a
lightning event too, which needs a strike.

An unread event does not wait. SparkFun's library gives the host about 1 s to read a lightning event and 1.5 s for a
disturber, which matches the IRQ pulse that BiffoBear describes, so poll every POLL_INTERVAL_MS or sooner. improwis
polls twice a second and still warns that fast events can slip past.

The datasheet asks the host to wait 2 ms after IRQ rises before it reads the register. A poll cannot see IRQ, so it
might read the register within those 2 ms. Nothing in the datasheet says what that read returns.

improwis also sees the undocumented code 0x2 now and then. `poll()` reports every code as it is, and an event whose
code lacks the lightning bit, such as 0x2, carries no lightning data. A poll cannot see the purge event, the IRQ pulse
with code 0 that marks a changed distance estimate, so `storm_distance_km()` reads the estimate on demand.

DFRobot's driver gives register access but catches and discards every write error, so the wrapper reads back each
register it writes and raises when the value did not stick. It never calls the driver's setters that print, the
`getStrikeEnergyRaw()` that divides by 16777, or the `powerUp()` that sends CALIB_RCO before the LCO has started.

The oscillator calibration waits LCO_STARTUP_MS for the LCO to start, sends CALIB_RCO, shows an oscillator on the IRQ
pin for CALIBRATION_DISPLAY_MS, and then polls 0x3A and 0x3B until both DONE bits rise. It raises if a NOK bit rises
or CALIBRATION_TIMEOUT_MS passes first. The datasheets disagree on which oscillator to show. austriamicrosystems'
2012 revision, DFRobot, and flashbee use DISP_TRCO, while ams' v5 and ScioSense's 1-05 use DISP_SRCO, as SparkFun
does. The wrapper follows the latest datasheet, and on 2026-12-14 both DONE bits rose that way on the real chip.

Normalisation follows the datasheet. The distance register holds kilometres, except that 0x01 means the storm is
overhead and 0x3F means out of range. It reads 0x00 until the chip has an estimate, which the datasheet's table leaves
out, so the wrapper treats it as no distance. The strike energy is a 21-bit number with no physical unit.

The chip draws about 60 µA while it listens and about 1 µA asleep. `wake()` recalibrates the oscillators, as the
datasheet requires after a power-down. The calibration depends on the antenna's tuning, and only the IRQ pin shows the
antenna's frequency, so the wrapper cannot tune it. It uses 96 pF, the value in four of DFRobot's five examples; their
MicroPython example uses 120 pF, and all of them tell the user to tune the board with an oscilloscope.
"""

import time

from micropython import const

from miasma.sensors.common import ensure_awake, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from DFRobot_AS3935_Lib import DFRobot_AS3935

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "AS3935"
# The board's switches choose one of these. They are I2C's reserved addresses, so I2C.scan() never finds the board.
AS3935_ADDRESSES = (0x01, 0x02, 0x03)
AS3935_ADDRESS = const(0x03)

DEFAULT_TUNING_CAPACITANCE_PF = const(96)
MAX_TUNING_CAPACITANCE_PF = const(120)
TUNING_CAPACITANCE_STEP_PF = const(8)
MAX_NOISE_FLOOR = const(7)
MAX_WATCHDOG_THRESHOLD = const(15)
MAX_SPIKE_REJECTION = const(15)
MINIMUM_STRIKE_SETTINGS = (1, 5, 9, 16)

# The event codes in the interrupt register, which As3935Event.kind holds.
INTERRUPT_NOISE_TOO_HIGH = const(0x01)
INTERRUPT_DISTURBER = const(0x04)
INTERRUPT_LIGHTNING = const(0x08)

STORM_OVERHEAD_CODE = const(0x01)
OUT_OF_RANGE_CODE = const(0x3F)
NO_ESTIMATE_CODE = const(0x00)
# The datasheet's maximum start-up time of the LCO (LCOSUT), and its wait with an oscillator shown on IRQ.
LCO_STARTUP_MS = const(2)
CALIBRATION_DISPLAY_MS = const(2)
# The datasheet's TRCOCAL is at most 2 ms, so this allows ten times that before giving up.
CALIBRATION_TIMEOUT_MS = const(20)
CALIBRATION_POLL_MS = const(1)
# SparkFun's library gives the host about 1 s to read a lightning event, so poll at least every 600 ms, which leaves
# 400 ms of that second to spare.
POLL_INTERVAL_MS = const(600)

_AFE_GAIN = const(0x00)
_THRESHOLDS = const(0x01)
_LIGHTNING_SETTINGS = const(0x02)
_INTERRUPT = const(0x03)
_ENERGY_LOW = const(0x04)
_ENERGY_MIDDLE = const(0x05)
_ENERGY_HIGH = const(0x06)
_DISTANCE = const(0x07)
_OSCILLATOR = const(0x08)
_TRCO_CALIBRATION = const(0x3A)
_SRCO_CALIBRATION = const(0x3B)
_PRESET_DEFAULT = const(0x3C)
_CALIB_RCO = const(0x3D)
_DIRECT_COMMAND = const(0x96)
# DFRobot's reset() and flashbee both wait after PRESET_DEFAULT, for 2 ms and 3 ms; the datasheet gives no figure.
_PRESET_WAIT_MS = const(3)

_POWER_DOWN = const(0x01)
_GAIN_MASK = const(0x3E)
_INDOOR_GAIN = const(0x24)
_OUTDOOR_GAIN = const(0x1C)
_NOISE_FLOOR_MASK = const(0x70)
_WATCHDOG_MASK = const(0x0F)
_CLEAR_STATISTICS = const(0x40)
_MINIMUM_STRIKES_MASK = const(0x30)
_SPIKE_REJECTION_MASK = const(0x0F)
_MASK_DISTURBER = const(0x20)
_INTERRUPT_MASK = const(0x0F)
_DISTANCE_MASK = const(0x3F)
_ENERGY_HIGH_MASK = const(0x1F)
_DISPLAY_SRCO = const(0x40)
_TUNING_MASK = const(0x0F)
_CALIBRATION_DONE = const(0x80)
_CALIBRATION_FAILED = const(0x40)
_MINIMUM_STRIKE_CODES = {1: 0x00, 5: 0x10, 9: 0x20, 16: 0x30}


def distance_km(distance_code: int) -> "int | None":
    """Return the distance to the storm in km from the distance register, 0 when the storm is overhead, and None when
    it is out of range or the chip has no estimate yet. The register holds kilometres directly."""
    code = distance_code & _DISTANCE_MASK
    if code in (OUT_OF_RANGE_CODE, NO_ESTIMATE_CODE):
        return None
    if code == STORM_OVERHEAD_CODE:
        return 0
    return code


def strike_energy(low: int, middle: int, high: int) -> int:
    """Join the three energy registers into the strike's 21-bit energy, a number with no physical unit."""
    return ((high & _ENERGY_HIGH_MASK) << 16) | (middle << 8) | low


def tuning_capacitance_code(capacitance_pf: int) -> int:
    """Return the TUN_CAP code for `capacitance_pf`, which must be a multiple of 8 pF from 0 to 120 pF."""
    if (
        not isinstance(capacitance_pf, int)
        or not 0 <= capacitance_pf <= MAX_TUNING_CAPACITANCE_PF
        or capacitance_pf % TUNING_CAPACITANCE_STEP_PF
    ):
        raise ValueError(f"the AS3935 tunes in 8 pF steps from 0 to 120 pF, not {capacitance_pf} pF")
    return capacitance_pf // TUNING_CAPACITANCE_STEP_PF


def _check_range(setting: str, value: int, maximum: int):
    if not isinstance(value, int) or not 0 <= value <= maximum:
        raise ValueError(f"the AS3935 {setting} is a whole number from 0 to {maximum}, not {value}")


class As3935Event:
    """One event from the interrupt register. `kind` is one of the INTERRUPT_ constants, or a code the datasheet does
    not describe.

    `lightning` is True when the lightning bit is set, even alongside another bit. A lightning event also carries
    `distance_code`, the raw distance register, `distance_km` as distance_km() gives it, `storm_overhead`, and
    `energy`. The other events leave them None and False.
    """

    def __init__(
        self,
        kind: int,
        distance_code: "int | None" = None,
        storm_overhead: bool = False,
        energy: "int | None" = None,
    ):
        self.kind = kind
        self.lightning = bool(kind & INTERRUPT_LIGHTNING)
        self.distance_code = distance_code
        self.distance_km = None if distance_code is None else distance_km(distance_code)
        self.storm_overhead = storm_overhead
        self.energy = energy


def _read(driver: "DFRobot_AS3935", register: int) -> int:
    driver.singRegRead(register)
    return driver.register[0]


def _write_bits(driver: "DFRobot_AS3935", register: int, mask: int, value: int, setting: str):
    """Write `value` into the `mask` bits of `register`, then check the read-back, because the driver discards write
    errors. The RuntimeError becomes a SensorError in open_on_route or run_on_route."""
    driver.singRegWrite(register, mask, value)
    if driver.register[0] & mask != value & mask:
        raise RuntimeError(f"register 0x{register:02x} did not keep the {setting}")


def _send_command(driver: "DFRobot_AS3935", register: int, command_name: str):
    if not driver.writeByte(register, _DIRECT_COMMAND):
        raise RuntimeError(f"the {command_name} command did not reach the chip")


def _power_up_and_calibrate(driver: "DFRobot_AS3935"):
    """Leave power-down and calibrate both RC oscillators, by the datasheet's procedure."""
    _write_bits(driver, _AFE_GAIN, _POWER_DOWN, 0, "power-up")
    time.sleep_us(LCO_STARTUP_MS * 1000)
    _send_command(driver, _CALIB_RCO, "CALIB_RCO")
    _write_bits(driver, _OSCILLATOR, _DISPLAY_SRCO, _DISPLAY_SRCO, "SRCO display")
    time.sleep_us(CALIBRATION_DISPLAY_MS * 1000)
    _write_bits(driver, _OSCILLATOR, _DISPLAY_SRCO, 0, "SRCO display")
    _await_calibration(driver)


def _await_calibration(driver: "DFRobot_AS3935"):
    """Poll both calibration status registers until both DONE bits rise, for at most CALIBRATION_TIMEOUT_MS."""
    deadline_ms = time.ticks_add(time.ticks_ms(), CALIBRATION_TIMEOUT_MS)
    while True:
        statuses = ((_read(driver, _TRCO_CALIBRATION), "TRCO"), (_read(driver, _SRCO_CALIBRATION), "SRCO"))
        for status, oscillator in statuses:
            if status & _CALIBRATION_FAILED:
                raise RuntimeError(f"the {oscillator} oscillator calibration failed")
        unfinished = [oscillator for status, oscillator in statuses if not status & _CALIBRATION_DONE]
        if not unfinished:
            return
        if time.ticks_diff(time.ticks_ms(), deadline_ms) >= 0:
            raise RuntimeError(
                f"the {' and '.join(unfinished)} oscillator calibration did not finish within {CALIBRATION_TIMEOUT_MS} ms"
            )
        time.sleep_ms(CALIBRATION_POLL_MS)


def _build_driver(i2c: "I2CBus", address: int) -> "DFRobot_AS3935":
    from DFRobot_AS3935_Lib import DFRobot_AS3935

    return DFRobot_AS3935(address, i2c)


class As3935:
    """An AS3935 on `route` at `address`, which the board's switches set to 0x01, 0x02, or 0x03.

    Construction restores the chip's defaults, sets the tuning capacitance and the indoor or outdoor gain, and
    calibrates the oscillators. It raises SensorNotFoundError, or DriverMissingError, if any step fails, and
    ValueError for an address or capacitance the board cannot take.
    """

    def __init__(
        self,
        route: "Route",
        address: int = AS3935_ADDRESS,
        indoor: bool = True,
        tuning_capacitance_pf: int = DEFAULT_TUNING_CAPACITANCE_PF,
    ):
        if address not in AS3935_ADDRESSES:
            raise ValueError(f"the AS3935 board answers at 0x01, 0x02, or 0x03, not 0x{address:02x}")
        tuning_code = tuning_capacitance_code(tuning_capacitance_pf)
        self.route = route
        self._asleep = False
        self._driver = open_on_route(route, SENSOR_NAME, lambda: self._open(address, bool(indoor), tuning_code))

    def _open(self, address: int, indoor: bool, tuning_code: int) -> "DFRobot_AS3935":
        driver = _build_driver(self.route.i2c, address)
        # The board is invisible to I2C.scan(), so this first command is also the presence check.
        _send_command(driver, _PRESET_DEFAULT, "PRESET_DEFAULT")
        time.sleep_us(_PRESET_WAIT_MS * 1000)
        _write_bits(driver, _OSCILLATOR, _TUNING_MASK, tuning_code, "tuning capacitance")
        _write_bits(driver, _AFE_GAIN, _GAIN_MASK, _INDOOR_GAIN if indoor else _OUTDOOR_GAIN, "indoor or outdoor gain")
        _power_up_and_calibrate(driver)
        return driver

    def _run(self, action: str, operation):
        return run_on_route(self.route, SENSOR_NAME, action, operation)

    def poll(self) -> "As3935Event | None":
        """Return the latest event, or None if nothing happened since the last poll.

        The read clears the event too, as the module docstring explains.

        Raises SensorReadError if the bus fails or the sensor is asleep.
        """
        ensure_awake(self.route, SENSOR_NAME, self._asleep, "a poll")
        return self._run("polling", self._read_event)

    def _read_event(self) -> "As3935Event | None":
        interrupt = _read(self._driver, _INTERRUPT) & _INTERRUPT_MASK
        if interrupt == 0:
            return None
        if not interrupt & INTERRUPT_LIGHTNING:
            return As3935Event(interrupt)
        energy = strike_energy(
            _read(self._driver, _ENERGY_LOW), _read(self._driver, _ENERGY_MIDDLE), _read(self._driver, _ENERGY_HIGH)
        )
        distance_code = _read(self._driver, _DISTANCE) & _DISTANCE_MASK
        return As3935Event(interrupt, distance_code, distance_code == STORM_OVERHEAD_CODE, energy)

    def storm_distance_km(self) -> "int | None":
        """Return the current distance estimate, which changes as the chip forgets old strikes. 0 means overhead, and
        None means out of range or no estimate yet. Raises SensorReadError if the bus fails or the sensor is asleep."""
        ensure_awake(self.route, SENSOR_NAME, self._asleep, "a distance read")
        return distance_km(self._run("reading the distance", lambda: _read(self._driver, _DISTANCE)))

    def sleep(self):
        """Power the chip down to about 1 µA. It detects nothing until `wake()`."""
        self._run("powering down", lambda: _write_bits(self._driver, _AFE_GAIN, _POWER_DOWN, _POWER_DOWN, "power-down"))
        self._asleep = True

    def wake(self):
        """Power the chip up and recalibrate its oscillators. Raises SensorReadError if the calibration fails."""
        self._run("waking", lambda: _power_up_and_calibrate(self._driver))
        self._asleep = False

    def set_indoor(self, indoor: bool):
        """Use the indoor gain, or the outdoor gain when `indoor` is False."""
        gain = _INDOOR_GAIN if indoor else _OUTDOOR_GAIN
        self._run(
            "setting the gain",
            lambda: _write_bits(self._driver, _AFE_GAIN, _GAIN_MASK, gain, "indoor or outdoor gain"),
        )

    def set_noise_floor(self, level: int):
        """Set the noise floor threshold, 0 to 7; the default is 2. Raise it when `poll()` reports noise."""
        _check_range("noise floor", level, MAX_NOISE_FLOOR)
        self._run(
            "setting the noise floor",
            lambda: _write_bits(self._driver, _THRESHOLDS, _NOISE_FLOOR_MASK, level << 4, "noise floor"),
        )

    def set_watchdog_threshold(self, threshold: int):
        """Set the watchdog threshold, 0 to 15; the default is 2. Higher rejects more disturbers and some lightning."""
        _check_range("watchdog threshold", threshold, MAX_WATCHDOG_THRESHOLD)
        self._run(
            "setting the watchdog threshold",
            lambda: _write_bits(self._driver, _THRESHOLDS, _WATCHDOG_MASK, threshold, "watchdog threshold"),
        )

    def set_spike_rejection(self, rejection: int):
        """Set the spike rejection, 0 to 15; the default is 2. Higher rejects more disturbers and some lightning."""
        _check_range("spike rejection", rejection, MAX_SPIKE_REJECTION)
        self._run(
            "setting the spike rejection",
            lambda: _write_bits(self._driver, _LIGHTNING_SETTINGS, _SPIKE_REJECTION_MASK, rejection, "spike rejection"),
        )

    def set_minimum_strikes(self, strikes: int):
        """Report lightning only after 1, 5, 9, or 16 strikes within 15 minutes; the default is 1."""
        if strikes not in _MINIMUM_STRIKE_CODES:
            raise ValueError(f"the AS3935 minimum strike count is one of {MINIMUM_STRIKE_SETTINGS}, not {strikes}")
        code = _MINIMUM_STRIKE_CODES[strikes]
        self._run(
            "setting the minimum strikes",
            lambda: _write_bits(self._driver, _LIGHTNING_SETTINGS, _MINIMUM_STRIKES_MASK, code, "minimum strikes"),
        )

    def set_disturber_detection(self, enabled: bool):
        """Report disturbers, or mask them when `enabled` is False. Disturbers are reported by default.

        Writing the setting reads the interrupt register first, which clears any event that `poll()` has not taken.
        """
        mask_value = 0 if enabled else _MASK_DISTURBER
        self._run(
            "setting disturber detection",
            lambda: _write_bits(self._driver, _INTERRUPT, _MASK_DISTURBER, mask_value, "disturber mask"),
        )

    def set_tuning_capacitance(self, capacitance_pf: int):
        """Set the antenna's tuning capacitance, in 8 pF steps from 0 to 120 pF, then recalibrate the oscillators if
        the chip is awake, since the calibration depends on the tuning."""
        code = tuning_capacitance_code(capacitance_pf)
        self._run(
            "setting the tuning capacitance",
            lambda: _write_bits(self._driver, _OSCILLATOR, _TUNING_MASK, code, "tuning capacitance"),
        )
        if not self._asleep:
            self._run("recalibrating", lambda: _power_up_and_calibrate(self._driver))

    def clear_statistics(self):
        """Clear the strike history that the distance estimate and the minimum strike count use."""

        def toggle():
            _write_bits(self._driver, _LIGHTNING_SETTINGS, _CLEAR_STATISTICS, _CLEAR_STATISTICS, "statistics bit")
            _write_bits(self._driver, _LIGHTNING_SETTINGS, _CLEAR_STATISTICS, 0, "statistics bit")
            _write_bits(self._driver, _LIGHTNING_SETTINGS, _CLEAR_STATISTICS, _CLEAR_STATISTICS, "statistics bit")

        self._run("clearing the statistics", toggle)
