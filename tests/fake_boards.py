"""The full Qw/ST bus as wired, as models on a fake bus, for the tests that run every module at once.

`make_boards()` matches the wiring: the PCA9548 on the hub, and one board per multiplexer channel, with the 9-DoF
board's two chips sharing IMU_CHANNEL. Tests take boards away with `without()`, or reach into one model to break it.
"""

from fake_as3935 import FakeAs3935
from fake_as7343 import FakeAs7343
from fake_bme690 import FakeBme690
from fake_ds3231 import FakeDs3231
from fake_i2c import EIO, FakeDevice, FakeMultiplexer
from fake_icp10125 import FakeIcp10125
from fake_lis3mdl import FakeLis3mdl
from fake_lsm6dsox import FakeLsm6dsox
from fake_scd41 import FakeScd41

from miasma.multiplexer import (
    AS3935_CHANNEL,
    AS7343_CHANNEL,
    BME690_CHANNEL,
    DS3231_CHANNEL,
    ICP10125_CHANNEL,
    IMU_CHANNEL,
    PMSA003I_CHANNEL,
    SCD41_CHANNEL,
)
from miasma.sensor_check import PMSA003I_ADDRESS

# The PCA9548, then every sensor behind it in channel order, as the sensor check screen lists them.
SCREEN_ORDER = (
    "PCA9548",
    "ICP-10125",
    "BME690",
    "SCD-41",
    "LSM6DSOX",
    "LIS3MDL",
    "PMSA003I",
    "AS7343",
    "DS3231",
    "AS3935",
)
SENSOR_NAMES = SCREEN_ORDER[1:]
NAMES_WITH_CODE = tuple(name for name in SENSOR_NAMES if name != "PMSA003I")

# The driver module each wrapper imports when it builds its sensor. The ICP-10125 and AS7343 wrappers need none.
DRIVER_MODULES = {
    "BME690": "breakout_bme69x",
    "SCD-41": "breakout_scd41",
    "LSM6DSOX": "lsm6dsox",
    "LIS3MDL": "micropython_lis3mdl",
    "DS3231": "ds3231_gen",
    "AS3935": "DFRobot_AS3935_Lib",
}


def make_boards() -> "dict[str, FakeDevice]":
    """Every board on the bill of materials that sits on the Qw/ST bus, keyed by the name its row shows. The
    PMSA003I needs no model yet, because Miasma only looks for an answer at its address."""
    return {
        "PCA9548": FakeMultiplexer(),
        "ICP-10125": FakeIcp10125(channel=ICP10125_CHANNEL),
        "BME690": FakeBme690(channel=BME690_CHANNEL),
        "SCD-41": FakeScd41(channel=SCD41_CHANNEL),
        "LSM6DSOX": FakeLsm6dsox(channel=IMU_CHANNEL),
        "LIS3MDL": FakeLis3mdl(channel=IMU_CHANNEL),
        "PMSA003I": FakeDevice(PMSA003I_ADDRESS, channel=PMSA003I_CHANNEL),
        "AS7343": FakeAs7343(channel=AS7343_CHANNEL),
        "DS3231": FakeDs3231(channel=DS3231_CHANNEL),
        "AS3935": FakeAs3935(channel=AS3935_CHANNEL),
    }


def without(boards: "dict[str, FakeDevice]", *names: str) -> "dict[str, FakeDevice]":
    return {name: board for name, board in boards.items() if name not in names}


class JammingPmsa003i(FakeDevice):
    """A PMSA003I that can fail one read and leave a wire held, which is what the overnight run of 2026-12-15 looked
    like from the Presto: an EIO from the PMSA003I, then a timeout from every other board.

    Call `jam_on_next_read(holder)` with a model from tests/fake_bus_lines.py. The next read then raises OSError(EIO)
    and adds `holder` to `lines`. Nobody knows which wire the real board held, so the tests try both.
    """

    def __init__(self, lines):
        super().__init__(PMSA003I_ADDRESS, channel=PMSA003I_CHANNEL)
        self.lines = lines
        self._holder = None

    def jam_on_next_read(self, holder):
        self._holder = holder

    def handle_read(self, count: int) -> bytes:
        holder = self._holder
        if holder is not None:
            self._holder = None
            self.lines.boards.append(holder)
            raise OSError(EIO)
        return super().handle_read(count)
