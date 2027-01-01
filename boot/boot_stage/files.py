"""The two file helpers that the boot stage needs. `miasma.storage` has the same two for the releases, and the boot
stage keeps its own, because it must start whatever is wrong with a release.

The Presto's flash holds littlefs, whose rename replaces the old file in one step, so a power cut during a write leaves
the old text or the new, never part of either.
"""

import errno
import os


def replace_file_text(path: str, text: str) -> None:
    """Put `text` in `path`, creating the file if needed, by writing another file and renaming it over `path`. Call it
    only before the display starts. Raises OSError if the file system fails."""
    with open(path + ".new", "w") as new_file:
        new_file.write(text)
    os.rename(path + ".new", path)


def read_saved_text(path: str) -> "str | None":
    """Return the text in `path` without the spaces and line ends around it, or None if there is no such file."""
    try:
        with open(path) as saved_file:
            return saved_file.read().strip()
    except OSError as error:
        if error.errno == errno.ENOENT:
            return None
        raise
