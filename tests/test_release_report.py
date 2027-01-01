"""Tests for miasma.release_report: what the Presto says about its releases, to the log, MQTT and the screen."""

import os

from fake_boot_link import FakeBootLink
from sample_release import FIRMWARE, KEY, SEQUENCE

from miasma import boot_link
from miasma.release_report import ReleaseReport, read_last_crash
from miasma.update_check import UpdateCheck

CRASH_PATH = "/tmp/miasma-crash-test.txt"


def report_for(link, last_crash: "str | None" = None, with_check: bool = True) -> ReleaseReport:
    check = UpdateCheck(link, "https://updates.example.org/m.json", KEY, FIRMWARE) if with_check else None
    return ReleaseReport(link, last_crash, check)


def test_a_confirmed_release_reports_itself_and_nothing_wrong():
    fields = report_for(FakeBootLink(sequence=SEQUENCE)).fields()
    assert fields == {
        "sequence": SEQUENCE,
        "standing": "confirmed",
        "last_run": "power lost",
        "last_install": None,
        "last_crash": None,
        "update_problem": None,
        "waiting": None,
        "rejected": None,
    }, fields


def test_a_release_on_trial_says_what_it_has_proved():
    link = FakeBootLink(sequence=SEQUENCE, standing="trial")
    report = report_for(link)
    for proofs, names in ((0, []), (1, ["installs"]), (6, ["ran", "checks"]), (7, ["installs", "ran", "checks"])):
        link.proofs = proofs
        fields = report.fields()
        assert fields is not None and fields["proved"] == names, fields


def test_a_rejected_release_and_the_crash_behind_it_are_reported():
    link = FakeBootLink(sequence=SEQUENCE, last_end="crashed", waiting=SEQUENCE + 5)
    link.rejected = {"sequence": SEQUENCE + 1, "reason": "crashed"}
    fields = report_for(link, f"{SEQUENCE + 1} ValueError: no such cat").fields()
    assert fields is not None
    assert fields["rejected"] == {"sequence": SEQUENCE + 1, "reason": "crashed"}
    assert fields["last_crash"] == f"{SEQUENCE + 1} ValueError: no such cat"
    assert fields["last_run"] == "crashed"
    assert fields["waiting"] == SEQUENCE + 5


def test_an_old_crash_is_not_passed_off_as_the_reason_for_a_newer_rejection():
    """The card keeps its last crash for good, while a hang leaves no crash file."""
    link = FakeBootLink(sequence=SEQUENCE)
    link.rejected = {"sequence": SEQUENCE + 1, "reason": "hung"}
    report = report_for(link, f"{SEQUENCE - 1} ValueError: no such cat")
    fields = report.fields()
    assert fields is not None and fields["last_crash"] is None, fields
    assert not any("crash on the card" in line for line in report.log_lines())


def test_a_crash_of_the_running_release_is_reported():
    fields = report_for(FakeBootLink(sequence=SEQUENCE), f"{SEQUENCE} ValueError: no such cat").fields()
    assert fields is not None and fields["last_crash"] == f"{SEQUENCE} ValueError: no such cat"


def test_a_failed_check_and_a_refused_manifest_are_problems():
    report = report_for(FakeBootLink())
    assert report.update_check is not None
    report.update_check.refusal = "release 7 is for firmware another"
    fields = report.fields()
    assert fields is not None and fields["update_problem"] == "release 7 is for firmware another"
    report.update_check.last_problem = "HttpError: 503"
    fields = report.fields()
    assert fields is not None and fields["update_problem"] == "HttpError: 503"


def test_updates_that_are_off_are_a_problem_too():
    fields = report_for(FakeBootLink(), with_check=False).fields()
    assert fields is not None and "off" in fields["update_problem"] and "Wi-Fi" in fields["update_problem"]


def test_the_outcome_of_the_updater_is_reported():
    boot_link.update_outcome = "failed: NetworkError: no Wi-Fi after 90 s"
    try:
        fields = report_for(FakeBootLink()).fields()
    finally:
        boot_link.update_outcome = ""
    assert fields is not None and fields["last_install"] == "failed: NetworkError: no Wi-Fi after 90 s"


def test_without_a_boot_stage_there_is_no_release():
    report = ReleaseReport(None, None, None)
    assert report.fields() is None
    assert report.log_lines() == ["release: none, because Miasma runs without its boot stage"]


def test_the_log_starts_with_the_release_and_whatever_went_wrong():
    link = FakeBootLink(sequence=SEQUENCE, standing="factory", last_end="crashed")
    link.rejected = {"sequence": SEQUENCE + 1, "reason": "crashed"}
    lines = report_for(link, f"{SEQUENCE + 1} ValueError: no such cat").log_lines()
    assert lines[0] == f"release: {SEQUENCE}, factory, boot 7; the last run: crashed"
    assert lines[1] == f"release: {SEQUENCE + 1} was rejected: crashed"
    assert lines[2] == f"release: the last crash on the card: {SEQUENCE + 1} ValueError: no such cat"
    assert len(lines) == 3, lines
    assert len(report_for(FakeBootLink()).log_lines()) == 1


def test_the_log_says_why_updates_are_off():
    lines = report_for(FakeBootLink(), with_check=False).log_lines()
    assert len(lines) == 2 and lines[1].startswith("update: off, because secrets.py lacks the Wi-Fi network"), lines


def test_the_crash_file_gives_one_short_line():
    with open(CRASH_PATH, "w") as crash_file:
        crash_file.write("1798761600 ValueError: " + "x" * 500 + "\nmore\n")
    line = read_last_crash(True, CRASH_PATH)
    assert line is not None and line.startswith("1798761600 ValueError: xxx") and len(line) <= 200
    assert "\n" not in line
    assert read_last_crash(False, CRASH_PATH) is None
    os.remove(CRASH_PATH)
    assert read_last_crash(True, CRASH_PATH) is None
    with open(CRASH_PATH, "wb") as crash_file:
        crash_file.write(b"\xff\xfe\n")
    assert read_last_crash(True, CRASH_PATH) is None
    os.remove(CRASH_PATH)
