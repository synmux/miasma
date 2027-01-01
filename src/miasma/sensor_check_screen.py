"""The sensor check screen, which comes between the splash screen and the main screen.

It lists the PCA9548 and every sensor behind it, one row each, with a status badge, in the design system's colours on
a flat `surface`. Every badge reads "checking" on `pending` until its check finishes, then turns `ok` for a module that
answered and responded, and `fail` for anything else: a missing board, a missing driver, or a board that did not
respond. The badge's word says which. A cat in the title row sums up: asleep while the checks run, then fresh in
`ok-ink` when every module passed, or poor in `fail-ink` when any failed. On the development Presto the checks took
about 2 s in all on 2026-12-14, 566 ms of it for the SCD-41, so the screen fills in row by row. Each result also goes
to the serial console with its reason.

Once the last row shows its result, the screen holds for HOLD_DURATION_MS, or until a new touch.

Each badge has a fixed width and covers the one before it, and each name is drawn again over itself, so a row changes
without redrawing anything behind it.
"""

from micropython import const

from miasma.boot_link import feed
from miasma.components import NO_WRAP_WIDTH, badge_width, draw_status_badge
from miasma.console import log
from miasma.draw import draw_icon, icon_size
from miasma.screen import wait_for_timeout_or_touch
from miasma.sensor_check import OUTCOMES
from miasma.theme import BADGE_HEIGHT, BODY_SCALE, HEADING_SCALE, MOCHA, ROW_PITCH, SPACE_6, TITLE_SCALE, Pens

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics
    from presto import Presto

    from miasma.sensor_check import ModuleCheck

HOLD_DURATION_MS = const(10_000)

TITLE = "Sensor check"
FOOTER = "Touch the screen to continue"
PENDING_LABEL = "checking"

# Sized for the full-resolution 480x480 framebuffer and ten rows, which end at y = 420.
ROWS_TOP = const(80)
SUMMARY_CAT_SCALE = const(2)


def _draw_row(
    display: "PicoGraphics",
    pens: Pens,
    screen_width: int,
    width_of_badge: int,
    row_index: int,
    name: str,
    label: str,
    status: str,
):
    row_top = ROWS_TOP + row_index * ROW_PITCH
    display.set_pen(pens.ink)
    display.text(name, SPACE_6, row_top + (ROW_PITCH - HEADING_SCALE * 6) // 2, NO_WRAP_WIDTH, HEADING_SCALE)
    badge_x = screen_width - SPACE_6 - width_of_badge
    draw_status_badge(display, pens, badge_x, row_top + (ROW_PITCH - BADGE_HEIGHT) // 2, label, status, width_of_badge)


def _draw_summary_cat(display: "PicoGraphics", pens: Pens, screen_width: int, finished: bool, failed: bool):
    cat_width, cat_height = icon_size("cat-asleep", SUMMARY_CAT_SCALE)
    x = screen_width - SPACE_6 - cat_width
    y = SPACE_6 + 2
    display.set_pen(pens.surface)
    display.rectangle(x, y, cat_width, cat_height)
    if not finished:
        display.set_pen(pens.ink_faint)
        draw_icon(display, "cat-asleep", x, y, SUMMARY_CAT_SCALE)
    elif failed:
        display.set_pen(pens.fail_ink)
        draw_icon(display, "cat-poor", x, y, SUMMARY_CAT_SCALE)
    else:
        display.set_pen(pens.ok_ink)
        draw_icon(display, "cat-fresh", x, y, SUMMARY_CAT_SCALE)


def show_sensor_check(presto: "Presto", checks: "list[ModuleCheck]", theme: str = MOCHA) -> bool:
    """Draw the sensor check screen, run each check in turn and show its result, then hold the screen for
    HOLD_DURATION_MS or until a new touch. Returns True if a touch ended the hold, so that the caller can wait for the
    finger to lift before the next screen takes input."""
    display = presto.display
    width = presto.width
    pens = Pens(display, theme)
    display.set_font("bitmap6")
    display.set_pen(pens.surface)
    display.clear()
    width_of_badge = badge_width(display, OUTCOMES + (PENDING_LABEL,))

    display.set_pen(pens.ink)
    display.text(TITLE, SPACE_6, SPACE_6, NO_WRAP_WIDTH, TITLE_SCALE)
    _draw_summary_cat(display, pens, width, False, False)
    for row_index, check in enumerate(checks):
        _draw_row(display, pens, width, width_of_badge, row_index, check.name, PENDING_LABEL, "pending")
    presto.update()

    passed_count = 0
    for row_index, check in enumerate(checks):
        feed()
        result = check.run()
        log(f"sensor check: {result.name}: {result.outcome}: {result.message}")
        if result.passed:
            passed_count += 1
        status = "ok" if result.passed else "fail"
        _draw_row(display, pens, width, width_of_badge, row_index, result.name, result.outcome, status)
        presto.update()
    log(f"sensor check: {passed_count} of {len(checks)} modules OK")

    _draw_summary_cat(display, pens, width, True, passed_count < len(checks))
    display.set_pen(pens.ink_muted)
    display.text(FOOTER, SPACE_6, presto.height - SPACE_6 - BODY_SCALE * 6, NO_WRAP_WIDTH, BODY_SCALE)
    presto.update()
    return wait_for_timeout_or_touch(presto, HOLD_DURATION_MS)
