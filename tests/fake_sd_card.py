"""A microSD card at the level of its SPI wires, so that the tests run the firmware's real driver against it.

`FakeSdCard` answers the commands of the SD specification's SPI mode, one byte out for each byte in, as the card in the
Presto's slot does. tests/fakes/machine.py connects the card in `sd_card_slot` to SPI0 and its chip select, and moves
the fake clock by the time that each byte takes. The blocks live in any block device, such as
`fake_flash.RamBlockDevice`.

The card can also misbehave as real ones do. It stays busy for a while after a write, or for good, and a busy card
ignores every command. It refuses a block, takes long to start, or leaves the slot. An empty slot reads as ones, because
the data line has a pull-up. A card that loses contact inside a block waits for the rest of it, and takes whatever comes
next for that. One that is left inside a block that it sends goes on with that block when it is next selected, and hears
no command until then, as the card in the second Presto did on 2027-01-01. Only CMD12 stops a read of several blocks.

Every block carries a checksum, which a card in SPI mode looks at only after command 59 has asked for that.
"""

import time

from micropython import const

BLOCK_BYTES = const(512)
IDLE = const(0x01)
ILLEGAL_COMMAND = const(0x04)
READ_TOKEN = const(0xFE)
WRITE_MANY_TOKEN = const(0xFC)
STOP_TOKEN = const(0xFD)
ACCEPTED = const(0xE5)
CHECKSUM_ERROR = const(0xEB)
WRITE_ERROR = const(0xED)
# The block protocol's operation that counts a device's blocks, from MicroPython's `vfs.AbstractBlockDev.ioctl`.
BLOCK_COUNT_OPERATION = const(4)
# A card with this many blocks, or a multiple of it, can describe itself as a high-capacity one.
HIGH_CAPACITY_UNIT_BLOCKS = const(1024)
FOR_EVER_MS = const(1_000_000_000)


def checksum(block) -> bytes:
    """The CRC-16 that follows a block on the wires, worked out bit by bit as section 4.5 of the specification shows."""
    register = 0
    for byte in block:
        register ^= byte << 8
        for _ in range(8):
            register = (register << 1 ^ 0x1021) & 0xFFFF if register & 0x8000 else register << 1
    return bytes((register >> 8, register & 0xFF))


