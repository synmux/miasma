"""The PCA9548 I2C multiplexer, and the route from the Presto to each board.

Eight boards sit behind the PCA9548, one per channel. Open a board's channel before you build its driver and before
every access, and keep one channel open at a time, because boards behind two open channels share one bus. A `Route`
does that for one board. The sensor wrappers in `miasma.sensors` take a route and select it before each operation.

The PCA9548 keeps its channel mask across a MicroPython soft reset, so building a `Multiplexer` closes every channel.

A missing multiplexer is not fatal. `Multiplexer.present` is then False, and a board wired straight to the Presto's
Qw/ST port in its place still answers on its route. Each `select()` looks for the multiplexer again, so one that a
stuck bus hid at start-up, or that is plugged in later, comes back by itself.

Give the multiplexer a `miasma.bus.BusGuard` and every `select()` first checks that no board holds SDA or SCL low,
and clears the bus if one does. After a transfer to the PCA9548 times out, or fails and leaves a wire low, it clears
the bus and tries the mask once more. A route behind the multiplexer shares that guard, and a route on the Presto's
Qw/ST port takes its own. `miasma.bus` explains why a transfer must never start on a stuck bus.
"""

import errno

from micropython import const

from miasma.bus import BusError, line_levels_text

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.bus import BusGuard, I2CBus

PCA9548_ADDRESS = const(0x70)
CHANNEL_COUNT = const(8)

# The channel map, as wired. A scan of each channel on 2026-12-14 found each board where this says. This is the only
# place the numbers live, so change them here when the wiring changes.
ICP10125_CHANNEL = const(0)
BME690_CHANNEL = const(1)
SCD41_CHANNEL = const(2)
IMU_CHANNEL = const(3)
PMSA003I_CHANNEL = const(4)
AS7343_CHANNEL = const(5)
DS3231_CHANNEL = const(6)
AS3935_CHANNEL = const(7)

ALL_CHANNELS_CLOSED = const(0)


class MultiplexerError(BusError):
    """A transfer to the PCA9548 failed, or its mask did not read back. `errno` holds the bus's error number, or EIO
    for a mask that did not read back, and the message names the step that failed."""


