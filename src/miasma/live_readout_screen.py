"""The live readout screen, Miasma's main screen, which follows the sensor check screen.

It shows one row per sensor behind the PCA9548, in channel order: the sensor's name on the left and its latest
reading on the right. The name is green while readings arrive and grey while the sensor starts up. A sensor that is
missing or not responding turns its whole row red, with the reason from the sensor check's labels, and the serial
console gets the full message, once per failure. `miasma.live_readout` runs each sensor on its own schedule, and
`miasma.readout_probes` sets the schedules.

Each row sits on an opaque panel over the wallpaper. A change redraws only that panel and sends only its strip of the
screen to the display with `partial_update()`. The screen redraws a row only when its status or its text changes.

As UI code, this module has no logic tests. Check its layout on the device, as AGENTS.md describes.
"""

from micropython import const

from miasma import VERSION
from miasma.console import log
from miasma.live_readout import FAILED, LIVE, LiveReadout, ReadoutRow, run_live_readout
from miasma.screen import (
    BACKGROUND_RGB,
    FAILED_RGB,
    FONT,
    FONT_HEIGHT,
    PASSED_RGB,
    PENDING_RGB,
    TEXT_RGB,
    WALLPAPER_IMAGE_PATH,
    draw_centred_png,
    wait_for_touch_release,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics
    from pngdec import PNG
    from presto import Presto

TITLE = "Live readout"

# Sized for the full-resolution 480x480 framebuffer and 22 lines of readings, which end at y = 464.
MARGIN = const(12)
TITLE_SCALE = const(3)
VERSION_SCALE = const(2)
ROWS_TOP = const(44)
TEXT_SCALE = const(2)
LINE_PITCH = const(16)
ROW_PADDING = const(2)
ROW_GAP = const(4)
NAME_GAP = const(12)
# Wider than the screen, so that PicoGraphics never wraps a line onto the line below. The clip keeps it in its panel.
NO_WRAP_WIDTH = const(4096)


class ReadoutLayout:
    """Where each row's panel, name, and lines go, worked out once from the screen width and the rows."""

    def __init__(self, display: "PicoGraphics", screen_width: int, rows: "list[ReadoutRow]"):
        widest_name = max(display.measure_text(row.name, TEXT_SCALE) for row in rows)
        self.panel_x = MARGIN // 2
        self.panel_width = screen_width - MARGIN
        self.name_x = MARGIN
        self.value_x = MARGIN + widest_name + NAME_GAP
        self.panel_tops = []
        self.panel_heights = []
        panel_top = ROWS_TOP
        for row in rows:
            panel_height = row.line_count * LINE_PITCH + 2 * ROW_PADDING
            self.panel_tops.append(panel_top)
            self.panel_heights.append(panel_height)
            panel_top += panel_height + ROW_GAP
        self.bottom = panel_top - ROW_GAP

    def line_y(self, row_index: int, line_index: int) -> int:
        text_offset = (LINE_PITCH - TEXT_SCALE * FONT_HEIGHT) // 2
        return self.panel_tops[row_index] + ROW_PADDING + line_index * LINE_PITCH + text_offset


class Pens:
    """The pens that the rows use, created once."""

    def __init__(self, display: "PicoGraphics"):
        self.background = display.create_pen(*BACKGROUND_RGB)
        self.text = display.create_pen(*TEXT_RGB)
        self.passed = display.create_pen(*PASSED_RGB)
        self.failed = display.create_pen(*FAILED_RGB)
        self.pending = display.create_pen(*PENDING_RGB)

    def for_status(self, status: str) -> "tuple[int, int]":
        """The pens for a row's name and for its lines."""
        if status == LIVE:
            return self.passed, self.text
        if status == FAILED:
            return self.failed, self.failed
        return self.pending, self.pending


def _draw_row(display: "PicoGraphics", layout: ReadoutLayout, pens: Pens, row_index: int, row: ReadoutRow):
    panel_top = layout.panel_tops[row_index]
    panel_height = layout.panel_heights[row_index]
    display.set_clip(layout.panel_x, panel_top, layout.panel_width, panel_height)
    display.set_pen(pens.background)
    display.rectangle(layout.panel_x, panel_top, layout.panel_width, panel_height)
    name_pen, lines_pen = pens.for_status(row.status)
    display.set_pen(name_pen)
    display.text(row.name, layout.name_x, layout.line_y(row_index, 0), NO_WRAP_WIDTH, TEXT_SCALE)
    display.set_pen(lines_pen)
    for line_index, line in enumerate(row.lines[: row.line_count]):
        display.text(line, layout.value_x, layout.line_y(row_index, line_index), NO_WRAP_WIDTH, TEXT_SCALE)
    display.remove_clip()


def _log_heartbeat(heartbeat: str):
    log(f"live readout: {heartbeat}")


def _log_values(values: str):
    log(f"live readout: values: {values}")


def show_live_readout(
    presto: "Presto",
    png: "PNG",
    readout: LiveReadout,
    wait_for_release: bool,
    duration_ms: "int | None" = None,
):
    """Draw the live readout, then keep each row up to date as `readout` runs it. Runs forever unless `duration_ms`
    is given, as for a screenshot under `just run`. Each row's announcements go to the serial console, and so do
    the readout's heartbeat, once a minute, and what every row shows, twice a minute.

    Pass `wait_for_release` as True when a touch ended the screen before, so that the finger lifts before this screen
    runs. The readout takes no input yet, but any control added to it must start after that wait.
    """
    display = presto.display
    width = presto.width
    draw_centred_png(display, png, WALLPAPER_IMAGE_PATH, width, presto.height)
    display.set_font(FONT)
    rows = readout.rows
    layout = ReadoutLayout(display, width, rows)
    pens = Pens(display)

    display.set_pen(pens.text)
    display.text(TITLE, MARGIN, MARGIN, NO_WRAP_WIDTH, TITLE_SCALE)
    version_text = f"Miasma {VERSION}"
    display.set_pen(pens.pending)
    version_x = width - MARGIN - display.measure_text(version_text, VERSION_SCALE)
    version_y = MARGIN + (TITLE_SCALE - VERSION_SCALE) * FONT_HEIGHT
    display.text(version_text, version_x, version_y, NO_WRAP_WIDTH, VERSION_SCALE)
    for row_index, row in enumerate(rows):
        _draw_row(display, layout, pens, row_index, row)
        row.mark_drawn()
    presto.update()
    log("live readout: drawn")

    if wait_for_release:
        wait_for_touch_release(presto)

    def after_run(row: ReadoutRow):
        announcement = row.take_announcement()
        if announcement is not None:
            log(f"live readout: {announcement}")
        if not row.needs_drawing:
            return
        row_index = rows.index(row)
        _draw_row(display, layout, pens, row_index, row)
        row.mark_drawn()
        presto.partial_update(0, layout.panel_tops[row_index], width, layout.panel_heights[row_index])

    run_live_readout(readout, after_run, duration_ms, _log_heartbeat, _log_values)
