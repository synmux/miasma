# ScreenHeader

The title row at the top of every new screen: an optional quantity icon, the title, an optional aside, and the page dots on the right.

**Status:** in `src/miasma/components.py`, as `draw_screen_header()`, for the Home, Verdicts, History and Light pages. The sensor check and the engineering screen draw their own titles.

## Provide

- `title`: the screen's subject in one or two words, or the time on Home (`14:32`, from the DS3231, 24-hour).
- `aside` (optional): a short qualifier in `body`, such as the date (`Wed 16 Dec`).
- `icon` and its series token (optional): the quantity's 13 by 13 icon, as on History.
- `pages` and `page` for the `PawDots`: 4 pages, counting the page from 0.

## Use

- The row's centre line is 36 px from the top: the `space-6` margin plus half of a scale 2 icon. The title is `heading` (scale 3) in `ink`, the aside is `body` in `ink-muted` with the bottoms of its capitals on the title's, and the icon sits 12 px before the title.
- Leave the right side to `PawDots`, plus any one control, such as History's range `SegmentedControl`, which ends a `space-4` gutter short of the dots.
- The block under the header starts at y 60 or lower.
- The strip down to y 60 is the target for the three taps that open the engineering screen (`LiveReadoutScreen`), so nothing in it takes a tap, except a control such as History's range `SegmentedControl`.

## Don't

- Don't add a second line, or put a status in the header. Statuses belong in badges and notices.
- Don't centre the title. Titles start at the left margin on every screen.

## Draw it on the Presto

```python
from miasma.draw import draw_icon
from miasma.theme import BODY_SCALE, HEADING_SCALE, SPACE_6

HEADER_CENTRE_Y = 36


def capitals_top(centre_y, scale):
    return centre_y - (7 * scale + 1) // 2


def draw_screen_header(display, pens, title, aside=None, icon=None, icon_pen=None):
    x = SPACE_6
    if icon:
        display.set_pen(icon_pen)
        draw_icon(display, icon, x, HEADER_CENTRE_Y - 13, 2)
        x += 26 + 12
    title_top = capitals_top(HEADER_CENTRE_Y, HEADING_SCALE)
    display.set_pen(pens.ink)
    display.text(title, x, title_top, 4096, HEADING_SCALE)
    if aside:
        x += display.measure_text(title, HEADING_SCALE) + 12
        display.set_pen(pens.ink_muted)
        display.text(aside, x, title_top + 6 * HEADING_SCALE - 6 * BODY_SCALE, 4096, BODY_SCALE)
```
