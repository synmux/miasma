"""The file helpers that the boot count and the readings' history share.

Everything that Miasma keeps on the Presto's flash goes through `replace_file_text()`, which writes a temporary file and
renames it over the real one. The Presto's flash holds littlefs, whose rename replaces the old file in one step, so a
power cut during a write leaves the old text or the new, never part of either.

Under `just run`, `src/` is mounted at `/remote` and the working directory is `/remote`, where nothing may write,
because every write there would land in the computer's `src/` folder. `running_from_flash()` tells the callers apart:
code that persists anything asks it first, and skips the write when it answers False.
"""

import errno
import os

FLASH_ROOT = "/"
TEMPORARY_SUFFIX = ".new"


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
        with open(path) as saved_file:
            return saved_file.read().strip()
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise
