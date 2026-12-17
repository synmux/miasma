# HomeScreen

The screen Miasma lives on: the verdict at a glance, then six readings, with air pressure first, because Miasma is first of all Mog's barometer.

**Status:** in `src/miasma/pages.py`, as the Home page. It is the screen after the sensor check, `miasma.views` works out what it shows, and `miasma.ui` runs it.

## What it shows

- A `ScreenHeader` with the time (`14:32`), the date in `ink-muted`, and `PawDots` for 4 pages, with page 0 current. The strip it sits in, the top 60 px, takes three taps to open the engineering screen (`LiveReadoutScreen`) and has no other action.
- The `VerdictCard` at (24, 60), 432 by 90, for the worst of the readings that feed the verdict. Touching it opens the Verdicts screen.
- Six tiles, `tile-width` by `tile-height` (210 by 90), in two columns of three with `space-3` (12 px) gutters, from y 162 to the bottom margin. The left column is the weather: pressure, temperature and humidity. The right column is the room: CO2, PM2.5 and the `LightTile`. Each `MetricTile` opens its History, and the `LightTile` opens the Light screen.
- When a `Notice` is due, a tile-sized notice takes the light tile's place, 210 by 90, for the first 5 s of each minute, and the light tile shows the rest of the time. The humidity tile stays.

## Draw it

Draw the header, card and tiles once. Then redraw each by region: the header's time each minute, the card when the level or its reason changes, and a tile when its reading changes, sending each region with `partial_update()`.
