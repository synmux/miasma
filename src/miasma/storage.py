"""The file helpers that the readings' history and the card log share, and the microSD card.

`replace_file_text()` writes a temporary file and renames it over the real one. The Presto's flash holds littlefs, whose
rename replaces the old file in one step, so a power cut during a write leaves the old text or the new, never part of
either. Before the display starts, `miasma.updater` and `miasma.installer` write to the flash through the helpers here,
and outside a release only the boot stage does. Under `just run` nothing does: `src/` is mounted at `/remote`, and a
write there would land in the computer's `src/` folder.

Nothing may write to the flash once `presto.Presto()` has started the display. The display driver runs on the RP2350's
second core, which has to pause while the flash is written or erased. In firmware v2.0.0 the driver never answers the
Pico SDK's request to pause, so the write waits for it for ever (pimoroni/presto issue 121, as docs/Storage.md explains).
On 2026-12-17 the first history save to `/history.json`, 10 minutes after start-up, hung the Presto so hard that Ctrl-C,
mpremote and a 1200-baud touch could not reach it, and only a power cycle brought it back. The boot stage writes before
`Presto()` and is safe, and so are mpremote's writes, because mpremote resets MicroPython first, which stops the second
core. `miasma.app.run()` calls `forbid_flash_writes()` before it builds the `Presto`, and from then on the helpers here
refuse any path that is not on the microSD card, so a mistake raises an error instead of hanging the device. They guard
only the writes that go through them, so `host/test_flash_writes.py` fails when any other module writes files itself.

The microSD card sits on its own SPI bus, SPI0 on GPIO 34 to 36 with its chip select on GPIO 39, which never touches the
flash. `mount_sd_card()` mounts it at SD_MOUNT_POINT, as Pimoroni's examples do, through the firmware's frozen `sdcard`
driver, which `miasma.sd_card` keeps from waiting for a failing card for ever. While no card is mounted there, a path
under SD_MOUNT_POINT belongs to the flash, and a plain folder of that name on the flash would take the writes. So only
the table of mounted file systems can say whether a path is on the card.
"""

import errno
import os
import time

import vfs
from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import BinaryIO, Callable

    from miasma.sd_card import GuardedSDCard

TEMPORARY_SUFFIX = ".new"

SD_MOUNT_POINT = "/sd"
SD_SPI_ID = const(0)
SD_SCK_PIN = const(34)
SD_MOSI_PIN = const(35)
SD_MISO_PIN = const(36)
SD_CHIP_SELECT_PIN = const(39)
# No new try starts after this long. One try takes up to about two seconds, and the watchdog allows 16.
SD_CARD_PATIENCE_MS = const(2_000)
SD_CARD_PAUSE_MS = const(100)

_flash_writes_forbidden = False
_mounted_card: "GuardedSDCard | None" = None


class FlashWriteForbiddenError(RuntimeError):
    """A write to the flash while the display runs, which would hang the Presto."""


def forbid_flash_writes():
    """Refuse every write that is not on the microSD card from now on. Call it before `presto.Presto()`."""
    global _flash_writes_forbidden
    _flash_writes_forbidden = True


def allow_flash_writes():
    """Allow writes to the flash again. Only the tests need this: nothing stops the display once it runs."""
    global _flash_writes_forbidden
    _flash_writes_forbidden = False


def flash_writes_forbidden() -> bool:
    return _flash_writes_forbidden


def sd_card_mounted() -> bool:
    """Whether a file system is mounted at SD_MOUNT_POINT. `os.stat()` cannot tell, because it also finds a plain folder
    of that name on the flash."""
    return any(mount_point == SD_MOUNT_POINT for _, mount_point in vfs.mount())


def require_flash_writes(path: str) -> None:
    """Raise FlashWriteForbiddenError if `path` is on the flash and the display may run."""
    if _flash_writes_forbidden and not on_sd_card(path):
        raise FlashWriteForbiddenError(f"refusing to write {path} to the flash while the display runs")


def on_sd_card(path: str) -> bool:
    """Whether `path` lies on the microSD card: under SD_MOUNT_POINT, while a card is mounted there."""
    return path.startswith(SD_MOUNT_POINT + "/") and sd_card_mounted()


def sd_card_mount_steps() -> "Generator[int, None, None]":
    """Try once to start the card in the slot and mount it at SD_MOUNT_POINT, in steps. Yields how many ms to wait before
    the next step. The card is mounted once the generator ends. Raises ImportError without the firmware's driver, and
    another error when there is no card, or none that works. No step takes longer than about 60 ms of waiting."""
    global _mounted_card
    from machine import SPI, Pin

    from miasma.sd_card import GuardedSDCard

    bus = SPI(
        SD_SPI_ID,
        sck=Pin(SD_SCK_PIN, Pin.OUT),
        mosi=Pin(SD_MOSI_PIN, Pin.OUT),
        miso=Pin(SD_MISO_PIN, Pin.OUT),
    )
    card = GuardedSDCard(bus, Pin(SD_CHIP_SELECT_PIN))
    yield from card.start()
    yield 0
    os.mount(card, SD_MOUNT_POINT)
    _mounted_card = card


def _mount_with_patience() -> int:
    """Mount the card, and return the try at which that worked. Raises the last try's error if none does.

    A reset does not cut the card's power. One that strikes in the middle of a write leaves the card busy, and it then
    refuses the first try or two of the next start. docs/Storage.md has the test that showed it.
    """
    began_ms = time.ticks_ms()
    tries = 0
    while True:
        tries += 1
        try:
            for wait_ms in sd_card_mount_steps():
                time.sleep_ms(wait_ms)
            return tries
        except OSError:
            if time.ticks_diff(time.ticks_ms(), began_ms) + SD_CARD_PAUSE_MS > SD_CARD_PATIENCE_MS:
                raise
        time.sleep_ms(SD_CARD_PAUSE_MS)


