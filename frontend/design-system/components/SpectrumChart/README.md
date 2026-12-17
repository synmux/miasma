# SpectrumChart

The light, band by band: a bar for each of the AS7343's twelve bands, each in the colour of its own light, so a lamp's spectrum shows its shape at a glance. A bracket marks the two blue bands that the light verdict counts.

**Status:** in `src/miasma/components.py`, as `draw_spectrum_chart()`, on the Light page. It needs only what the AS7343 wrapper reports today.

## Provide

- `irradiance`: the wrapper's `irradiance_mw_per_m2`, one estimate per band, or `None` for a saturated reading.
- `message` (optional): a few words to show in place of the bars, such as `Too dark to read`.

## Use

- The chart sits on `spectrum-well`, inside the Light screen's well, 400 px wide. Bars 24 px wide with 8 px gaps run from 405 nm to 745 nm, and the infrared bar stands 18 px further off, because nobody can see that light.
- Each bar's height is the band's `spectral_density()`: its estimate divided by its width at half height from the datasheet. A wide band such as FY, 100 nm across, gathers more light than a narrow one under the same lamp, so raw estimates would make it tower over every chart. The bars scale to the brightest visible band.
- A visible bar is filled with `band-<peak>`, the most saturated colour the screen can show with the hue of light at that wavelength, and capped with 2 px of `spectrum-ink`. The cap carries the value, so the dark 450 nm bar still has a visible edge on the well.
- The infrared bar is a 2 px outline in `band-855` (`spectrum-ink-muted`). When it outgrows the visible bands, as under a filament bulb, it runs to the top, drops its top edge and shows `trend-up`.
- The wavelengths sit under the baseline in `body` and `spectrum-ink-muted`, in two staggered rows, because one row at a 32 px pitch would run them together. Under them, a bracket in `spectrum-ink-muted` spans the 450 nm and 475 nm bars, labelled `Blue`.
- With no bars to draw, the message sits in the middle of the bars' space, in `prose`.

## Don't

- Don't label the bars with values or give them an axis. Their heights are relative to the brightest band, and the Light screen states the numbers that matter.
- Don't fill the infrared bar with red. It is not red light.

## Draw it on the Presto

```python
from miasma.draw import draw_icon
from miasma.light import BANDS, BLUE_CHANNELS, spectral_density
from miasma.theme import BODY_SCALE, PROSE_FONT, PROSE_SCALE

BAR_WIDTH = 24
BAR_GAP = 8
INFRARED_GAP = 18


def bar_x(left, index):
    extra = INFRARED_GAP - BAR_GAP if index == len(BANDS) - 1 else 0
    return left + index * (BAR_WIDTH + BAR_GAP) + extra


def draw_spectrum_chart(display, pens, x, y, width, height, irradiance, message=None):
    chart_width = len(BANDS) * BAR_WIDTH + (len(BANDS) - 2) * BAR_GAP + INFRARED_GAP
    left = x + (width - chart_width) // 2
    blue_label_top = y + height - 12
    bracket_y = blue_label_top - 10
    label_rows = (bracket_y - 36, bracket_y - 20)
    baseline_y = label_rows[0] - 8
    bars_height = baseline_y - y
    density = spectral_density(irradiance) if irradiance and not message else None
    brightest = max(density[name] for name, _, _ in BANDS[:-1]) if density else 0
    for index, (name, peak, _) in enumerate(BANDS):
        band_x = bar_x(left, index)
        if brightest > 0:
            share = density[name] / brightest
            bar_height = max(2, round(min(1, share) * bars_height))
            top = baseline_y - bar_height
            display.set_pen(getattr(pens, f"band_{peak}"))
            if index == len(BANDS) - 1:
                display.rectangle(band_x, top, 2, bar_height)
                display.rectangle(band_x + BAR_WIDTH - 2, top, 2, bar_height)
                if share > 1:
                    draw_icon(display, "trend-up", band_x + 5, top + 4, 2)
                else:
                    display.rectangle(band_x, top, BAR_WIDTH, 2)
            else:
                display.rectangle(band_x, top, BAR_WIDTH, bar_height)
                display.set_pen(pens.spectrum_ink)
                display.rectangle(band_x, top, BAR_WIDTH, 2)
        display.set_pen(pens.spectrum_ink_muted)
        label = str(peak)
        label_x = band_x + (BAR_WIDTH - display.measure_text(label, BODY_SCALE)) // 2
        display.text(label, label_x, label_rows[index % 2], 4096, BODY_SCALE)
    display.set_pen(pens.spectrum_ink_muted)
    display.rectangle(left, baseline_y, chart_width, 2)
    if brightest <= 0:
        text = message or "No light to read"
        display.set_font(PROSE_FONT)
        text_x = left + (chart_width - display.measure_text(text, PROSE_SCALE)) // 2
        display.text(text, text_x, y + (bars_height - 16) // 2, 4096, PROSE_SCALE)
        display.set_font("bitmap6")
    blue = [index for index, (name, _, _) in enumerate(BANDS) if name in BLUE_CHANNELS]
    bracket_left = bar_x(left, blue[0])
    bracket_right = bar_x(left, blue[-1]) + BAR_WIDTH
    display.rectangle(bracket_left, bracket_y, bracket_right - bracket_left, 2)
    display.rectangle(bracket_left, bracket_y - 6, 2, 6)
    display.rectangle(bracket_right - 2, bracket_y - 6, 2, 6)
    label_x = bracket_left + (bracket_right - bracket_left - display.measure_text("Blue", BODY_SCALE)) // 2
    display.text("Blue", label_x, blue_label_top, 4096, BODY_SCALE)
```

Redraw the whole chart when a reading arrives, every 2 s: it is one region, sent with `partial_update()`.
