# PawDots

Which page is showing, of Home, Verdicts, History, Light and the live readout: a paw for the current page and a pip for each of the others.

**Status:** proposal; not in `src/` yet.

## Provide

- `pages`: how many pages sit side by side (5: Home, Verdicts, History, Light, and the live readout). Five dots take 102 px.
- `current`: the index of the page on screen.

## Use

- Each mark is a 7 by 7 icon at scale 2 (14 px), with 8 px between them, right-aligned to the margin on the header's centre line.
- The current page is `paw` in `lime-ink`, and the others are `pip` in `ink-faint`. The paw's shape marks it as well as its colour.
- The dots only show where you are. A tap on the screen's left or right third moves a page, and the dots redraw.

## Don't

- Don't use the paw anywhere else except the `VerdictScale` marker and the `SettlingMeter`'s head.
- Don't show the dots on the splash or the sensor check. They are not pages.

## Draw it on the Presto

```python
from miasma_draw import draw_icon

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
