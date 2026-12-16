# HistoryScreen

One quantity over the last hour or the last 24 hours, picked from a row of chips.

**Status:** proposal; not in `src/` yet.

## What it shows

- A `ScreenHeader` with the quantity's icon and name, a `SegmentedControl` for `1 h` and `24 h`, and `PawDots` on page 1.
- The current value as `numeral` with its unit, and the window's minimum and maximum in `body` and `ink-faint`.
- A `HistoryChart` 432 px wide.
- A `QuantityPicker` along the bottom margin.

## Draw it

Draw everything once. Redraw the newest bar and the value line as samples arrive, the chart and value when the range or quantity changes, and the picker when a chip is chosen.
