"""Tests for miasma.console: the one way Miasma writes to the serial console."""

import time

from fake_clock import advance

from miasma.console import CONSOLE_DRAIN_MS, add_line_sink, drain, log, remove_line_sink, running_ms, stamp


def milliseconds_in(stamped: str) -> int:
    """The time in a stamped line, in milliseconds."""
    seconds_text = stamped[len("Miasma [") : stamped.index("]")]
    whole_seconds, milliseconds = seconds_text.split(".")
    assert len(milliseconds) == 3, stamped
    return int(whole_seconds) * 1000 + int(milliseconds)


def test_a_line_carries_miasmas_name_and_running_time_before_the_message():
    stamped = stamp("sensor check: 9 of 10 modules OK")
    assert stamped.startswith("Miasma [")
    assert stamped.endswith("] sensor check: 9 of 10 modules OK")
    # Seven columns of seconds and three of milliseconds, so the messages line up for 115 days.
    assert stamped.index("]") == len("Miasma [") + 11, stamped


def test_the_stamp_counts_the_time_between_lines_to_the_millisecond():
    lines = []
    log("first", lines.append)
    advance(1_250)
    log("second", lines.append)
    advance(7)
    log("third", lines.append)
    assert milliseconds_in(lines[1]) - milliseconds_in(lines[0]) == 1_250
    assert milliseconds_in(lines[2]) - milliseconds_in(lines[1]) == 7
    assert lines[2].endswith("] third")


def test_the_running_time_never_goes_back():
    before_ms = running_ms()
    advance(3)
    assert running_ms() - before_ms == 3
    assert running_ms() - before_ms == 3


def test_drain_waits_with_sleep_ms_so_that_the_usb_task_can_send_the_console():
    # On the Presto only a wait in `sleep_ms()` runs MicroPython's scheduler, which sends the console's bytes over
    # USB. `sleep_us()` busy-waits, and the bytes stay in the Presto.
    waits_ms = []
    real_sleep_ms = time.sleep_ms

    def recording_sleep_ms(duration_ms: int):
        waits_ms.append(duration_ms)
        real_sleep_ms(duration_ms)

    time.sleep_ms = recording_sleep_ms
    try:
        before_ms = time.ticks_ms()
        drain()
        waited_ms = time.ticks_diff(time.ticks_ms(), before_ms)
    finally:
        time.sleep_ms = real_sleep_ms
    assert waits_ms == [CONSOLE_DRAIN_MS], waits_ms
    assert waited_ms == CONSOLE_DRAIN_MS
    assert CONSOLE_DRAIN_MS >= 2, "sleep_ms(1) can return at once on the Presto"


def test_a_line_sink_gets_every_stamped_line_until_removed():
    received = []
    written = []
    add_line_sink(received.append)
    try:
        log("to the sink", written.append)
    finally:
        remove_line_sink(received.append)
    log("after removal", written.append)
    assert received == written[:1]
    assert received[0].endswith("to the sink")
