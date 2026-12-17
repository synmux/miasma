# QuantityPicker

A row of chips along the bottom of the History screen, one per quantity, that picks what the chart shows.

**Status:** in `src/miasma/components.py`, as `draw_quantity_picker()`. The History page draws each chip as its own region with `draw_quantity_chip()`, so that a tap redraws one chip.

## Provide

- `quantities`: up to six series, in a fixed order: pressure, temperature, humidity, CO2, particles, gas. That is Home's order, with gas, which has no tile on Home, last.
- `selected`: the index of the quantity on the chart.

## Use

- Chips share 432 px with 7 px gaps (66 by 56 each, more than `touch-min`), with `radius-md`, on `surface-tile`, each with its icon at scale 2 in `series-<quantity>`.
- The chosen chip has a `stroke-bold` (4 px) frame in `lime-ink`. The frame marks the choice, and the icons keep their colours.
- A chip for a missing sensor is still there, with its icon in `ink-faint`. Choosing it shows the chart's empty state.

## Don't

- Don't add text to the chips. The `ScreenHeader` names the chosen quantity.
- Don't scroll the row. Six is the limit.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, rounded_rectangle
from miasma.theme import RADIUS_MD, STROKE_BOLD

CHIP_GAP = 7
CHIP_HEIGHT = 56


def draw_quantity_picker(display, pens, x, y, width, quantities, selected):
    chip_width = (width - CHIP_GAP * (len(quantities) - 1)) // len(quantities)
    for index, quantity in enumerate(quantities):
        chip_x = x + index * (chip_width + CHIP_GAP)
        if index == selected:
            display.set_pen(pens.lime_ink)
            rounded_rectangle(display, chip_x, y, chip_width, CHIP_HEIGHT, RADIUS_MD)
            display.set_pen(pens.surface_tile)
            inset = STROKE_BOLD
            rounded_rectangle(
                display, chip_x + inset, y + inset, chip_width - 2 * inset, CHIP_HEIGHT - 2 * inset, RADIUS_MD - inset
            )
        else:
            display.set_pen(pens.surface_tile)
            rounded_rectangle(display, chip_x, y, chip_width, CHIP_HEIGHT, RADIUS_MD)
        display.set_pen(getattr(pens, f"series_{quantity}"))
        draw_icon(display, quantity, chip_x + (chip_width - 26) // 2, y + (CHIP_HEIGHT - 26) // 2, 2)
```
