"""Placeholder application: shows a splash screen and the sensor check screen, then draws one status screen over a
wallpaper.

TODO: replace the status screen with the real monitor (sensor polling, display, MQTT reporting). See "Design" in
README.md.
"""

import os

from micropython import const
from pngdec import PNG
from presto import Presto

from miasma import VERSION
from miasma.bus import open_qwst_bus
from miasma.multiplexer import Multiplexer
from miasma.screen import (
    FONT,
    TEXT_RGB,
    WALLPAPER_IMAGE_PATH,
    draw_centred_png,
    wait_for_timeout_or_touch,
    wait_for_touch_release,
)
from miasma.sensor_check import sensor_checks
from miasma.sensor_check_screen import show_sensor_check

# Sized for the full-resolution 480x480 framebuffer.
MARGIN = const(24)
TITLE_SCALE = const(8)
BODY_SCALE = const(4)
STATUS_TOP = const(128)
LINE_HEIGHT = const(48)

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
SPLASH_DURATION_MS = const(10_000)


def run():
    presto = Presto(full_res=True, ambient_light=True)
    display = presto.display
    png = PNG(display)
    text_width = presto.width - 2 * MARGIN

    if draw_centred_png(display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        wait_for_timeout_or_touch(presto, SPLASH_DURATION_MS)

    i2c = open_qwst_bus()
    sensor_check_skipped_by_touch = show_sensor_check(presto, png, sensor_checks(i2c, Multiplexer(i2c)))

    draw_centred_png(display, png, WALLPAPER_IMAGE_PATH, presto.width, presto.height)
    display.set_font(FONT)
    display.set_pen(display.create_pen(*TEXT_RGB))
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

    if sensor_check_skipped_by_touch:
        # The main screen is already showing. Swallow the touch that ended the sensor check so it cannot also press a
        # control here. Any future input handling must start after this.
        wait_for_touch_release(presto)
