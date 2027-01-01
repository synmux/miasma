"""The page that the screen shows before Miasma restarts for an update, so that a dark screen alarms nobody.

The updater runs before the display starts, so the screen is dark until it has finished, which takes a minute or more.
"""

import time

from micropython import const

from miasma.boot_link import feed
from miasma.components import draw_notice
from miasma.layout import UPDATE_NOTICE
from miasma.theme import MOCHA, Pens

TYPE_CHECKING = False
if TYPE_CHECKING:
    from presto import Presto

HOLD_MS = const(6_000)
TEXT = (
    "Miasma is restarting to look for an update. The screen goes dark for a few minutes, and then it all comes back."
    " Please leave it plugged in."
)


def show_update_page(presto: "Presto", theme: str = MOCHA) -> None:
    """Draw the page, and leave it up for HOLD_MS."""
    display = presto.display
    pens = Pens(display, theme)
    display.set_pen(pens.surface)
    display.clear()
    draw_notice(display, pens, UPDATE_NOTICE, TEXT, False, "cat-asleep")
    presto.update()
    feed()
    time.sleep_ms(HOLD_MS)
