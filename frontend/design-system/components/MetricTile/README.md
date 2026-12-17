# MetricTile

One quantity at a glance: its icon, its name, its latest value, its unit, and which way it is heading. Touching the tile opens that quantity's history.

**Status:** in `src/miasma/components.py`, as `draw_metric_tile()`, with `miasma.views.metric_tile()` working out what it shows.

## Provide

- `quantity`: one of the series, `pressure`, `temperature`, `humidity`, `co2`, `particles`, `gas`, `light` or `lightning`, which picks the icon and its colour. On Home, the light has its own `LightTile`.
- `label`: a short name (`Pressure`, `Temp`, `Humidity`, `CO2`, `PM2.5`) of 8 characters or fewer at scale 2.
- `value` and `unit`: the reading as text, at the formatter's precision. Pressure shows whole hectopascals on Home (`1013 hPa`). That is the ICP-10125's absolute accuracy, ±1 hPa, and the widest value with a decimal (`1000.0 hPa`) would overrun the tile.
- `trend` (optional): `up`, `down` or `flat`, against the reading 15 minutes ago. Pressure compares with 3 hours ago instead, as forecasters do, and stays `flat` under a change of 0.1 hPa, where the Met Office's "rising slowly" and "falling slowly" begin. Leave it out until there is history.
- `change` (pressure only): the change over those 3 hours to a tenth, signed (`+0.4`, `-1.4`). The sensor's readings scatter by a few pascals, so a tenth of a hectopascal, 10 Pa, is a real change even though the absolute value is good only to the hectopascal.
- `stale` (optional): true when the reading is older than its sensor's interval allows, which turns the value `ink-muted`.
- `settling` (optional): seconds left and seconds in all, while a reading settles, as the PMSA003I does for 30 s after it starts. A `SettlingMeter` then takes the value's place, its text in `ink-muted`, and the tile shows no number.

## Use

- The tile is `tile-width` by `tile-height` (210 by 90), `radius-md`, on `surface-tile`, or `surface-pressed` while a finger is on it.
- The icon is scale 2 in `series-<quantity>`, 12 px in from the top-left corner. The label is `body` in `ink-muted`, centred on the icon, and the trend arrow is scale 2 in `ink-muted` at the top right, with the change in `body` and `ink-muted` 6 px before it.
- The value is `numeral` (scale 6) in `ink`, 12 px in from the bottom-left corner, with the unit in `body` and `ink-muted` 8 px after it, the bottoms of their capitals level.
- A missing sensor's tile shows `--` in `ink-muted` and its unit, and opening it still works: History then says the sensor is missing. `ink-faint` never goes on a tile.

## Don't

- Don't colour the value. The icon carries the series colour, and the verdict card carries judgement. The `LightTile` is the one exception, because the light's colour is its reading.
- Don't put more than six tiles on Home: two columns of three, pressure first.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, rounded_rectangle
from miasma.theme import BODY_SCALE, NUMERAL_SCALE, RADIUS_MD


def draw_metric_tile(
    display,
    pens,
    x,
    y,
    width,
    height,
    quantity,
    label,
    value,
    unit,
    trend=None,
    change=None,
    stale=False,
    pressed=False,
):
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(getattr(pens, f"series_{quantity}"))
    draw_icon(display, quantity, x + 12, y + 12, 2)
    display.set_pen(pens.ink_muted)
    display.text(label, x + 12 + 26 + 8, y + 12 + 13 - 7, 4096, BODY_SCALE)
    if trend:
        draw_icon(display, f"trend-{trend}", x + width - 12 - 14, y + 18, 2)
    if change:
        change_x = x + width - 12 - 14 - 6 - display.measure_text(change, BODY_SCALE)
        display.text(change, change_x, y + 12 + 13 - 7, 4096, BODY_SCALE)
    value_y = y + height - 12 - 6 * NUMERAL_SCALE
    display.set_pen(pens.ink_muted if stale or value == "--" else pens.ink)
    display.text(value, x + 12, value_y, 4096, NUMERAL_SCALE)
    unit_x = x + 12 + display.measure_text(value, NUMERAL_SCALE) + 8
    display.set_pen(pens.ink_muted)
    display.text(unit, unit_x, value_y + 6 * NUMERAL_SCALE - 6 * BODY_SCALE, 4096, BODY_SCALE)
```
