# VerdictsScreen

Page 2 of 4, beside Home: why the verdict is what it is. Home's verdict is the worst of several readings, and this screen shows each one with its own level, its own scale, and what to do about it.

**Status:** in `src/miasma/pages.py`, as the Verdicts page. `miasma.verdicts` decides which readings feed the verdict and at what limits, and the wiki's [Verdicts](https://github.com/synmux/miasma/wiki/Verdicts) page gives them.

## What it shows

- A `ScreenHeader` with the title `Verdicts`, the aside `worst decides`, and `PawDots` for 4 pages, with page 1 current.
- The `VerdictCard` at (24, 60), 432 by 90, the same card as Home's: the worst reading's level, its reason (`Blue light 23%`) and its advice.
- A `VerdictTile` for each reading that feeds the verdict, two by two, 210 by 141 with `space-3` (12 px) gutters, from y 162 to the bottom margin. In order, they are CO2, PM2.5, gas and the light.
- Once the config file gives the humidity or the pressure boundaries, both join after the light. The six tiles are then short `VerdictTile`s, 210 by 90, in three rows with the same gutters, which end at the same bottom margin.
- The pressure's level stays on its tile. The card is for what someone in the room can change, and nobody can change the pressure, so it never sets the card.
- A reading with no level keeps its tile and is left out of the worst. That covers the gas without boundaries from the config file, the PMSA003I while it settles, and the light in a dark room or outside the blue-light window. Its tile shows `--`, or a word such as `settling` or `too dark`, or its reading.
- When two readings share the worst level, the card names the first in that order.

## How to reach it

Touching Home's `VerdictCard` opens this screen, as does a swipe left from Home, or a tap on blank space in its right third. Touching a tile opens that quantity's History, and the light's tile opens the Light screen.

## Draw it

Draw everything once. When a reading arrives, redraw its tile, and redraw the card when the worst level or its reading changes.
