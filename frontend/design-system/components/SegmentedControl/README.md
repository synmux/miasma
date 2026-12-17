# SegmentedControl

One choice from two to four, side by side: the theme (`Latte`, `Mocha`, `Auto`) or the history range (`1 h`, `24 h`).

**Status:** in `src/miasma/components.py`, as `draw_segmented_control()`, for History's range.

## Provide

- `labels`: two to four short labels, sentence case, each of 7 characters or fewer at scale 2.
- `selected`: the index of the current choice.
- `pressed` (optional): the index under a finger, while it is down.

## Use

- The track is `touch-min` (48 px) tall, `radius-md`, on `surface-tile`. Segments share its width equally.
- The chosen segment is a `lime` fill inset 4 px, with `radius-sm`, and its label in `on-lime`. A pressed segment is `surface-pressed`, and other labels are `ink-muted`. Labels are `body`, centred.
- A choice takes effect when the finger lifts, and redraws the whole control.

## Don't

- Don't use it for actions. A segment is a state, and a `Button` does things.
- Don't put more than one segmented control in a header.

## Draw it on the Presto

```python
from miasma.draw import rounded_rectangle
from miasma.theme import BODY_SCALE, RADIUS_MD, RADIUS_SM


def draw_segmented_control(display, pens, x, y, width, height, labels, selected, pressed=None):
    display.set_pen(pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    segment_width = width // len(labels)
    for index, label in enumerate(labels):
        segment_x = x + index * segment_width
        if index in (selected, pressed):
            display.set_pen(pens.lime if index == selected else pens.surface_pressed)
            rounded_rectangle(display, segment_x + 4, y + 4, segment_width - 8, height - 8, RADIUS_SM)
        display.set_pen(pens.on_lime if index == selected else pens.ink_muted)
        label_x = segment_x + (segment_width - display.measure_text(label, BODY_SCALE)) // 2
        display.text(label, label_x, y + height // 2 - 7, 4096, BODY_SCALE)
```
