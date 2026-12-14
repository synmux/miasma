"""A register-level model of the LIS3MDL magnetometer, for jposada202020's driver and the wrapper.

The model follows ST's datasheet, DS9463, and its application note, AN4602:

- WHO_AM_I (0x0F) reads 0x3D, or `identity` to stand in for another chip.
- A multibyte access steps through the registers only when bit 7 of the register address is set (DS9463, section
  5.1.1). Without it, every byte comes from the one register. The chip on the development Presto steps through them
  either way, but the model holds to the datasheet, so a wrapper that drops bit 7 fails its tests.
- At power-on the chip is powered down, with MD = 11 in CTRL_REG3, and the other control registers hold their
  defaults. REBOOT and SOFT_RST in CTRL_REG2 always read 0.
- In continuous-conversion mode, MD = 00, the first sample arrives one turn-on time after the mode starts (AN4602,
  Table 8), then one arrives every 1 / ODR. A sample converts `field_microtesla` to counts at the full scale that held
  when its conversion began, writes them to OUT_X_L to OUT_Z_H, and sets the data-available bits in STATUS_REG, ZYXDA
  among them. A conversion lasts TON (AN4602, Table 9).
- Reading OUT_X_H clears those bits, as AN4602, section 3.2.1, says of the data-ready signal.
- Neither document says whether a conversion that is under way when power-down arrives finishes. The model lets it
  finish, which is the harder case for the wrapper.
- `stalled` stops every sample, like a chip that never finishes a conversion. `leave_stale_sample()` leaves counts in
  the output registers with ZYXDA set, as a run that never read its last sample does. `power_cycle()` puts every
  register back to its power-on value. `ms_until_next_sample()` lets a test stop the clock part-way through a
  conversion.
- A write that the model does not cover, such as a reboot, a soft reset, single-conversion mode, or a register other
  than CTRL_REG1 to CTRL_REG5, fails the test.
"""

import struct
import time

from fake_i2c import FakeDevice

LIS3MDL_ADDRESS = 0x1C
LIS3MDL_IDENTITY = 0x3D

WHO_AM_I = 0x0F
CTRL_REG1 = 0x20
CTRL_REG2 = 0x21
CTRL_REG3 = 0x22
CTRL_REG4 = 0x23
CTRL_REG5 = 0x24
STATUS_REG = 0x27
OUT_X_L = 0x28
OUT_X_H = 0x29

AUTO_INCREMENT = 0x80
REGISTER_BITS = 0x7F
FAST_ODR = 0x02
LOW_POWER = 0x20
MODE_BITS = 0x03
CONTINUOUS = 0x00
SINGLE_CONVERSION = 0x01
ZYXDA = 0x08
DATA_AVAILABLE = 0x0F
OVERRUN = 0xF0
REBOOT_AND_SOFT_RESET = 0x0C

POWER_ON_CONTROL = {CTRL_REG1: 0x10, CTRL_REG2: 0x00, CTRL_REG3: 0x03, CTRL_REG4: 0x00, CTRL_REG5: 0x00}
# DO codes 0 to 7 in CTRL_REG1, with FAST_ODR off (DS9463, Table 21).
DATA_RATES_HZ = (0.625, 1.25, 2.5, 5, 10, 20, 40, 80)
# By full-scale code, ±4, ±8, ±12, and ±16 gauss (DS9463, Table 3).
COUNTS_PER_GAUSS = (6842, 3421, 2281, 1711)
# By operating mode: low-power, medium-performance, high-performance, and ultra-high-performance.
TURN_ON_MS = (1.2, 1.91, 3.48, 6.65)
CONVERSION_MS = (0.9, 1.65, 3.23, 6.4)
MICROTESLA_PER_GAUSS = 100


def _now_ms() -> int:
    """The fake clock as a plain integer, so the model can compare it with fractional times."""
    return time.ticks_diff(time.ticks_ms(), 0)


