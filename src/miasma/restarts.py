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


def read_restart_count(path: str) -> int:
    """Return the count saved in `path`, or 0 if the file does not exist.

    Raises ValueError if the file holds anything but a whole number of 0 or more, and OSError if the file system fails.
    """
    try:
        with open(path) as restarts_file:
            saved_text = restarts_file.read()
    except OSError as error:
        if error.errno == errno.ENOENT:
            return 0
        raise
    count = int(saved_text.strip())
    if count < 0:
        raise ValueError(f"{path} holds {count}, but a count cannot be negative")
    return count


def count_restart(path: str = RESTARTS_PATH) -> int:
    """Add one to the count in `path`, creating the file if needed, and return the new count.

    Raises ValueError, and leaves the file as it was, if the file holds anything but a whole number of 0 or more.
    Raises OSError if the file system fails.
    """
    count = read_restart_count(path) + 1
    temporary_path = path + TEMPORARY_SUFFIX
    with open(temporary_path, "w") as temporary_file:
        temporary_file.write(f"{count}\n")
    os.rename(temporary_path, path)
    return count


def count_boot(
    path: str = RESTARTS_PATH,
    working_directory: "str | None" = None,
    report: "Callable[[str], object]" = log,
) -> "int | None":
    """Count this boot in `path` and report the new count, if main.py runs from the flash root.

    Returns the new count, or None when nothing was counted. A failure is reported, not raised, because the count must
    never stop Miasma from starting. `working_directory` defaults to `os.getcwd()`, and `report` to
    `miasma.console.log`, which writes to the serial console.
    """
    if working_directory is None:
        working_directory = os.getcwd()
    if working_directory != FLASH_ROOT:
        report(f"boot not counted in {path}, because Miasma runs from {working_directory}, not from flash")
        return None
    try:
        count = count_restart(path)
    except (OSError, ValueError) as error:
        report(f"could not count this boot in {path}: {type(error).__name__}: {error}")
        return None
    report(f"boot {count} counted in {path}")
    return count
