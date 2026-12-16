# MetricTile

One quantity at a glance: its icon, its name, its latest value, its unit, and which way it is heading. Touching the tile opens that quantity's history.

**Status:** proposal; not in `src/` yet.

## Provide

- `quantity`: one of the series, `temperature`, `humidity`, `pressure`, `co2`, `particles`, `gas`, `light` or `lightning`, which picks the icon and its colour.
- `label`: a short name (`Temp`, `Humidity`, `CO2`, `PM2.5`) of 11 characters or fewer at scale 2.
- `value` and `unit`: the reading as text, at the formatter's precision.
- `trend` (optional): `up`, `down` or `flat`, against the reading 15 minutes ago. Leave it out until there is history.
- `stale` (optional): true when the reading is older than its sensor's interval allows, which turns the value `ink-faint`.

## Use

- The tile is `tile-width` (208) by 90, `radius-md`, on `surface-tile`, or `surface-pressed` while a finger is on it.
- The icon is scale 2 in `series-<quantity>`, 12 px in from the top-left corner. The label is `body` in `ink-muted`, centred on the icon, and the trend arrow is scale 2 in `ink-muted` at the top right.
- The value is `numeral` (scale 6) in `ink`, 12 px in from the bottom-left corner, with the unit in `body` and `ink-muted` 8 px after it, the bottoms of their capitals level.
- A missing sensor's tile shows `--` in `ink-faint` and its unit, and opening it still works: History then says the sensor is missing.

## Don't

- Don't colour the value. The icon carries the series colour, and the verdict card carries judgement.
- Don't put more than four tiles on Home.

## Draw it on the Presto

```python
from miasma_draw import draw_icon, rounded_rectangle
from miasma_theme import BODY_SCALE, NUMERAL_SCALE, RADIUS_MD


def draw_metric_tile(display, pens, x, y, width, height, quantity, label, value, unit, trend=None, pressed=False):
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(getattr(pens, f"series_{quantity}"))
    draw_icon(display, quantity, x + 12, y + 12, 2)
    display.set_pen(pens.ink_muted)
    display.text(label, x + 12 + 26 + 8, y + 12 + 13 - 7, 4096, BODY_SCALE)
    if trend:
        draw_icon(display, f"trend-{trend}", x + width - 12 - 14, y + 18, 2)
    value_y = y + height - 12 - 6 * NUMERAL_SCALE
    display.set_pen(pens.ink)
    display.text(value, x + 12, value_y, 4096, NUMERAL_SCALE)
    unit_x = x + 12 + display.measure_text(value, NUMERAL_SCALE) + 8
    display.set_pen(pens.ink_muted)
    display.text(unit, unit_x, value_y + 6 * NUMERAL_SCALE - 6 * BODY_SCALE, 4096, BODY_SCALE)
```
