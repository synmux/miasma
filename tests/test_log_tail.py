"""Tests for miasma.log_tail: the console's latest lines, kept for the engineering screen's log tab."""

from miasma.log_tail import LogTail


def test_the_tail_keeps_the_latest_lines_in_order_and_counts_every_one():
    tail = LogTail(capacity=3)
    assert tail.lines() == []
    assert tail.added == 0
    for index in range(5):
        tail.add(f"Miasma [     12.{index:03d}] line {index}")
    assert tail.added == 5
    assert tail.lines() == ["[12.002] line 2", "[12.003] line 3", "[12.004] line 4"]


def test_a_line_without_the_console_stamp_is_kept_as_it_is():
    tail = LogTail(capacity=2)
    tail.add("plain text")
    assert tail.lines() == ["plain text"]
