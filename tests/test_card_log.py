"""Tests for miasma.card_log: the serial console's lines, copied to a file a day on the microSD card."""

import os

import fake_clock
import scratch_files

from miasma.card_log import (
    BUFFER_LINES,
    FLUSH_EVERYTHING_LIMIT_MS,
    FLUSH_INTERVAL_MS,
    LONGEST_PAUSE_MS,
    MOST_CHARACTERS_PER_FLUSH,
    CardLog,
)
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
    log.flush_everything()
    text = read(folder + "/20261217.txt")
    assert "card log: dropped 5 lines while waiting" in text
    assert "line 4\n" not in text
    assert text.endswith(f"line {BUFFER_LINES + 4}\n")


def flush_all(log: CardLog) -> int:
    """Flush whenever it is due until nothing waits. Returns how many flushes that took."""
    flushes = 0
    while log.waiting:
        fake_clock.advance(100)
        flushes += log.flush_if_due()
        assert flushes < 1_000
    return flushes


def test_lines_that_could_not_be_written_wait_for_the_next_try_and_it_is_reported_once():
    log, folder, _, messages = card_log()
    log.directory = "/no/such/folder/for/miasma/logs"
    log.add("first")
    assert log.flush() is False
    log.add("second")
    assert log.flush() is False
    assert len(messages.lines) == 1, messages.lines
    assert messages.lines[0].startswith("card log: could not write /no/such/folder"), messages.lines
    log.directory = folder
    assert log.flush() is True
    assert read(folder + "/20261217.txt").endswith("Z first\n2026-12-17T03:15:44Z second\n")
    assert messages.lines[1:] == ["card log: writing again"], messages.lines


