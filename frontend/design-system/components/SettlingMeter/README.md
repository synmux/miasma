# SettlingMeter

A countdown for a reading that is not ready yet, such as the PMSA003I's 30 seconds after it opens, with a paw walking along the track.

**Status:** proposal. The live readout shows the countdown as text today (`settling, 23 s left`). This adds the track for Home and History.

## Provide

- `seconds_left` and `seconds_total`, from the probe: `settling_seconds_left` and `pmsa003i.WARM_UP_MS // 1000`.

## Use

- The line reads `settling, <n> s left` in `body` and `ink-faint`, the readout's own words. A 4 px track in `line` sits under it, filling in `ink-muted` as time passes, with `paw` at scale 2 in `ink-muted` at the fill's end.
- Redraw it once a second, and remove it when the reading settles.

## Don't

- Don't colour the meter lime or a status. Settling is a wait, not a verdict or a status.
- Don't show a number for the reading while it settles, except on the diagnostic readout, which shows everything.

## Draw it on the Presto

```python
from miasma.draw import draw_icon
from miasma.theme import BODY_SCALE


def draw_settling_meter(display, pens, x, y, width, seconds_left, seconds_total):
    display.set_pen(pens.ink_faint)
    display.text(f"settling, {seconds_left} s left", x, y, 4096, BODY_SCALE)
    track_y = y + 22
    done = (width - 14) * (seconds_total - seconds_left) // seconds_total
    display.set_pen(pens.line)
    display.rectangle(x, track_y + 5, width, 4)
    display.set_pen(pens.ink_muted)
    display.rectangle(x, track_y + 5, done, 4)
    draw_icon(display, "paw", x + done, track_y, 2)
```
