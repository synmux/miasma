"""Tests for miasma.storage: the file helpers that the boot count and the history share.

These tests write real files, in a folder of their own under the system's temporary folder, because the helpers' whole
job is to survive on a file system.
"""

import os
import sys
import time

from assertions import expect_error
from fake_clock import advance
from fake_flash import CARD_BLOCK_BYTES, CARD_BLOCKS, blank_card, call_on_presto_file_systems, formatted_card
from fake_sd_card import FakeSdCard
from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.storage import (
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
    open_for_writing,
    read_saved_text,
    remove_directory,
    remove_file,
    rename_path,
    replace_file_text,
    replace_file_text_steps,
    sd_card_failure,
    sd_card_mount_steps,
    sd_card_mounted,
    unmount_sd_card,
)

SCRATCH_FOLDER_NAME = "miasma-storage-test"
CARD_BYTES = CARD_BLOCKS * CARD_BLOCK_BYTES


def ignore_report(message: str):
    """Take a report that a test does not check."""


def test_the_temporary_file_takes_the_suffix_new():
    assert TEMPORARY_SUFFIX == ".new"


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
    assert read_saved_text(path, 100) is None
    write_text(path, "  12\n")
    assert read_saved_text(path, 100) == "12"


def test_read_saved_text_gives_an_empty_string_for_an_empty_file():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/saved.txt"
    write_text(path, "")
    assert read_saved_text(path, 100) == ""


def test_read_saved_text_raises_os_error_for_a_path_that_is_not_a_file():
    # A folder in place of the file is a file system fault, not a missing file, so it must not read as None.
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    try:
        result = read_saved_text(folder, 100)
    except OSError:
        return
    raise AssertionError(f"expected OSError, got {result!r}")


def test_paths_under_the_sd_mount_point_are_on_the_card_while_it_is_mounted():
    assert SD_MOUNT_POINT == "/sd"

    def check_paths(flash):
        assert not on_sd_card("/sd/miasma-history.json")
        assert mount_sd_card(ignore_report)
        assert on_sd_card("/sd/miasma-history.json")
        assert not on_sd_card("/sd")
        assert not on_sd_card("/sdcard.json")
        assert not on_sd_card("/history.json")
        assert not on_sd_card("RESTARTS.txt")

    call_on_presto_file_systems(check_paths, card=formatted_card())


def test_once_flash_writes_are_forbidden_a_write_off_the_card_raises_and_writes_nothing():
    path = empty_scratch_folder(SCRATCH_FOLDER_NAME) + "/forbidden.txt"
    forbid_flash_writes()
    try:
        assert flash_writes_forbidden()
        error = expect_error(FlashWriteForbiddenError, lambda: replace_file_text(path, "text"))
        assert path in str(error)
        assert read_saved_text(path, 100) is None
    finally:
        allow_flash_writes()
    assert not flash_writes_forbidden()
    replace_file_text(path, "text")
    assert read_text(path) == "text"


def test_without_the_cards_driver_mounting_reports_and_returns_false():
    """`call_without_module()` would hide `machine` and `miasma` too, and the report would be about one of those."""
    messages = []
    hidden_names = ("sdcard", "miasma.sd_card")
    saved_modules = {name: sys.modules.pop(name) for name in hidden_names if name in sys.modules}
    # A module with nothing in it.
    sys.modules["sdcard"] = type("Empty", (), {})  # pyright: ignore[reportArgumentType] - any object will do
    try:
        assert mount_sd_card(messages.append) is False
    finally:
        for name in hidden_names:
            sys.modules.pop(name, None)
        sys.modules.update(saved_modules)
    assert len(messages) == 1
    assert "sdcard driver is missing" in messages[0] and "SDCard" in messages[0], messages


def test_a_card_mounts_once_and_then_counts_as_mounted():
    messages = []

    def mount_twice(flash):
        assert mount_sd_card(messages.append) is True
        assert mount_sd_card(messages.append) is True

    call_on_presto_file_systems(mount_twice, card=formatted_card())
    assert messages == ["storage: microSD card mounted at /sd", "storage: microSD card already mounted at /sd"]


