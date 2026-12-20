"""Tests for miasma.card_log: the serial console's lines, copied to a file a day on the microSD card."""

import fake_clock
import scratch_files

from miasma.card_log import BUFFER_LINES, FLUSH_INTERVAL_MS, CardLog
from miasma.local_time import UNKNOWN_UTC_STAMP, epoch_from_civil

FOLDER_NAME = "miasma-card-log-tests"
DAY_S = epoch_from_civil(2026, 12, 17, 3, 15, 44)


class WallClock:
    def __init__(self, epoch_s: int):
        self.epoch_s = epoch_s

    def __call__(self) -> int:
        return self.epoch_s


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)


def card_log(clock_set: bool = True, epoch_s: int = DAY_S) -> "tuple[CardLog, str, WallClock, Messages]":
    folder = scratch_files.empty_scratch_folder(FOLDER_NAME)
    wall_clock = WallClock(epoch_s)
    messages = Messages()
    log = CardLog(folder, wall_clock, report=messages)
    log.clock_set = clock_set
    return log, folder, wall_clock, messages


def read(path: str) -> str:
    with open(path) as log_file:
        return log_file.read()


def test_lines_land_in_a_file_named_for_the_utc_day_with_the_time_in_front():
    log, folder, _, _ = card_log()
    log.add("Miasma [      4.189] starting Miasma 0.1.0")
    assert log.flush() is True
    assert read(folder + "/20261217.txt") == "2026-12-17T03:15:44Z Miasma [      4.189] starting Miasma 0.1.0\n"


def test_each_flush_appends_and_a_new_day_starts_a_new_file():
    log, folder, wall_clock, _ = card_log()
    log.add("first")
    log.flush()
    log.add("second")
    log.flush()
    assert read(folder + "/20261217.txt").count("\n") == 2
    wall_clock.epoch_s = epoch_from_civil(2026, 12, 18, 0, 0, 1)
    log.add("third")
    log.flush()
    assert read(folder + "/20261218.txt").endswith("third\n")
    assert read(folder + "/20261217.txt").count("\n") == 2


def test_lines_wait_for_the_clock_and_then_go_to_its_day():
    log, folder, _, _ = card_log(clock_set=False)
    log.add("before the clock")
    assert log.flush() is False
    log.clock_set = True
    log.add("after the clock")
    assert log.flush() is True
    text = read(folder + "/20261217.txt")
    assert text.startswith(UNKNOWN_UTC_STAMP + " before the clock\n")
    assert text.endswith("Z after the clock\n")


def test_the_buffer_keeps_only_the_newest_lines_and_says_how_many_it_dropped():
    log, folder, _, _ = card_log(clock_set=False)
    for line_number in range(BUFFER_LINES + 5):
        log.add(f"line {line_number}")
    log.clock_set = True
    log.flush()
    text = read(folder + "/20261217.txt")
    assert "card log: dropped 5 lines while waiting" in text
    assert "line 4\n" not in text
    assert text.endswith(f"line {BUFFER_LINES + 4}\n")


def test_a_failing_card_stops_the_log_and_reports_once():
    log, _, _, messages = card_log()
    log.directory = "/no/such/folder/for/miasma/logs"
    log.add("a line")
    assert log.flush() is False
    log.add("another")
    assert log.flush() is False
    assert len(messages.lines) == 1
    assert "card log: stopped" in messages.lines[0]
    assert log.enabled is False


def test_flush_if_due_waits_for_the_interval():
    log, folder, _, _ = card_log()
    log.add("a line")
    assert log.flush_if_due() is False
    fake_clock.advance(FLUSH_INTERVAL_MS)
    assert log.flush_if_due() is True
    assert read(folder + "/20261217.txt").endswith("a line\n")


def test_a_due_flush_that_fails_still_says_that_it_went_to_the_card():
    # Monitor.tick() passes this on to the screen, which then leaves its refresh for the next idle call, because a
    # write that fails can take as long as one that succeeds.
    log, _, _, _ = card_log()
    log.directory = "/no/such/folder/for/miasma/logs"
    log.add("a line")
    fake_clock.advance(FLUSH_INTERVAL_MS)
    assert log.flush_if_due() is True
    assert log.enabled is False
    log.add("another")
    fake_clock.advance(FLUSH_INTERVAL_MS)
    assert log.flush_if_due() is False
