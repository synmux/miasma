"""The firmware's microSD card driver, with a limit on everything that a failing card can keep it waiting for.

The firmware's frozen `sdcard` driver trusts the card. After each block that it writes it waits for the card to stop
being busy, with no limit, so a card that stays busy hangs Miasma until the watchdog resets the chip. When the card
refuses a block, it drops the block without a word. It sends no checksum and looks at none. Starting a card can hold the
caller for more than five seconds, and a card that was left in the middle of a read can refuse ten starts in a row.
GuardedSDCard keeps that driver's commands and replaces those five parts:

- Once a card has kept one job waiting for WAIT_LIMIT_MS, the job ends with an OSError. A job is whatever the loop
  does with the card in one go, such as a flush of the log. All its long waits count together, because a card that
  takes 200 ms for each of ten blocks holds the loop as long as one that is stuck for two seconds. The first
  _ORDINARY_WAIT_MS of each wait don't count once it is over. Every card has such waits, and a job that reads hundreds
  of blocks would otherwise lose a card that has nothing wrong with it.
- So does a job with a block that the card refuses.
- Each block carries its checksum both ways. A bad contact can then damage a file only by making its write fail. A card
  that a reset caught inside a block waits for the rest of it, and takes the next start's commands for that. The checksum
  makes it throw such a block away and keep the old one, where it would otherwise write the commands into the file.
- `start()` is a generator, so that the live readout's loop can start a card in short steps between its other work.
- It first ends whatever the card was in the middle of. A card that a reset, or the limit above, left inside a block
  that it was sending goes on with that block when it is next selected, and takes the commands of the next start for
  nothing until the block is out.

One failure is enough. The file system writes again when a file closes after a failed write, and when the garbage
collector finds a file that never closed, and each of those would wait for the card as long as the first. So after a
failure GuardedSDCard raises at once, without touching the card, and keeps the reason in `failure`. Whoever mounted the
card then takes it off, and tries it again with a new GuardedSDCard.

The limits come from the SD Physical Layer Simplified Specification, version 3.01. Section 4.6.2.2 lets a card stay
busy for 250 ms after a block, or 500 ms on some, and strongly recommends that the host waits for more than 500 ms. It
says nothing of several slow blocks in a row, so giving up a card for those is Miasma's own choice.
Section 4.2.3 gives a card one second to start, and has the host repeat the question for at least that long. Section 4.5
defines the checksum, and section 7.2.2 the command that makes a card in SPI mode look at it.
"""

import time
from array import array

from micropython import const
from sdcard import SDCard

from miasma.boot_link import feed

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from machine import SPI, Pin

WAIT_LIMIT_MS = const(600)
READY_LIMIT_MS = const(1_500)
READY_POLL_MS = const(50)

# A card starts at 400 kHz or less. The fast rate is the firmware driver's own default.
_START_BAUDRATE = const(100_000)
_FAST_BAUDRATE = const(1_320_000)
_RESET_TRIES = const(5)

# The bits of a card's first answer, R1, and of the byte that answers a block.
_IDLE = const(0x01)
_ILLEGAL_COMMAND = const(0x04)
_DATA_ANSWER_MASK = const(0x1F)
_DATA_ACCEPTED = const(0x05)
# CMD8's argument: 2.7 V to 3.6 V, and a pattern that the card sends back. ACMD41's says that the host takes
# high-capacity cards, which is also the bit that says in the card's OCR register that it is one.
_VOLTAGE_CHECK = const(0x01AA)
_HIGH_CAPACITY_HOST = const(0x4000_0000)
_HIGH_CAPACITY_CARD = const(0x40)
_BLOCK_BYTES = const(512)
_BLOCK_TOKEN = const(0xFE)
# This much of each wait is part of the transfer, and no sign of a slow card. The second Presto's card took 3 or 4 ms to
# find a block on 2027-01-01, and 7 ms at most.
_ORDINARY_WAIT_MS = const(10)
# A card has this long to send a block that it was asked for.
_BLOCK_LIMIT_MS = const(100)


def _checksum_steps() -> "array[int]":
    """What each value of the checksum's upper byte does to the rest: CRC-16 with the polynomial 0x1021."""
    steps = array("H", bytes(512))
    for upper_byte in range(256):
        step = upper_byte << 8
        for _ in range(8):
            step = step << 1 ^ 0x1021 if step & 0x8000 else step << 1
            step &= 0xFFFF
        steps[upper_byte] = step
    return steps


_CHECKSUM_STEPS = _checksum_steps()


