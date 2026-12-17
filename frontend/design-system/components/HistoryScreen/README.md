# HistoryScreen

Page 3 of 4: one quantity over the last hour or the last 24 hours, picked from a row of chips.

**Status:** in `src/miasma/pages.py`, as the History page. `miasma.views.history_view()` works out what it shows, and `miasma.ui` runs it.

## What it shows

- A `ScreenHeader` with the quantity's icon and name (`Pressure`, `Temp`, `CO2`), a `SegmentedControl` 120 px wide for `1 h` and `24 h`, and `PawDots` for 4 pages, with page 2 current. The control ends 16 px before the dots, at x 240, which leaves `Pressure`, the longest title, 49 px clear. It sits in the header strip, so three taps on it do not open the engineering screen.
- The current value as `numeral` with its unit, and the window's minimum and maximum in `body` and `ink-faint`.
- A `HistoryChart` 432 px wide.
- A `QuantityPicker` along the bottom margin, pressure first.

## Draw it

Draw everything once. Redraw the newest bar and the value line as samples arrive, the chart and value when the range or quantity changes, and the picker when a chip is chosen.
