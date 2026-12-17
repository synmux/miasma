Miasma is Mog's barometer and ambient air monitor. It lives on a Pimoroni Presto, a square touchscreen of 480 by 480 pixels and about 4 inches, and people read it from across a room. Home answers two questions before any other: whether the air is all right, and what the pressure is doing. Everything here is for that screen, drawn with `PicoGraphics` in `MicroPython`. Sizes are device pixels, each about 0.15 mm on glass of roughly 170 pixels to the inch. Every colour pair is measured as the panel shows it, after quantisation to RGB565, which keeps five bits of red, six of green, and five of blue (RGB).

## Principles

The verdict and the pressure come first. Home opens with a verdict at a glance, which the `VerdictCard` gives with its cat, its word and its place on the scale. The pressure tile sits first in the grid below it, because Miasma replaces Mog's barometer and pressure is what it is for. The other readings follow in tiles, the reasons behind the verdict on the Verdicts screen, and diagnostics on the live readout.

A screen is calm by default, mostly `surface` and `ink`. Colour always means something. Lime marks the brand, a live sensor or the chosen control, a status colour marks a status, a verdict colour marks a verdict, and a series colour marks a quantity. Decoration gets no colour of its own.

Readings stay honest. Show each one with its unit and the precision its formatter gives it. A reading that is settling, stale or missing says so in words, such as `settling, 23 s left` or `not found`. Never draw a placeholder number.

Any part can be missing. Miasma must run without any sensor, or without the multiplexer, so every component has a state for no data. Design that state first.

The cat stays gentle. Cats show mood, and one cat per screen is the limit, beside the paw that marks where you are. Words carry no cat puns.

## Content

Write UK English, plain and short. Write source strings in sentence case, as in `"Sensor check"` and `"Touch the screen to continue"`. bitmap6 draws every letter as a capital anyway, and bitmap8 keeps the case you wrote.

- Status labels are code. Use the sensor check's outcomes exactly as `miasma.sensor_check.OUTCOMES` spells them, which are `OK`, `not found`, `no driver` and `no response`, plus `checking` while a check runs. The readout's red rows reuse them.
- A reading puts the number first, then a space and the unit, with two spaces between quantities on one line, as in `1013.25 hPa  21.4 C`, `PM1 2  PM2.5 3  PM10 4 ug/m3` and `612 ppm CO2`. Keep each formatter's decimals.
- Units on the live readout stay ASCII, as `C`, `%RH`, `hPa`, `ppm`, `ug/m3`, `um`, `uT`, `m/s2` and `dps`. Home's temperature tile writes `°C`. `°` (UTF-8 `C2 B0`) was checked on the Presto on 2026-12-16 and draws a degree glyph in bitmap6 at scale 2. pimoroni-pico v1.29.0, the source of this firmware, maps it to a glyph in both fonts. It maps `µ` to a blank and `³` to `3`, so keep `ug/m3` and `uT`.
- Each verdict is one word, from `Fresh`, `Fair`, `Stale`, `Poor` and `Foul`, and never `Good` or `Bad`. Every reading at `stale` or worse comes with advice, an instruction of 24 characters or fewer in `prose`, such as `Open a window` or `Use a warmer lamp`.
- Home shows pressure in whole hectopascals (`1013 hPa`), the sensor's absolute accuracy, with its change over the last 3 hours to a tenth beside the trend arrow (`+0.4`). A colour temperature is a whole hundred kelvin with `K` (`2700 K`), named `warm`, `neutral` or `cool`.
- A notice is one or two sentences in bitmap8, saying what happened and then what to do. `Lots of interference. Move the sensor box away from the Presto.` `Lightning 12 km away.`
- Leave out emoji, which neither font has, and leave exclamation marks and jokes out of data. Times are 24-hour (`14:32`), dates are short (`Wed 16 Dec`), and the readout's clock line stays in ISO form with `UTC`.

## Colour

