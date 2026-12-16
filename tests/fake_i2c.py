"""A register-level fake of the Qw/ST bus, the PCA9548 multiplexer, and the boards on it, for the logic tests.

FakeI2C has the method set of `machine.I2C` that Miasma and the drivers use. A board answers only while it is reachable:
a board on the Presto's Qw/ST port always is, and a board behind the multiplexer is only while the multiplexer has its
channel open. An address nobody answers raises OSError(EIO), as rp2's `machine.I2C` does, and two reachable boards at
one address fail the test, because on the real bus their replies would collide.

Give the bus a fake_bus_lines.BusLines to model its two wires. While a board holds one low, every `machine.I2C`
method raises OSError(ETIMEDOUT), as rp2's does after its 50 ms timeout. Pimoroni's C drivers have no timeout, so on
the Presto they would never return, and `device_for_firmware_driver()` raises FirmwareDriverHangError in their place.
A wire that a board takes during a read is different: CollidingReadBackMultiplexer models that.
"""

import errno

import uctypes

EIO = 5
FIRST_SCANNED_ADDRESS = 0x08
LAST_SCANNED_ADDRESS = 0x77


def _byte_view(buffer: "bytearray | memoryview") -> bytearray:
    """Return a bytearray over `buffer`'s memory, so that a read fills it byte by byte, as rp2's `machine.I2C` does.

    The drivers read into typed buffers too. micropython-lib's lsm6dsox reads into a memoryview of an array('h'),
    whose len() counts three 2-byte items, not six bytes, so writing to it by index would put one byte in each item.
    """
    return uctypes.bytearray_at(uctypes.addressof(buffer), len(bytes(buffer)))


class FakeDevice:
    """A board with a 256-byte register file. Register writes and reads auto-increment, as on most sensor chips.

    Subclasses override `handle_write` and `handle_read` for chips that speak in commands instead of registers.
    """

    def __init__(self, address: int, channel: "int | None" = None):
        self.address = address
        self.channel = channel
        self.registers = bytearray(256)
        self.register_pointer = 0
        self.writes = []

    def write_registers(self, register: int, data: bytes):
        for offset, value in enumerate(data):
            self.registers[(register + offset) & 0xFF] = value
        self.writes.append((register, bytes(data)))

    def read_registers(self, register: int, count: int) -> bytes:
        return bytes(self.registers[(register + offset) & 0xFF] for offset in range(count))

    def handle_write(self, data: bytes):
        """A plain write: the first byte sets the register pointer, and any further bytes are written from there."""
        self.register_pointer = data[0]
        if len(data) > 1:
            self.write_registers(data[0], data[1:])

    def handle_read(self, count: int) -> bytes:
        """A plain read: the bytes from the register pointer onwards."""
        return self.read_registers(self.register_pointer, count)


class FakeMultiplexer(FakeDevice):
    """The PCA9548: one control byte, whose bits open channels 0 to 7."""

    def __init__(self, address: int = 0x70):
        super().__init__(address)
        self.channel_mask = 0
        self.mask_writes = []

    def handle_write(self, data: bytes):
        self.channel_mask = data[-1]
        self.mask_writes.append(data[-1])

    def handle_read(self, count: int) -> bytes:
        return bytes([self.channel_mask]) * count


class CollidingReadBackMultiplexer(FakeMultiplexer):
    """A PCA9548 with a board behind it that takes SDA while the mask that opens its channel reads back. The PMSA003I on
    channel 4 did this five times in the soak tests of 2026-12-15 and 2026-12-16, and two clock pulses freed it each
    time.

    While `opened_mask` is set, each of the next `collisions` reads raises OSError(EIO) and puts a board from
    `make_holder()` on `lines`, a fake_bus_lines.BusLines, to hold SDA afterwards. The pico-sdk's blocking read returns
    as soon as a transfer aborts, without waiting for a STOP, so `machine.I2C` reports EIO there. The ETIMEDOUT that
    FakeI2C raises is for a wire that is already low when a transfer starts.
    """

    def __init__(self, lines, make_holder, opened_mask: int, collisions: int = 1):
        super().__init__()
        self.lines = lines
        self.make_holder = make_holder
        self.opened_mask = opened_mask
        self.collisions = collisions

    def handle_read(self, count: int) -> bytes:
        if self.collisions > 0 and self.channel_mask == self.opened_mask:
            self.collisions -= 1
            self.lines.boards.append(self.make_holder())
            raise OSError(EIO)
        return super().handle_read(count)


