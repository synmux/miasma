"""Placeholder application: shows a splash screen, then draws one status screen over a wallpaper.

TODO: replace with the real monitor (sensor polling, display, MQTT reporting). See CONTEXT.md.
"""

import os
import time

from pngdec import PNG
from presto import Presto

from miasma import VERSION

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

MARGIN = 12
TITLE_SCALE = 4
BODY_SCALE = 2
LINE_HEIGHT = 24

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
WALLPAPER_IMAGE_PATH = "images/bg.png"
SPLASH_DURATION_SECONDS = 10


def draw_centred_png(display: "PicoGraphics", png: PNG, image_path: str, width: int, height: int) -> bool:
    """Clear the screen and draw a PNG centred on it. Returns False, leaving a plain fill, if it cannot be read."""
    display.set_pen(display.create_pen(16, 24, 32))
    display.clear()
    try:
        png.open_file(image_path)
        png.decode((width - png.get_width()) // 2, (height - png.get_height()) // 2)
    except OSError as error:
        print(f"Miasma: could not draw {image_path}: {error}")
        return False
    return True


def run():
    presto = Presto()
    display = presto.display
    png = PNG(display)
    text_width = presto.width - 2 * MARGIN

    if draw_centred_png(display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        time.sleep(SPLASH_DURATION_SECONDS)

    draw_centred_png(display, png, WALLPAPER_IMAGE_PATH, presto.width, presto.height)

    display.set_pen(display.create_pen(220, 230, 240))
    display.text("Miasma", MARGIN, MARGIN, text_width, TITLE_SCALE)

    status_lines = [
        f"Miasma {VERSION}",
        f"MicroPython {os.uname().release}",
        f"Display {presto.width}x{presto.height}",
    ]
    for line_number, status_line in enumerate(status_lines):
        display.text(status_line, MARGIN, 64 + line_number * LINE_HEIGHT, text_width, BODY_SCALE)

    presto.update()
    print(f"Miasma {VERSION}: status screen drawn")