Draw only with colour tokens, never with RGB literals. The one exception is the light's own colour, which `miasma.light.cct_colour()` works out from the reading, because there the colour is the measurement. Two themes share every token name, Mocha (dark, the default) and Latte (light). On the Presto, build `Pens(display, theme)` from `miasma.theme` once per theme, and read each pen by its name with hyphens turned into underscores, as in `pens.ink_muted`. Switching theme means building new pens and redrawing everything.

Every colour is Catppuccin except `lime`, `#b5e84c`. It is the middle of the wordmark's own gradient, and it is the same in both themes.

- Use `surface` for every screen's background. `surface-well` is a sunken panel, such as a row of the live readout. `surface-tile` is anything raised, including tiles, cards, controls, and idle buttons. `surface-pressed` shows only while a finger is down. Latte's tiles take Catppuccin's crust, because its surface0 leaves secondary text under 4.5:1.
- Words go in `ink`. Units, labels and footers go in `ink-muted`. The version, timestamps, and starting or waiting lines go in `ink-faint`, which reads on `surface` and `surface-well` and never on `surface-tile`.
- A `lime` fill always carries `on-lime` text. Lime as text, an outline or a small mark is `lime-ink`, and `lime-wash` is a lime-tinted ground. Give each screen one lime fill at most besides its status badges, either the chosen segment or the primary button.
- Fill badges with `ok` (an alias of `lime`), `warn`, `fail`, or `pending`. Each has an `on-` colour for its label and an `-ink` colour for text on a surface, and a notice sits on `warn-wash`. Every status carries its word as well as its colour.
- Colour the verdict word, the cat, and the scale marker with `verdict-fresh`, `verdict-fair`, `verdict-stale`, `verdict-poor`, or `verdict-foul`, each on its own `verdict-<level>-wash`. In Mocha, fresh and fair differ mostly in hue, so a verdict always shows its word, the cat's face and the paw's place on the scale as well as its colour.
- Each series token marks one quantity, through its tile icon, its picker chip, and its chart bars. The series are `series-temperature`, `series-humidity`, `series-pressure`, `series-co2`, `series-particles`, `series-gas`, `series-light` and `series-lightning`. A chart shows one series, so two series never need telling apart.
- The panel is RGB565. Close tints collapse into one colour and gradients band, so use solid colours only. Washes are solid colours, mixed in advance. The contrast table lists every pair after quantisation. Where a Latte colour fell short of its floor, it keeps its hue and chroma and only its lightness drops. That applies to `lime-ink`, `warn`, `fail`, `ink-faint`, `verdict-fresh`, `verdict-fair`, `verdict-stale`, and every series colour except `series-lightning`.
- Light is shown on the dark in both themes, as it would look in a dark room. `spectrum-well` is the ground under the `LightTile` and the Light screen's spectrum, with `spectrum-ink`, `spectrum-ink-muted` and `spectrum-ink-faint` for words on it. These tokens hold Mocha's values in Latte too. Each `band-<nm>` token is the most saturated colour the screen can show with the hue of light at that wavelength, and `band-855`, the infrared, is an outline colour, never a fill.
- The ambient LEDs are on whenever Miasma runs. If they carry meaning, let them show the verdict colour, dimly and steadily. They never flash.

## Type

bitmap6 is the house face. Miasma already draws with it, all in capitals, and its clipped corners match the wordmark's blocky letters. Use it only at the scales its styles name. Those are `display` (scale 10) for the colour temperature on the Light screen, `numeral` (scale 6) for a tile's reading, `title` (scale 5) for the verdict word and a roomy screen title, `heading` (scale 3) for a compact title, a sensor name or a verdict tile's reading, and `body` (scale 2) for everything small. Scale 1 is 0.9 mm tall, too small to use.

bitmap8 is for sentences, as `prose` at scale 2. It has lowercase, so notices and advice read as speech, not as labels.

