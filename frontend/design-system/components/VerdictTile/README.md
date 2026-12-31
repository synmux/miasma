# VerdictTile

One reading's own verdict on the Verdicts screen: what it reads, which level that is, what to do about it at `stale` or worse, and where it sits on the scale.

**Status:** in `src/miasma/components.py`, as `draw_verdict_tile()`, and at its short height as `draw_short_verdict_tile()`. `miasma.verdicts` decides which readings feed the verdict and at what limits, and the wiki's [Verdicts](https://github.com/synmux/miasma/wiki/Verdicts) page gives them.

## Provide

- `quantity` and `label`: the series, which picks the icon and its colour, and a short name of 5 characters or fewer (`CO2`, `PM2.5`, `Gas`, `Light`), or of 8 or fewer on the short tile (`Humidity`, `Pressure`).
- `reading`: the value as the readout formats it, of 10 characters or fewer (`702 ppm`, `92.4 kohm`, `23% blue`), or the reason there is none (`too dark`, `settling`).
- `level`: the reading's own level, or none when it cannot be judged.
- `advice`: an instruction for `stale` and worse, in sentence case, that fits two lines (`Open a window`, `Use a warmer lamp`). Leave it out at `fresh` and `fair`.

## Use

- The tile is 210 by 141, `radius-md`, on `surface-tile`, or `surface-pressed` while a finger is on it. Touching it opens that quantity's History, or the Light screen for the light.
- The icon is scale 2 in `series-<quantity>`, 12 px in, with the label in `body` and `ink-muted` beside it. The level's word is `heading` in `ink` at the top right, or `--` in `ink-muted` with no level.
- The reading is `heading` in `ink`, 46 px down. The advice is `prose` in `ink`, 70 px down, wrapped to the tile's width less its padding.
- A `VerdictScale` 186 px wide runs along the bottom, 12 px in. With no level it has no raised step and no paw.
- The level's colour lives on the scale and nowhere else. At 18 px, Latte's verdict colours would fall short of 4.5:1 as text, so the word stays in `ink`.

## The short tile

With six tiles on the Verdicts screen, each is 210 by 90, the height of a `MetricTile`, and there is no room for the advice. The `VerdictCard` above still gives the worst reading's.

- The icon, the label and the `VerdictScale` are as above, but sit 8 px from the top and bottom edges. They stay 12 px in from the sides.
- The level's word is `body`, not `heading`, because `Pressure` beside a `heading` word would meet it.
- The reading is `heading` in `ink`, 36 px down.

## Don't

- Don't add advice at `fresh` or `fair`. An empty space under the reading says there is nothing to do.
- Don't draw a cat on a tile. The Verdicts screen's cat is the one on its card.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, rounded_rectangle
from miasma.theme import BODY_SCALE, HEADING_SCALE, PROSE_FONT, PROSE_SCALE, RADIUS_MD

VERDICT_WORDS = {"fresh": "Fresh", "fair": "Fair", "stale": "Stale", "poor": "Poor", "foul": "Foul"}


def draw_verdict_tile(display, pens, x, y, width, height, quantity, label, reading, level, advice=None, pressed=False):
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(getattr(pens, f"series_{quantity}"))
    draw_icon(display, quantity, x + 12, y + 12, 2)
    display.set_pen(pens.ink_muted)
    display.text(label, x + 12 + 26 + 8, y + 12 + 13 - 7, 4096, BODY_SCALE)
    word = VERDICT_WORDS[level] if level else "--"
    display.set_pen(pens.ink if level else pens.ink_muted)
    word_x = x + width - 12 - display.measure_text(word, HEADING_SCALE)
    display.text(word, word_x, y + 12 + 13 - 11, 4096, HEADING_SCALE)
    display.set_pen(pens.ink)
    display.text(reading, x + 12, y + 46, 4096, HEADING_SCALE)
    if advice:
        display.set_font(PROSE_FONT)
        display.text(advice, x + 12, y + 70, width - 24, PROSE_SCALE)
        display.set_font("bitmap6")
    draw_verdict_scale(display, pens, x + 12, y + height - 12 - 24, width - 24, level)
```

`draw_verdict_scale()` is the `VerdictScale` recipe. Given no level, it draws five resting steps.

```python
def draw_short_verdict_tile(display, pens, x, y, width, height, quantity, label, reading, level, pressed=False):
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(getattr(pens, f"series_{quantity}"))
    draw_icon(display, quantity, x + 12, y + 8, 2)
    display.set_pen(pens.ink_muted)
    display.text(label, x + 12 + 26 + 8, y + 8 + 13 - 7, 4096, BODY_SCALE)
    word = VERDICT_WORDS[level] if level else "--"
    display.set_pen(pens.ink if level else pens.ink_muted)
    word_x = x + width - 12 - display.measure_text(word, BODY_SCALE)
    display.text(word, word_x, y + 8 + 13 - 7, 4096, BODY_SCALE)
    display.set_pen(pens.ink)
    display.text(reading, x + 12, y + 36, 4096, HEADING_SCALE)
    draw_verdict_scale(display, pens, x + 12, y + height - 8 - 24, width - 24, level)
```