class FakeLis3mdl(FakeDevice):
    def __init__(self, address: int = LIS3MDL_ADDRESS, channel: "int | None" = None, identity: int = LIS3MDL_IDENTITY):
        super().__init__(address, channel)
        self.identity = identity
        self.field_microtesla = (0.0, 0.0, 0.0)
        self.stalled = False
        self._power_on()

    def _power_on(self):
        self.registers = bytearray(256)
        self.registers[WHO_AM_I] = self.identity
        for register, value in POWER_ON_CONTROL.items():
            self.registers[register] = value
        self._next_sample_ms: "float | None" = None
        self._next_sample_range_code: "int | None" = None
        self._in_flight_ms: "float | None" = None
        self._in_flight_range_code = 0

    def power_cycle(self):
        self._power_on()

    def leave_stale_sample(self, counts: "tuple[int, int, int]"):
        self._store(counts)
        self.registers[STATUS_REG] |= DATA_AVAILABLE

    def ms_until_next_sample(self) -> float:
        self._advance()
        if self._next_sample_ms is None:
            raise AssertionError("the chip is not converting")
        return self._next_sample_ms - _now_ms()

    def _range_code(self) -> int:
        return (self.registers[CTRL_REG2] >> 5) & 0x03

    def _mode_index(self) -> int:
        """The slower of the X and Y axes' operating mode and the Z axis's, from 0 for low-power to 3 for
        ultra-high-performance."""
        return max((self.registers[CTRL_REG1] >> 5) & 0x03, (self.registers[CTRL_REG4] >> 2) & 0x03)

    def _period_ms(self) -> float:
        if self.registers[CTRL_REG1] & FAST_ODR:
            raise AssertionError("the model covers 0.625 Hz to 80 Hz, not the FAST_ODR rates")
        if self.registers[CTRL_REG3] & LOW_POWER:
            return 1000 / DATA_RATES_HZ[0]
        return 1000 / DATA_RATES_HZ[(self.registers[CTRL_REG1] >> 2) & 0x07]

    def _conversion_under_way(self, now: int) -> bool:
        next_sample_ms = self._next_sample_ms
        return next_sample_ms is not None and next_sample_ms - CONVERSION_MS[self._mode_index()] <= now

    def _store(self, counts: "tuple[int, int, int] | list[int]"):
        for offset, value in enumerate(struct.pack("<3h", *counts)):
            self.registers[OUT_X_L + offset] = value

    def _take_sample(self, range_code: int):
        counts = []
        for microtesla in self.field_microtesla:
            count = round(microtesla / MICROTESLA_PER_GAUSS * COUNTS_PER_GAUSS[range_code])
            counts.append(max(-32768, min(32767, count)))
        self._store(counts)
        if self.registers[STATUS_REG] & ZYXDA:
            self.registers[STATUS_REG] |= OVERRUN
        self.registers[STATUS_REG] |= DATA_AVAILABLE

    def _advance(self):
        """Land every sample that has fallen due since the last access."""
        if self.stalled:
            return
        now = _now_ms()
        if self._in_flight_ms is not None and now >= self._in_flight_ms:
            self._take_sample(self._in_flight_range_code)
            self._in_flight_ms = None
        while self._next_sample_ms is not None and now >= self._next_sample_ms:
            snapshot = self._next_sample_range_code
            self._next_sample_range_code = None
            self._take_sample(self._range_code() if snapshot is None else snapshot)
            self._next_sample_ms += self._period_ms()

    def _write_range(self, value: int):
        if value & REBOOT_AND_SOFT_RESET:
            raise AssertionError("the model has no reboot or soft reset")
        if self._next_sample_range_code is None and self._conversion_under_way(_now_ms()):
            self._next_sample_range_code = self._range_code()
        self.registers[CTRL_REG2] = value

    def _write_mode(self, value: int):
        new_mode = value & MODE_BITS
        if new_mode == SINGLE_CONVERSION:
            raise AssertionError("the model has no single-conversion mode")
        old_mode = self.registers[CTRL_REG3] & MODE_BITS
        now = _now_ms()
        if old_mode == CONTINUOUS and new_mode != CONTINUOUS:
            if self._conversion_under_way(now):
                self._in_flight_ms = self._next_sample_ms
                snapshot = self._next_sample_range_code
                self._in_flight_range_code = self._range_code() if snapshot is None else snapshot
            self._next_sample_ms = None
            self._next_sample_range_code = None
        self.registers[CTRL_REG3] = value
        if new_mode == CONTINUOUS and old_mode != CONTINUOUS:
            self._next_sample_ms = now + TURN_ON_MS[self._mode_index()]

    def _addresses(self, register: int, count: int) -> "list[int]":
        first = register & REGISTER_BITS
        if register & AUTO_INCREMENT:
            return [(first + offset) & REGISTER_BITS for offset in range(count)]
        return [first] * count

    def write_registers(self, register: int, data: bytes):
        self._advance()
        for address, value in zip(self._addresses(register, len(data)), data):
            if address == CTRL_REG3:
                self._write_mode(value)
            elif address == CTRL_REG2:
                self._write_range(value)
            elif address in (CTRL_REG1, CTRL_REG4, CTRL_REG5):
                self.registers[address] = value
            else:
                raise AssertionError(f"the model does not cover writes to 0x{address:02x}")
        self.writes.append((register, bytes(data)))

    def read_registers(self, register: int, count: int) -> bytes:
        self._advance()
        addresses = self._addresses(register, count)
        data = bytes(self.registers[address] for address in addresses)
        if OUT_X_H in addresses:
            self.registers[STATUS_REG] &= ~(DATA_AVAILABLE | OVERRUN)
        return data