- Lay text out with `display.measure_text(text, scale)`, never by counting characters, and size each fixed-width part, such as a badge, to its widest label.
- Pass a huge wrap width (`NO_WRAP_WIDTH`, 4096) for a single line, and clip it to the panel. `prose` alone wraps, at a pitch of `(height + 1) * scale`, which is 18 px.
- Align two sizes of text on one row by the bottoms of their capitals. A bitmap6 capital fills rows one to five of its glyph, so it ends `6 * scale` pixels below the y you pass.
- The Bitmap6 and Bitmap8 web fonts are the same glyphs, converted pixel for pixel. A CSS size of six pixels times the scale draws bitmap6 at that scale.

## Space and layout

- The screen is `screen` (480 px) square. Inset screens by `space-6` (24 px), except the live readout, which packs 22 lines and keeps its `space-3` (12 px). Everything sits on a 4 px grid, from `space-1` to `space-12`.
- Home has a header row, the `VerdictCard` at 432 by 90 from (24, 60), and six tiles at `tile-width` by `tile-height` (210 by 90) in two columns of three, with `space-3` gutters, ending at the bottom margin. The left column is the weather, pressure first, then temperature and humidity. The right column is the room: CO2, PM2.5 and the light.
- The Verdicts and Light screens keep Home's rhythm. A 90 px card sits at (24, 60), and their tiles or well start 12 px below it.
- Make anything pressable at least `touch-min` (48 px) on its shortest side, and bigger where there is room. On the pages, a press counts only after the panel has read untouched for 160 ms (`CONTACT_SETTLE_MS`), and on the splash and the sensor check after half a second (`RELEASE_SETTLE_MS`), so a finger never lands on the next screen. The panel has no hover, so show `surface-pressed` while the finger is down.
- Redraw by region. A full `update()` takes 24 ms and a strip sent with `partial_update()` takes about 3 ms, while the AS3935 needs a poll every 250 ms. Make each component an opaque rectangle that can redraw alone.

## Shape

Readout panels and the screen itself use `radius-none`. Badges and chips use `radius-sm` (4 px). Tiles, buttons, notices and controls use `radius-md` (8 px), and the verdict card alone uses `radius-lg` (16 px). Draw each with `rounded_rectangle()` from `miasma.draw`. `PicoGraphics` has no anti-aliasing, so a 4 px corner draws as a clipped corner, like bitmap6's own letters.

`stroke-thin` (2 px) draws gridlines and outlines, and `stroke-bold` (4 px) draws the chosen frame. Anything that carries meaning is at least 2 px thick. Use no shadows, gradients or alpha, because elevation comes from the surface steps alone.

## Motion

Miasma does not animate. A state changes by redrawing its region. A reading updates in place, the settling meter moves once a second, and the cat changes face when the verdict changes. Nothing blinks, scrolls or fades.

## Iconography

Icons are pixel art on bitmap6's grid, in a single ink, drawn with the current pen through `draw_icon(display, name, x, y, scale)` in `miasma.draw`. Cats are 19 by 13, a head 15 pixels wide with whiskers either side. Quantity icons are 13 by 13, and the paw, the pip, and the trend arrows are 7 by 7. Draw icons at scale 2 beside `body` and `heading` text, and the verdict card's cat at scale 3.

- Cats show mood. `cat-fresh`, `cat-fair`, `cat-stale`, `cat-poor` and `cat-foul` follow the verdict, each in its verdict colour. `cat-asleep`, in `ink-faint`, means starting, waiting or night, and `cat-alert`, in `warn-ink`, means look now. Each mood has its own face, in order eyes closed and smiling, eyes open, eyes half shut, a frown, and ears flat with a hiss.
- The paw means you are here. It marks the current page in `PawDots`, the current level on the `VerdictScale` and the head of the `SettlingMeter`, and nothing else.
- The pip is the square dot over the wordmark's i. In `PawDots` it marks each page that is not current.
- The SVGs under Icons are drawn in `#7f849c`, for viewing only. On the Presto every icon takes the current pen.

