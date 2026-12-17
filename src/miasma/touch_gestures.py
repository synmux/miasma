"""Turns polls of the touch panel into gestures: a press, then a tap, a swipe, or a plain lift.

The main loop polls the panel every TOUCH_POLL_INTERVAL_MS or so, and passes `update()` whether a finger is down,
where, and whether the poll read the panel at all. The recogniser follows one contact at a time:

- PRESS comes at the first poll of a contact that counts, with the point it landed on. A contact counts only when the
  polls have read the panel untouched for CONTACT_SETTLE_MS before it, which ignores a finger that bounces. The
  recogniser starts with no untouched polls behind it, so a finger still down from the screen before is ignored until
  it lifts, however late the first poll comes. A contact that does not count is ignored until it lifts.
- A poll that did not read the panel changes nothing. The firmware's FT6236 driver reads a NACKed sample as no touch
  and then skips its next 20 polls without reading, about 420 ms, so under a resting finger it reports a lift that never
  happened. The screen sees that back-off in the driver and passes `panel_read=False` for those polls. Knowing them
  apart lets CONTACT_SETTLE_MS be short, so taps that come every half second, as syn taps, all count. The waits in
  `miasma.screen`, which cannot see the back-off, keep their longer RELEASE_SETTLE_MS.
- SLIDE comes once, when the finger has moved further than TAP_SLOP_PX from where it landed, so that the screen can
  draw a pressed tile as released.
- On the lift, a contact that never slid is a TAP at the point it landed on. One that slid at least
  SWIPE_MIN_DISTANCE_PX across, further across than up or down, is SWIPE_LEFT or SWIPE_RIGHT, named for the way the
  finger went. Anything else is a LIFT.

A tap or a swipe that falls wholly inside a blocking sensor read, which can last about 200 ms, never reaches a poll, so
it is lost. Nothing here can see it.

Nothing here touches the panel or the clock, so the logic tests feed it scripted polls.
"""

import time

from micropython import const

PRESS = "press"
SLIDE = "slide"
TAP = "tap"
SWIPE_LEFT = "swipe left"
SWIPE_RIGHT = "swipe right"
LIFT = "lift"
GESTURES = (PRESS, SLIDE, TAP, SWIPE_LEFT, SWIPE_RIGHT, LIFT)

# How far a finger may drift from where it landed and still tap. A fingertip covers about 60 px of the Presto's panel.
TAP_SLOP_PX = const(30)
# How far across a finger must travel for a swipe: a sixth of the screen's width.
SWIPE_MIN_DISTANCE_PX = const(80)
# How long the polls must read the panel untouched before a new contact counts, eight polls: long enough to ignore a
# finger that bounces, and short enough that a tap every half second, with about 400 ms off the glass between, counts.
CONTACT_SETTLE_MS = const(160)


class TouchEvent:
    """One gesture: its kind, and the point where the contact landed, in screen pixels."""

    def __init__(self, kind: str, x: int, y: int):
        self.kind = kind
        self.x = x
        self.y = y

    def __repr__(self) -> str:
        return f"TouchEvent({self.kind!r}, {self.x}, {self.y})"


class TouchGestures:
    """Follows one contact at a time across polls of the panel."""

    def __init__(self):
        self._untouched_since_ms = None
        self._contact_counts = False
        self._in_contact = False
        self._start_x = 0
        self._start_y = 0
        self._last_x = 0
        self._last_y = 0
        self._slid = False

    def update(self, touched: bool, x: int, y: int, now_ms, panel_read: bool = True) -> "TouchEvent | None":
        """Take one poll: whether a finger is down, where, when, as a `time.ticks_ms()` value, and whether the poll read
        the panel. Returns the gesture that the poll completes, if any. A poll that did not read the panel changes
        nothing."""
        if not panel_read:
            return None
        if touched:
            return self._touched(x, y, now_ms)
        return self._untouched(now_ms)

    def _touched(self, x: int, y: int, now_ms) -> "TouchEvent | None":
        if not self._in_contact:
            self._in_contact = True
            untouched_since_ms = self._untouched_since_ms
            self._contact_counts = (
                untouched_since_ms is not None and time.ticks_diff(now_ms, untouched_since_ms) >= CONTACT_SETTLE_MS
            )
            self._untouched_since_ms = None
            if not self._contact_counts:
                return None
            self._start_x = self._last_x = x
            self._start_y = self._last_y = y
            self._slid = False
            return TouchEvent(PRESS, x, y)
        if not self._contact_counts:
            return None
        self._last_x = x
        self._last_y = y
        if not self._slid and (abs(x - self._start_x) >= TAP_SLOP_PX or abs(y - self._start_y) >= TAP_SLOP_PX):
            self._slid = True
            return TouchEvent(SLIDE, self._start_x, self._start_y)
        return None

    def _untouched(self, now_ms) -> "TouchEvent | None":
        if self._untouched_since_ms is None:
            self._untouched_since_ms = now_ms
        if not self._in_contact:
            return None
        self._in_contact = False
        if not self._contact_counts:
            return None
        return TouchEvent(self._lift_kind(), self._start_x, self._start_y)

    def _lift_kind(self) -> str:
        if not self._slid:
            return TAP
        across = self._last_x - self._start_x
        down = self._last_y - self._start_y
        if abs(across) >= SWIPE_MIN_DISTANCE_PX and abs(across) > abs(down):
            return SWIPE_LEFT if across < 0 else SWIPE_RIGHT
        return LIFT
