# Button

A labelled action, such as `Set the clock` or `Back`. Primary is lime and is the one thing a screen is for; secondary sits on `surface-tile`.

**Status:** in `src/miasma/components.py`, as `draw_button()`, for the engineering screen's Wi-Fi tab, the only button that Miasma has. That one keeps a fixed width while its label changes, and it has no `pressed` state, because the tab redraws as soon as the finger lifts. As with every tap in Miasma, where the finger lands decides, so one that lands on the button still counts if it drifts under 30 px across and under 30 px up or down before it lifts.

## Provide

- `label`: a verb first, in sentence case, of 20 characters or fewer.
- `variant`: `primary` (at most one per screen) or `secondary`.
- `pressed`: true while a finger is on it.

## Use

- The button is `touch-min` (48 px) tall, with 24 px either side of the label and at least 96 px wide, `radius-md`, and its label in `body`.
- Primary is `lime` with `on-lime` text, and pressed it is `lime-wash` with `lime-ink` text. Secondary is `surface-tile` with `ink` text, and pressed it is `surface-pressed`.
- The action runs when a finger that landed on the button lifts, unless it drifted 30 px or more, across or up or down.

## Don't

- Don't put a primary button on Home. Home is for reading, not doing.
- Don't use a button for a choice that stays chosen. Use a `SegmentedControl`.

## Draw it on the Presto

```python
from miasma.draw import rounded_rectangle
from miasma.theme import BODY_SCALE, RADIUS_MD, TOUCH_MIN


def draw_button(display, pens, x, y, label, primary=False, pressed=False):
    width = max(display.measure_text(label, BODY_SCALE) + 48, 96)
    if primary:
        fill, text = (pens.lime_wash, pens.lime_ink) if pressed else (pens.lime, pens.on_lime)
    else:
        fill, text = (pens.surface_pressed if pressed else pens.surface_tile), pens.ink
    display.set_pen(fill)
    rounded_rectangle(display, x, y, width, TOUCH_MIN, RADIUS_MD)
    display.set_pen(text)
    display.text(label, x + 24, y + TOUCH_MIN // 2 - 7, 4096, BODY_SCALE)
    return width
```
