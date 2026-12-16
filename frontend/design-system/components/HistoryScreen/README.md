# HistoryScreen

One quantity over the last hour or the last 24 hours, picked from a row of chips.

**Status:** proposal; not in `src/` yet.

## What it shows

- A `ScreenHeader` with the quantity's icon and name (`Pressure`, `Temp`, `CO2`), a `SegmentedControl` 120 px wide for `1 h` and `24 h`, and `PawDots` on page 2 of 5. The control ends 16 px before the dots, at x 218, which leaves `Pressure`, the longest title, 27 px clear.
- The current value as `numeral` with its unit, and the window's minimum and maximum in `body` and `ink-faint`.
- A `HistoryChart` 432 px wide.
- A `QuantityPicker` along the bottom margin, pressure first.

## Draw it

Draw everything once. Redraw the newest bar and the value line as samples arrive, the chart and value when the range or quantity changes, and the picker when a chip is chosen.
