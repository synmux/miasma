# Notice

A sentence or two that wants attention, with an icon, on a calm ground. It asks for an action or gives news, and it never shows a reading.

**Status:** in `src/miasma/components.py`, as `draw_notice()`, with `miasma.views.home_notice()` choosing Home's. The first two notices it is for come from the AS3935: disturbers climbing, which means the sensor box is too close to the Presto, and lightning nearby.

## Provide

- `text`: one or two sentences in UK English: what happened, then what to do.
- `tone`: `warn` for something to act on, or `info` for something to know.
- `icon`: `cat-alert` for a warning, or the quantity's icon (in its series colour) for information.

## Use

- The notice spans the margins at 432 px, `radius-md`, at least 58 px tall, growing with its text. Where it takes a 90 px slot, as on Home or in place of the Light screen's card, it is 90 px tall and centres its text.
- A warning is `warn-wash` with its icon in `warn-ink`, and information is `surface-tile` with its icon in the series colour. Text is always `ink`, in `prose` (bitmap8 at scale 2), wrapped to the space after the icon.
- Show one notice at a time, at the bottom of Home in place of the bottom row of tiles, and clear it when its cause clears.

## Don't

- Don't use a notice for a failed sensor. That is a `StatusBadge` on the sensor check and a red row on the readout.
- Don't stack notices, and don't make one flash.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, icon_size, rounded_rectangle
from miasma.theme import PROSE_FONT, PROSE_PITCH, PROSE_SCALE, RADIUS_MD


def draw_notice(
    display, pens, x, y, width, text, line_count, warn=True, icon="cat-alert", icon_pen=None, min_height=58
):
    icon_width, icon_height = icon_size(icon, 2)
    height = max(32 + line_count * PROSE_PITCH - 2, min_height)
    display.set_pen(pens.warn_wash if warn else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pens.warn_ink if warn else icon_pen)
    draw_icon(display, icon, x + 16, y + (height - icon_height) // 2, 2)
    text_x = x + 16 + icon_width + 12
    display.set_font(PROSE_FONT)
    display.set_pen(pens.ink)
    display.text(text, text_x, y + (height - (line_count * PROSE_PITCH - 2)) // 2, x + width - 16 - text_x, PROSE_SCALE)
    display.set_font("bitmap6")
    return height
```

Count the lines by measuring words against the wrap width, as `display.text()` wraps them.
