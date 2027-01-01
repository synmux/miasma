"""The file helpers that the boot count and the readings' history share, and the microSD card.

Everything that Miasma keeps on the Presto's flash goes through `replace_file_text()`, which writes a temporary file and
renames it over the real one. The Presto's flash holds littlefs, whose rename replaces the old file in one step, so a
power cut during a write leaves the old text or the new, never part of either.

Under `just run`, `src/` is mounted at `/remote` and the working directory is `/remote`, where nothing may write,
because every write there would land in the computer's `src/` folder. `running_from_flash()` tells the callers apart:
code that persists anything asks it first, and skips the write when it answers False.

Nothing may write to the flash once `presto.Presto()` has started the display. The display driver runs on the RP2350's
second core, which has to pause while the flash is written or erased. In firmware v2.0.0 the driver never answers the
Pico SDK's request to pause, so the write waits for it for ever (pimoroni/presto issue 121, as docs/Storage.md explains).
On 2026-12-17 the first history save to `/history.json`, 10 minutes after start-up, hung the Presto so hard that Ctrl-C,
mpremote and a 1200-baud touch could not reach it, and only a power cycle brought it back. `count_boot()` writes before
`Presto()` and is safe, and so are mpremote's writes, because mpremote resets MicroPython first, which stops the second
core. `miasma.app.run()` calls `forbid_flash_writes()` before it builds the `Presto`, and from then on the helpers here
refuse any path that is not on the microSD card, so a mistake raises an error instead of hanging the device. They guard
only the writes that go through them, so `host/test_flash_writes.py` fails when any other module writes files itself.

The microSD card sits on its own SPI bus, SPI0 on GPIO 34 to 36 with its chip select on GPIO 39, which never touches the
flash. `mount_sd_card()` mounts it at SD_MOUNT_POINT, as Pimoroni's examples do, through the firmware's frozen `sdcard`
driver. While no card is mounted there, a path under SD_MOUNT_POINT belongs to the flash, and a plain folder of that
name on the flash would take the writes. So only the table of mounted file systems can say whether a path is on the card.
"""

import errno
import os

import vfs
from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

FLASH_ROOT = "/"
TEMPORARY_SUFFIX = ".new"

SD_MOUNT_POINT = "/sd"
SD_SPI_ID = const(0)
SD_SCK_PIN = const(34)
SD_MOSI_PIN = const(35)
SD_MISO_PIN = const(36)
SD_CHIP_SELECT_PIN = const(39)

_flash_writes_forbidden = False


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


def on_sd_card(path: str) -> bool:
    """Whether `path` lies on the microSD card: under SD_MOUNT_POINT, while a card is mounted there."""
    return path.startswith(SD_MOUNT_POINT + "/") and sd_card_mounted()


def mount_sd_card(report: "Callable[[str], object]" = log) -> bool:
    """Mount the microSD card at SD_MOUNT_POINT and return True, or report why not and return False. A card that is
    already mounted counts as mounted."""
    if sd_card_mounted():
        report(f"storage: microSD card already mounted at {SD_MOUNT_POINT}")
        return True
    try:
        import sdcard
        from machine import SPI, Pin

        bus = SPI(
            SD_SPI_ID,
            sck=Pin(SD_SCK_PIN, Pin.OUT),
            mosi=Pin(SD_MOSI_PIN, Pin.OUT),
            miso=Pin(SD_MISO_PIN, Pin.OUT),
        )
        card = sdcard.SDCard(bus, Pin(SD_CHIP_SELECT_PIN))
        os.mount(card, SD_MOUNT_POINT)
    except ImportError as error:
        report(f"storage: no microSD card, because the sdcard driver is missing: {error}")
        return False
    except (OSError, AttributeError, TypeError, ValueError) as error:
        report(f"storage: no microSD card mounted at {SD_MOUNT_POINT}: {type(error).__name__}: {error}")
        return False
    report(f"storage: microSD card mounted at {SD_MOUNT_POINT}")
    return True


def running_from_flash(working_directory: "str | None" = None) -> bool:
    """Return whether Miasma runs from the Presto's flash, which is when the working directory is FLASH_ROOT.

    `working_directory` defaults to `os.getcwd()`. Under `just run` it is `/remote`, a mount of the computer's `src/`
    folder, so this returns False there and nothing writes files.
    """
    if working_directory is None:
        working_directory = os.getcwd()
    return working_directory == FLASH_ROOT


def replace_file_text(path: str, text: str) -> None:
    """Put `text` in `path`, creating the file if needed, by writing `path` + TEMPORARY_SUFFIX and renaming it over
    `path`. On littlefs the rename takes one step, so a power cut leaves the old text or the new, never part of either.
    On the microSD card's FAT file system, MicroPython's rename deletes `path` first, so a power cut between the two
    steps leaves only the temporary file, complete. A reader that finds `path` missing should read that one instead,
    as `HistoryStore.load()` does.

    Raises FlashWriteForbiddenError for a path off the microSD card once `forbid_flash_writes()` has run, and OSError
    if the file system fails.
    """
    if _flash_writes_forbidden and not on_sd_card(path):
        raise FlashWriteForbiddenError(f"refusing to write {path} to the flash while the display runs")
    temporary_path = path + TEMPORARY_SUFFIX
    with open(temporary_path, "w") as temporary_file:
        temporary_file.write(text)
    os.rename(temporary_path, path)


def append_file_text(path: str, text: str) -> None:
    """Add `text` to the end of `path`, creating the file if needed. Raises FlashWriteForbiddenError for a path off the
    microSD card once `forbid_flash_writes()` has run, and OSError if the file system fails."""
    if _flash_writes_forbidden and not on_sd_card(path):
        raise FlashWriteForbiddenError(f"refusing to write {path} to the flash while the display runs")
    with open(path, "a") as appended_file:
        appended_file.write(text)


def make_directory(path: str) -> None:
    """Create the folder `path` unless it exists. Raises FlashWriteForbiddenError off the card once flash writes are
    forbidden, and OSError if the file system fails."""
    if _flash_writes_forbidden and not on_sd_card(path):
        raise FlashWriteForbiddenError(f"refusing to make {path} on the flash while the display runs")
    try:
        os.stat(path)
    except OSError:
        os.mkdir(path)


def read_saved_text(path: str) -> "str | None":
    """Return what `path` holds, without surrounding spaces or line endings, or None if the file does not exist.

    Raises OSError if the file system fails.
    """
    try:
        with open(path) as saved_file:
            return saved_file.read().strip()
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise
