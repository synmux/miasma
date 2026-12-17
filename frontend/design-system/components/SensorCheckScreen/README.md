# SensorCheckScreen

The screen between the splash and Home that checks every module once and shows each result as it lands.

**Status:** in `src/miasma/sensor_check_screen.py`, as `show_sensor_check(presto, checks, theme=MOCHA)`, in the system's colours on a flat `surface`, with a summary cat. The wallpaper, `images/bg.png`, is gone.

## What it shows

- The title `Sensor check` in `title` (scale 5) and `ink` at the margins.
- One `SensorCheckRow` per module, in channel order, starting at y 80.
- A `MoodCat` at scale 2 in the title row's right corner: `cat-asleep` while checks run, then `cat-fresh` in `ok-ink` or `cat-poor` in `fail-ink`.
- Once every check has finished, the footer `Touch the screen to continue` in `body` and `ink-muted`, 24 px above the bottom.

## Draw it

Clear to `surface`, draw the title and every row as `checking`, then `update()`. Run each check, then redraw its row and `update()` again, and draw the cat and the footer last. Hold for `HOLD_DURATION_MS` or a new touch, as `show_sensor_check()` does.
