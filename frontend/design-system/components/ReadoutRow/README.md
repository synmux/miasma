# ReadoutRow

One sensor on the live readout: its name, then its latest lines, on an opaque panel that redraws alone.

**Status:** in `src/miasma/components.py`, as `draw_readout_panel()`, which `miasma.engineering_screen` calls for each row.

## Provide

- `name`: the sensor's `SENSOR_NAME`.
- `status`: the row's state from `miasma.live_readout`: `LIVE`, `STARTING`, `WAITING` or `FAILED`.
- `lines`: the row's text, from its `<sensor>_lines()` formatter, `STARTING_TEXT`, `WAITING_TEXT`, or the failure's outcome label. Their number fixes the panel's height.

## Use

- The panel is `surface-well`, square (`radius-none`), across the screen less half the `space-3` margin either side, `line-pitch` (16 px) per line plus 2 px of padding top and bottom, with 4 px between panels.
- Names line up at the `space-3` margin. Values start a fixed 12 px after the widest name, worked out once.
- Colours by state: **live** has its name in `ok-ink` and its lines in `ink`. **Starting** and **waiting** have both in `ink-faint`. **Failed** has both in `fail-ink`, with the sensor check's label as the line. Data that is not a failure, such as `clock not set`, a missing gas reading or a saturated AS7343, stays live.
- Redraw a row only when its status or text changes, and send only its strip with `presto.partial_update(0, top, width, height)`.

## Don't

- Don't put changing numbers, such as a retry count, in a failure line. Each new number redraws the row.
- Don't round a formatter's figures to fit. Change the formatter.

## Draw it on the Presto

```python
from miasma.theme import BODY_SCALE, LINE_PITCH, SPACE_3

ROW_PADDING = 2
NO_WRAP_WIDTH = 4096


def row_pens(pens, status):
    if status == LIVE:
        return pens.ok_ink, pens.ink
    if status == FAILED:
        return pens.fail_ink, pens.fail_ink
    return pens.ink_faint, pens.ink_faint


def draw_readout_row(display, pens, panel_top, panel_height, value_x, row, screen_width):
    panel_x = SPACE_3 // 2
    display.set_clip(panel_x, panel_top, screen_width - SPACE_3, panel_height)
    display.set_pen(pens.surface_well)
    display.rectangle(panel_x, panel_top, screen_width - SPACE_3, panel_height)
    name_pen, lines_pen = row_pens(pens, row.status)
    text_offset = (LINE_PITCH - BODY_SCALE * 6) // 2
    display.set_pen(name_pen)
    display.text(row.name, SPACE_3, panel_top + ROW_PADDING + text_offset, NO_WRAP_WIDTH, BODY_SCALE)
    display.set_pen(lines_pen)
    for line_index, line in enumerate(row.lines[: row.line_count]):
        line_y = panel_top + ROW_PADDING + line_index * LINE_PITCH + text_offset
        display.text(line, value_x, line_y, NO_WRAP_WIDTH, BODY_SCALE)
    display.remove_clip()
```
