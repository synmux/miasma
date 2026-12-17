# PawDots

Which page is showing, of Home, Verdicts, History and Light: a paw for the current page and a pip for each of the others.

**Status:** in `src/miasma/components.py`, as `draw_paw_dots()`.

## Provide

- `pages`: how many pages sit side by side (4: Home, Verdicts, History and Light). Four dots take 80 px.
- `current`: the index of the page on screen, counting from 0.

## Use

- Each mark is a 7 by 7 icon at scale 2 (14 px), with 8 px between them, right-aligned to the margin on the header's centre line.
- The current page is `paw` in `lime-ink`, and the others are `pip` in `ink-faint`. The paw's shape marks it as well as its colour.
- The dots only show where you are. A swipe, or a tap on blank space in the screen's left or right third, moves a page, and the dots redraw.

## Don't

- Don't use the paw anywhere else except the `VerdictScale` marker and the `SettlingMeter`'s head.
- Don't show the dots on the splash, the sensor check or the engineering screen. They are not pages.

## Draw it on the Presto

```python
from miasma.draw import draw_icon

DOT_SIZE = 14
DOT_GAP = 8


def draw_paw_dots(display, pens, right_x, centre_y, pages, current):
    total_width = pages * DOT_SIZE + (pages - 1) * DOT_GAP
    start_x = right_x - total_width
    for page in range(pages):
        display.set_pen(pens.lime_ink if page == current else pens.ink_faint)
        icon = "paw" if page == current else "pip"
        draw_icon(display, icon, start_x + page * (DOT_SIZE + DOT_GAP), centre_y - DOT_SIZE // 2, 2)
```
