"""The application: a splash screen, the sensor check screen, then the live readout, which runs until power-off.

TODO: the real monitor, with a designed main screen, MQTT reporting (the block diagram in "Design" in README.md), and
Wi-Fi with network time (the TODO under "DS3231" in README.md).
"""

import machine
from micropython import const
from pngdec import PNG
from presto import Presto

from miasma import VERSION
from miasma.bus import open_guarded_qwst_bus
from miasma.console import log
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
    # The cause is logged as the number that MicroPython gives. "Over-the-air updates" in README.md says how little
    # the rp2 port tells apart, so read it beside the boot count and the gaps in the log, never alone.
    log(f"starting Miasma {VERSION}, reset cause {machine.reset_cause()}")
    presto = Presto(full_res=True, ambient_light=True)
    png = PNG(presto.display)

    if draw_centred_png(presto.display, png, SPLASH_IMAGE_PATH, presto.width, presto.height):
        presto.update()
        wait_for_timeout_or_touch(presto, SPLASH_DURATION_MS)

    # The guard checks the bus's two wires before every transfer, and frees the bus if a board holds one. Without it,
    # a stuck bus hangs Pimoroni's C drivers for good, as `miasma.bus` explains.
    i2c, guard = open_guarded_qwst_bus()
    multiplexer = Multiplexer(i2c, guard=guard)
    sensor_check_skipped_by_touch = show_sensor_check(presto, png, sensor_checks(i2c, multiplexer))
    readout = LiveReadout(live_readout_rows(i2c, multiplexer), guard)
    show_live_readout(presto, png, readout, sensor_check_skipped_by_touch)
