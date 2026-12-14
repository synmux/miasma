"""Tests for miasma.screen's touch waits, against a fake Presto whose touch panel follows a script on the fake clock."""

import time

from miasma.screen import TOUCH_POLL_INTERVAL_MS, wait_for_timeout_or_touch, wait_for_touch_release

WAIT_DURATION_MS = 10_000


class FakeTouchPanel:
    def __init__(self):
        self.state = False


class FakePresto:
    """The part of a Presto that the waits use. `touch_changes` holds (ms after construction, touched) pairs in time
    order, and `touch_poll()` reads the panel as the script says it stands at the fake clock's current time, as the
    real panel reports whatever the finger is doing when it is polled."""

    def __init__(self, touched_at_start: bool = False, touch_changes: "tuple[tuple[int, bool], ...]" = ()):
        self.started_ms = time.ticks_ms()
        self.touched_at_start = touched_at_start
        self.touch_changes = touch_changes
        self.touch = FakeTouchPanel()
        self.touch.state = touched_at_start
        self.polls = 0

    def touch_poll(self):
        self.polls += 1
        elapsed_ms = time.ticks_diff(time.ticks_ms(), self.started_ms)
        touched = self.touched_at_start
        for change_ms, touched_after_change in self.touch_changes:
            if change_ms <= elapsed_ms:
                touched = touched_after_change
        self.touch.state = touched

    def elapsed_ms(self) -> int:
        return time.ticks_diff(time.ticks_ms(), self.started_ms)


def test_the_wait_times_out_when_nobody_touches_the_screen():
    presto = FakePresto()
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_a_press_ends_the_wait_within_one_poll():
    presto = FakePresto(touch_changes=((3_000, True),))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 3_000 <= presto.elapsed_ms() < 3_000 + TOUCH_POLL_INTERVAL_MS


def test_a_press_before_the_first_poll_ends_the_wait_at_once():
    presto = FakePresto(touch_changes=((0, True),))
    presto.touch.state = False  # The press lands between construction and the wait's first poll.
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert presto.elapsed_ms() == 0


def test_a_finger_already_on_the_screen_does_not_end_the_wait():
    presto = FakePresto(touched_at_start=True)
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_lifting_the_finger_and_pressing_again_ends_the_wait():
    presto = FakePresto(touched_at_start=True, touch_changes=((500, False), (2_000, True)))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 2_000 <= presto.elapsed_ms() < 2_000 + TOUCH_POLL_INTERVAL_MS


def test_a_finger_lifted_without_a_new_press_lets_the_wait_time_out():
    presto = FakePresto(touched_at_start=True, touch_changes=((500, False),))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_wait_for_touch_release_returns_once_the_finger_lifts():
    presto = FakePresto(touched_at_start=True, touch_changes=((700, False),))
    wait_for_touch_release(presto)
    assert 700 <= presto.elapsed_ms() < 700 + TOUCH_POLL_INTERVAL_MS
    assert presto.touch.state is False


def test_wait_for_touch_release_returns_at_once_when_nobody_is_touching():
    presto = FakePresto()
    wait_for_touch_release(presto)
    assert presto.elapsed_ms() == 0
    assert presto.polls == 1
