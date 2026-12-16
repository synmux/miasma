# Icons

Miasma's pixel icons: single ink, drawn on bitmap6's pixel grid. These SVGs are drawn in `#7f849c` (Catppuccin Mocha overlay1) so that they read on a light or a dark page. On the Presto every icon takes the current pen, through `draw_icon(display, name, x, y, scale)` in `miasma_draw.py`, which holds the same bitmaps.

- `cat-fresh.svg`, `cat-fair.svg`, `cat-stale.svg`, `cat-poor.svg`, `cat-foul.svg`: the verdict's mood, 19 by 13, inked in `verdict-<level>`. Draw them at scale 5 on the verdict card and scale 2 elsewhere.
- `cat-asleep.svg`: starting, waiting or night, in `ink-faint`. `cat-alert.svg`: look now, in `warn-ink`.
- `temperature.svg`, `humidity.svg`, `pressure.svg`, `co2.svg`, `particles.svg`, `gas.svg`, `light.svg`, `lightning.svg`: one per quantity, 13 by 13, inked in its `series-<quantity>`. Draw them at scale 2.
- `clock.svg`: the DS3231 and anything about time, 13 by 13, in `ink-muted`.
- `paw.svg`: you are here. It marks the current page, the verdict scale's current step and the settling meter's head, 7 by 7, in `lime-ink`, the verdict colour, or `ink-muted`.
- `pip.svg`: the wordmark's square dot, 7 by 7. A page that is not current, in `ink-faint`.
- `trend-up.svg`, `trend-down.svg`, `trend-flat.svg`: a tile's direction against 15 minutes ago, 7 by 7, in `ink-muted`.
