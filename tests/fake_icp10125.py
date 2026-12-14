"""A model of the ICP-10125 for the fake `breakout_icp10125` driver: one measurement per command, then idle."""

from fake_i2c import FakeDevice

ICP10125_ADDRESS = 0x63
LOW_POWER = 0x609C
NORMAL = 0x6825
LOW_NOISE = 0x70DF
ULTRA_LOW_NOISE = 0x7866


class FakeIcp10125(FakeDevice):
    def __init__(self, channel: "int | None" = None):
        super().__init__(ICP10125_ADDRESS, channel)
        self.temperature_celsius = 22.25
        self.pressure_pa = 100_812.5
        self.corrupt_next_reading = False
        self.commands = []

    def measure(self, command: int) -> "tuple[float, float, bool]":
        """Return temperature, pressure, and whether every CRC in the reply matched."""
        self.commands.append(command)
        if self.corrupt_next_reading:
            self.corrupt_next_reading = False
            return 0.0, 0.0, False
        return self.temperature_celsius, self.pressure_pa, True
