"""A register-level model of the LSM6DSOX accelerometer and gyroscope, for micropython-lib's driver and the wrapper.

The model follows ST's datasheet, DS12814, and its application note, AN5272:

- WHO_AM_I (0x0F) reads 0x6C, or `identity` to stand in for another chip.
- Setting SW_RESET in CTRL3_C puts every register back to its default and clears the bit. With `reset_sticks` the bit
  stays set, like a chip whose reset never finishes.
- A multibyte access steps through the registers only while IF_INC, bit 2 of CTRL3_C, is set. It is set by default.
- The output registers, 0x20 to 0x2D, hold the counts that `set_counts()` gives, as one little-endian sample.
- Reading the output registers before both sensors have settled fails the test. AN5272 gives the gyroscope 70 ms to
  start from power-down, then two samples to discard at 12.5 Hz or three at 26 Hz to 833 Hz (Tables 18 and 19), and
  two samples after a change of rate in high-performance mode. With LPF2 on, the accelerometer discards two samples
  from power-down (Table 13) and three after a change of rate (Table 12).
- `power_cycle()` puts every register back to its power-on value, as unplugging the board does.
"""

import struct
import time

from fake_i2c import FakeDevice

LSM6DSOX_ADDRESS = 0x6A
LSM6DSOX_IDENTITY = 0x6C

WHO_AM_I = 0x0F
CTRL1_XL = 0x10
CTRL2_G = 0x11
CTRL3_C = 0x12
CTRL8_XL = 0x17
OUT_TEMP_L = 0x20
LAST_OUTPUT = 0x2D

SW_RESET = 0x01
IF_INC = 0x04
BDU = 0x40
CTRL3_C_DEFAULT = IF_INC

GYROSCOPE_TURN_ON_MS = 70
# The output data rate codes in CTRL1_XL and CTRL2_G, from 1 to 7, in Hz. The model covers no others.
RATES_HZ = {1: 12.5, 2: 26, 3: 52, 4: 104, 5: 208, 6: 416, 7: 833}


def _now_ms() -> int:
    """The fake clock as a plain integer, so the model can compare it with fractional deadlines."""
    return time.ticks_diff(time.ticks_ms(), 0)


def _rate_code(control: int) -> int:
    code = control >> 4
    if code and code not in RATES_HZ:
        raise AssertionError(f"the model covers 12.5 Hz to 833 Hz, not output data rate code {code}")
    return code


def _period_ms(code: int) -> float:
    return 1000 / RATES_HZ[code]


def _gyroscope_discarded_samples(code: int) -> int:
    """AN5272 Table 19: samples to discard after the gyroscope's start, with LPF1 off as the driver leaves it."""
    return 2 if RATES_HZ[code] == 12.5 else 3


class FakeLsm6dsox(FakeDevice):
    def __init__(
        self, address: int = LSM6DSOX_ADDRESS, channel: "int | None" = None, identity: int = LSM6DSOX_IDENTITY
    ):
        super().__init__(address, channel)
        self.identity = identity
        self.reset_sticks = False
        self._sample = bytes(LAST_OUTPUT - OUT_TEMP_L + 1)
        self._power_on()

    def _power_on(self):
        self.registers = bytearray(256)
        self.registers[WHO_AM_I] = self.identity
        self.registers[CTRL3_C] = CTRL3_C_DEFAULT
        self._load_sample()
        self._gyroscope_started_ms = 0.0
        self._gyroscope_settled_ms = 0.0
        self._accelerometer_settled_ms = 0.0

    def power_cycle(self):
        self._power_on()

    def set_counts(
        self,
        temperature: int = 0,
        rotation: "tuple[int, int, int]" = (0, 0, 0),
        acceleration: "tuple[int, int, int]" = (0, 0, 0),
    ):
        """Set the raw sample that the output registers hold: temperature, then gyroscope X, Y and Z, then
        accelerometer X, Y and Z, each a signed 16-bit count."""
        self._sample = struct.pack("<7h", temperature, *rotation, *acceleration)
        self._load_sample()

    def _load_sample(self):
        for offset, value in enumerate(self._sample):
            self.registers[OUT_TEMP_L + offset] = value

    def _settled_ms(self) -> float:
        return max(self._gyroscope_settled_ms, self._accelerometer_settled_ms)

    def _write_gyroscope_control(self, value: int):
        old_code = _rate_code(self.registers[CTRL2_G])
        new_code = _rate_code(value)
        now = _now_ms()
        if new_code and not old_code:
            discarded = _gyroscope_discarded_samples(new_code)
            self._gyroscope_started_ms = now
            self._gyroscope_settled_ms = now + GYROSCOPE_TURN_ON_MS + discarded * _period_ms(new_code)
        elif new_code and new_code != old_code:
            discarded = _gyroscope_discarded_samples(new_code)
            start_settled = self._gyroscope_started_ms + GYROSCOPE_TURN_ON_MS + discarded * _period_ms(new_code)
            self._gyroscope_settled_ms = max(start_settled, now + 2 * _period_ms(new_code))
        self.registers[CTRL2_G] = value

    def _write_accelerometer_control(self, value: int):
        old_code = _rate_code(self.registers[CTRL1_XL])
        new_code = _rate_code(value)
        if new_code and new_code != old_code:
            discarded = 2 if not old_code else 3
            self._accelerometer_settled_ms = _now_ms() + discarded * _period_ms(new_code)
        self.registers[CTRL1_XL] = value

    def _write_control_3(self, value: int):
        if value & SW_RESET and not self.reset_sticks:
            self._power_on()
            return
        self.registers[CTRL3_C] = value

    def _write_register(self, register: int, value: int):
        if register == CTRL1_XL:
            self._write_accelerometer_control(value)
        elif register == CTRL2_G:
            self._write_gyroscope_control(value)
        elif register == CTRL3_C:
            self._write_control_3(value)
        elif register != WHO_AM_I:
            self.registers[register] = value

    def _addresses(self, register: int, count: int) -> "list[int]":
        if self.registers[CTRL3_C] & IF_INC:
            return [(register + offset) & 0xFF for offset in range(count)]
        return [register] * count

    def write_registers(self, register: int, data: bytes):
        for address, value in zip(self._addresses(register, len(data)), data):
            self._write_register(address, value)
        self.writes.append((register, bytes(data)))

    def read_registers(self, register: int, count: int) -> bytes:
        addresses = self._addresses(register, count)
        if any(OUT_TEMP_L <= address <= LAST_OUTPUT for address in addresses):
            now = _now_ms()
            if now < self._settled_ms():
                raise AssertionError(
                    f"output read at {now} ms, before the sensors settle at {self._settled_ms()} ms (AN5272)"
                )
        return bytes(self.registers[address] for address in addresses)
