"""Helpers that every Miasma screen shares: drawing a centred PNG, and waiting for a timeout or a touch.

Nothing here imports the firmware's `presto` or `pngdec`, so the logic tests can run the waits against a fake Presto
on the MicroPython Unix port.
"""

import time

from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Protocol

    from picographics import PicoGraphics
    from pngdec import PNG

    class TouchPanel(Protocol):
        """The part of the firmware's FT6236 touch driver that the waits read."""

        @property
        def state(self) -> object:
            """Truthy while the finger with touch ID 0 is on the panel, as of the last poll."""
            ...

        @property
        def state2(self) -> object:
            """Truthy while a finger with another touch ID is on the panel, as of the last poll."""
            ...

    class TouchScreen(Protocol):
        """The part of a `presto.Presto` that the waits use. Tests pass a fake that has it too."""

        @property
        def touch(self) -> "TouchPanel": ...

        def touch_poll(self) -> None: ...


TOUCH_POLL_INTERVAL_MS = const(20)

# How long the panel must read untouched before the finger counts as lifted. When the panel NACKs, the firmware's
# FT6236 driver reads the sample as no touch and then skips its next 20 polls (I2C_BACKOFF_POLLS), which looks like a
# lift of 21 polls, 420 ms at TOUCH_POLL_INTERVAL_MS. The settle time outlasts that, so a single dropped sample under a
# resting finger never reads as a new press.
RELEASE_SETTLE_MS = const(500)

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
WALLPAPER_IMAGE_PATH = "images/bg.png"

# PicoGraphics' 6-pixel bitmap font, which is also its default. Glyphs are FONT_HEIGHT pixels tall at scale 1, and
# proportional, so `display.measure_text()` gives each string's width.
FONT = "bitmap6"
FONT_HEIGHT = const(6)

# The fill behind a PNG, and the whole background when the PNG cannot be read.
BACKGROUND_RGB = (16, 24, 32)
TEXT_RGB = (220, 230, 240)

# The status colours that the sensor check and the live readout share: green for a module that works, red for one
# that does not, and grey while a check or a sensor has not finished starting.
PASSED_RGB = (64, 192, 96)
FAILED_RGB = (224, 72, 64)
PENDING_RGB = (112, 120, 128)


def draw_centred_png(display: "PicoGraphics", png: "PNG", image_path: str, width: int, height: int) -> bool:
    """Clear the screen and draw a PNG centred on it. Returns False, leaving a plain fill, if it cannot be read.

    The PNG is read into memory in binary mode first. pngdec's `open_file()` opens files in text mode, which works on
    the Presto's flash but not over the `/remote` mount that `just run` uses: mpremote then decodes the PNG's bytes as
    UTF-8 on the computer, fails, and leaves the Presto waiting for the read to finish.
    """
    display.set_pen(display.create_pen(*BACKGROUND_RGB))
    display.clear()
    try:
        with open(image_path, "rb") as image_file:
            image_data = image_file.read()
        png.open_RAM(image_data)
        png.decode((width - png.get_width()) // 2, (height - png.get_height()) // 2)
    except OSError as error:
        log(f"could not draw {image_path}: {error}")
        return False
    return True


class ReleaseTracker:
    """Polls the touch panel and tracks how long it has read untouched, with either touch slot counting as a finger."""

    def __init__(self):
        self._untouched_since_ms = None

    def poll(self, presto: "TouchScreen") -> bool:
        """Poll the panel, and return True when a finger is on it."""
        presto.touch_poll()
        touch = presto.touch
        if touch.state or touch.state2:
            self._untouched_since_ms = None
            return True
        if self._untouched_since_ms is None:
            self._untouched_since_ms = time.ticks_ms()
        return False

    def settled(self) -> bool:
        """True once the panel has read untouched for RELEASE_SETTLE_MS, counted from the first poll at the earliest."""
        untouched_since_ms = self._untouched_since_ms
        return (
            untouched_since_ms is not None and time.ticks_diff(time.ticks_ms(), untouched_since_ms) >= RELEASE_SETTLE_MS
        )


def wait_for_timeout_or_touch(presto: "TouchScreen", duration_ms: int) -> bool:
    """Wait up to duration_ms for a new press anywhere on the screen. Returns True at the press, or False on timeout.

    A press counts only once the panel has read untouched for RELEASE_SETTLE_MS, counted from the start of the wait at
    the earliest. The touch that dismissed one screen therefore cannot also dismiss the next, a finger resting on the
    panel only lets the wait run out, even through a dropped sample, and a tap in a screen's first half second does not
    count.
    """
    started_ms = time.ticks_ms()
    release = ReleaseTracker()
    while True:
        settled_before_poll = release.settled()
        if release.poll(presto) and settled_before_poll:
            return True
        if time.ticks_diff(time.ticks_ms(), started_ms) >= duration_ms:
            return False
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)


def wait_for_touch_release(presto: "TouchScreen"):
    """Block until the panel has read untouched for RELEASE_SETTLE_MS, so a dropped sample cannot end the wait while a
    finger is still down. With nobody touching the screen, it returns after RELEASE_SETTLE_MS."""
    release = ReleaseTracker()
    while True:
        release.poll(presto)
        if release.settled():
            return
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)
