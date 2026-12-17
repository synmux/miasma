"""The engineering screen: every sensor's latest raw reading, one row per sensor behind the PCA9548, in channel order.

Nothing in the main pages leads here. Three taps on a page's header strip open it, and the next tap closes it, as
`miasma.navigation` explains, and it never times out. Its rows are the live readout's: the name in `ok-ink` and the
lines in `ink` while readings arrive, both in `ink-faint` while the sensor starts, and both in `fail-ink`, with the
sensor check's label, after a failure. The serial console gets the full message.

Each row sits on an opaque `surface-well` panel, so a change redraws only that panel and sends only its strip to the
panel with `partial_update()`. The network's state would belong here too, but the 22 lines already reach y = 464, so it
goes to the console's `network:` line after each heartbeat instead.

As UI code, this module has no logic tests. Check its layout on the device, as AGENTS.md describes.
"""

from micropython import const

from miasma import VERSION
from miasma.components import NO_WRAP_WIDTH, draw_readout_panel
from miasma.live_readout import FAILED, LIVE
from miasma.theme import BODY_SCALE, HEADING_SCALE, LINE_PITCH

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

    from miasma.live_readout import ReadoutRow
    from miasma.theme import Pens

TITLE = "Engineering"

# Sized for the full-resolution 480x480 framebuffer and 22 lines of readings, which end at y = 464.
MARGIN = const(12)
ROWS_TOP = const(44)
ROW_PADDING = const(2)
ROW_GAP = const(4)
NAME_GAP = const(12)


class EngineeringScreen:
    """Where each row's panel, name and lines go, worked out once from the screen width and the rows, and the drawing
    of the whole screen or of one row."""

    def __init__(self, display: "PicoGraphics", pens: "Pens", screen_width: int, rows: "list[ReadoutRow]"):
        self.display = display
        self.pens = pens
        self.screen_width = screen_width
        self.rows = rows
        widest_name = max(display.measure_text(row.name, BODY_SCALE) for row in rows)
        self.value_x = MARGIN + widest_name + NAME_GAP
        self.panel_rects = []
        panel_top = ROWS_TOP
        for row in rows:
            panel_height = row.line_count * LINE_PITCH + 2 * ROW_PADDING
            self.panel_rects.append((MARGIN // 2, panel_top, screen_width - MARGIN, panel_height))
            panel_top += panel_height + ROW_GAP

    def draw_all(self):
        """Clear the screen and draw the title, the version, and every row."""
        display = self.display
        pens = self.pens
        display.set_pen(pens.surface)
        display.clear()
        display.set_pen(pens.ink)
        display.text(TITLE, MARGIN, MARGIN, NO_WRAP_WIDTH, HEADING_SCALE)
        version_text = f"Miasma {VERSION}"
        display.set_pen(pens.ink_faint)
        version_x = self.screen_width - MARGIN - display.measure_text(version_text, BODY_SCALE)
        display.text(version_text, version_x, MARGIN + 6, NO_WRAP_WIDTH, BODY_SCALE)
        for row_index in range(len(self.rows)):
            self.draw_row(row_index)

    def draw_row(self, row_index: int) -> "tuple[int, int, int, int]":
        """Draw one row's panel and return its rectangle, for `partial_update()`."""
        row = self.rows[row_index]
        pens = self.pens
        if row.status == LIVE:
            name_pen, lines_pen = pens.ok_ink, pens.ink
        elif row.status == FAILED:
            name_pen, lines_pen = pens.fail_ink, pens.fail_ink
        else:
            name_pen, lines_pen = pens.ink_faint, pens.ink_faint
        rect = self.panel_rects[row_index]
        draw_readout_panel(
            self.display,
            pens,
            rect,
            MARGIN,
            self.value_x,
            row.name,
            row.lines[: row.line_count],
            name_pen,
            lines_pen,
            ROW_PADDING,
        )
        row.mark_drawn()
        return rect