class FakeSdCard:
    """A card with `blocks` as its memory. `ready_after_polls` is how many questions find it still starting.

    `write_busy_ms` is how long the card stays busy after each block, and `read_delay_ms` how long it takes to find one
    that it was asked for. `refuse_writes` makes it answer a block with a write error. `damage_reads` turns over one bit
    of each block that it sends. It gives no answer to the command `misses_command`, as one on a bad contact may not,
    and calls `unknown_command` illegal. `stay_busy(duration_ms)` makes it busy now, as a reset in the middle of a write
    leaves it, and `pull_out()` empties the slot. With `lose_contact_at` set, the card hears nothing more once it has
    that many bytes of a block, until `touch_again()`. It keeps its power, as through a reset of the Presto.
    """

    def __init__(self, blocks, ready_after_polls: int = 0, write_busy_ms: int = 0):
        self.blocks = blocks
        self.block_count = blocks.ioctl(BLOCK_COUNT_OPERATION, 0)
        self.high_capacity = self.block_count % HIGH_CAPACITY_UNIT_BLOCKS == 0
        self.ready_after_polls = ready_after_polls
        self.write_busy_ms = write_busy_ms
        self.read_delay_ms = 0
        self.refuse_writes = False
        self.damage_reads = False
        self.misses_command: "int | None" = None
        self.unknown_command: "int | None" = None
        self.lose_contact_at: "int | None" = None
        self.in_slot = True
        # Every command that the card took, so that a test can tell whether the driver touched it.
        self.commands = []
        self._busy_until_ms = time.ticks_ms()
        self._selected = False
        self._power_on()

    def _power_on(self):
        self._started = False
        self._checks = False
        self._polls_left = self.ready_after_polls
        self._application_command = False
        self._answer = bytearray()
        self._answer_position = 0
        # Whether the answer is a block that the card was asked for.
        self._sends_block = False
        self._command = bytearray()
        # The block that the next data goes to while a write is open, or None.
        self._write_block = None
        self._writes_many = False
        self._data = None
        self._busy_after_answer = False
        self._reading_from = None
        self._describes_itself = False
        self._one_block = False
        self._block_due_ms = time.ticks_ms()

    def pull_out(self):
        self.in_slot = False

    def put_back(self):
        """Put the card in the slot. It lost its power meanwhile, so it has to be started again."""
        self.in_slot = True
        self._busy_until_ms = time.ticks_ms()
        self._power_on()

    def touch_again(self):
        self.in_slot = True

    def stay_busy(self, duration_ms: int = FOR_EVER_MS):
        self._busy_until_ms = time.ticks_add(time.ticks_ms(), duration_ms)

    def select(self, selected: bool):
        """The chip select changed. A card lets go of the data line when it is not selected."""
        self._selected = selected
        if not selected:
            if not self._is_sending_block():
                self._answer = bytearray()
                self._answer_position = 0
            self._command = bytearray()

    def _is_sending_block(self) -> bool:
        return self._sends_block and self._answer_position < len(self._answer)

    def _is_busy(self) -> bool:
        return time.ticks_diff(self._busy_until_ms, time.ticks_ms()) > 0

    def exchange(self, sent: int) -> int:
        """Take one byte and return the byte that the card sends at the same time."""
        if not self.in_slot or not self._selected:
            return 0xFF
        if self._answer_position < len(self._answer):
            returned = self._answer[self._answer_position]
            self._answer_position += 1
            if self._answer_position == len(self._answer) and self._busy_after_answer:
                self._busy_after_answer = False
                self.stay_busy(self.write_busy_ms)
        elif self._is_busy():
            return 0x00
        else:
            returned = self._next_read_byte()
        self._take(sent)
        return returned

    def _next_read_byte(self) -> int:
        """What the card sends of its own accord: its description, the next block of a read that goes on until CMD12, or
        ones."""
        if time.ticks_diff(self._block_due_ms, time.ticks_ms()) > 0:
            return 0xFF
        if self._describes_itself:
            self._describes_itself = False
            self._sends_block = True
            # A checksum of zeros, which is wrong, as from the cards that the driver allows for.
            self._answer = bytearray((READ_TOKEN,)) + self._description() + bytes(2)
            self._answer_position = 0
            return 0xFF
        if self._reading_from is None:
            return 0xFF
        self._send_block(self._reading_from)
        self._reading_from = None if self._one_block else self._reading_from + 1
        self._look_for_block()
        return 0xFF

    def _look_for_block(self):
        self._block_due_ms = time.ticks_add(time.ticks_ms(), self.read_delay_ms)

    def _reply(self, *sent: int):
        """Send these bytes after one byte's pause, which the specification calls NCR."""
        self._sends_block = False
        self._answer = bytearray((0xFF,) + sent)
        self._answer_position = 0

    def _send_block(self, block_number: int):
        block = bytearray(BLOCK_BYTES)
        self.blocks.readblocks(block_number, block)
        sums = checksum(block)
        if self.damage_reads:
            block[100] ^= 0x10
        self._sends_block = True
        self._answer = bytearray((READ_TOKEN,)) + block + sums
        self._answer_position = 0

    def _take(self, sent: int):
        if self._data is not None:
            self._data.append(sent)
            if len(self._data) == self.lose_contact_at:
                self.lose_contact_at = None
                self.in_slot = False
            if len(self._data) == BLOCK_BYTES + 2:
                self._finish_block()
            return
        if self._command:
            self._command.append(sent)
            if len(self._command) == 6:
                number = self._command[0] & 0x3F
                argument = int.from_bytes(self._command[1:5], "big")
                self._command = bytearray()
                self._obey(number, argument)
            return
        if self._write_block is not None and sent in (READ_TOKEN, WRITE_MANY_TOKEN):
            self._data = bytearray()
        elif self._write_block is not None and sent == STOP_TOKEN:
            self._write_block = None
            self.stay_busy(self.write_busy_ms)
        elif sent & 0xC0 == 0x40:
            self._command.append(sent)

    def _finish_block(self):
        assert self._data is not None and self._write_block is not None
        self._sends_block = False
        if self.refuse_writes:
            self._answer = bytearray((WRITE_ERROR,))
        elif self._checks and self._data[BLOCK_BYTES:] != checksum(self._data[:BLOCK_BYTES]):
            self._answer = bytearray((CHECKSUM_ERROR,))
        else:
            self.blocks.writeblocks(self._write_block, self._data[:BLOCK_BYTES])
            self._answer = bytearray((ACCEPTED,))
            self._busy_after_answer = True
        self._answer_position = 0
        self._data = None
        self._write_block = self._write_block + 1 if self._writes_many else None

    def _block_number(self, argument: int) -> int:
        return argument if self.high_capacity else argument // BLOCK_BYTES

    def _obey(self, number: int, argument: int):
        if self._is_sending_block() and (number != 12 or self._one_block):
            return
        if number == self.misses_command:
            return
        self.commands.append(number)
        # A new command ends the wait for a description that is still due.
        self._describes_itself = False
        application_command, self._application_command = self._application_command, False
        state = 0 if self._started else IDLE
        if number == self.unknown_command:
            self._reply(state | ILLEGAL_COMMAND)
        elif number == 0:
            self._power_on()
            self._reply(IDLE)
        elif number == 8:
            self._reply(state, 0, 0, argument >> 8 & 0x0F, argument & 0xFF)
        elif number == 55:
            self._application_command = True
            self._reply(state)
        elif number == 41 and application_command:
            if self._polls_left > 0:
                self._polls_left -= 1
            else:
                self._started = True
            self._reply(0 if self._started else IDLE)
        elif number == 58:
            self._reply(state, 0xC0 if self.high_capacity else 0x80, 0xFF, 0x80, 0)
        elif not self._started:
            self._reply(state | ILLEGAL_COMMAND)
        elif number == 9:
            self._reply(0)
            self._one_block = True
            self._reading_from = None
            self._describes_itself = True
            self._look_for_block()
        elif number == 16:
            self._reply(0)
        elif number == 17:
            self._reply(0)
            self._one_block = True
            self._reading_from = self._block_number(argument)
            self._look_for_block()
        elif number == 18:
            self._reply(0)
            self._one_block = False
            self._reading_from = self._block_number(argument)
            self._look_for_block()
        elif number == 12:
            self._reading_from = None
            self._reply(0)
        elif number == 59:
            self._checks = bool(argument & 1)
            self._reply(0)
        elif number in (24, 25):
            self._write_block = self._block_number(argument)
            self._writes_many = number == 25
            self._reply(0)
        else:
            self._reply(ILLEGAL_COMMAND)

    def _description(self) -> bytes:
        """The CSD register, from which the driver works out how many blocks the card has."""
        register = bytearray(16)
        if self.high_capacity:
            size = self.block_count // HIGH_CAPACITY_UNIT_BLOCKS - 1
            register[0] = 0x40
            register[7] = size >> 16 & 0x3F
            register[8] = size >> 8 & 0xFF
            register[9] = size & 0xFF
        else:
            # Blocks of 512 bytes, in groups of four.
            size = self.block_count // 4 - 1
            register[5] = 9
            register[6] = size >> 10 & 0x03
            register[7] = size >> 2 & 0xFF
            register[8] = (size & 0x03) << 6
        return bytes(register)
