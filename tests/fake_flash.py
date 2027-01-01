"""The Presto's file systems in RAM: littlefs on a fake flash at `/`, and a microSD card that may be in its slot.

The flash counts every block that is written or erased. On the Presto, either one hangs the device while the display
runs, so a test can prove that code left the flash alone instead of trusting that it raised an error.

`call_on_presto_file_systems()` unmounts the computer's own file system while it runs, so nothing inside it can import a
module that is not loaded yet, and nothing inside it can touch the computer's files.
"""

import os

import machine
import vfs
from fake_sd_card import FakeSdCard

# `mount_sd_card()` imports this when it runs, while the computer's file system is away.
import miasma.sd_card  # noqa: F401
from miasma.storage import unmount_sd_card

FLASH_BLOCK_BYTES = 4096
FLASH_BLOCKS = 32
CARD_BLOCK_BYTES = 512
CARD_BLOCKS = 256

# The block protocol's operations, from MicroPython's `vfs.AbstractBlockDev.ioctl`.
BLOCK_COUNT_OPERATION = 4
BLOCK_SIZE_OPERATION = 5
BLOCK_ERASE_OPERATION = 6


class RamBlockDevice:
    """A block device in RAM. `changes` counts the writes and erases since it was made. It keeps only the blocks that
    something has written, each by itself, because the tests' heap rarely has room for a whole device in one piece."""

    def __init__(self, block_bytes: int, block_count: int):
        self.block_bytes = block_bytes
        self.block_count = block_count
        self._written: "dict[int, bytearray]" = {}
        self.changes = 0

    def readblocks(self, block_num: int, buf, offset: int = 0):
        target = memoryview(buf)
        for block_number, start, position, length in self._pieces(block_num, offset, len(buf)):
            block = self._written.get(block_number)
            target[position : position + length] = (
                bytes(length) if block is None else memoryview(block)[start : start + length]
            )

    def writeblocks(self, block_num: int, buf, offset: int = 0):
        self.changes += 1
        source = memoryview(buf)
        for block_number, start, position, length in self._pieces(block_num, offset, len(buf)):
            if block_number not in self._written:
                self._written[block_number] = bytearray(self.block_bytes)
            self._written[block_number][start : start + length] = source[position : position + length]

    def _pieces(self, block_number: int, offset: int, length: int):
        """Split a transfer at the ends of the blocks: each piece's block, its place in the block and in the transfer,
        and its length."""
        assert block_number * self.block_bytes + offset + length <= self.block_bytes * self.block_count
        position = 0
        while position < length:
            whole_blocks, start = divmod(offset + position, self.block_bytes)
            piece = min(self.block_bytes - start, length - position)
            yield block_number + whole_blocks, start, position, piece
            position += piece

    def ioctl(self, op: int, arg: int):
        if op == BLOCK_COUNT_OPERATION:
            return self.block_count
        if op == BLOCK_SIZE_OPERATION:
            return self.block_bytes
        if op == BLOCK_ERASE_OPERATION:
            self.changes += 1
            return 0
        return None


def blank_card() -> RamBlockDevice:
    """A microSD card that nobody has formatted."""
    return RamBlockDevice(CARD_BLOCK_BYTES, CARD_BLOCKS)


def formatted_card() -> RamBlockDevice:
    """A microSD card with an empty FAT file system."""
    card = blank_card()
    vfs.VfsFat.mkfs(card)  # pyright: ignore[reportArgumentType] - a duck-typed block device
    return card


def put_in_slot(card: "RamBlockDevice | FakeSdCard | None"):
    """Put `card` in the microSD slot, or leave the slot empty."""
    if isinstance(card, RamBlockDevice):
        card = FakeSdCard(card)
    machine.sd_card_slot = card  # pyright: ignore[reportAttributeAccessIssue] - the fake module has this


def call_on_presto_file_systems(
    operation, card: "RamBlockDevice | FakeSdCard | None" = None, sd_folder_on_flash: bool = False
):
    """Call `operation(flash)` with a fresh littlefs flash mounted at `/` and `card` in the slot, not yet mounted, then
    put the computer's file system back. Returns what `operation` returns. A test that wants the card to misbehave
    passes a FakeSdCard of its own. `sd_folder_on_flash` makes a plain folder at `/sd` on the flash, which looks like a
    mounted card to `os.stat()`."""
    flash = RamBlockDevice(FLASH_BLOCK_BYTES, FLASH_BLOCKS)
    vfs.VfsLfs2.mkfs(flash)  # pyright: ignore[reportArgumentType] - a duck-typed block device
    working_directory = os.getcwd()
    computer_mounts = vfs.mount()
    for _, mount_point in computer_mounts:
        vfs.umount(mount_point)
    try:
        vfs.mount(flash, "/")
        if sd_folder_on_flash:
            os.mkdir("/sd")
        put_in_slot(card)
        return operation(flash)
    finally:
        # The module would keep the card, and all its blocks, for the rest of the tests.
        unmount_sd_card()
        put_in_slot(None)
        for _, mount_point in vfs.mount():
            vfs.umount(mount_point)
        for file_system, mount_point in computer_mounts:
            vfs.mount(file_system, mount_point)
        os.chdir(working_directory)
