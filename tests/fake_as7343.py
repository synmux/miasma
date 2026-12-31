"""A register-level model of the AS7343: its register banks, power states, auto-SMUX measurement, and data latch.

The model fails the test when the wrapper breaks one of the datasheet's rules:

- Registers 0x80 and above answer only while CFG0's REG_BANK bit is clear, and the ID register only while it is set.
  The model drops writes to, and returns 0 from, whichever bank is not selected.
- The measurement configuration may change only while PON is set and SP_EN is clear.
- Auto-SMUX setting 1 is reserved.

AVALID rises once every auto-SMUX cycle has had its integration time plus `cycle_overhead_ms`, and clearing SP_EN or
PON drops it. Reading ASTATUS latches the finished measurement into the data registers. Before then, they hold
whatever the last latch left, which starts as zeros.
"""

import time

from fake_i2c import FakeDevice

AS7343_ADDRESS = 0x39
PART_ID = 0x81

ID = 0x5A
ENABLE = 0x80
ATIME = 0x81
STATUS2 = 0x90
ASTATUS = 0x94
DATA = 0x95
CFG0 = 0xBF
CFG1 = 0xC6
LED = 0xCD
ASTEP = 0xD4
CFG20 = 0xD6

PON = 0x01
SP_EN = 0x02
WEN = 0x08
REG_BANK = 0x10
AVALID = 0x40
LED_ACT = 0x80
ASAT = 0x80

CYCLE_CHANNELS = (("FZ", "FY", "FXL", "NIR"), ("F2", "F3", "F4", "F6"), ("F1", "F7", "F8", "F5"))
AUTO_SMUX_CYCLES = {0: 1, 2: 2, 3: 3}
CONFIGURATION_REGISTERS = (ATIME, CFG1, ASTEP, ASTEP + 1, CFG20)
FIRST_BANK_ONE_REGISTER = 0x20


class FakeAs7343(FakeDevice):
    def __init__(self, channel: "int | None" = None, part_id: int = PART_ID):
        super().__init__(AS7343_ADDRESS, channel)
        self.part_id = part_id
        self.registers[CFG1] = 9
        self.registers[ASTEP] = 999 & 0xFF
        self.registers[ASTEP + 1] = 999 >> 8
        self.registers[LED] = 0x04
        names = [name for cycle in CYCLE_CHANNELS for name in cycle]
        self.raw_counts = {name: 1000 + 100 * index for index, name in enumerate(names)}
        self.visible_counts = 2500
        self.analog_saturation = False
        self.flags_digital_saturation = True
        self.clips_below_full_scale_by = 0
        self.cycle_overhead_ms = 3
        self.stuck = False
        self.measurement_started_ms = None
        self.measurement_configurations = []

    @property
    def asleep(self) -> bool:
        return not self.registers[ENABLE] & PON

    @property
    def led_on(self) -> bool:
        return bool(self.registers[LED] & LED_ACT)

    @property
    def bank_one_selected(self) -> bool:
        return bool(self.registers[CFG0] & REG_BANK)

    def configuration(self) -> "dict[str, int]":
        return {
            "gain_code": self.registers[CFG1] & 0x1F,
            "atime": self.registers[ATIME],
            "astep": self.registers[ASTEP] | (self.registers[ASTEP + 1] << 8),
            "auto_smux": (self.registers[CFG20] >> 5) & 0x03,
        }

    def _accessible(self, register: int) -> bool:
        if register == CFG0:
            return True
        if register >= ENABLE:
            return not self.bank_one_selected
        return register >= FIRST_BANK_ONE_REGISTER and self.bank_one_selected

    def _measuring(self) -> bool:
        return self.registers[ENABLE] & (PON | SP_EN) == PON | SP_EN

    def _measurement_duration_ms(self, configuration: "dict[str, int]") -> float:
        integration_time_ms = (configuration["atime"] + 1) * (configuration["astep"] + 1) * 2.78 / 1000
        return AUTO_SMUX_CYCLES[configuration["auto_smux"]] * (integration_time_ms + self.cycle_overhead_ms)

    def _measurement_finished(self) -> bool:
        if self.measurement_started_ms is None or self.stuck:
            return False
        elapsed_ms = time.ticks_diff(time.ticks_ms(), self.measurement_started_ms)
        return elapsed_ms >= self._measurement_duration_ms(self.measurement_configurations[-1])

    def _write_enable(self, value: int):
        was_measuring = self._measuring()
        self.registers[ENABLE] = value
        if self._measuring() and not was_measuring:
            configuration = self.configuration()
            if configuration["auto_smux"] not in AUTO_SMUX_CYCLES:
                raise AssertionError("auto-SMUX setting 1 is reserved")
            if configuration["atime"] == 0 and configuration["astep"] == 0:
                raise AssertionError("ATIME and ASTEP must not both be 0")
            self.measurement_configurations.append(configuration)
            self.measurement_started_ms = time.ticks_ms()
        elif not self._measuring():
            self.measurement_started_ms = None

    def write_registers(self, register: int, data: bytes):
        for offset, value in enumerate(data):
            address = (register + offset) & 0xFF
            if not self._accessible(address):
                continue
            if address == ENABLE:
                self._write_enable(value)
                continue
            if address in CONFIGURATION_REGISTERS:
                if self.asleep:
                    raise AssertionError(f"configuration register 0x{address:02x} written before PON")
                if self._measuring():
                    raise AssertionError(f"configuration register 0x{address:02x} written while SP_EN is set")
            self.registers[address] = value
        self.writes.append((register, bytes(data)))

    def _latch(self):
        if not self._measurement_finished():
            return
        configuration = self.measurement_configurations[-1]
        full_scale = min((configuration["atime"] + 1) * (configuration["astep"] + 1), 65535)
        highest_count = full_scale - self.clips_below_full_scale_by
        clipped = False
        for cycle_index in range(AUTO_SMUX_CYCLES[configuration["auto_smux"]]):
            counts = [self.raw_counts[name] for name in CYCLE_CHANNELS[cycle_index]]
            counts += [self.visible_counts, self.visible_counts]
            for position, count in enumerate(counts):
                clipped = clipped or count > highest_count
                value = min(count, highest_count)
                address = DATA + 2 * (6 * cycle_index + position)
                self.registers[address] = value & 0xFF
                self.registers[address + 1] = value >> 8
        saturated = self.analog_saturation or (clipped and self.flags_digital_saturation)
        self.registers[ASTATUS] = configuration["gain_code"] | (ASAT if saturated else 0)

    def read_registers(self, register: int, count: int) -> bytes:
        values = bytearray()
        for offset in range(count):
            address = (register + offset) & 0xFF
            if not self._accessible(address):
                values.append(0)
            elif address == ID:
                values.append(self.part_id)
            elif address == STATUS2:
                values.append(AVALID if self._measurement_finished() else 0)
            else:
                if address == ASTATUS:
                    self._latch()
                values.append(self.registers[address])
        return bytes(values)
