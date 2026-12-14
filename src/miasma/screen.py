"""Helpers that every Miasma screen shares: drawing a centred PNG, and waiting for a timeout or a touch.

Nothing here imports the firmware's `presto` or `pngdec`, so the logic tests can run the waits against a fake Presto
on the MicroPython Unix port.
"""

import time

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Protocol

    from picographics import PicoGraphics
    from pngdec import PNG

    class TouchPanel(Protocol):
        """The part of the firmware's FT6236 touch driver that the waits read."""

        @property
        def state(self) -> object:
            """Truthy while a finger is on the panel, as of the last poll."""
            ...

    class TouchScreen(Protocol):
        """The part of a `presto.Presto` that the waits use. Tests pass a fake that has it too."""

        @property
        def touch(self) -> "TouchPanel": ...

        def touch_poll(self) -> None: ...


TOUCH_POLL_INTERVAL_MS = const(20)

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
WALLPAPER_IMAGE_PATH = "images/bg.png"

# PicoGraphics' 6-pixel bitmap font, which is also its default. Glyphs are FONT_HEIGHT pixels tall at scale 1, and
# proportional, so `display.measure_text()` gives each string's width.
FONT = "bitmap6"
FONT_HEIGHT = const(6)

# The fill behind a PNG, and the whole background when the PNG cannot be read.
BACKGROUND_RGB = (16, 24, 32)
TEXT_RGB = (220, 230, 240)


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
        print(f"Miasma: could not draw {image_path}: {error}")
        return False
    return True


def wait_for_timeout_or_touch(presto: "TouchScreen", duration_ms: int) -> bool:
    """Wait up to duration_ms for a new press anywhere on the screen. Returns True at the press, or False on timeout.

    A finger that `presto.touch.state` already reports must lift and press again before it counts, so the touch that
    dismissed one screen cannot also dismiss the next. Call this straight after the `presto.update()` that shows the
    screen, because `update()` polls the panel. A finger left on the panel only lets the wait run out.
    """
    started_ms = time.ticks_ms()
    was_touched = presto.touch.state
    while True:
        presto.touch_poll()
        touched = presto.touch.state
        if touched and not was_touched:
            return True
        was_touched = touched
        if time.ticks_diff(time.ticks_ms(), started_ms) >= duration_ms:
            return False
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)


def wait_for_touch_release(presto: "TouchScreen"):
    """Block until no finger is on the screen."""
    presto.touch_poll()
    while presto.touch.state:
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)
        presto.touch_poll()