class Multiplexer:
    """A PCA9548 at `address` on `i2c`, or a stand-in that opens no channel while no multiplexer answers there.

    `guard` is the bus's BusGuard, or None to run without one, as some tests and `just set-clock` do.

    `present` is True once the multiplexer has answered. While it is False, `probe_error` holds the error from the
    last attempt to find it, which tells a multiplexer that is not there (EIO) from a bus that is stuck.
    """

    def __init__(self, i2c: "I2CBus", address: int = PCA9548_ADDRESS, guard: "BusGuard | None" = None):
        self.i2c = i2c
        self.address = address
        self.guard = guard
        self.present = False
        self.probe_error: "OSError | None" = None
        try:
            self._set_mask(ALL_CHANNELS_CLOSED)
        except OSError as error:
            self.probe_error = error
        else:
            self.present = True

    def _write_mask(self, channel_mask: int):
        """Write the mask and read it back, once. Raises MultiplexerError.

        The PCA9548 joins a channel to the bus at the STOP that ends the write, so the read-back is the first transfer
        that the boards behind it see. With a guard, the wires are read between the two, and a failed read-back gives
        their levels, which tell a board that already held a wire when its channel opened from one that took it during
        the read-back.
        """
        step = "writing"
        levels_after_write = ""
        guard = self.guard
        try:
            self.i2c.writeto(self.address, bytes([channel_mask]))
            if guard is not None:
                sda_level, scl_level = guard.lines()
                levels_after_write = f", with {line_levels_text(sda_level, scl_level)} after the write"
            step = "reading back"
            read_back = self.i2c.readfrom(self.address, 1)[0]
        except OSError as error:
            error_number = error.errno
            raise MultiplexerError(
                error_number if isinstance(error_number, int) else errno.EIO,
                f"PCA9548 at 0x{self.address:02x} failed while {step} mask 0x{channel_mask:02x}"
                f"{levels_after_write}: {error}",
            ) from None
        if read_back != channel_mask:
            raise MultiplexerError(
                errno.EIO, f"PCA9548 at 0x{self.address:02x} reads back 0x{read_back:02x}, not 0x{channel_mask:02x}"
            )

    def _set_mask(self, channel_mask: int):
        """Check the bus's wires, then write the mask. After a timeout, or a failure that leaves a wire low, clear the
        bus and try once more.

        Raises BusStuckError if a board holds a wire low, and MultiplexerError if the PCA9548 does not take the mask.
        """
        guard = self.guard
        if guard is not None:
            guard.ensure_idle()
        try:
            self._write_mask(channel_mask)
        except MultiplexerError as error:
            # A timeout means the bus stuck after the wires were checked, and the clear also starts the I2C controller
            # again. A wire left low after any other failure means a board took it during the transfer. The PMSA003I
            # took SDA while the mask that opened its channel read back, five times in the soak tests of 2026-12-15 and
            # 2026-12-16. An EIO that leaves both wires high is a multiplexer that did not answer, and another try only
            # repeats it.
            if guard is None or (error.errno != errno.ETIMEDOUT and guard.idle()):
                raise
            guard.recover(f"after a failed transfer to the PCA9548 ({error})")
            self._write_mask(channel_mask)

    def select(self, channel: int):
        """Open `channel` and close every other one.

        Raises ValueError for a channel outside 0 to 7. Raises OSError if a board holds the bus, if a multiplexer
        that answered before stops answering or fails to switch, or if the transfer times out or fails and leaves a
        wire low. Returns without opening anything while no multiplexer answers at all, so that a board wired straight
        to the Presto's Qw/ST port can still be reached.
        """
        if not 0 <= channel < CHANNEL_COUNT:
            raise ValueError(f"the PCA9548 has channels 0 to {CHANNEL_COUNT - 1}, not {channel}")
        if self.present:
            self._set_mask(1 << channel)
            return
        try:
            self._set_mask(1 << channel)
        except OSError as error:
            self.probe_error = error
            # A stuck bus, a timeout, and a failure that leaves a wire low all say the bus itself is in trouble, and no
            # driver may start a transfer on such a bus. Any other failure means the multiplexer is still missing.
            guard = self.guard
            if (
                not isinstance(error, MultiplexerError)
                or error.errno == errno.ETIMEDOUT
                or (guard is not None and not guard.idle())
            ):
                raise
            return
        self.present = True
        self.probe_error = None

    def close_all(self):
        """Close every channel, leaving only the boards on the Presto's Qw/ST port reachable."""
        if self.present:
            self._set_mask(ALL_CHANNELS_CLOSED)


class Route:
    """How to reach one board: the bus, plus the multiplexer channel in front of the board if it has one.

    A route behind the multiplexer uses the multiplexer's guard. Pass `guard` only for a board on the Presto's Qw/ST
    port, ahead of the multiplexer.
    """

    def __init__(
        self,
        i2c: "I2CBus",
        multiplexer: "Multiplexer | None" = None,
        channel: "int | None" = None,
        guard: "BusGuard | None" = None,
    ):
        if (multiplexer is None) != (channel is None):
            raise ValueError("a route needs both a multiplexer and a channel, or neither")
        if multiplexer is not None and guard is not None:
            raise ValueError("a route behind a multiplexer uses the multiplexer's guard, so pass no guard of its own")
        self.i2c = i2c
        self.multiplexer = multiplexer
        self.channel = channel
        self.guard = guard if multiplexer is None else multiplexer.guard

    def select(self):
        """Make the board reachable, after checking that no board holds the bus. Call it before every access, since
        another route may have switched channels. Raises OSError if the bus is stuck or the multiplexer fails."""
        if self.multiplexer is not None and self.channel is not None:
            self.multiplexer.select(self.channel)
        elif self.guard is not None:
            self.guard.ensure_idle()

    def announce_untimed(self, sensor_name: str, action: str):
        """Tell the guard that an operation is about to start in a driver with no timeout, so that the serial console
        names it before it can hang."""
        if self.guard is not None:
            self.guard.announce_untimed(sensor_name, action, self)

    def note(self, sensor_name: str, action: str, error: "Exception | None" = None):
        """Tell the guard which operation just ran on this route, and the error it raised if it failed, so that a
        report of a stuck bus can name the last operation."""
        if self.guard is not None:
            self.guard.note_operation(sensor_name, action, self, error)

    def __str__(self) -> str:
        if self.channel is None:
            return "the Presto's Qw/ST port"
        return f"multiplexer channel {self.channel}"
