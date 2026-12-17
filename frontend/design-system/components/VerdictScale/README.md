# VerdictScale

Where the air sits on Miasma's five levels, from `fresh` to `foul`: five equal steps, with the current one raised, coloured, and marked with a paw.

**Status:** in `src/miasma/components.py`, as `draw_verdict_scale()`, drawn in the `VerdictCard`'s top right corner, 160 px wide, and along the bottom of each `VerdictTile`, 186 px wide.

## Provide

- `level`: the current verdict level.
- `width`: the space to fill. Five steps share it, with 6 px gaps.

## Use

- Every other step is a 4 px bar in `line-strong`. The current step is an 8 px bar in `verdict-<level>`, with `paw` at scale 2 centred above it in the same colour. The whole scale is 24 px tall.
- With no level, every step rests and there is no paw. A reading that cannot be judged shows that way on its `VerdictTile`.
- At 160 px each step is 27 px wide, and at 186 px it is 32 px: both leave the 14 px paw room.
- The levels always run in the same order, fresh on the left, so the paw's position means the same thing every time.

## Don't

- Don't colour every step in its own verdict colour. Five colours at once is noise, and the raised step is what matters.
- Don't label the steps. The card's or the tile's word names the current one.

## Draw it on the Presto

```python
from miasma.draw import draw_icon

LEVELS = ("fresh", "fair", "stale", "poor", "foul")
STEP_GAP = 6


def draw_verdict_scale(display, pens, x, y, width, level):
    step_width = (width - STEP_GAP * (len(LEVELS) - 1)) // len(LEVELS)
    for index, step_level in enumerate(LEVELS):
        step_x = x + index * (step_width + STEP_GAP)
        if step_level == level:
            display.set_pen(getattr(pens, f"verdict_{level}"))
            display.rectangle(step_x, y + 16, step_width, 8)
            draw_icon(display, "paw", step_x + (step_width - 14) // 2, y, 2)
        else:
            display.set_pen(pens.line_strong)
            display.rectangle(step_x, y + 18, step_width, 4)
```
