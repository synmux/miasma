# VerdictCard

Whether the air is all right, in one card: a cat's face, a word, the reading that decided it, what to do, and its place on the scale. Home and the Verdicts screen show the worst reading's card, and the Light screen shows the light's own.

**Status:** proposal; not in `src/` yet. Which readings set the level, and at what thresholds, is still open. CO2 from the SCD-41, PM2.5 from the PMSA003I and the BME690's gas excursion are the candidates, with the light's blue share, whose limits the LightScreen README proposes. The worst reading sets Home's level.

## Provide

- `level`: `fresh`, `fair`, `stale`, `poor` or `foul`, worked out from the readings outside the component.
- `reason`: the reading or readings that set the level, as the readout formats them (`CO2 1240 ppm`). When a sensor is missing, name the ones that are left.
- `advice` (optional): an instruction of 24 characters or fewer for `stale` and worse (`Open a window`).

## Use

- The card is 432 by 90 at (24, 60), `radius-lg`, filled with `verdict-<level>-wash`. Touching it on Home opens the Verdicts screen.
- The cat is `cat-<level>` at scale 3 (57 by 39), 20 px in and centred top to bottom, in `verdict-<level>`. The word is `title` (scale 5) in `verdict-<level>`, 20 px right of the cat and 12 px down.
- A `VerdictScale` 160 px wide sits in the top right corner, 20 px in and 15 px down, so its bar meets the word's baseline.
- Under the word come the reason in `body` and `ink`, 50 px down, and the advice in `prose` and `ink-muted`, 66 px down.
- Redraw the whole card when the level changes, and only the reason line when only a reading changes.
- With no reading that can set a level, draw `cat-asleep` in `ink-faint` on `surface-tile`, with the word `Waiting` in `ink-faint` and no scale.

## Don't

- Don't show more than one cat on a screen. The card's cat is the one.
- Don't colour the numbers in the card.

## Draw it on the Presto

```python
from miasma.draw import draw_icon, icon_size, rounded_rectangle
from miasma.theme import BODY_SCALE, PROSE_FONT, PROSE_SCALE, RADIUS_LG, TITLE_SCALE

VERDICT_WORDS = {"fresh": "Fresh", "fair": "Fair", "stale": "Stale", "poor": "Poor", "foul": "Foul"}
CAT_SCALE = 3
SCALE_WIDTH = 160


def draw_verdict_card(display, pens, x, y, width, height, level, reason, advice=None):
    display.set_pen(getattr(pens, f"verdict_{level}_wash"))
    rounded_rectangle(display, x, y, width, height, RADIUS_LG)
    display.set_pen(getattr(pens, f"verdict_{level}"))
    cat_width, cat_height = icon_size(f"cat-{level}", CAT_SCALE)
    draw_icon(display, f"cat-{level}", x + 20, y + (height - cat_height) // 2, CAT_SCALE)
    text_x = x + 20 + cat_width + 20
    display.text(VERDICT_WORDS[level], text_x, y + 12, 4096, TITLE_SCALE)
    draw_verdict_scale(display, pens, x + width - 20 - SCALE_WIDTH, y + 15, SCALE_WIDTH, level)
    display.set_pen(pens.ink)
    display.text(reason, text_x, y + 50, 4096, BODY_SCALE)
    if advice:
        display.set_pen(pens.ink_muted)
        display.set_font(PROSE_FONT)
        display.text(advice, text_x, y + 66, 4096, PROSE_SCALE)
        display.set_font("bitmap6")
```

`draw_verdict_scale()` is the `VerdictScale` recipe.
