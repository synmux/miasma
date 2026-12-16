# VerdictCard

The Home screen's first job: one card that says whether the air is all right, as a cat's face, a word, the reading that decided it, and its place on the scale.

**Status:** proposal; not in `src/` yet. Which readings set the level, and at what thresholds, is still open: CO2 from the SCD-41, PM2.5 from the PMSA003I and the BME690's gas excursion are the candidates.

## Provide

- `level`: `fresh`, `fair`, `stale`, `poor` or `foul`, worked out from the readings outside the component.
- `reason`: the reading or readings that set the level, as the readout formats them (`CO2 1240 ppm`). When a sensor is missing, name the ones that are left.
- `advice` (optional): an instruction of 24 characters or fewer for `stale` and worse (`Open a window`).

## Use

- The card is 432 by 184 at (24, 60), `radius-lg`, filled with `verdict-<level>-wash`.
- The cat is `cat-<level>` at scale 5 (95 by 65), 24 px in and 28 px down, in `verdict-<level>`. The word is `display` (scale 10) in `verdict-<level>`, 24 px right of the cat. Then come the reason in `ink` and the advice in `ink-muted`, both `body`.
- The `VerdictScale` runs along the bottom, 24 px in from each side and from the bottom.
- Redraw the whole card when the level changes, and only the reason line when only a reading changes.
- With no reading that can set a level, draw `cat-asleep` in `ink-faint` on `surface-tile`, with the word `Waiting` in `ink-faint`.

## Don't

- Don't show more than one cat on Home. The card's cat is the one.
- Don't make the card a button, and don't colour the numbers in it.

## Draw it on the Presto

```python
from miasma_draw import draw_icon, icon_size, rounded_rectangle
from miasma_theme import BODY_SCALE, DISPLAY_SCALE, RADIUS_LG

VERDICT_WORDS = {"fresh": "Fresh", "fair": "Fair", "stale": "Stale", "poor": "Poor", "foul": "Foul"}


def draw_verdict_card(display, pens, x, y, width, height, level, reason, advice=None):
    display.set_pen(getattr(pens, f"verdict_{level}_wash"))
    rounded_rectangle(display, x, y, width, height, RADIUS_LG)
    mark_pen = getattr(pens, f"verdict_{level}")
    display.set_pen(mark_pen)
    cat_width, _cat_height = icon_size(f"cat-{level}", 5)
    draw_icon(display, f"cat-{level}", x + 24, y + 28, 5)
    text_x = x + 24 + cat_width + 24
    display.text(VERDICT_WORDS[level], text_x, y + 22, 4096, DISPLAY_SCALE)
    display.set_pen(pens.ink)
    display.text(reason, text_x, y + 92, 4096, BODY_SCALE)
    if advice:
        display.set_pen(pens.ink_muted)
        display.text(advice, text_x, y + 110, 4096, BODY_SCALE)
    draw_verdict_scale(display, pens, x + 24, y + height - 48, width - 48, level)
```
