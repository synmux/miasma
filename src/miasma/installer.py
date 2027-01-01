"""Puts a release on the flash beside the others, without ever touching the one that runs.

A release directory is complete or it does not count. So `install()` unpacks a pack under a name that ends in
PARTIAL_SUFFIX, reads every file back and checks its hash, and only then gives the directory its real name, with one
rename, which littlefs does in one step. `clean_up()` goes the other way: it renames a release before it deletes the
first file. The boot stage never starts a directory whose name is no sequence.

Each function that can take long is a generator, which yields every CHUNK_BYTES or so, and the caller feeds the
watchdog between its steps. They write to the flash, so they run only before the display starts, and they raise
FlashWriteForbiddenError after that. `miasma.updater` runs them.
"""

import binascii
import hashlib
import io
import os

import deflate
from micropython import const

from miasma.storage import make_directory, open_for_writing, remove_directory, remove_file, rename_path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator, Iterable

    from miasma.manifest import Pack, ReleaseFile

PARTIAL_SUFFIX = ".partial"
CHUNK_BYTES = const(4_096)
# What an install leaves free, for the boot stage's own files and for littlefs to work in.
SPARE_BYTES = const(65_536)
# The window of the gzip format, in bits.
_WINDOW_BITS = const(15)


class InstallError(Exception):
    """A release that could not be put on the flash, for a reason that is not the flash's own fault."""


def require_room(pack: "Pack", directory: str) -> None:
    """Raise InstallError unless the file system that holds `directory` has room for the release. Every file counts
    for whole blocks and one more, which is more than littlefs takes."""
    block_bytes, _, _, free_blocks = os.statvfs(directory)[:4]
    needed = SPARE_BYTES
    for each in pack.files:
        needed += (each.size // block_bytes + 2) * block_bytes
    free = free_blocks * block_bytes
    if free < needed:
        raise InstallError(f"no room: the release needs {needed} bytes, and the flash has {free}")


def install(content: bytes, pack: "Pack", releases_directory: str, sequence: int) -> "Generator[None, None, None]":
    """Put the release in `content`, the pack's bytes, in `releases_directory` under `sequence`. Raises InstallError if
    the pack is not what the manifest says, and OSError if the flash fails. Neither leaves a finished release."""
    directory = f"{releases_directory}/{sequence}"
    yield from _unpack_and_check(content, pack, directory + PARTIAL_SUFFIX)
    rename_path(directory + PARTIAL_SUFFIX, directory)


def rehearse(content: bytes, pack: "Pack", releases_directory: str, sequence: int) -> "Generator[None, None, None]":
    """Do all that `install()` does but the rename, then delete the result. A release on trial proves this way that it
    can install the one that comes after it."""
    directory = f"{releases_directory}/{sequence}{PARTIAL_SUFFIX}"
    yield from _unpack_and_check(content, pack, directory)
    yield from _remove(directory)


def is_whole(pack: "Pack", directory: str) -> "Generator[None, None, bool]":
    """Whether `directory` holds every file of the release, each with its size and hash. A power cut after the rename
    leaves a whole release that nobody has started."""
    try:
        yield from _check_files(pack.files, directory)
    except (InstallError, OSError):
        return False
    return True


def clean_up(releases_directory: str, keep: "Iterable[int]") -> "Generator[None, None, None]":
    """Delete everything in `releases_directory` but the releases whose sequences are in `keep`."""
    names_to_keep = [str(sequence) for sequence in keep]
    try:
        names = os.listdir(releases_directory)
    except OSError:
        return
    for name in names:
        if name in names_to_keep:
            continue
        path = f"{releases_directory}/{name}"
        if not name.endswith(PARTIAL_SUFFIX):
            # Half a release must never stand under a release's name, and the power may go during the deletion.
            yield from _remove(path + PARTIAL_SUFFIX)
            rename_path(path, path + PARTIAL_SUFFIX)
            path += PARTIAL_SUFFIX
        yield from _remove(path)


def _unpack_and_check(content: bytes, pack: "Pack", directory: str) -> "Generator[None, None, None]":
    if len(content) != pack.size:
        raise InstallError(f"the pack has {len(content)} bytes, not {pack.size}")
    digest = hashlib.sha256()
    view = memoryview(content)
    for start in range(0, len(content), CHUNK_BYTES):
        digest.update(view[start : start + CHUNK_BYTES])
        yield
    if binascii.hexlify(digest.digest()).decode() != pack.sha256:
        raise InstallError("the pack's hash is not the manifest's")
    yield from _remove(directory)
    _make_directories(directory)
    stream = deflate.DeflateIO(io.BytesIO(content), deflate.GZIP, _WINDOW_BITS)
    made = set()
    for each in pack.files:
        folder = each.path.rpartition("/")[0]
        if folder and folder not in made:
            _make_directories(f"{directory}/{folder}")
            made.add(folder)
        remaining = each.size
        with open_for_writing(f"{directory}/{each.path}") as release_file:
            while remaining:
                chunk = _read(stream, min(remaining, CHUNK_BYTES))
                if not chunk:
                    raise InstallError(f"the pack ends inside {each.path}")
                release_file.write(chunk)
                remaining -= len(chunk)
                yield
    if _read(stream, 1):
        raise InstallError("the pack holds more than the manifest says")
    yield from _check_files(pack.files, directory)


def _read(stream: "deflate.DeflateIO", size: int) -> bytes:
    try:
        return stream.read(size)
    except (EOFError, OSError, ValueError) as error:
        raise InstallError(f"the pack is no gzip file: {type(error).__name__}: {error}") from None


def _check_files(files: "list[ReleaseFile]", directory: str) -> "Generator[None, None, None]":
    """Read every file back from the flash. Raises InstallError for one whose size or hash is wrong."""
    buffer = bytearray(CHUNK_BYTES)
    view = memoryview(buffer)
    for each in files:
        digest = hashlib.sha256()
        size = 0
        with open(f"{directory}/{each.path}", "rb") as release_file:
            while True:
                count = release_file.readinto(buffer)
                if not count:
                    break
                digest.update(view[:count])
                size += count
                yield
        if size != each.size or binascii.hexlify(digest.digest()).decode() != each.sha256:
            raise InstallError(f"{each.path} reads back wrong: {size} bytes of {each.size}, or another hash")
        yield


def _make_directories(path: str) -> None:
    """Make the directory `path` and those above it that are missing."""
    for index in range(1, len(path) + 1):
        if index == len(path) or path[index] == "/":
            make_directory(path[:index])


def _remove(path: str) -> "Generator[None, None, None]":
    """Delete `path`, a file or a directory with everything in it, if it is there."""
    try:
        names = os.listdir(path)
    except OSError:
        try:
            remove_file(path)
        except OSError:
            # Nothing was there. If something was, and it stays, what follows fails over it and says so.
            pass
        return
    for name in names:
        yield from _remove(f"{path}/{name}")
        yield
    remove_directory(path)
