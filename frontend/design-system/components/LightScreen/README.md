# LightScreen

Page 4 of 4: what the room's light is like, and how much of it is blue.

**Status:** in `src/miasma/pages.py`, as the Light page, with `miasma.verdicts.light_card()` and `light_well()` working out what it shows. The colour temperature needs the band-to-XYZ matrix that Miasma has not chosen, so the well shows `--` in its place. The blue share, the verdict and the bars need only what the AS7343 wrapper reports today.

## What it shows

- A `ScreenHeader` with `light` in `series-light`, the title `Light`, and `PawDots` for 4 pages, with page 3 current.
- The light's own `VerdictCard` at (24, 60), 432 by 90. Its level comes from `light_level(blue_share(irradiance))`, its reason is the share (`Blue light 7%`), and its advice is one of `Warm light, little blue`, `Some blue in the light`, `Use a warmer lamp`, `Switch to a warm lamp`, `Dim or warm the lights` and, outside the window when blue light counts, `Counts from 20:30`, or `Counts in the evening` while the clock is not set. The time is when the window opens that day.
- The spectrum well, on `spectrum-well` with `radius-md`, from y 162 to the bottom margin. Inside it are the colour temperature in `display` (scale 10) and the light's own colour, with `K` in `heading`, then `describe_cct()`'s word at the top right in `heading` and `spectrum-ink`, and a `SpectrumChart` below them.
- When the room is too dark, a `Notice` replaces the card, 90 px tall, with `cat-asleep` in `ink-muted`, and the text `Too dark to judge the light.` The number becomes `--` and the chart says `Too dark to read`. When the light is too bright for the sensor, a warning `Notice` with `cat-alert` replaces the card instead, and the chart says `Too bright to read`.

## The light verdict

Less blue light is better. The blue share is the 450 nm and 475 nm bands' estimates over those of the visible bands, 405 nm to 690 nm. A white LED puts its blue in those two bands, close to the peak of melanopsin, the eye's body-clock pigment. The violet bands at 405 nm and 425 nm stay out, because counting them made a cool LED look less blue than a blackbody of the same colour temperature.

| Level   | Blue share up to | Blackbody at the limit | CIE lamps, seen the same way          |
| ------- | ---------------- | ---------------------- | ------------------------------------- |
| `fresh` | 9%               | 3300 K                 | filament bulb (A) 7%, 2700 K LED 8%   |
| `fair`  | 17%              | 5300 K                 | 4100 K LED 14%, fluorescent (FL2) 15% |
| `stale` | 20%              | 6500 K                 | daylight (D65) 20%                    |
| `poor`  | 24%              | 10000 K                | 6600 K LED 23%                        |
| `foul`  | above 24%        |                        |                                       |

The limits are blackbodies at those temperatures, seen through the datasheet's band peaks and widths, then rounded. The lamps are CIE reference spectra, seen through the same bands. Nobody has checked either against real lamps under Miasma's own sensor, and the datasheet allows each band's responsivity to vary between parts.

Below 35 mW/m² over the visible bands, about 5 lux, the Light page shows a notice in place of the card. Home's verdict leaves the light out below 70 mW/m², about 10 lux. Above that, the light's level is one more reading for Home's verdict, and the worst reading decides, but only inside the blue-light window, and never while the clock is not set. The window runs from the later of 20:30 and civil dusk to the earlier of 06:00 and civil dawn, in UK time, with dusk and dawn worked out by `miasma.twilight`. On Home and the Verdicts page the light counts as `stale` at worst. The Light page keeps all five levels, and outside the window its card still shows the share's level, with the advice that says when the window opens. "Verdicts" in the repository's `README.md` gives the reasons for the window, the limits and the cap.

## Draw it

Draw everything once. When a reading arrives, every 2 s, redraw the well's number and word and the chart. Redraw the card only when the level or the share's whole percent changes.
