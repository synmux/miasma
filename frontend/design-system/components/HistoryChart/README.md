# HistoryChart

One quantity over the last hour or the last 24 hours, as one bar per sample, the newest on the right.

**Status:** in `src/miasma/components.py`, as `draw_history_chart()`. On-device history covers the last hour and the last 24 hours, and `miasma.history` keeps it.

## Provide

- `quantity`: the series to draw, which sets the bars' colour.
- `samples`: the values, oldest first: 60 for an hour (one a minute) or 96 for 24 hours (one per 15 minutes). A missing sample is `None` and draws no bar.
- `minimum` and `maximum`: the value range the chart's height covers. Fix them per quantity, so the same height always means the same reading.
- `gridlines` (optional): up to three round values worth reading off, labelled at the left in `ink-faint`.
- `startLabel` and `endLabel`: `-60 min` and `now`, or `-24 h` and `now`.

## Use

- The width is 432 px. Bars are the widest whole number of pixels that fits, with a 1 px gap between them, right-aligned, so `now` always sits on the right edge.
- Bars are `series-<quantity>`, except the newest, which is `ink`. Gridlines are `stroke-thin` in `line`, and the baseline is `stroke-thin` in `line-strong`.
- Put the current value above the chart as `numeral` with its unit, and the range as `body` in `ink-faint` (`min 598  max 731  last hour`).
- Redraw only the newest bar each time a sample arrives, until the window shifts, then redraw the chart.

## Don't

- Don't draw two quantities on one chart. Pick the quantity with the `QuantityPicker`.
- Don't rescale to each window's own minimum and maximum. That makes small changes look large.

## Draw it on the Presto

```python
from miasma.theme import BODY_SCALE, STROKE_THIN


def draw_history_chart(display, pens, x, y, width, height, quantity, samples, minimum, maximum, gridlines=()):
    span = maximum - minimum
    for value in gridlines:
        line_y = y + height - (value - minimum) * height // span
        display.set_pen(pens.line)
        display.rectangle(x, line_y, width, STROKE_THIN)
        display.set_pen(pens.ink_faint)
        display.text(str(value), x, line_y - 16, 4096, BODY_SCALE)
    bar_width = (width - (len(samples) - 1)) // len(samples)
    left = x + width - (len(samples) * bar_width + len(samples) - 1)
    series_pen = getattr(pens, f"series_{quantity}")
    for index, sample in enumerate(samples):
        if sample is None:
            continue
        bar_height = max(2, (min(max(sample, minimum), maximum) - minimum) * height // span)
        display.set_pen(pens.ink if index == len(samples) - 1 else series_pen)
        display.rectangle(left + index * (bar_width + 1), y + height - bar_height, bar_width, bar_height)
    display.set_pen(pens.line_strong)
    display.rectangle(x, y + height, width, STROKE_THIN)
```