class FirmwareDriverHangError(Exception):
    """A Pimoroni C driver touched a stuck bus. On the Presto it would wait for ever, because pimoroni-pico v1.29.0's
    `common/pimoroni_i2c.cpp` calls the pico-sdk's `i2c_write_blocking` and `i2c_read_blocking`, which have no
    timeout. No wrapper catches this, so it fails the test."""


class FakeI2C:
    """The bus. Pass every board, the multiplexer included, to the constructor, and `lines` to model the wires."""

    def __init__(self, *devices: FakeDevice, lines=None):
        self.devices = list(devices)
        self.lines = lines

    def _wires_are_stuck(self) -> bool:
        lines = self.lines
        if lines is None:
            return False
        if not lines.pins_on_i2c:
            raise AssertionError("a transfer started while the bus pins were GPIOs, before the bus was reopened")
        return not lines.idle()

    def _wait_for_the_wires(self):
        """What every `machine.I2C` transfer does first: time out if a board holds a wire low."""
        if self._wires_are_stuck():
            raise OSError(errno.ETIMEDOUT)

    def device_for_firmware_driver(self, address: int) -> FakeDevice:
        """The board that a Pimoroni C driver reaches at `address`. The fake firmware drivers call this."""
        if self._wires_are_stuck():
            raise FirmwareDriverHangError(f"a firmware driver reached for 0x{address:02x} on a stuck bus")
        return self.device_at(address)

    def _multiplexer(self) -> "FakeMultiplexer | None":
        for device in self.devices:
            if isinstance(device, FakeMultiplexer):
                return device
        return None

    def _reachable(self, device: FakeDevice) -> bool:
        if device.channel is None:
            return True
        multiplexer = self._multiplexer()
        return multiplexer is not None and bool(multiplexer.channel_mask & (1 << device.channel))

    def device_at(self, address: int) -> FakeDevice:
        answering = [device for device in self.devices if device.address == address and self._reachable(device)]
        if not answering:
            raise OSError(EIO)
        if len(answering) > 1:
            raise AssertionError(f"two boards answer at 0x{address:02x} at once")
        return answering[0]

    def scan(self) -> "list[int]":
        self._wait_for_the_wires()
        found = []
        for address in range(FIRST_SCANNED_ADDRESS, LAST_SCANNED_ADDRESS + 1):
            try:
                self.device_at(address)
            except OSError:
                continue
            found.append(address)
        return found

    def writeto(self, address: int, buffer: bytes, stop: bool = True) -> int:
        self._wait_for_the_wires()
        self.device_at(address).handle_write(bytes(buffer))
        return len(buffer)

    def readfrom(self, address: int, count: int, stop: bool = True) -> bytes:
        self._wait_for_the_wires()
        return self.device_at(address).handle_read(count)

    def readfrom_into(self, address: int, buffer: "bytearray | memoryview", stop: bool = True):
        target = _byte_view(buffer)
        data = self.readfrom(address, len(target))
        for index, value in enumerate(data):
            target[index] = value

    def writeto_mem(self, address: int, register: int, buffer: bytes, addrsize: int = 8):
        self._wait_for_the_wires()
        self.device_at(address).write_registers(register, bytes(buffer))

    def readfrom_mem(self, address: int, register: int, count: int, addrsize: int = 8) -> bytes:
        self._wait_for_the_wires()
        return self.device_at(address).read_registers(register, count)

    def readfrom_mem_into(self, address: int, register: int, buffer: "bytearray | memoryview", addrsize: int = 8):
        target = _byte_view(buffer)
        data = self.readfrom_mem(address, register, len(target))
        for index, value in enumerate(data):
            target[index] = value
