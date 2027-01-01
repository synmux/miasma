"""A flash chip in RAM that holds a real littlefs file system, and that can lose its power at any operation.

It has the Presto's block size and program size. `cut_after(n)` lets n more writes and erasures through, then fails
half-way into the next one and everything after it, as a flash does whose supply has gone. It fails by returning a
negative errno, which littlefs handles. An exception would jump out of the C code half-way.
"""

import errno

import vfs

BLOCK_BYTES = 4_096
PROGRAM_BYTES = 256
MOUNT_POINT = "/fake-flash"

_IOCTL_BLOCK_COUNT = 4
_IOCTL_BLOCK_SIZE = 5
_IOCTL_ERASE = 6


_mounted: "PowerCutFlash | None" = None


class PowerCutFlash:
    def __init__(self, block_count: int = 64):
        # A block that nothing has written is not here, and reads as erased. One bytearray for the whole chip would ask
        # for more memory in one piece than a long test run leaves.
        self.block_count = block_count
        self.blocks = {}
        self.operations = 0
        self._allowed = None
        self._dead = False
        self._torn = False
        vfs.VfsLfs2.mkfs(self, progsize=PROGRAM_BYTES)  # pyright: ignore[reportArgumentType] - the stub's AbstractBlockDev is no real class
        self.mounted = False

    def mount(self) -> str:
        """Switch the power on and mount the file system, in place of any other fake flash. Returns where."""
        global _mounted
        if _mounted is not None:
            _mounted.unmount()
        _mounted = self
        file_system = vfs.VfsLfs2(self, progsize=PROGRAM_BYTES)  # pyright: ignore[reportArgumentType] - as above
        vfs.mount(file_system, MOUNT_POINT)
        self.mounted = True
        self.operations = 0
        return MOUNT_POINT

    def unmount(self):
        self._allowed = None
        self._dead = False
        if self.mounted:
            vfs.umount(MOUNT_POINT)
            self.mounted = False

    def cut_after(self, operations: int):
        self._allowed = self.operations + operations

    def _powered(self) -> bool:
        """Count one operation, and say whether the power lasts until its end. The first one that it does not is torn."""
        self._torn = False
        if self._dead:
            return False
        self.operations += 1
        if self._allowed is not None and self.operations > self._allowed:
            self._dead = True
            self._torn = True
            return False
        return True

    def readblocks(self, block: int, buffer, offset: int = 0):
        if self._dead:
            return -errno.EIO
        content = self.blocks.get(block)
        buffer[:] = b"\xff" * len(buffer) if content is None else memoryview(content)[offset : offset + len(buffer)]
        return 0

    def writeblocks(self, block: int, buffer, offset: int = 0):
        whole = self._powered()
        if whole or self._torn:
            if block not in self.blocks:
                self.blocks[block] = bytearray(b"\xff" * BLOCK_BYTES)
            size = len(buffer) if whole else len(buffer) // 2
            self.blocks[block][offset : offset + size] = memoryview(buffer)[:size]
        return 0 if whole else -errno.EIO

    def ioctl(self, operation: int, argument: int):
        if operation == _IOCTL_BLOCK_COUNT:
            return self.block_count
        if operation == _IOCTL_BLOCK_SIZE:
            return BLOCK_BYTES
        if operation == _IOCTL_ERASE:
            whole = self._powered()
            if whole:
                self.blocks.pop(argument, None)
            elif self._torn and argument in self.blocks:
                half = BLOCK_BYTES // 2
                self.blocks[argument][:half] = b"\xff" * half
            if not whole:
                return -errno.EIO
        return 0
