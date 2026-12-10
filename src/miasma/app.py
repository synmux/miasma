"""Placeholder application: draws one status screen, so the toolchain can be checked end to end.

TODO: replace with the real monitor (sensor polling, display, MQTT reporting). See CONTEXT.md.
"""

import os

from presto import Presto

from miasma import VERSION

MARGIN = 12
TITLE_SCALE = 4
BODY_SCALE = 2
LINE_HEIGHT = 24


def run():
    presto = Presto()
    display = presto.display
    text_width = presto.width - 2 * MARGIN

    display.set_pen(display.create_pen(16, 24, 32))
    display.clear()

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
