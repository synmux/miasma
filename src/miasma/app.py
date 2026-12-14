"""Placeholder application: shows a splash screen, then draws one status screen over a wallpaper.

TODO: replace with the real monitor (sensor polling, display, MQTT reporting). See "Design" in README.md.
"""

import os
import time

from pngdec import PNG
from presto import Presto

from miasma import VERSION

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

# Sized for the full-resolution 480x480 framebuffer.
MARGIN = 24
TITLE_SCALE = 8
BODY_SCALE = 4
STATUS_TOP = 128
LINE_HEIGHT = 48

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
WALLPAPER_IMAGE_PATH = "images/bg.png"
SPLASH_DURATION_MS = 10_000
TOUCH_POLL_INTERVAL_MS = 20


def draw_centred_png(display: "PicoGraphics", png: PNG, image_path: str, width: int, height: int) -> bool:
    """Clear the screen and draw a PNG centred on it. Returns False, leaving a plain fill, if it cannot be read.

    The PNG is read into memory in binary mode first. pngdec's `open_file()` opens files in text mode, which works on
    the Presto's flash but not over the `/remote` mount that `just run` uses: mpremote then decodes the PNG's bytes as
    UTF-8 on the computer, fails, and leaves the Presto waiting for the read to finish.
    """
    display.set_pen(display.create_pen(16, 24, 32))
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


def wait_for_timeout_or_touch(presto: Presto, duration_ms: int) -> bool:
    """Wait up to duration_ms. Returns True as soon as the screen is touched anywhere, or False on timeout."""
    started_at = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), started_at) < duration_ms:
        presto.touch_poll()
        if presto.touch.state:
            return True
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)
    return False


def wait_for_touch_release(presto: Presto):
    """Block until no finger is on the screen."""
    presto.touch_poll()
    while presto.touch.state:
        time.sleep_ms(TOUCH_POLL_INTERVAL_MS)
        presto.touch_poll()


def run():
    presto = Presto(full_res=True, ambient_light=True)
    display = presto.display
    png = PNG(display)
    text_width = presto.width - 2 * MARGIN

    splash_skipped_by_touch = False
    if draw_centred_png(display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        splash_skipped_by_touch = wait_for_timeout_or_touch(presto, SPLASH_DURATION_MS)

    draw_centred_png(display, png, WALLPAPER_IMAGE_PATH, presto.width, presto.height)

    display.set_pen(display.create_pen(220, 230, 240))
    display.text("Miasma", MARGIN, MARGIN, text_width, TITLE_SCALE)

    status_lines = [
        f"Miasma {VERSION}",
        f"MicroPython {os.uname().release}",
        f"Display {presto.width}x{presto.height}",
    ]
    for line_number, status_line in enumerate(status_lines):
        display.text(status_line, MARGIN, STATUS_TOP + line_number * LINE_HEIGHT, text_width, BODY_SCALE)

    presto.update()
    print(f"Miasma {VERSION}: status screen drawn")

    if splash_skipped_by_touch:
        # The main screen is already showing. Swallow the touch that skipped the splash so it cannot
        # also press a control here. Any future input handling must start after this.
        wait_for_touch_release(presto)