def mounted_after(card: FakeSdCard) -> "tuple[bool, list[str], int]":
    """Mount `card` as the start does. Return what `mount_sd_card()` returned and reported, and how long it took."""
    messages = []

    def mount(flash):
        began_ms = time.ticks_ms()
        mounted = mount_sd_card(messages.append)
        return mounted, messages, time.ticks_diff(time.ticks_ms(), began_ms)

    return call_on_presto_file_systems(mount, card=card)


def test_a_card_that_a_reset_caught_in_a_write_gets_more_tries():
    card = FakeSdCard(formatted_card())
    card.stay_busy(200)
    mounted, messages, _ = mounted_after(card)
    assert mounted
    assert messages == ["storage: microSD card mounted at /sd, at try 3"], messages


def test_a_card_that_never_answers_keeps_the_start_waiting_for_two_seconds():
    card = FakeSdCard(formatted_card())
    card.stay_busy()
    mounted, messages, took_ms = mounted_after(card)
    assert not mounted
    assert messages == ["storage: no microSD card mounted at /sd: OSError: no SD card"]
    # The last try starts within the two seconds, and takes its few milliseconds.
    assert 1_850 <= took_ms <= 2_060, took_ms


def test_slow_tries_never_keep_the_watchdog_waiting():
    """A card that answers but never finishes starting costs the most, and the watchdog allows 16 s."""
    mounted, messages, took_ms = mounted_after(FakeSdCard(formatted_card(), ready_after_polls=1_000_000))
    assert not mounted
    assert "still starting" in messages[0]
    assert took_ms < 4_000, took_ms


def test_a_card_can_be_mounted_in_steps_that_each_fit_between_two_readings():
    """The live readout's loop may not wait 350 ms for anything."""

    def mount_in_steps(flash):
        longest_ms = 0
        began_ms = time.ticks_ms()
        for wait_ms in sd_card_mount_steps():
            assert not sd_card_mounted()
            longest_ms = max(longest_ms, time.ticks_diff(time.ticks_ms(), began_ms))
            advance(wait_ms)
            began_ms = time.ticks_ms()
        assert sd_card_mounted()
        return max(longest_ms, time.ticks_diff(time.ticks_ms(), began_ms))

    longest_ms = call_on_presto_file_systems(mount_in_steps, FakeSdCard(formatted_card(), ready_after_polls=20))
    assert longest_ms < 100, longest_ms


def test_a_card_that_fails_says_why_and_comes_off_without_a_write_to_the_flash():
    card = FakeSdCard(formatted_card())

    def lose_the_card(flash):
        assert mount_sd_card(ignore_report)
        forbid_flash_writes()
        changes_before = flash.changes
        append_file_text("/sd/log.txt", "before\n")
        assert sd_card_failure() is None
        card.pull_out()
        expect_error(OSError, lambda: append_file_text("/sd/log.txt", "lost\n"))
        assert sd_card_failure()
        unmount_sd_card()
        assert not sd_card_mounted()
        assert sd_card_failure() is None
        expect_error(FlashWriteForbiddenError, lambda: append_file_text("/sd/log.txt", "to the flash\n"))
        assert flash.changes == changes_before, f"{flash.changes - changes_before} changes to the flash"
        card.put_back()
        assert mount_sd_card(ignore_report)
        append_file_text("/sd/log.txt", "after\n")
        assert read_text("/sd/log.txt") == "before\nafter\n"

    try:
        call_on_presto_file_systems(lose_the_card, card)
    finally:
        allow_flash_writes()


def test_a_missing_file_and_a_full_card_are_not_the_cards_failure():
    """A card that still answers stays mounted, because taking it off would cure neither."""

    def use_the_card(flash):
        assert mount_sd_card(ignore_report)
        assert read_saved_text("/sd/none.txt", 100) is None
        expect_error(OSError, lambda: append_file_text("/sd/log.txt", "x" * CARD_BYTES))
        assert sd_card_failure() is None

    call_on_presto_file_systems(use_the_card, card=formatted_card())


