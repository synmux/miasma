"""Tests for miasma.log_relay: the console's lines, kept until the network service publishes them over MQTT."""

from miasma.local_time import UNKNOWN_UTC_STAMP, epoch_from_civil
from miasma.log_relay import BUFFER_LINES, LogRelay

STAMP_S = epoch_from_civil(2026, 12, 17, 20, 15, 0)


def relay(clock_set: bool = True) -> LogRelay:
    log_relay = LogRelay(wall_clock=lambda: STAMP_S)
    log_relay.clock_set = clock_set
    return log_relay


def test_lines_come_out_in_order_with_the_utc_time_in_front():
    log_relay = relay()
    log_relay.add("Miasma [      4.189] starting Miasma 0.1.0")
    log_relay.add("Miasma [      4.200] second")
    assert log_relay.waiting == 2
    assert log_relay.take(10) == [
        "2026-12-17T20:15:00Z Miasma [      4.189] starting Miasma 0.1.0",
        "2026-12-17T20:15:00Z Miasma [      4.200] second",
    ]
    assert log_relay.waiting == 0
    assert log_relay.take(10) == []


def test_lines_before_the_clock_carry_the_unknown_stamp():
    log_relay = relay(clock_set=False)
    log_relay.add("early")
    assert log_relay.take(1) == [UNKNOWN_UTC_STAMP + " early"]


def test_take_hands_out_at_most_the_count_asked_for():
    log_relay = relay()
    for index in range(5):
        log_relay.add(f"line {index}")
    assert [line[-6:] for line in log_relay.take(2)] == ["line 0", "line 1"]
    assert [line[-6:] for line in log_relay.take(10)] == ["line 2", "line 3", "line 4"]


def test_the_buffer_drops_the_oldest_and_says_how_many_when_it_hands_out_lines():
    log_relay = relay()
    for index in range(BUFFER_LINES + 3):
        log_relay.add(f"line {index}")
    assert log_relay.waiting == BUFFER_LINES
    lines = log_relay.take(2)
    assert lines[0] == "2026-12-17T20:15:00Z log relay: dropped 3 lines while MQTT could not take them", lines[0]
    assert lines[1].endswith("line 3"), lines[1]
    assert not any("dropped" in line for line in log_relay.take(BUFFER_LINES))


def test_lines_given_back_go_out_first_next_time():
    log_relay = relay()
    for index in range(4):
        log_relay.add(f"line {index}")
    lines = log_relay.take(3)
    log_relay.give_back(lines[1:])
    assert [line[-6:] for line in log_relay.take(10)] == ["line 1", "line 2", "line 3"]


def test_giving_back_more_than_the_buffer_holds_drops_the_oldest():
    log_relay = relay()
    for index in range(BUFFER_LINES):
        log_relay.add(f"line {index}")
    taken = log_relay.take(5)
    for index in range(5):
        log_relay.add(f"late {index}")
    log_relay.give_back(taken)
    assert log_relay.waiting == BUFFER_LINES
    assert log_relay.take(1)[0].endswith("dropped 5 lines while MQTT could not take them")


def test_the_relay_never_logs_so_it_can_sit_behind_the_console():
    # A sink that called log() would call itself. The relay only keeps lines, so adding one prints nothing.
    log_relay = relay()
    from miasma import console

    printed = []
    console.add_line_sink(log_relay.add)
    try:
        console.log("through the console", write=printed.append)
    finally:
        console.remove_line_sink(log_relay.add)
    assert len(printed) == 1
    assert log_relay.take(1)[0].endswith("] through the console")
