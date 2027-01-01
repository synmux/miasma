"""Tests for miasma.screen's touch waits, against a fake Presto whose touch panel follows a script on the fake clock."""

import time

from fake_boot_link import FakeBootLink, while_linked

from miasma.screen import (
    RELEASE_SETTLE_MS,
    TOUCH_POLL_INTERVAL_MS,
    wait_for_timeout_or_touch,
    wait_for_touch_release,
)

WAIT_DURATION_MS = 10_000
# The firmware's FT6236 driver reads a NACKed sample as no touch, then skips I2C_BACKOFF_POLLS (20) polls.
DROPPED_SAMPLE_MS = 21 * TOUCH_POLL_INTERVAL_MS


class FakeTouchPanel:
    def __init__(self):
        self.state = False
        self.state2 = False


class FakePresto:
    """The part of a Presto that the waits use. `touch_changes` holds (ms after construction, touched) pairs in time
    order, and `touch_poll()` reads the panel as the script says it stands at the fake clock's current time, as the
    real panel reports whatever the finger is doing when it is polled. `finger_slot` names the panel attribute that the
    finger shows up in: the FT6236 reports a finger in `state2` when it gives it touch ID 1."""

    def __init__(
        self,
        touched_at_start: bool = False,
        touch_changes: "tuple[tuple[int, bool], ...]" = (),
        finger_slot: str = "state",
    ):
        self.started_ms = time.ticks_ms()
        self.touched_at_start = touched_at_start
        self.touch_changes = touch_changes
        self.finger_slot = finger_slot
        self.touch = FakeTouchPanel()
        self.polls = 0

    def touch_poll(self):
        self.polls += 1
        elapsed_ms = time.ticks_diff(time.ticks_ms(), self.started_ms)
        touched = self.touched_at_start
        for change_ms, touched_after_change in self.touch_changes:
            if change_ms <= elapsed_ms:
                touched = touched_after_change
        setattr(self.touch, self.finger_slot, touched)

    def elapsed_ms(self) -> int:
        return time.ticks_diff(time.ticks_ms(), self.started_ms)


def test_the_release_settle_time_outlasts_a_dropped_touch_sample():
    assert RELEASE_SETTLE_MS > DROPPED_SAMPLE_MS


def test_the_wait_times_out_when_nobody_touches_the_screen():
    presto = FakePresto()
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_a_press_ends_the_wait_within_one_poll():
    presto = FakePresto(touch_changes=((3_000, True),))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 3_000 <= presto.elapsed_ms() < 3_000 + TOUCH_POLL_INTERVAL_MS


def test_a_finger_in_the_second_touch_slot_counts_too():
    presto = FakePresto(touch_changes=((3_000, True),), finger_slot="state2")
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 3_000 <= presto.elapsed_ms() < 3_000 + TOUCH_POLL_INTERVAL_MS


def test_a_tap_before_the_panel_has_settled_does_not_count():
    presto = FakePresto(touch_changes=((100, True), (300, False), (1_500, True)))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 1_500 <= presto.elapsed_ms() < 1_500 + TOUCH_POLL_INTERVAL_MS


def test_a_finger_already_on_the_screen_does_not_end_the_wait():
    presto = FakePresto(touched_at_start=True)
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_a_dropped_sample_under_a_resting_finger_does_not_count_as_a_press():
    presto = FakePresto(touched_at_start=True, touch_changes=((3_000, False), (3_000 + DROPPED_SAMPLE_MS, True)))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False


def test_lifting_the_finger_and_pressing_again_ends_the_wait():
    presto = FakePresto(touched_at_start=True, touch_changes=((500, False), (2_000, True)))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is True
    assert 2_000 <= presto.elapsed_ms() < 2_000 + TOUCH_POLL_INTERVAL_MS


def test_a_finger_lifted_without_a_new_press_lets_the_wait_time_out():
    presto = FakePresto(touched_at_start=True, touch_changes=((500, False),))
    assert wait_for_timeout_or_touch(presto, WAIT_DURATION_MS) is False
    assert WAIT_DURATION_MS <= presto.elapsed_ms() < WAIT_DURATION_MS + TOUCH_POLL_INTERVAL_MS


def test_wait_for_touch_release_returns_once_the_finger_has_stayed_off():
    presto = FakePresto(touched_at_start=True, touch_changes=((700, False),))
    wait_for_touch_release(presto)
    released_for_ms = presto.elapsed_ms() - 700
    assert RELEASE_SETTLE_MS <= released_for_ms < RELEASE_SETTLE_MS + TOUCH_POLL_INTERVAL_MS


def test_wait_for_touch_release_ignores_a_dropped_sample():
    presto = FakePresto(
        touched_at_start=True, touch_changes=((300, False), (300 + DROPPED_SAMPLE_MS, True), (2_000, False))
    )
    wait_for_touch_release(presto)
    released_for_ms = presto.elapsed_ms() - 2_000
    assert RELEASE_SETTLE_MS <= released_for_ms < RELEASE_SETTLE_MS + TOUCH_POLL_INTERVAL_MS


def test_wait_for_touch_release_waits_only_the_settle_time_when_nobody_is_touching():
    presto = FakePresto()
    wait_for_touch_release(presto)
    assert RELEASE_SETTLE_MS <= presto.elapsed_ms() < RELEASE_SETTLE_MS + TOUCH_POLL_INTERVAL_MS


def test_the_waits_feed_the_watchdog_for_as_long_as_they_last():
    while_linked(FakeBootLink(), lambda: wait_for_timeout_or_touch(FakePresto(), 60_000))
    held_for_a_minute = FakePresto(touched_at_start=True, touch_changes=((60_000, False),))
    while_linked(FakeBootLink(), lambda: wait_for_touch_release(held_for_a_minute))
