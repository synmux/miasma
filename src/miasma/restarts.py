"""Count the Presto's boots in RESTARTS.txt on its flash, so that a brownout overnight leaves a trace.

`src/main.py` calls `count_boot()` before the application starts, so every start of main.py from flash adds one.
That covers power-on, the resets that `just reset` and `just deploy` send, a soft reset at the REPL, and any reset the
RP2350 makes by itself, such as one after a brownout. Note the count before a soak test and compare it afterwards.
`just restarts` prints it.

Under `just run`, main.py runs from the /remote mount, and `just run` must never write to flash. `count_boot()`
therefore counts only when the working directory is the flash root.

The new count goes to a temporary file first, and a rename then puts that file in RESTARTS.txt's place. The Presto's
flash holds littlefs, whose rename replaces the old file in one step, so a brownout during the write leaves the
previous count in place.

`just zero-restarts` sets the count to 0 before a soak test. It calls `request_count_reset()` on the Presto, which
writes the word in `RESET_REQUEST` in place of the count, then resets the Presto. The boot that follows finds the word,
writes 0, and does not count itself, so the Presto runs from flash with a count of 0 until its next boot. The word goes
in through the Presto's own code, so a Presto running older code fails with ImportError and keeps its count.
"""

import errno
import os

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

FLASH_ROOT = "/"
RESTARTS_PATH = "/RESTARTS.txt"
TEMPORARY_SUFFIX = ".new"
# What RESTARTS.txt holds between `request_count_reset()` and the next boot from flash, which sets the count to 0.
RESET_REQUEST = "reset"


def replace_file_text(path: str, text: str) -> None:
    """Put `text` in `path`, creating the file if needed, by writing `path` + TEMPORARY_SUFFIX and renaming it over
    `path`. On littlefs the rename takes one step, so a power cut leaves the old text or the new, never part of either.

    Raises OSError if the file system fails.
    """
    temporary_path = path + TEMPORARY_SUFFIX
    with open(temporary_path, "w") as temporary_file:
        temporary_file.write(text)
    os.rename(temporary_path, path)


def read_saved_text(path: str) -> "str | None":
    """Return what `path` holds, without surrounding spaces or line endings, or None if the file does not exist.

    Raises OSError if the file system fails.
    """
    try:
        with open(path) as restarts_file:
            return restarts_file.read().strip()
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise


def read_restart_count(path: str) -> int:
    """Return the count saved in `path`, or 0 if the file does not exist.

    Raises ValueError if the file holds anything but a whole number of 0 or more, a pending reset request included, and
    OSError if the file system fails.
    """
    saved_text = read_saved_text(path)
    if saved_text is None:
        return 0
    count = int(saved_text)
    if count < 0:
        raise ValueError(f"{path} holds {count}, but a count cannot be negative")
    return count


def count_restart(path: str = RESTARTS_PATH) -> int:
    """Add one to the count in `path`, creating the file if needed, and return the new count.

    Raises ValueError, and leaves the file as it was, if the file holds anything but a whole number of 0 or more.
    Raises OSError if the file system fails.
    """
    count = read_restart_count(path) + 1
    replace_file_text(path, f"{count}\n")
    return count


def request_count_reset(path: str = RESTARTS_PATH) -> None:
    """Put RESET_REQUEST in `path`, so that the next boot from flash sets the count to 0 and does not count itself.

    `just zero-restarts` calls this on the Presto through mpremote, then resets it. Raises OSError if the file system
    fails.
    """
    replace_file_text(path, f"{RESET_REQUEST}\n")


def count_boot(
    path: str = RESTARTS_PATH,
    working_directory: "str | None" = None,
    report: "Callable[[str], object]" = log,
) -> "int | None":
    """Count this boot in `path` and report the new count, if main.py runs from the flash root.

    When `path` holds RESET_REQUEST, set the count to 0 instead, report that, and return 0, so this boot is not
    counted. Returns the new count, or None when nothing was counted. A failure is reported, not raised, because the count must
    never stop Miasma from starting. `working_directory` defaults to `os.getcwd()`, and `report` to
    `miasma.console.log`, which writes to the serial console.
    """
    if working_directory is None:
        working_directory = os.getcwd()
    if working_directory != FLASH_ROOT:
        report(f"boot not counted in {path}, because Miasma runs from {working_directory}, not from flash")
        return None
    try:
        if read_saved_text(path) == RESET_REQUEST:
            replace_file_text(path, "0\n")
            report(f"boot count in {path} reset to 0, as requested; this boot is not counted")
            return 0
        count = count_restart(path)
    except (OSError, ValueError) as error:
        report(f"could not count this boot in {path}: {type(error).__name__}: {error}")
        return None
    report(f"boot {count} counted in {path}")
    return count
