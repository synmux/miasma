"""The PCA9548 I2C multiplexer, and the route from the Presto to each board.

Eight boards sit behind the PCA9548, one per channel. Open a board's channel before you build its driver and before
every access, and keep one channel open at a time, because boards behind two open channels share one bus. A `Route`
does that for one board. The sensor wrappers in `miasma.sensors` take a route and select it before each operation.

The PCA9548 keeps its channel mask across a MicroPython soft reset, so building a `Multiplexer` closes every channel.

A missing multiplexer is not fatal. `Multiplexer.present` is then False, `select()` does nothing, and a board wired
straight to the hub still answers on its route.
"""

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.bus import I2CBus

PCA9548_ADDRESS = const(0x70)
CHANNEL_COUNT = const(8)

# Provisional channel map, in bill-of-materials order. Nobody has wired the multiplexer yet.
# TODO: confirm each channel once the boards are wired, and keep this the only place the numbers live.
BME690_CHANNEL = const(0)
ICP10125_CHANNEL = const(1)
AS7343_CHANNEL = const(2)
SCD41_CHANNEL = const(3)
PMSA003I_CHANNEL = const(4)
DS3231_CHANNEL = const(5)
IMU_CHANNEL = const(6)
AS3935_CHANNEL = const(7)

ALL_CHANNELS_CLOSED = const(0)


class Multiplexer:
    """A PCA9548 at `address` on `i2c`, or a stand-in that does nothing when no multiplexer answers there."""

    def __init__(self, i2c: "I2CBus", address: int = PCA9548_ADDRESS):
        self.i2c = i2c
        self.address = address
        try:
            self._write_mask(ALL_CHANNELS_CLOSED)
        except OSError:
            self.present = False
        else:
            self.present = True

    def _write_mask(self, channel_mask: int):
        self.i2c.writeto(self.address, bytes([channel_mask]))
        read_back = self.i2c.readfrom(self.address, 1)[0]
        if read_back != channel_mask:
            raise OSError(f"PCA9548 at 0x{self.address:02x} reads back 0x{read_back:02x}, not 0x{channel_mask:02x}")

    def select(self, channel: int):
        """Open `channel` and close every other one. Raises OSError if the multiplexer stops answering or fails to
        switch, and ValueError for a channel outside 0 to 7."""
        if not 0 <= channel < CHANNEL_COUNT:
            raise ValueError(f"the PCA9548 has channels 0 to {CHANNEL_COUNT - 1}, not {channel}")
        if self.present:
            self._write_mask(1 << channel)

    def close_all(self):
        """Close every channel, leaving only the boards on the hub reachable."""
        if self.present:
            self._write_mask(ALL_CHANNELS_CLOSED)


class Route:
    """How to reach one board: the bus, plus the multiplexer channel in front of the board if it has one."""

    def __init__(self, i2c: "I2CBus", multiplexer: "Multiplexer | None" = None, channel: "int | None" = None):
        if (multiplexer is None) != (channel is None):
            raise ValueError("a route needs both a multiplexer and a channel, or neither")
        self.i2c = i2c
        self.multiplexer = multiplexer
        self.channel = channel

    def select(self):
        """Make the board reachable. Call it before every access, since another route may have switched channels."""
        if self.multiplexer is not None and self.channel is not None:
            self.multiplexer.select(self.channel)

    def __str__(self) -> str:
        if self.channel is None:
            return "the hub"
        return f"multiplexer channel {self.channel}"
