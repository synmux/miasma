# SensorCheckRow

One module on the sensor check: its name on the left and a `StatusBadge` on the right.

**Status:** drawn by `miasma.sensor_check_screen` today. This is the same row in the system's colours.

## Provide

- `name`: the module's `SENSOR_NAME`, or `PCA9548` for the multiplexer.
- `label` and `status` for its `StatusBadge`. Start every row as `checking`/`pending`, then redraw it when its check returns.

## Use

- Rows start at y 80 and repeat every `row-pitch` (34 px). Ten rows end at y 420, which leaves the footer room above the bottom margin.
- The name is `heading` (scale 3) in `ink` at the `space-6` margin, centred in the pitch. The badge ends at the right margin, centred in the pitch.
- Redraw only the row whose check finished. Each badge covers the one before it and the name redraws over itself, so nothing behind the row needs redrawing.

## Don't

- Don't colour the name. The badge carries the state.
- Don't reorder rows. They follow the multiplexer's channel order, as `sensor_checks()` returns them.

## Draw it on the Presto

```python
from miasma.theme import HEADING_SCALE, ROW_PITCH, SPACE_6

ROWS_TOP = 80


def draw_check_row(display, pens, row_index, name, label, status, badge_width_px, screen_width):
    row_top = ROWS_TOP + row_index * ROW_PITCH
    display.set_pen(pens.ink)
    display.text(name, SPACE_6, row_top + (ROW_PITCH - HEADING_SCALE * 6) // 2, screen_width, HEADING_SCALE)
    badge_x = screen_width - SPACE_6 - badge_width_px
    draw_status_badge(display, pens, badge_x, row_top + (ROW_PITCH - BADGE_HEIGHT) // 2, label, status, badge_width_px)
```
