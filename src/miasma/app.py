"""The application: a splash screen, the sensor check screen, then the live readout, which runs until power-off.

TODO: the real monitor (a designed main screen, MQTT reporting, and Wi-Fi with network time). See "Design" in
README.md.
"""

from micropython import const
from pngdec import PNG
from presto import Presto

from miasma.bus import open_qwst_bus
from miasma.live_readout import LiveReadout
from miasma.live_readout_screen import show_live_readout
from miasma.multiplexer import Multiplexer
from miasma.readout_probes import live_readout_rows
from miasma.screen import draw_centred_png, wait_for_timeout_or_touch
from miasma.sensor_check import sensor_checks
from miasma.sensor_check_screen import show_sensor_check

# Relative to the src/ root, which is the working directory under both `just run` and a deployed boot.
SPLASH_IMAGE_PATH = "images/splash.png"
SPLASH_DURATION_MS = const(10_000)


def run():
    presto = Presto(full_res=True, ambient_light=True)
    png = PNG(presto.display)

    if draw_centred_png(presto.display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        wait_for_timeout_or_touch(presto, SPLASH_DURATION_MS)

    i2c = open_qwst_bus()
    multiplexer = Multiplexer(i2c)
    sensor_check_skipped_by_touch = show_sensor_check(presto, png, sensor_checks(i2c, multiplexer))
    show_live_readout(presto, png, LiveReadout(live_readout_rows(i2c, multiplexer)), sensor_check_skipped_by_touch)
