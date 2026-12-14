"""The sensor check screen, which comes between the splash screen and the main screen.

It lists the PCA9548 and every sensor behind it, one row each, with a status badge. Every badge reads "checking" in
grey until its check finishes, then turns green for a module that answered and responded, and red for anything else:
a missing board, a missing driver, a board that did not respond, or the PMSA003I, which has no code yet. The badge
text says which. On the development Presto the checks took about 2 s in all on 2026-12-14, 566 ms of it for the
SCD-41, so the screen fills in row by row. Each result also goes to the serial console with its reason.

Once the last row shows its result, the screen holds for HOLD_DURATION_MS, or until a new touch.

Each badge has a fixed width and covers the one before it, and each name is drawn again over itself, so a row
changes without redrawing the wallpaper behind it.
"""

from micropython import const

from miasma.screen import (
    BACKGROUND_RGB,
    FONT,
    FONT_HEIGHT,
    TEXT_RGB,
    WALLPAPER_IMAGE_PATH,
    draw_centred_png,
    wait_for_timeout_or_touch,
)
from miasma.sensor_check import OUTCOMES

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics
    from pngdec import PNG
    from presto import Presto

    from miasma.sensor_check import ModuleCheck

HOLD_DURATION_MS = const(10_000)

TITLE = "Sensor check"
FOOTER = "Touch the screen to continue"
PENDING_LABEL = "checking"

PASSED_RGB = (64, 192, 96)
FAILED_RGB = (224, 72, 64)
PENDING_RGB = (112, 120, 128)

# Sized for the full-resolution 480x480 framebuffer and ten rows.
MARGIN = const(24)
TITLE_SCALE = const(5)
ROWS_TOP = const(80)
ROW_PITCH = const(34)
NAME_SCALE = const(3)
BADGE_HEIGHT = const(26)
BADGE_PADDING = const(10)
LABEL_SCALE = const(2)
FOOTER_SCALE = const(2)


class RowLayout:
    """Where each part of a row goes, worked out once from the screen width and the widest badge label."""

    def __init__(self, display: "PicoGraphics", screen_width: int):
        widest_label = max(display.measure_text(label, LABEL_SCALE) for label in OUTCOMES + (PENDING_LABEL,))
        self.screen_width = screen_width
        self.badge_width = widest_label + 2 * BADGE_PADDING
        self.badge_x = screen_width - MARGIN - self.badge_width

    def row_top(self, row_index: int) -> int:
        return ROWS_TOP + row_index * ROW_PITCH


def _draw_row(
    display: "PicoGraphics", layout: RowLayout, row_index: int, name: str, label: str, badge_rgb: "tuple[int, int, int]"
):
    row_top = layout.row_top(row_index)
    display.set_pen(display.create_pen(*TEXT_RGB))
    display.text(name, MARGIN, row_top + (ROW_PITCH - NAME_SCALE * FONT_HEIGHT) // 2, layout.screen_width, NAME_SCALE)

    badge_top = row_top + (ROW_PITCH - BADGE_HEIGHT) // 2
    display.set_pen(display.create_pen(*badge_rgb))
    display.rectangle(layout.badge_x, badge_top, layout.badge_width, BADGE_HEIGHT)
    label_x = layout.badge_x + (layout.badge_width - display.measure_text(label, LABEL_SCALE)) // 2
    label_y = badge_top + (BADGE_HEIGHT - LABEL_SCALE * FONT_HEIGHT) // 2
    display.set_pen(display.create_pen(*BACKGROUND_RGB))
    display.text(label, label_x, label_y, layout.screen_width, LABEL_SCALE)


def show_sensor_check(presto: "Presto", png: "PNG", checks: "list[ModuleCheck]") -> bool:
    """Draw the sensor check screen, run each check in turn and show its result, then hold the screen for
    HOLD_DURATION_MS or until a new touch. Returns True if a touch ended the hold, so that the caller can wait for the
    finger to lift before the next screen takes input."""
    display = presto.display
    width = presto.width
    draw_centred_png(display, png, WALLPAPER_IMAGE_PATH, width, presto.height)
    display.set_font(FONT)
    layout = RowLayout(display, width)

    display.set_pen(display.create_pen(*TEXT_RGB))
    display.text(TITLE, MARGIN, MARGIN, width, TITLE_SCALE)
    for row_index, check in enumerate(checks):
        _draw_row(display, layout, row_index, check.name, PENDING_LABEL, PENDING_RGB)
    presto.update()

    passed_count = 0
    for row_index, check in enumerate(checks):
        result = check.run()
        print(f"Miasma: sensor check: {result.name}: {result.outcome}: {result.message}")
        if result.passed:
            passed_count += 1
        _draw_row(display, layout, row_index, result.name, result.outcome, PASSED_RGB if result.passed else FAILED_RGB)
        presto.update()
    print(f"Miasma: sensor check: {passed_count} of {len(checks)} modules OK")

    display.set_pen(display.create_pen(*TEXT_RGB))
    display.text(FOOTER, MARGIN, presto.height - MARGIN - FOOTER_SCALE * FONT_HEIGHT, width, FOOTER_SCALE)
    presto.update()
    return wait_for_timeout_or_touch(presto, HOLD_DURATION_MS)
