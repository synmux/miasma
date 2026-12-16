# LiveReadoutScreen

The engineering screen, the diagnostic view: one `ReadoutRow` per sensor behind the multiplexer, 22 lines in all, ending at y 464.

**Status:** in `src/miasma/live_readout_screen.py` today, as the main screen. This is it in the system's colours, on a flat `surface`. With Home in place, it becomes the hidden engineering screen. It is not one of the four pages, so it has no `PawDots`. Three taps on a page's header strip, the top 60 px, open it, and the next tap leaves it. It never times out.

## What it shows

- The title `Live readout` in `heading` (scale 3) and `ink`, at the readout's `space-3` margin, and the version `Miasma 0.1.0` in `body` and `ink-faint`, right-aligned with the bottoms of their capitals level.
- Nine `ReadoutRow`s in channel order: ICP-10125, BME690, SCD-41, LSM6DSOX, LIS3MDL, PMSA003I, AS7343, DS3231, AS3935.

## Draw it

Clear to `surface`, draw the title, the version and every row, then `update()`. After each row's run, redraw that row alone and `partial_update()` its strip, as `show_live_readout()` does.
