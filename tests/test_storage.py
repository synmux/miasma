"""Tests for miasma.storage: the file helpers that the boot count and the history share.

These tests write real files, in a folder of their own under the system's temporary folder, because the helpers' whole
job is to survive on a file system.
"""

import os

from assertions import expect_error
from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.storage import (
    FLASH_ROOT,
    SD_MOUNT_POINT,
    TEMPORARY_SUFFIX,
    FlashWriteForbiddenError,
    allow_flash_writes,
    append_file_text,
    flash_writes_forbidden,
    forbid_flash_writes,
    make_directory,
    mount_sd_card,
    on_sd_card,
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


def test_paths_under_the_sd_mount_point_are_on_the_card():
    assert SD_MOUNT_POINT == "/sd"
    assert on_sd_card("/sd/miasma-history.json")
    assert not on_sd_card("/sd")
    assert not on_sd_card("/sdcard.json")
    assert not on_sd_card("/history.json")
    assert not on_sd_card("RESTARTS.txt")


def test_once_flash_writes_are_forbidden_a_write_off_the_card_raises_and_writes_nothing():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/forbidden.txt"
    forbid_flash_writes()
    try:
        assert flash_writes_forbidden()
        error = expect_error(FlashWriteForbiddenError, lambda: replace_file_text(path, "text"))
        assert path in str(error)
        assert read_saved_text(path) is None
    finally:
        allow_flash_writes()
    assert not flash_writes_forbidden()
    replace_file_text(path, "text")
    assert read_text(path) == "text"


def test_without_a_card_or_its_driver_mounting_reports_and_returns_false():
    messages = []
    assert mount_sd_card(messages.append) is False
    assert len(messages) == 1
    assert "microSD" in messages[0]


def test_append_and_make_directory_refuse_the_flash_while_writes_are_forbidden():
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    forbid_flash_writes()
    try:
        expect_error(FlashWriteForbiddenError, lambda: append_file_text(folder + "/log.txt", "line\n"))
        expect_error(FlashWriteForbiddenError, lambda: make_directory(folder + "/logs"))
    finally:
        allow_flash_writes()
    make_directory(folder + "/logs")
    make_directory(folder + "/logs")
    append_file_text(folder + "/logs/log.txt", "one\n")
    append_file_text(folder + "/logs/log.txt", "two\n")
    assert read_text(folder + "/logs/log.txt") == "one\ntwo\n"
    os.remove(folder + "/logs/log.txt")
    os.rmdir(folder + "/logs")
