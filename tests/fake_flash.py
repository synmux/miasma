"""The Presto's file systems in RAM: littlefs on a fake flash at `/`, and a microSD card that may be in its slot.

The flash counts every block that is written or erased. On the Presto, either one hangs the device while the display
runs, so a test can prove that code left the flash alone instead of trusting that it raised an error.

`call_on_presto_file_systems()` unmounts the computer's own file system while it runs, so nothing inside it can import a
module that is not loaded yet, and nothing inside it can touch the computer's files.
"""

import os

# `mount_sd_card()` imports both of these when it runs, while the computer's file system is away.
import machine  # noqa: F401
import sdcard
import vfs

FLASH_BLOCK_BYTES = 4096
FLASH_BLOCKS = 32
CARD_BLOCK_BYTES = 512
CARD_BLOCKS = 256

# The block protocol's operations, from MicroPython's `vfs.AbstractBlockDev.ioctl`.
BLOCK_COUNT_OPERATION = 4
BLOCK_SIZE_OPERATION = 5
BLOCK_ERASE_OPERATION = 6


class RamBlockDevice:
    """A block device in RAM. `changes` counts the writes and erases since it was made."""

    def __init__(self, block_bytes: int, block_count: int):
        self.block_bytes = block_bytes
        self.block_count = block_count
        self.contents = bytearray(block_bytes * block_count)
        self.changes = 0

    def readblocks(self, block_num: int, buf, offset: int = 0):
        start = block_num * self.block_bytes + offset
        buf[:] = memoryview(self.contents)[start : start + len(buf)]

    def writeblocks(self, block_num: int, buf, offset: int = 0):
        self.changes += 1
        start = block_num * self.block_bytes + offset
        self.contents[start : start + len(buf)] = buf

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


def call_on_presto_file_systems(operation, card: "RamBlockDevice | None" = None, sd_folder_on_flash: bool = False):
    """Call `operation(flash)` with a fresh littlefs flash mounted at `/` and `card` in the slot, not yet mounted, then
    put the computer's file system back. Returns what `operation` returns. `sd_folder_on_flash` makes a plain folder
    at `/sd` on the flash, which looks like a mounted card to `os.stat()`."""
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
        sdcard.inserted_card = card  # pyright: ignore[reportAttributeAccessIssue] - the fake driver has this
        return operation(flash)
    finally:
        sdcard.inserted_card = None  # pyright: ignore[reportAttributeAccessIssue] - the fake driver has this
        for _, mount_point in vfs.mount():
            vfs.umount(mount_point)
        for file_system, mount_point in computer_mounts:
            vfs.mount(file_system, mount_point)
        os.chdir(working_directory)
