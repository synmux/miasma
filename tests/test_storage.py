"""Tests for miasma.storage: the file helpers that the boot count and the history share.

These tests write real files, in a folder of their own under the system's temporary folder, because the helpers' whole
job is to survive on a file system.
"""

import os

from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.storage import (
    FLASH_ROOT,
    TEMPORARY_SUFFIX,
    read_saved_text,
    replace_file_text,
    running_from_flash,
)

SCRATCH_FOLDER_NAME = "miasma-storage-test"


def test_the_flash_root_is_the_top_of_the_presto_file_system():
    assert FLASH_ROOT == "/"


def test_the_temporary_file_takes_the_suffix_new():
    assert TEMPORARY_SUFFIX == ".new"


def test_running_from_flash_is_true_only_in_the_flash_root():
    assert running_from_flash(FLASH_ROOT)
    assert not running_from_flash("/remote")
    assert not running_from_flash("/lib")
    assert not running_from_flash("")


def test_running_from_flash_defaults_to_the_current_working_directory():
    assert running_from_flash() == (os.getcwd() == FLASH_ROOT)


def test_replace_file_text_replaces_what_the_file_held_and_leaves_no_temporary_file_behind():
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    path = folder + "/saved.txt"
    replace_file_text(path, "first\n")
    replace_file_text(path, "second\n")
    assert read_text(path) == "second\n"
    assert os.listdir(folder) == ["saved.txt"]


def test_replace_file_text_creates_the_file_when_there_is_none():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/saved.txt"
    replace_file_text(path, "new\n")
    assert read_text(path) == "new\n"


def test_replace_file_text_raises_os_error_in_a_folder_that_does_not_exist():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/no-such-folder/saved.txt"
    try:
        replace_file_text(path, "text")
    except OSError:
        return
    raise AssertionError("expected OSError")


def test_replace_file_text_leaves_the_old_file_when_the_new_text_cannot_be_written():
    # A power cut while the temporary file is open leaves a half-written temporary file next to the untouched old one.
    # Simulate it: the old file must survive, and the next replace must still succeed over the stale temporary file.
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    path = folder + "/saved.txt"
    write_text(path, "old\n")
    write_text(path + TEMPORARY_SUFFIX, "half writ")
    assert read_text(path) == "old\n"
    replace_file_text(path, "new\n")
    assert read_text(path) == "new\n"
    assert os.listdir(folder) == ["saved.txt"]


def test_read_saved_text_strips_the_text_and_gives_none_for_a_missing_file():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/saved.txt"
    assert read_saved_text(path) is None
    write_text(path, "  12\n")
    assert read_saved_text(path) == "12"


def test_read_saved_text_gives_an_empty_string_for_an_empty_file():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/saved.txt"
    write_text(path, "")
    assert read_saved_text(path) == ""


def test_read_saved_text_raises_os_error_for_a_path_that_is_not_a_file():
    # A folder in place of the file is a file system fault, not a missing file, so it must not read as None.
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    try:
        result = read_saved_text(folder)
    except OSError:
        return
    raise AssertionError(f"expected OSError, got {result!r}")
