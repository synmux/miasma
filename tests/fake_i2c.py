"""A register-level fake of the Qw/ST bus, the PCA9548 multiplexer, and the boards on it, for the logic tests.

FakeI2C has the method set of `machine.I2C` that Miasma and the drivers use. A board answers only while it is reachable:
a board on the hub always is, and a board behind the multiplexer is only while the multiplexer has its channel open.
An address nobody answers raises OSError(EIO), as rp2's `machine.I2C` does, and two reachable boards at one address
fail the test, because on the real bus their replies would collide.
"""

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


class FakeI2C:
    """The bus. Pass every board, the multiplexer included, to the constructor."""

    def __init__(self, *devices: FakeDevice):
        self.devices = list(devices)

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
        found = []
        for address in range(FIRST_SCANNED_ADDRESS, LAST_SCANNED_ADDRESS + 1):
            try:
                self.device_at(address)
            except OSError:
                continue
            found.append(address)
        return found

    def writeto(self, address: int, buffer: bytes, stop: bool = True) -> int:
        self.device_at(address).handle_write(bytes(buffer))
        return len(buffer)

    def readfrom(self, address: int, count: int, stop: bool = True) -> bytes:
        return self.device_at(address).handle_read(count)

    def readfrom_into(self, address: int, buffer: "bytearray | memoryview", stop: bool = True):
        target = _byte_view(buffer)
        data = self.readfrom(address, len(target))
        for index, value in enumerate(data):
            target[index] = value

    def writeto_mem(self, address: int, register: int, buffer: bytes, addrsize: int = 8):
        self.device_at(address).write_registers(register, bytes(buffer))

    def readfrom_mem(self, address: int, register: int, count: int, addrsize: int = 8) -> bytes:
        return self.device_at(address).read_registers(register, count)

    def readfrom_mem_into(self, address: int, register: int, buffer: "bytearray | memoryview", addrsize: int = 8):
        target = _byte_view(buffer)
        data = self.readfrom_mem(address, register, len(target))
        for index, value in enumerate(data):
            target[index] = value
