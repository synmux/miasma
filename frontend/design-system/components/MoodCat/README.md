# MoodCat

The air's mood as a small pixel cat: seven faces, one per verdict level plus asleep and alert. This is the system's one mascot-like touch, and it always means something.

**Status:** the icons are in `miasma.draw.ICONS`, and the pages and the sensor check draw them with `draw_icon()`.

## Provide

- `mood`: `fresh`, `fair`, `stale`, `poor`, `foul`, `asleep` or `alert`.
- `scale`: 2 beside text, in notices and in the sensor check's corner, or 5 on the `VerdictCard`. The other scales are for specimens.

## Use

- A cat is 19 by 13 pixels: a 15-wide head with whiskers on two rows. At scale 2 it is 38 by 26, about the height of a `heading` line.
- Ink each verdict cat with its `verdict-<level>`. Draw `cat-asleep` in `ink-faint` for starting, waiting or a dimmed night screen, and `cat-alert` in `warn-ink` for something to look at now.
- The faces carry the meaning without colour: eyes closed and smiling, open, half shut, frowning, then ears flat with a hiss. That keeps the verdict readable for anyone who cannot tell its colours apart.
- On the sensor check, a cat in the title row sums up the checks: `cat-asleep` while they run, `cat-fresh` in `ok-ink` when all pass, `cat-poor` in `fail-ink` when any fail.

## Don't

- Don't draw more than one cat on a screen, and don't animate it. A cat changes face only when its state changes.
- Don't redraw the cats in another style, or add new faces without a state for them to mean.

## Draw it on the Presto

```python
from miasma.draw import draw_icon


def draw_mood_cat(display, pens, mood, x, y, scale):
    if mood == "asleep":
        display.set_pen(pens.ink_faint)
    elif mood == "alert":
        display.set_pen(pens.warn_ink)
    else:
        display.set_pen(getattr(pens, f"verdict_{mood}"))
    draw_icon(display, f"cat-{mood}", x, y, scale)
```