def test_a_card_mounts_over_a_folder_called_sd_on_the_flash_and_takes_the_writes():
    def write_to_card(flash):
        assert mount_sd_card(ignore_report) is True
        forbid_flash_writes()
        changes_before = flash.changes
        make_directory("/sd/logs")
        append_file_text("/sd/logs/20270101.txt", "line\n")
        replace_file_text("/sd/miasma-history.json", "{}")
        assert read_text("/sd/logs/20270101.txt") == "line\n"
        assert read_text("/sd/miasma-history.json") == "{}"
        assert flash.changes == changes_before, f"{flash.changes - changes_before} changes to the flash"

    for sd_folder_on_flash in (False, True):
        try:
            call_on_presto_file_systems(write_to_card, formatted_card(), sd_folder_on_flash)
        finally:
            allow_flash_writes()


def test_a_card_that_goes_between_the_steps_of_a_replacement_leaves_the_flash_alone():
    """The path belongs to the flash from then on."""

    def replace(flash):
        assert mount_sd_card(ignore_report) is True
        forbid_flash_writes()
        steps = replace_file_text_steps("/sd/miasma-history.json", "{}")
        next(steps)
        changes_before = flash.changes
        unmount_sd_card()
        expect_error(FlashWriteForbiddenError, lambda: next(steps))
        assert flash.changes == changes_before, f"{flash.changes - changes_before} changes to the flash"

    try:
        call_on_presto_file_systems(replace, formatted_card())
    finally:
        allow_flash_writes()


def test_without_a_mounted_card_nothing_under_sd_reaches_the_flash():
    # syn asked on 2027-01-01 that Miasma never write to the flash with the display on, even with no microSD card.
    def try_to_write(flash):
        messages = []
        assert mount_sd_card(messages.append) is False
        assert len(messages) == 1
        assert "no microSD card" in messages[0]
        forbid_flash_writes()
        changes_before = flash.changes
        expect_error(FlashWriteForbiddenError, lambda: make_directory("/sd/logs"))
        expect_error(FlashWriteForbiddenError, lambda: append_file_text("/sd/log.txt", "line\n"))
        expect_error(FlashWriteForbiddenError, lambda: replace_file_text("/sd/miasma-history.json", "{}"))
        assert flash.changes == changes_before, f"{flash.changes - changes_before} changes to the flash"

    for sd_folder_on_flash in (False, True):
        for card in (None, blank_card()):
            try:
                call_on_presto_file_systems(try_to_write, card, sd_folder_on_flash)
            finally:
                allow_flash_writes()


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


def test_the_helpers_that_install_a_release_write_rename_and_delete():
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    make_directory(folder + "/release")
    with open_for_writing(folder + "/release/part") as release_file:
        release_file.write(b"\x00\xff")
    rename_path(folder + "/release", folder + "/whole")
    with open(folder + "/whole/part", "rb") as release_file:
        assert release_file.read() == b"\x00\xff"
    remove_file(folder + "/whole/part")
    remove_directory(folder + "/whole")
    assert os.listdir(folder) == []


def test_each_of_those_helpers_refuses_the_flash_while_writes_are_forbidden():
    """An install that went on after the display started would hang the Presto at its next step, whichever that is."""
    folder = empty_scratch_folder(SCRATCH_FOLDER_NAME)
    make_directory(folder + "/release")
    write_text(folder + "/release/part", "kept")
    forbid_flash_writes()
    try:
        for write in (
            lambda: open_for_writing(folder + "/release/part"),
            lambda: rename_path(folder + "/release", folder + "/whole"),
            lambda: rename_path("/sd/release", folder + "/whole"),
            lambda: rename_path(folder + "/release", "/sd/whole"),
            lambda: remove_file(folder + "/release/part"),
            lambda: remove_directory(folder + "/release"),
        ):
            expect_error(FlashWriteForbiddenError, write)
    finally:
        allow_flash_writes()
    assert read_text(folder + "/release/part") == "kept"
    remove_file(folder + "/release/part")
    remove_directory(folder + "/release")
