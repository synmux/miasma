"""Tests for miasma.restarts: the boot count in RESTARTS.txt.

These tests write real files, in a folder of their own under the system's temporary folder, because the count's
whole job is to survive on a file system.
"""

import os

from assertions import expect_error

from miasma.restarts import FLASH_ROOT, RESTARTS_PATH, count_boot, count_restart, read_restart_count

TEST_FOLDER_NAME = "miasma-restarts-test"


def empty_test_folder() -> str:
    """Return a folder for one test's files, created if missing and emptied if not."""
    folder = (os.getenv("TMPDIR") or "/tmp").rstrip("/") + "/" + TEST_FOLDER_NAME
    try:
        entry_names = os.listdir(folder)
    except OSError:
        os.mkdir(folder)
        return folder
    for entry_name in entry_names:
        os.remove(folder + "/" + entry_name)
    return folder


def write_text(path: str, text: str):
    with open(path, "w") as text_file:
        text_file.write(text)


def read_text(path: str) -> str:
    with open(path) as text_file:
        return text_file.read()


def test_the_count_lives_in_restarts_txt_at_the_flash_root():
    assert FLASH_ROOT == "/"
    assert RESTARTS_PATH == "/RESTARTS.txt"


def test_a_missing_file_counts_as_no_restarts():
    path = empty_test_folder() + "/RESTARTS.txt"
    assert read_restart_count(path) == 0


def test_the_first_count_creates_the_file_holding_one():
    folder = empty_test_folder()
    path = folder + "/RESTARTS.txt"
    assert count_restart(path) == 1
    assert read_text(path) == "1\n"


def test_each_count_adds_one_to_the_saved_count():
    path = empty_test_folder() + "/RESTARTS.txt"
    write_text(path, "41\n")
    assert count_restart(path) == 42
    assert count_restart(path) == 43
    assert read_text(path) == "43\n"
    assert read_restart_count(path) == 43


def test_a_count_without_a_trailing_newline_still_reads():
    path = empty_test_folder() + "/RESTARTS.txt"
    write_text(path, " 7 ")
    assert read_restart_count(path) == 7


def test_counting_leaves_no_temporary_file_behind():
    folder = empty_test_folder()
    count_restart(folder + "/RESTARTS.txt")
    count_restart(folder + "/RESTARTS.txt")
    assert os.listdir(folder) == ["RESTARTS.txt"]


def test_a_file_that_holds_no_whole_number_raises_value_error_and_stays_as_it_was():
    for bad_text in ("banana\n", "", "4.5\n", "-3\n"):
        path = empty_test_folder() + "/RESTARTS.txt"
        write_text(path, bad_text)
        expect_error(ValueError, lambda bad_path=path: count_restart(bad_path))
        assert read_text(path) == bad_text


def test_count_boot_counts_and_reports_when_main_runs_from_the_flash_root():
    path = empty_test_folder() + "/RESTARTS.txt"
    reports = []
    assert count_boot(path, FLASH_ROOT, reports.append) == 1
    assert count_boot(path, FLASH_ROOT, reports.append) == 2
    assert read_text(path) == "2\n"
    assert reports == [f"Miasma: boot 1 counted in {path}", f"Miasma: boot 2 counted in {path}"]


def test_count_boot_writes_nothing_under_just_run_which_runs_from_the_remote_mount():
    folder = empty_test_folder()
    path = folder + "/RESTARTS.txt"
    reports = []
    assert count_boot(path, "/remote", reports.append) is None
    assert os.listdir(folder) == []
    assert reports == [f"Miasma: boot not counted in {path}, because Miasma runs from /remote, not from flash"]


def test_count_boot_reports_a_bad_file_instead_of_raising_and_leaves_it_alone():
    path = empty_test_folder() + "/RESTARTS.txt"
    write_text(path, "banana\n")
    reports = []
    assert count_boot(path, FLASH_ROOT, reports.append) is None
    assert read_text(path) == "banana\n"
    assert len(reports) == 1
    assert reports[0].startswith(f"Miasma: could not count this boot in {path}: ValueError: ")


def test_count_boot_reports_a_file_system_error_instead_of_raising():
    path = empty_test_folder() + "/no-such-folder/RESTARTS.txt"
    reports = []
    assert count_boot(path, FLASH_ROOT, reports.append) is None
    assert len(reports) == 1
    assert reports[0].startswith(f"Miasma: could not count this boot in {path}: OSError: ")
