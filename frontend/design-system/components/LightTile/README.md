# LightTile

The room's light on Home: its colour temperature in kelvin, drawn in the light's own colour on a well that stays dark in both themes. Touching the tile opens the Light screen.

**Status:** in `src/miasma/components.py`, as `draw_light_tile()`, with `miasma.views.light_tile()` choosing the state. A colour temperature needs a matrix from the AS7343's bands to CIE XYZ, the colour space of the International Commission on Illumination, and Miasma has not chosen one, so `miasma.light.chromaticity()` takes the matrix as an argument. Until then the tile has an `unmeasured` state, which shows `--`. The other states need nothing the wrapper lacks.

## Provide

- `state`: `reading`, `dark`, `bright`, `coloured`, `missing` or `unmeasured`.
- `kelvin`: the correlated colour temperature, for `reading`, from `miasma.light.cct_and_duv()`.
- `colour` (optional): the light's own colour as `(r, g, b)`, for `coloured`, from `miasma.light.xy_to_rgb()`.

Settle the state in this order. With no sensor, it is `missing`. A saturated reading is `bright`, and `is_dark()` makes it `dark`. If the light has no temperature, or its Duv is further from zero than `COLOURED_LIGHT_DUV` (0.05), it is `coloured`. Anything else is `reading`. While Miasma has no matrix, a light that is neither saturated nor dark is `unmeasured`, which draws like `missing`: `--` with no word, and the icon in `spectrum-ink-faint`.

## Use

- The tile is `tile-width` by `tile-height` (210 by 90), `radius-md`, on `spectrum-well`, or `spectrum-pressed` while a finger is on it. It looks the same in Latte and Mocha, because a light colour on a pale ground vanishes.
- The icon is `light` at scale 2, 12 px in, in the light's colour from `cct_colour(kelvin)`. The label `Light` is `body` in `spectrum-ink-muted`.
- The word at the top right is `describe_cct()`'s: `warm` below 3300 K, `neutral` from 3300 K to 5300 K and `cool` above, the colour appearance groups of EN 12464-1. In other states it is `dark`, `bright` or `coloured`, and a missing sensor shows no word.
- The value is `numeral` (scale 6), to the nearest 100 K from `format_cct()`, in the light's colour, with `K` in `body` and `spectrum-ink-muted`. Every colour `cct_colour()` makes, from 1667 K to 25000 K, holds at least 7:1 on the well after quantisation.
- In every other state, the value is `--` in `spectrum-ink-faint`. A `coloured` tile draws its icon in the light's own colour, and the rest draw it in `spectrum-ink-faint`.

## Don't

- Don't judge the light on the tile. Its colour is the measurement, and the blue-light verdict belongs to the `VerdictCard`.
- Don't put the tile on `surface-tile`. Warm white on Latte's pale grey vanishes.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, rounded_rectangle
from miasma.light import cct_colour, describe_cct, format_cct
from miasma.theme import BODY_SCALE, NUMERAL_SCALE, RADIUS_MD

STATE_WORDS = {"dark": "dark", "bright": "bright", "coloured": "coloured", "missing": "", "unmeasured": ""}


def draw_light_tile(display, pens, x, y, width, height, state, kelvin=None, colour=None, pressed=False):
    display.set_pen(pens.spectrum_pressed if pressed else pens.spectrum_well)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    light_pen = pens.spectrum_ink_faint
    if state == "reading":
        light_pen = display.create_pen(*cct_colour(kelvin))
    elif state == "coloured" and colour:
        light_pen = display.create_pen(*colour)
    display.set_pen(light_pen)
    draw_icon(display, "light", x + 12, y + 12, 2)
    display.set_pen(pens.spectrum_ink_muted)
    display.text("Light", x + 12 + 26 + 8, y + 12 + 13 - 7, 4096, BODY_SCALE)
    word = describe_cct(kelvin) if state == "reading" else STATE_WORDS[state]
    if word:
        display.text(word, x + width - 12 - display.measure_text(word, BODY_SCALE), y + 12 + 13 - 7, 4096, BODY_SCALE)
    value = format_cct(kelvin) if state == "reading" else "--"
    value_y = y + height - 12 - 6 * NUMERAL_SCALE
    display.set_pen(light_pen if state == "reading" else pens.spectrum_ink_faint)
    display.text(value, x + 12, value_y, 4096, NUMERAL_SCALE)
    unit_x = x + 12 + display.measure_text(value, NUMERAL_SCALE) + 8
    display.set_pen(pens.spectrum_ink_muted)
    display.text("K", unit_x, value_y + 6 * NUMERAL_SCALE - 6 * BODY_SCALE, 4096, BODY_SCALE)
```

On the Presto's RGB565 framebuffer, `create_pen()` only packs the colour into a number, so a new pen for each reading costs nothing.
