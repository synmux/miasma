# StatusBadge

A fixed-width badge that names one module's state in a word, on a fill that says the same thing in colour.

**Status:** in `src/miasma/components.py`, as `draw_status_badge()`, which `miasma.sensor_check_screen` calls, with `radius-sm` corners. It replaces the square badge in `PASSED_RGB`, `FAILED_RGB` or `PENDING_RGB`.

## Provide

- `label`: one of `miasma.sensor_check.OUTCOMES` (`OK`, `not found`, `no driver`, `no response`), `checking` while a check runs, or a one-word state such as `settling`.
- `status`: `ok`, `fail`, `pending` or `warn`. A passed check is `ok`, every other outcome is `fail`, and a check still running is `pending`.
- `width`: the widest label in the set plus 10 px either side, worked out once, so badges line up in a column and a new label never moves them.

## Use

- Height is `badge-height` (26 px), corners are `radius-sm`, and the label is `body` (scale 2), centred.
- Fill with the status token and write the label in its `on-` partner: `ok` with `on-ok`, `fail` with `on-fail`, `pending` with `on-pending`, `warn` with `on-warn`.
- The word carries the meaning, so the colour is never alone.

## Don't

- Don't invent labels. The labels are the code's outcomes, verbatim.
- Don't put a badge on `lime-wash` or a verdict wash. Badges sit on `surface` or `surface-well`.

## Draw it on the Presto

```python
from miasma.draw import rounded_rectangle
from miasma.theme import BADGE_HEIGHT, BODY_SCALE, RADIUS_SM

BADGE_LABELS = ("checking", "OK", "not found", "no driver", "no response")
BADGE_PADDING = 10
STATUS_PENS = {
    "ok": ("ok", "on_ok"),
    "fail": ("fail", "on_fail"),
    "pending": ("pending", "on_pending"),
    "warn": ("warn", "on_warn"),
}


def badge_width(display):
    return max(display.measure_text(label, BODY_SCALE) for label in BADGE_LABELS) + 2 * BADGE_PADDING


def draw_status_badge(display, pens, x, y, label, status, width):
    fill_name, text_name = STATUS_PENS[status]
    display.set_pen(getattr(pens, fill_name))
    rounded_rectangle(display, x, y, width, BADGE_HEIGHT, RADIUS_SM)
    display.set_pen(getattr(pens, text_name))
    label_x = x + (width - display.measure_text(label, BODY_SCALE)) // 2
    display.text(label, label_x, y + (BADGE_HEIGHT - BODY_SCALE * 6) // 2, 4096, BODY_SCALE)
```