def checksum_in_bytecode(block: "bytes | bytearray | memoryview", length: int, steps: "array[int]") -> int:
    """The checksum of the first `length` bytes. It takes the Presto 2.8 ms for a block, out of 10.5 ms to read one."""
    checksum = 0
    for index in range(length):
        checksum = (checksum & 0xFF) << 8 ^ steps[checksum >> 8 ^ block[index]]
    return checksum


_checksum_of: "Callable[..., int]" = checksum_in_bytecode
try:
    from miasma.native_checksum import checksum_in_machine_code

    _checksum_of = checksum_in_machine_code
except SyntaxError:
    # This MicroPython compiles nothing to machine code. The Presto's does.
    pass


def block_checksum(block: "bytes | bytearray | memoryview") -> int:
    """The checksum that follows a block on the wires."""
    return _checksum_of(block, len(block), _CHECKSUM_STEPS)


class GuardedSDCard(SDCard):
    """A microSD card on `spi` with `cs` as its chip select. Step through `start()` before anything else."""

    def __init__(self, spi: "SPI", cs: "Pin"):
        # Why the card failed, or None while it works.
        self.failure: "str | None" = None
        # Whether the card looks at the checksums. None does before it has started.
        self._checks = False
        self._checksum = bytearray(2)
        # How long the card has kept the present job waiting beyond what is ordinary, and at how many blocks.
        self._waited_ms = 0
        self._long_waits = 0
        super().__init__(spi, cs)

    def init_card(self, baudrate: int) -> None:
        """Nothing. The firmware driver's constructor calls this to start the card, and `start()` does that here."""

    def start_job(self) -> None:
        """Say that what follows is a new job, with all of WAIT_LIMIT_MS for its waits."""
        self._waited_ms = 0
        self._long_waits = 0

    def start(self) -> "Generator[int, None, None]":
        """Start the card, as a generator that yields how many ms to wait before its next step. No step lasts longer
        than the two that find an empty slot, about 60 ms each. Raises OSError if the card cannot be started."""
        self.cs.init(self.cs.OUT, value=1)
        self.init_spi(_START_BAUDRATE)
        # A card needs at least 74 clock cycles before its first command.
        self.spi.write(b"\xff" * 16)
        # Only this command stops a read of several blocks. Any other card takes no notice, or calls it illegal.
        self.cmd(12, 0, skip1=True)
        # The rest of a block, its token and its checksum are 515 bytes at most.
        self.cs(0)
        self.spi.write(self.dummybuf)
        self.spi.write(b"\xff" * 16)
        self._release()
        yield 0
        for _ in range(_RESET_TRIES):
            if self.cmd(0, 0) == _IDLE:
                break
        else:
            raise OSError("no SD card")
        yield 0
        answer = self.cmd(8, _VOLTAGE_CHECK, 4)
        if answer not in (_IDLE, _IDLE | _ILLEGAL_COMMAND):
            raise OSError(f"the microSD card answered {answer} to command 8")
        # Only a card of version 2 or later knows CMD8, and only such a card can be a high-capacity one.
        version_2 = answer == _IDLE
        yield from self._wait_until_ready(_HIGH_CAPACITY_HOST if version_2 else 0)
        self.cdv = _BLOCK_BYTES
        if version_2:
            # A negative count keeps the first byte of the answer, which holds the capacity bit. Without an answer that
            # byte would be all ones, and a standard card would pass for a high-capacity one.
            answer = self.cmd(58, 0, -4)
            if answer != 0:
                raise OSError(f"the microSD card answered {answer} to command 58")
            if self.tokenbuf[0] & _HIGH_CAPACITY_CARD:
                # Its commands count in blocks, and not in bytes.
                self.cdv = 1
        self.sectors = self._count_blocks()
        if self.cmd(16, _BLOCK_BYTES) != 0:
            raise OSError("the microSD card does not take blocks of 512 bytes")
        # Only now, because some cards send no good checksum with the short block that describes them. A card that does
        # not know this command works as it did with the firmware's driver.
        answer = self.cmd(59, 1)
        if answer not in (0, _ILLEGAL_COMMAND):
            raise OSError(f"the microSD card answered {answer} to command 59")
        self._checks = answer == 0
        self.init_spi(_FAST_BAUDRATE)
        # The mount comes next, and shall not pay for the wait for the card's description.
        self.start_job()

    def _wait_until_ready(self, argument: int) -> "Generator[int, None, None]":
        began_ms = time.ticks_ms()
        while True:
            self.cmd(55, 0)
            if self.cmd(41, argument) == 0:
                return
            if time.ticks_diff(time.ticks_ms(), began_ms) >= READY_LIMIT_MS:
                raise OSError(f"the microSD card was still starting after {READY_LIMIT_MS} ms")
            yield READY_POLL_MS

    def _count_blocks(self) -> int:
        """Work out how many blocks the card has from its CSD register, whose two layouts section 5.3 describes."""
        if self.cmd(9, 0, 0, False) != 0:
            raise OSError("the microSD card did not describe itself")
        register = bytearray(16)
        self.readinto(register)
        layout = register[0] >> 6
        if layout == 1:
            return ((register[7] << 16 | register[8] << 8 | register[9]) + 1) * 1024
        if layout != 0:
            raise OSError(f"the microSD card described itself in an unknown layout, {layout}")
        size = (register[6] & 0x03) << 10 | register[7] << 2 | register[8] >> 6
        size_multiplier = (register[9] & 0x03) << 1 | register[10] >> 7
        block_length_bits = register[5] & 0x0F
        return ((size + 1) << (size_multiplier + 2) << block_length_bits) // _BLOCK_BYTES

    def readblocks(self, block_num: int, buf) -> None:
        self._use(super().readblocks, block_num, buf)

    def writeblocks(self, block_num: int, buf) -> None:
        self._use(super().writeblocks, block_num, buf)

    def _use(self, transfer: "Callable[[int, bytearray], object]", block_number: int, buffer) -> None:
        """Run one transfer, unless the card has failed before, and remember the first failure."""
        if self.failure is not None:
            raise OSError(f"the microSD card has failed: {self.failure}")
        try:
            transfer(block_number, buffer)
        except OSError as error:
            self.failure = str(error)
            raise
        # A card that is slow but within the limits can take seconds over one file.
        feed()

    def readinto(self, buf) -> None:
        """Receive one block. The firmware driver's `readblocks()` calls this."""
        self.cs(0)
        began_ms = time.ticks_ms()
        while True:
            self.spi.readinto(self.tokenbuf, 0xFF)
            waited_ms = time.ticks_diff(time.ticks_ms(), began_ms)
            if self.tokenbuf[0] == _BLOCK_TOKEN:
                break
            self._check_wait(waited_ms)
            if waited_ms > _BLOCK_LIMIT_MS:
                self._release()
                raise OSError("the microSD card did not send a block")
            time.sleep_ms(1)
        self._count_wait(waited_ms)
        self.spi.readinto(buf, 0xFF)
        self.spi.readinto(self._checksum, 0xFF)
        self._release()
        if self._checks and block_checksum(buf) != self._checksum[0] << 8 | self._checksum[1]:
            raise OSError("a block from the microSD card arrived damaged")

    def write(self, token: int, buf) -> None:
        """Send one block behind `token`. The firmware driver's `writeblocks()` calls this."""
        checksum = block_checksum(buf)
        self._checksum[0] = checksum >> 8
        self._checksum[1] = checksum & 0xFF
        self.cs(0)
        self.spi.read(1, token)
        self.spi.write(buf)
        self.spi.write(self._checksum)
        self.spi.readinto(self.tokenbuf, 0xFF)
        answer = self.tokenbuf[0] & _DATA_ANSWER_MASK
        if answer != _DATA_ACCEPTED:
            self._release()
            raise OSError(f"the microSD card refused a block, with answer {answer:#x}")
        self._wait_while_busy()

    def write_token(self, token: int) -> None:
        """End a write of several blocks. The firmware driver's `writeblocks()` calls this."""
        self.cs(0)
        self.spi.read(1, token)
        self.spi.write(b"\xff")
        self._wait_while_busy()

    def _wait_while_busy(self) -> None:
        """Wait until the card lets go of the data line, which it holds low while it is busy, and deselect it."""
        began_ms = time.ticks_ms()
        while True:
            self.spi.readinto(self.tokenbuf, 0xFF)
            if self.tokenbuf[0] != 0:
                self._count_wait(time.ticks_diff(time.ticks_ms(), began_ms))
                self._release()
                return
            self._check_wait(time.ticks_diff(time.ticks_ms(), began_ms))

    def _count_wait(self, wait_ms: int) -> None:
        """Add a wait that is over to the present job's."""
        if wait_ms > _ORDINARY_WAIT_MS:
            self._waited_ms += wait_ms - _ORDINARY_WAIT_MS
            self._long_waits += 1

    def _check_wait(self, present_wait_ms: int) -> None:
        """Give the card up if the present wait and the job's earlier ones come to more than the limit."""
        if self._waited_ms + present_wait_ms > WAIT_LIMIT_MS:
            self._release()
            raise OSError(
                f"the microSD card was still busy after {present_wait_ms} ms "
                f"(earlier long waits: {self._long_waits}, {self._waited_ms} ms)"
            )

    def _release(self) -> None:
        self.cs(1)
        # A card lets go of the data line only at the next clock cycles.
        self.spi.write(b"\xff")
