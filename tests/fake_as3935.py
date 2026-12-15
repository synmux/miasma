"""A register-level model of the AS3935 lightning sensor, for DFRobot's driver and the wrapper to talk to.

The model follows the datasheet:

- PRESET_DEFAULT (0x96 to 0x3C) restores every register's default.
- The LCO needs 2 ms to start after the chip leaves power-down, and a CALIB_RCO (0x96 to 0x3D) sent sooner raises
  AssertionError, because the datasheet starts the calibration only once the LCO has settled.
- CALIB_RCO starts an oscillator calibration. Setting DISP_SRCO, waiting 2 ms, and clearing it again finishes the
  calibration. `calibration_lag_ms` later, the DONE bits in 0x3A and 0x3B go high, or the NOK bits when
  `calibration_fails`, or neither when `calibration_never_finishes`.
- Only the top four bits of register 0x03 are writable. Its low four bits show the latest event, and reading the
  register clears them. The datasheet says only that the read drops the IRQ line. The development Presto confirmed
  the clear for disturbers on 2026-12-15, and a lightning event is still untested.
- A powered-down chip detects nothing.

With `rejects_writes` set, every write fails on the bus while reads still work, so the tests can show that the wrapper
notices the writes that DFRobot's driver swallows.
"""

import time

from fake_i2c import EIO, FakeDevice

AS3935_ADDRESS = 0x03

AFE_GAIN = 0x00
THRESHOLDS = 0x01
LIGHTNING_SETTINGS = 0x02
INTERRUPT = 0x03
ENERGY_LOW = 0x04
ENERGY_MIDDLE = 0x05
ENERGY_HIGH = 0x06
DISTANCE = 0x07
OSCILLATOR = 0x08
TRCO_CALIBRATION = 0x3A
SRCO_CALIBRATION = 0x3B
PRESET_DEFAULT = 0x3C
CALIB_RCO = 0x3D
DIRECT_COMMAND = 0x96

POWER_DOWN = 0x01
MASK_DISTURBER = 0x20
CLEAR_STATISTICS = 0x40
DISPLAY_SRCO = 0x40
CALIBRATION_DONE = 0x80
CALIBRATION_FAILED = 0x40
INTERRUPT_NOISE_TOO_HIGH = 0x01
INTERRUPT_DISTURBER = 0x04
INTERRUPT_LIGHTNING = 0x08

DEFAULT_REGISTERS = {AFE_GAIN: 0x24, THRESHOLDS: 0x22, LIGHTNING_SETTINGS: 0xC2}
READ_ONLY_REGISTERS = (ENERGY_LOW, ENERGY_MIDDLE, ENERGY_HIGH, DISTANCE, TRCO_CALIBRATION, SRCO_CALIBRATION)
CALIBRATION_DISPLAY_MS = 2
LCO_STARTUP_MS = 2


