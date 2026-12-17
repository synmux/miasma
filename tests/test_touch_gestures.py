"""Tests for miasma.touch_gestures: polls of the touch panel in, presses, taps and swipes out.

Each test plays a script of polls at TOUCH_POLL_INTERVAL_MS spacing, as the main loop polls the panel, and checks the
events that come out. Times are plain milliseconds from the recogniser's creation.
"""

from miasma.screen import TOUCH_POLL_INTERVAL_MS
from miasma.touch_gestures import (
    CONTACT_SETTLE_MS,
    LIFT,
    PRESS,
    SLIDE,
    SWIPE_LEFT,
    SWIPE_MIN_DISTANCE_PX,
    SWIPE_RIGHT,
    TAP,
    TAP_SLOP_PX,
    TouchGestures,
)

# The firmware's FT6236 driver reads a NACKed sample as no touch, then skips I2C_BACKOFF_POLLS (20) polls.
DROPPED_SAMPLE_MS = 21 * TOUCH_POLL_INTERVAL_MS


class Script:
    """Feeds polls to a recogniser and collects every event, with the time it came out."""

    def __init__(self, started_ms: int = 0):
        self.gestures = TouchGestures()
        self.now_ms = started_ms
        self.events = []

    def poll(self, touched: bool, x: int = 0, y: int = 0, panel_read: bool = True):
        event = self.gestures.update(touched, x, y, self.now_ms, panel_read)
        if event is not None:
            self.events.append((self.now_ms, event))
        self.now_ms += TOUCH_POLL_INTERVAL_MS

    def idle(self, duration_ms: int):
        for _ in range(duration_ms // TOUCH_POLL_INTERVAL_MS):
            self.poll(False)

    def dropped_sample(self):
        """The firmware's FT6236 driver after a NACK: it reports no touch and skips its next 20 polls without reading
        the panel, which the screen sees in the driver's back-off counter."""
        for _ in range(DROPPED_SAMPLE_MS // TOUCH_POLL_INTERVAL_MS):
            self.poll(False, panel_read=False)

    def hold(self, duration_ms: int, x: int, y: int):
        for _ in range(duration_ms // TOUCH_POLL_INTERVAL_MS):
            self.poll(True, x, y)

    def slide(self, duration_ms: int, start_x: int, start_y: int, end_x: int, end_y: int):
        steps = duration_ms // TOUCH_POLL_INTERVAL_MS
        for step in range(steps):
            self.poll(
                True,
                start_x + (end_x - start_x) * step // (steps - 1),
                start_y + (end_y - start_y) * step // (steps - 1),
            )

    def kinds(self) -> "list[str]":
        return [event.kind for _, event in self.events]


def test_a_tap_after_the_panel_settles_gives_a_press_then_a_tap_where_it_landed():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.hold(100, 300, 200)
    script.idle(100)
    assert script.kinds() == [PRESS, TAP]
    tap = script.events[1][1]
    assert (tap.x, tap.y) == (300, 200)


def test_a_touch_in_the_first_half_second_is_ignored_from_press_to_lift():
    script = Script()
    script.idle(100)
    script.hold(200, 300, 200)
    script.idle(200)
    assert script.kinds() == []


def test_a_touch_before_the_panel_settles_is_ignored_even_when_it_lasts():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.hold(100, 300, 200)
    script.idle(CONTACT_SETTLE_MS - 100)
    script.hold(2_000, 300, 200)
    script.idle(100)
    assert script.kinds() == [PRESS, TAP]


def test_taps_with_the_settle_time_between_them_all_count():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    for _ in range(3):
        script.hold(100, 240, 30)
        script.idle(CONTACT_SETTLE_MS + 40)
    assert script.kinds() == [PRESS, TAP, PRESS, TAP, PRESS, TAP]


def test_a_dropped_sample_under_a_resting_finger_is_neither_a_lift_nor_a_second_press():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.hold(1_000, 240, 300)
    script.dropped_sample()
    script.hold(1_000, 240, 300)
    assert script.kinds() == [PRESS]
    script.idle(100)
    assert script.kinds() == [PRESS, TAP]


def test_taps_every_half_second_all_count():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    for _ in range(3):
        script.hold(100, 240, 30)
        script.idle(400)
    assert script.kinds() == [PRESS, TAP, PRESS, TAP, PRESS, TAP]


def test_a_bounce_shorter_than_the_settle_time_is_ignored():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.hold(100, 240, 300)
    script.idle(40)
    script.hold(100, 240, 300)
    script.idle(CONTACT_SETTLE_MS + 40)
    assert script.kinds() == [PRESS, TAP]


def test_a_fast_slide_to_the_left_is_a_left_swipe():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.slide(200, 400, 300, 400 - SWIPE_MIN_DISTANCE_PX - 20, 310)
    script.idle(100)
    assert script.kinds() == [PRESS, SLIDE, SWIPE_LEFT]


def test_a_slide_to_the_right_is_a_right_swipe_with_its_start_point():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.slide(200, 80, 300, 80 + SWIPE_MIN_DISTANCE_PX + 20, 280)
    script.idle(100)
    assert script.kinds() == [PRESS, SLIDE, SWIPE_RIGHT]
    swipe = script.events[-1][1]
    assert (swipe.x, swipe.y) == (80, 300)


def test_a_short_slide_is_neither_a_tap_nor_a_swipe():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.slide(200, 200, 300, 200 + TAP_SLOP_PX + 10, 300)
    script.idle(100)
    assert script.kinds() == [PRESS, SLIDE, LIFT]


def test_a_mostly_vertical_slide_is_not_a_swipe():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.slide(300, 200, 100, 200 + SWIPE_MIN_DISTANCE_PX + 10, 100 + 2 * SWIPE_MIN_DISTANCE_PX)
    script.idle(100)
    assert script.kinds() == [PRESS, SLIDE, LIFT]


def test_a_wobble_within_the_slop_still_taps():
    script = Script()
    script.idle(CONTACT_SETTLE_MS + 100)
    script.poll(True, 200, 200)
    script.poll(True, 200 + TAP_SLOP_PX - 1, 200)
    script.poll(True, 200, 200 + TAP_SLOP_PX - 1)
    script.idle(100)
    assert script.kinds() == [PRESS, TAP]


def test_a_tap_counts_from_the_first_poll_after_the_settle_time():
    script = Script(started_ms=5_000)
    script.idle(CONTACT_SETTLE_MS)
    script.hold(40, 10, 10)
    script.idle(40)
    assert script.kinds() == [PRESS, TAP]


def test_a_finger_already_down_when_the_recogniser_starts_is_ignored_until_it_lifts():
    script = Script()
    # The first poll can come late: the loop's first runs, such as the SCD-41's 580 ms build, come first.
    script.now_ms += CONTACT_SETTLE_MS + 100
    script.hold(2_000, 240, 240)
    script.idle(CONTACT_SETTLE_MS + 40)
    script.hold(100, 300, 200)
    script.idle(100)
    assert script.kinds() == [PRESS, TAP]
    assert script.events[0][0] >= (CONTACT_SETTLE_MS + 100) + 2_000 + CONTACT_SETTLE_MS