## Logo and imagery

The wordmark exists only inside `splash.png`, as lime running to yellow on a dark ground, with a cyan tagline. Show that PNG as it is, centred on the splash screen, in both themes. Never redraw the wordmark in bitmap6 or recolour it. Miasma uses no other imagery. Every screen but the splash has a flat `surface`. The old grey wallpaper, `images/bg.png`, lay outside the palette and banded on the panel, so it is gone.

## Light

The AS7343 sees the light in twelve bands, from violet at 405 nm to the near infrared at 855 nm. Miasma shows that light three ways.

- **Colour temperature.** The bands give CIE XYZ, the International Commission on Illumination's colour space, through a matrix, XYZ gives a chromaticity, and the chromaticity gives the colour temperature and its distance from the blackbody line, Duv. `miasma.light` does the last two steps and takes the matrix as an argument, because Miasma has not chosen one. The `LightTile` on Home and the Light screen draw the number in the light's own colour, on `spectrum-well`.
- **Coloured light.** When the Duv is further from zero than 0.05, the light is too far from white for a colour temperature to mean much, so the screens say `coloured` instead of a number.
- **Blue light.** Less blue light is better. The blue share is the 450 nm and 475 nm bands over the visible bands, and it sets the light's verdict. The LightScreen README gives the limits and how they were found. The verdict feeds Home's like any other reading, but only in the evening and at night, between civil dusk and dawn as `miasma.twilight` works them out, and "Verdicts" in the repository's `README.md` gives the window, the limits and the lux floor.
- **Spectrum.** The Light screen's `SpectrumChart` draws one bar per band, each in its own light's colour, divided by the band's width so that the bands compare.

## Screens

Miasma shows the splash first. The sensor check follows, in the system's colours and with a summary cat, and then Home. Four pages sit side by side, in this order: Home, Verdicts, History and Light. `PawDots` shows which page is open. The live readout is not a page. It is the engineering screen, in the system's colours as the diagnostic view, and nothing on screen leads to it. Each screen has a component under Screens, drawn pixel for pixel.

The theme setting offers `Latte`, `Mocha` and `Auto` in a `SegmentedControl`, with Mocha as the default. Auto is meant to choose from the AS7343's light reading, with a gap between its two switching points so that it cannot flicker. Nobody has chosen or tested those points yet, so Auto means Mocha until somebody does.

### Navigation

- Swipe left anywhere below the header to turn to the next page, and swipe right to turn back.
- A tap on a card, tile or chip opens what it leads to. Home's verdict card opens Verdicts, a reading's tile opens its History, and the light's tile opens Light.
- A tap on blank space below the header, in the left third of the screen, turns back a page, and one in the right third turns to the next.
- Three taps on the header strip, the top 60 px, open the engineering screen from any page. Taps about half a second apart work, and each must lift within 1.5 s of the one before. A tap on History's range control does not count. The next tap or swipe leaves it, unless it lifts within a second of the third tap. Nothing else opens it.
- A page other than Home returns to Home after 2 minutes untouched. The engineering screen never times out.

## Using this system

- On the Presto, `miasma.theme` holds both themes' colours, the scales and the sizes, and `miasma.draw` holds the icons, `draw_icon()` and `rounded_rectangle()`. Both are in `src/miasma/`, generated from these tokens by `frontend/tools/build_tokens.py` and `frontend/tools/build_icons.py`, so change the tokens and icons there and rebuild. `miasma.light` is hand-written. Draw each component as its README's recipe does.
- On the web, load `tokens.css`, set `data-theme` to `mocha` or `latte`, and use the Bitmap6 and Bitmap8 fonts. `components/bundle.js` defines `window.Miasma`. It holds a canvas `Display` with the `PicoGraphics` calls (`setPen`, `rectangle`, `circle`, `text` and `measureText`), RGB565 quantisation, the firmware's glyphs, and every component as a draw function. `Miasma.mount(canvas, draw)` redraws when the theme changes.
