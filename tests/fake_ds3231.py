"""A register-level model of the DS3231 real-time clock, for Peter Hinch's driver and the wrapper to talk to.

The model follows the datasheet:

- The registers run from 0x00 to 0x12, and a multibyte access wraps from 0x12 back to 0x00.
- The status register starts with OSF and EN32kHz set, as at power-on. OSF stays set until written to 0, and with
  `oscillator_stopped` it never clears, like a chip whose crystal has failed. A1F and A2F only take writes of 0.
- The temperature registers are read-only, and `set_temperature()` stands in for a conversion.

The clock does not tick, so a test reads back exactly what it wrote.
"""

from fake_i2c import FakeDevice

DS3231_ADDRESS = 0x68

SECONDS = 0x00
HOURS = 0x02
WEEKDAY = 0x03
MONTH = 0x05
CONTROL = 0x0E
STATUS = 0x0F
TEMPERATURE_HIGH = 0x11
TEMPERATURE_LOW = 0x12
LAST_REGISTER = 0x12

OSCILLATOR_STOP_FLAG = 0x80
ENABLE_32KHZ = 0x08
ALARM_FLAGS = 0x03
CONTROL_POWER_ON = 0x1C


class FakeDs3231(FakeDevice):
    def __init__(self, channel: "int | None" = None):
        super().__init__(DS3231_ADDRESS, channel)
        self.oscillator_stopped = False
        self.registers[STATUS] = OSCILLATOR_STOP_FLAG | ENABLE_32KHZ
        self.registers[CONTROL] = CONTROL_POWER_ON

    def set_temperature(self, celsius: float):
        code = round(celsius * 4) & 0x3FF
        self.registers[TEMPERATURE_HIGH] = code >> 2
        self.registers[TEMPERATURE_LOW] = (code & 0x03) << 6

    def set_time_registers(self, values: bytes):
        """Put raw values in 0x00 to 0x06, as another tool might have left them."""
        for offset, value in enumerate(values):
            self.registers[SECONDS + offset] = value

    def _write_status(self, value: int):
        stop_flag = self.registers[STATUS] & OSCILLATOR_STOP_FLAG
        if not value & OSCILLATOR_STOP_FLAG and not self.oscillator_stopped:
            stop_flag = 0
        alarm_flags = self.registers[STATUS] & value & ALARM_FLAGS
        self.registers[STATUS] = stop_flag | (value & ENABLE_32KHZ) | alarm_flags

    def write_registers(self, register: int, data: bytes):
        for offset, value in enumerate(data):
            address = (register + offset) % (LAST_REGISTER + 1)
            if address == STATUS:
                self._write_status(value)
            elif address not in (TEMPERATURE_HIGH, TEMPERATURE_LOW):
                self.registers[address] = value
        self.writes.append((register, bytes(data)))

    def read_registers(self, register: int, count: int) -> bytes:
        return bytes(self.registers[(register + offset) % (LAST_REGISTER + 1)] for offset in range(count))