def test_a_file_that_cannot_be_written_is_tried_less_and_less_often():
    """A full card answers, so nothing takes it off, and a failed write costs as much time as a good one."""
    log, _, _, _ = card_log()
    log.directory = "/no/such/folder/for/miasma/logs"
    log.add("a line")
    pauses = []
    for _ in range(12):
        began_ms = fake_clock.now_ms()
        while not log.flush_if_due():
            fake_clock.advance(1_000)
        pauses.append((fake_clock.now_ms() - began_ms) // 1000)
    assert pauses[:4] == [5, 10, 20, 40], pauses
    assert pauses[-1] == LONGEST_PAUSE_MS // 1000, pauses


def test_without_a_card_the_lines_wait_and_go_to_the_next_one_at_once():
    log, folder, _, messages = card_log()
    log.enabled = False
    log.add("first")
    fake_clock.advance(10 * FLUSH_INTERVAL_MS)
    assert log.flush() is False
    assert log.flush_if_due() is False
    log.add("second")
    log.enabled = True
    assert log.flush_if_due() is True
    assert read(folder + "/20261217.txt").endswith("Z first\n2026-12-17T03:15:44Z second\n")
    assert messages.lines == []


def test_another_card_without_the_folder_gets_one():
    """The first card can fail in the history's save, so that no flush finds out."""
    log, folder, _, messages = card_log()
    log.directory = folder + "/logs"
    log.add("on the first card")
    assert log.flush() is True
    log.enabled = False
    log.flush_if_due()
    log.directory = folder + "/other-card"
    log.enabled = True
    log.add("on the second card")
    assert log.flush() is True, messages.lines
    assert read(folder + "/other-card/20261217.txt").endswith("on the second card\n")


def test_the_dropped_lines_are_still_counted_after_a_write_that_failed():
    log, folder, _, _ = card_log()
    log.directory = "/no/such/folder/for/miasma/logs"
    for line_number in range(BUFFER_LINES + 3):
        log.add(f"line {line_number}")
    assert log.flush() is False
    log.add("one more")
    log.directory = folder
    log.flush_everything()
    assert log.waiting == 0
    text = read(folder + "/20261217.txt")
    assert text.count("card log: dropped 4 lines while waiting") == 1, text[:200]
    assert text.count("\n") == BUFFER_LINES + 1


def test_a_long_wait_is_written_in_parts_that_each_take_little_time():
    """All of it at once would hold the live readout's loop for over a second."""
    log, folder, _, _ = card_log(clock_set=False)
    line = "x" * 100
    for line_number in range(BUFFER_LINES):
        log.add(f"{line_number} {line}")
    log.clock_set = True
    fake_clock.advance(FLUSH_INTERVAL_MS)
    began_ms = fake_clock.now_ms()
    sizes = []
    written = 0
    while log.waiting:
        if log.flush_if_due():
            size = len(read(folder + "/20261217.txt"))
            sizes.append(size - written)
            written = size
        fake_clock.advance(20)
    assert max(sizes) <= MOST_CHARACTERS_PER_FLUSH, max(sizes)
    assert fake_clock.now_ms() - began_ms < 60_000
    lines = read(folder + "/20261217.txt").split("\n")
    assert [int(each.split(" ")[1]) for each in lines[:-1]] == list(range(BUFFER_LINES))


def test_lines_that_waited_over_midnight_go_to_the_file_of_their_own_day():
    log, folder, wall_clock, _ = card_log(clock_set=False)
    log.add("before the clock")
    log.clock_set = True
    log.add("the day before")
    wall_clock.epoch_s = epoch_from_civil(2026, 12, 19, 0, 0, 1)
    log.add("the day after")
    flushes = 0
    while log.flush():
        flushes += 1
    assert flushes == 2, flushes
    assert log.waiting == 0
    lines_before = read(folder + "/20261217.txt").split("\n")
    assert [line.split("Z ")[-1] for line in lines_before] == ["before the clock", "the day before", ""], lines_before
    assert read(folder + "/20261219.txt") == "2026-12-19T00:00:01Z the day after\n"


def test_many_lines_from_before_the_clock_go_to_the_file_of_the_next_line_with_a_date():
    log, folder, wall_clock, _ = card_log(clock_set=False)
    filler = "x" * 80
    for number in range(2 * MOST_CHARACTERS_PER_FLUSH // len(filler)):
        log.add(f"{filler} {number}")
    log.clock_set = True
    log.add("the clock is set")
    wall_clock.epoch_s += 86_400
    log.flush_everything()
    text = read(folder + "/20261217.txt")
    assert text.count(filler) == 2 * MOST_CHARACTERS_PER_FLUSH // len(filler)
    assert text.endswith("the clock is set\n")
    assert os.listdir(folder) == ["20261217.txt"]


def test_a_line_longer_than_one_flush_still_goes():
    log, folder, _, _ = card_log()
    log.add("y" * (2 * MOST_CHARACTERS_PER_FLUSH))
    log.add("z")
    assert flush_all(log) == 2
    assert read(folder + "/20261217.txt").endswith("y\n2026-12-17T03:15:44Z z\n")


def test_a_flush_before_a_restart_writes_everything():
    log, folder, _, _ = card_log()
    for line_number in range(BUFFER_LINES):
        log.add(f"{line_number} " + "x" * 100)
    log.flush_everything()
    assert log.waiting == 0
    assert read(folder + "/20261217.txt").count("\n") == BUFFER_LINES


def test_a_flush_before_a_restart_leaves_the_watchdog_time_for_the_restart():
    """After a crash and at the end of a trial nothing feeds the watchdog, which allows 16 s."""
    log, _, _, _ = card_log()
    for number in range(BUFFER_LINES):
        log.add(f"{number:0100d}")

    def a_second_for_each_flush() -> int:
        fake_clock.advance(1_000)
        return DAY_S

    log.wall_clock = a_second_for_each_flush
    started_ms = fake_clock.now_ms()
    log.flush_everything()
    lasted_ms = fake_clock.now_ms() - started_ms
    assert FLUSH_EVERYTHING_LIMIT_MS <= lasted_ms <= FLUSH_EVERYTHING_LIMIT_MS + 1_000, lasted_ms
    assert 0 < log.waiting < BUFFER_LINES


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
    assert log.flush_if_due() is False