def mount_sd_card(report: "Callable[[str], object]" = log) -> bool:
    """Mount the microSD card at SD_MOUNT_POINT and return True, or report why not and return False. A card that is
    already mounted counts as mounted. Without a card in the slot this takes SD_CARD_PATIENCE_MS, so only the start
    calls it. `miasma.card_keeper` tries again from the live readout's loop."""
    if sd_card_mounted():
        report(f"storage: microSD card already mounted at {SD_MOUNT_POINT}")
        return True
    try:
        tries = _mount_with_patience()
    except ImportError as error:
        report(f"storage: no microSD card, because the sdcard driver is missing: {error}")
        return False
    except (OSError, AttributeError, TypeError, ValueError) as error:
        report(f"storage: no microSD card mounted at {SD_MOUNT_POINT}: {type(error).__name__}: {error}")
        return False
    report(f"storage: microSD card mounted at {SD_MOUNT_POINT}" + (f", at try {tries}" if tries > 1 else ""))
    return True


def sd_card_failure() -> "str | None":
    """Why the mounted card stopped working, or None while it works or none is mounted. Every read and write fails once
    this gives a reason, until `unmount_sd_card()` and a new start. A missing file or a full card is no such failure."""
    return None if _mounted_card is None else _mounted_card.failure


def start_sd_card_job() -> None:
    """Give the card its full patience for what the loop does with it next. `miasma.sd_card` adds up a job's waits, and
    gives the card up once they pass its limit."""
    if _mounted_card is not None:
        _mounted_card.start_job()


def unmount_sd_card() -> None:
    """Take the card's file system off SD_MOUNT_POINT, without a word to the card. Every write there then raises
    FlashWriteForbiddenError while the display runs, because the path belongs to the flash again."""
    global _mounted_card
    _mounted_card = None
    if sd_card_mounted():
        os.umount(SD_MOUNT_POINT)


def replace_file_text(path: str, text: str) -> None:
    """Put `text` in `path`, creating the file if needed, by writing `path` + TEMPORARY_SUFFIX and renaming it over
    `path`. On littlefs the rename takes one step, so a power cut leaves the old text or the new, never part of either.
    On the microSD card's FAT file system, MicroPython's rename deletes `path` first, so a power cut between the two
    steps leaves only the temporary file, complete. A reader that finds `path` missing should read that one instead,
    as `HistoryStore.load()` does.

    Raises FlashWriteForbiddenError for a path off the microSD card once `forbid_flash_writes()` has run, and OSError
    if the file system fails.
    """
    for _ in replace_file_text_steps(path, text):
        pass


def replace_file_text_steps(path: str, text: str) -> "Generator[None, None, None]":
    """Do what `replace_file_text()` does as a generator that stops once between the write and the rename, for a loop
    that has no time for both in one go. Dropping it there leaves `path` as it was."""
    require_flash_writes(path)
    temporary_path = path + TEMPORARY_SUFFIX
    with open(temporary_path, "w") as temporary_file:
        temporary_file.write(text)
    yield
    # The card can have gone meanwhile, and the path then belongs to the flash.
    require_flash_writes(path)
    os.rename(temporary_path, path)


def append_file_text(path: str, text: str) -> None:
    """Add `text` to the end of `path`, creating the file if needed. Raises FlashWriteForbiddenError for a path off the
    microSD card once `forbid_flash_writes()` has run, and OSError if the file system fails."""
    require_flash_writes(path)
    with open(path, "a") as appended_file:
        appended_file.write(text)


def make_directory(path: str) -> None:
    """Create the folder `path` unless it exists. Raises FlashWriteForbiddenError off the card once flash writes are
    forbidden, and OSError if the file system fails."""
    require_flash_writes(path)
    try:
        os.stat(path)
    except OSError:
        os.mkdir(path)


def open_for_writing(path: str) -> "BinaryIO":
    """Open `path` for writing bytes, emptying it if it exists. Raises FlashWriteForbiddenError off the card once flash
    writes are forbidden, and OSError if the file system fails. Nothing looks at the later writes to the file, so only
    code that is done with it before the display starts may use this on the flash."""
    require_flash_writes(path)
    return open(path, "wb")


def rename_path(path: str, new_path: str) -> None:
    """Rename a file or a folder. Raises FlashWriteForbiddenError off the card once flash writes are forbidden, and
    OSError if the file system fails."""
    require_flash_writes(path)
    require_flash_writes(new_path)
    os.rename(path, new_path)


def remove_file(path: str) -> None:
    """Delete the file `path`. Raises FlashWriteForbiddenError off the card once flash writes are forbidden, and OSError
    if it is not there or the file system fails."""
    require_flash_writes(path)
    os.remove(path)


def remove_directory(path: str) -> None:
    """Delete the empty folder `path`. Raises as `remove_file()` does."""
    require_flash_writes(path)
    os.rmdir(path)


def read_saved_text(path: str, most_characters: int) -> "str | None":
    """Return what `path` holds, without surrounding spaces or line endings, or None if the file does not exist.

    Raises OSError if the file system fails, and ValueError if the file holds more than `most_characters`. On a damaged
    card a file can claim any size, and reading it all would leave Miasma without memory.
    """
    try:
        with open(path) as saved_file:
            text = saved_file.read(most_characters + 1)
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise
    if len(text) > most_characters:
        raise ValueError(f"{path} holds more than {most_characters} characters")
    return text.strip()
