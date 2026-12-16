# HomeScreen

The screen Miasma lives on: the verdict at a glance, then the four readings people ask about most.

**Status:** proposal; not in `src/` yet. It replaces the live readout as the screen after the sensor check.

## What it shows

- A `ScreenHeader` with the time (`14:32`), the date in `ink-muted`, and `PawDots` on page 0.
- The `VerdictCard` at (24, 60), 432 by 184.
- Four `MetricTile`s, 208 by 90 with 16 px gutters: temperature, humidity, CO2, and pressure. Each opens its History.
- When a `Notice` is due, it takes the lower row of tiles.

## Draw it

Draw the header, card and tiles once. Then redraw each by region: the header's time each minute, the card when the level or its reason changes, and a tile when its reading changes, sending each region with `partial_update()`.