class FakeAs3935(FakeDevice):
    def __init__(self, address: int = AS3935_ADDRESS, channel: "int | None" = None):
        super().__init__(address, channel)
        self.calibration_fails = False
        self.calibration_never_finishes = False
        self.calibration_lag_ms = 0
        self.rejects_writes = False
        self.calibrations = 0
        self.statistics_clears = 0
        self.register_reads = 0
        self._lco_started_ms = time.ticks_ms()
        self.pending_interrupt = 0
        self._preset_defaults()

    def _preset_defaults(self):
        self.registers = bytearray(256)
        for register, value in DEFAULT_REGISTERS.items():
            self.registers[register] = value
        self.pending_interrupt = 0
        self._calibration_requested = False
        self._srco_display_started_ms = None
        self._calibration_result = None
        self._calibration_ready_ms = 0

    @property
    def powered_down(self) -> bool:
        return bool(self.registers[AFE_GAIN] & POWER_DOWN)

    def strike(self, distance_code: int, energy: int):
        """A lightning event: the chip stores its energy and the new distance estimate, then raises INT_L."""
        if self.powered_down:
            return
        self.registers[ENERGY_LOW] = energy & 0xFF
        self.registers[ENERGY_MIDDLE] = (energy >> 8) & 0xFF
        self.registers[ENERGY_HIGH] = (energy >> 16) & 0x1F
        self.registers[DISTANCE] = distance_code & 0x3F
        self.pending_interrupt = INTERRUPT_LIGHTNING

    def disturb(self):
        if not self.powered_down and not self.registers[INTERRUPT] & MASK_DISTURBER:
            self.pending_interrupt = INTERRUPT_DISTURBER

    def report_noise(self):
        if not self.powered_down:
            self.pending_interrupt = INTERRUPT_NOISE_TOO_HIGH

    def _write_oscillator(self, value: int):
        display_was_on = bool(self.registers[OSCILLATOR] & DISPLAY_SRCO)
        display_is_on = bool(value & DISPLAY_SRCO)
        self.registers[OSCILLATOR] = value
        if display_is_on and not display_was_on and self._calibration_requested:
            self._srco_display_started_ms = time.ticks_ms()
        if display_was_on and not display_is_on and self._srco_display_started_ms is not None:
            displayed_ms = time.ticks_diff(time.ticks_ms(), self._srco_display_started_ms)
            if displayed_ms >= CALIBRATION_DISPLAY_MS and not self.calibration_never_finishes:
                self._calibration_result = CALIBRATION_FAILED if self.calibration_fails else CALIBRATION_DONE
                self._calibration_ready_ms = time.ticks_add(time.ticks_ms(), self.calibration_lag_ms)
                self._calibration_requested = False
            self._srco_display_started_ms = None

    def _publish_calibration(self):
        if self._calibration_result is None:
            return
        if time.ticks_diff(time.ticks_ms(), self._calibration_ready_ms) < 0:
            return
        self.registers[TRCO_CALIBRATION] = self._calibration_result
        self.registers[SRCO_CALIBRATION] = self._calibration_result
        self._calibration_result = None
        self.calibrations += 1

    def _write_afe_gain(self, value: int):
        if self.registers[AFE_GAIN] & POWER_DOWN and not value & POWER_DOWN:
            self._lco_started_ms = time.ticks_ms()
        self.registers[AFE_GAIN] = value

    def write_registers(self, register: int, data: bytes):
        if self.rejects_writes:
            raise OSError(EIO)
        for offset, value in enumerate(data):
            address = (register + offset) & 0xFF
            if address == PRESET_DEFAULT and value == DIRECT_COMMAND:
                if self.powered_down:
                    self._lco_started_ms = time.ticks_ms()
                self._preset_defaults()
            elif address == CALIB_RCO and value == DIRECT_COMMAND:
                lco_running_ms = time.ticks_diff(time.ticks_ms(), self._lco_started_ms)
                if lco_running_ms < LCO_STARTUP_MS:
                    raise AssertionError(f"CALIB_RCO sent {lco_running_ms} ms after power-up, before the LCO settled")
                self._calibration_requested = True
                self._calibration_result = None
                self.registers[TRCO_CALIBRATION] = 0
                self.registers[SRCO_CALIBRATION] = 0
            elif address == OSCILLATOR:
                self._write_oscillator(value)
            elif address == AFE_GAIN:
                self._write_afe_gain(value)
            elif address == INTERRUPT:
                self.registers[INTERRUPT] = value & 0xF0
            elif address == LIGHTNING_SETTINGS:
                if self.registers[address] & CLEAR_STATISTICS and not value & CLEAR_STATISTICS:
                    self.statistics_clears += 1
                self.registers[address] = value
            elif address not in READ_ONLY_REGISTERS:
                self.registers[address] = value
        self.writes.append((register, bytes(data)))

    def read_registers(self, register: int, count: int) -> bytes:
        self.register_reads += 1
        self._publish_calibration()
        values = bytearray()
        for offset in range(count):
            address = (register + offset) & 0xFF
            if address == INTERRUPT:
                values.append((self.registers[INTERRUPT] & 0xF0) | self.pending_interrupt)
                self.pending_interrupt = 0
            else:
                values.append(self.registers[address])
        return bytes(values)
