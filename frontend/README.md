# Miasma frontend

The design system for Miasma's screens, in two themes, Catppuccin Latte and Mocha, with the wordmark's lime as the accent. Nothing in `src/` uses it yet. Adopting it is a separate change, which "Adoption" below describes.

The design system is also published as a Claude artifact, which shows every token, type style, component and icon live, in both themes: <https://claude.ai/artifact/LY9A3aYXjPqzhigfgsaEb7>. It is private to syn until shared. `design-system/` here mirrors its files, so agents working in this repository can read it without the artifact.

## Layout

| Path                                                    | What it holds                                                                                                                                                                                                          |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `design-system/README.md`                               | The brand book, covering principles, content, colour, type, layout, shape, motion, icons, and screens. Read it first.                                                                                                  |
| `design-system/contrast.md`                             | Every colour pair the system relies on, measured after RGB565 quantisation, in both themes.                                                                                                                            |
| `design-system/tokens.json`, `design-system/tokens.css` | The tokens, with 60 colours per theme, six type styles, spacing, sizes, radii, and strokes. The spectrum and band colours are the same in both themes.                                                                 |
| `design-system/fonts/`                                  | `Bitmap6` and `Bitmap8`, PicoGraphics' `bitmap6` and `bitmap8` converted pixel for pixel to TrueType (`.ttf`) and WOFF2 web fonts.                                                                                     |
| `design-system/components/`                             | One folder per component, each with a live `preview.html` and a README that says what to provide, how to use it, what to avoid, and how to draw it in `MicroPython`. `bundle.js` draws them the way PicoGraphics does. |
| `design-system/assets/Icons/`                           | The pixel icons as SVGs, with seven mood cats, nine quantities, the paw, the pip, and three trend arrows.                                                                                                              |
| `device/miasma_theme.py`                                | Generated. Both themes' colours as (red, green, blue) tuples, the type scales, the sizes, and a `Pens` class.                                                                                                          |
| `device/miasma_draw.py`                                 | Generated. The icon bitmaps, `draw_icon()`, `icon_size()` and `rounded_rectangle()`.                                                                                                                                   |
| `device/miasma_light.py`                                | Hand-written. Colour temperature and Duv from a chromaticity, the colour of light at a temperature, the blue share and its verdict, the dark limit, and the bands' peaks and widths.                                   |
| `tools/`                                                | The generators, and `bundle/miasma.js`, the source of `components/bundle.js`.                                                                                                                                          |
| `tests/test_device_modules.py`                          | Tests for the two generated device modules against a fake display that fills pixels as PicoGraphics does.                                                                                                              |
| `tests/test_light.py`                                   | Tests for `miasma_light.py`, against the CIE's chromaticities for illuminant A, D65 and FL2.                                                                                                                           |

## Rebuilding

Run these from the repository root. Each writes only under `frontend/`.

```bash
uv run --no-project python frontend/tools/build_tokens.py
git clone --depth 1 --branch v1.29.0 https://github.com/pimoroni/pimoroni-pico.git /tmp/pimoroni-pico
uv run --no-project --with fonttools --with brotli --with numpy --with colour-science python frontend/tools/build_fonts.py /tmp/pimoroni-pico
uv run --no-project python frontend/tools/build_icons.py
uv run --no-project python frontend/tools/build_bundle.py
```

`build_tokens.py` exits with status 1 if any colour pair falls below its floor. Change colours there, never in the generated files. The icons are drawn as text in `tools/icon_bitmaps.py`. `build_bundle.py` copies the light constants from `device/miasma_light.py` into `bundle.js`, so rebuild the bundle after changing them.

## Checks

- `uv run --frozen ruff check frontend` and `uv run --frozen ruff format --check frontend` pass, which `just lint` also runs, because ruff covers the whole repository.
- `uv run --frozen mpy-cross` compiles the three device modules for MicroPython 1.29. `just compile` does not reach `frontend/`.
- `python3 frontend/tests/test_device_modules.py` and `python3 frontend/tests/test_light.py` run the device tests under CPython. They are written to run under the MicroPython Unix port too, which has not been tried. `just test` does not run them.
- On 2026-12-16, `miasma_light.py` matched the colour-science library's implementation of Ohno's 2013 method within 10 K of colour temperature and 0.0001 of Duv for illuminants A, D50, D65, FL2, FL11 and LED-B3. Its colour for each temperature matched Planck's law through the CIE 1931 observer within one step in 255.
- The canvas renderer in `bundle.js` and `device/miasma_draw.py` filled the same pixels for every icon and seven rounded rectangles when compared on 2026-12-16.

None of the screens has been drawn on the Presto. The previews are pixel-exact copies of what the code should draw, not screenshots from the device.

## Adoption

1. Copy `device/miasma_theme.py` and `device/miasma_draw.py` into `src/miasma/`.
2. In `miasma.screen`, replace `BACKGROUND_RGB`, `TEXT_RGB`, `PASSED_RGB`, `FAILED_RGB` and `PENDING_RGB` with pens from `Pens(display, theme)`. Clear to `surface` and stop drawing `images/bg.png`.
3. Recolour the sensor check and the live readout as their component READMEs describe. Their layouts stay as they are.
4. Copy `device/miasma_light.py` into `src/miasma/` too, and build Home, Verdicts, History and Light from their components.
5. Check each screen on the Presto with the screenshot method in AGENTS.md, in both themes.

## Open decisions

These are syn's to make. The design system names a placeholder for each and says so.

- Which readings set the verdict, and at what thresholds. CO2, PM2.5, the BME690's gas excursion and the light's blue share are the candidates. The LightScreen README proposes limits for the blue share, worked out from blackbodies and not yet checked against real lamps.
- Which matrix turns the AS7343's bands into CIE XYZ, which the colour temperature needs. The candidates are the ams golden-device table that ESPHome uses, which comes with ESPHome's GPLv3 licence; a matrix of Miasma's own, fitted to the datasheet's band curves; and a calibration of this sensor against a reference meter or known lamps.
- Whether blue light counts against the verdict at every hour or only in the evening. Blue-rich light helps by day, and the DS3231 knows the time.
- Where the dark limit for judging light should sit. 35 mW/m² over the visible bands is about 5 lux, and at the wrapper's default gain the blue bands count very little there, so the app may need to raise the gain or the integration time in dim light.
- The AS7343 light levels where Auto switches between Latte and Mocha. Until they exist, Auto means Mocha.
- Whether to use `°C` on Home. The pimoroni-pico source maps `°` to a degree glyph, and nobody has checked it on the Presto.
- How to move between the five pages: Home, Verdicts, History, Light and the readout. The components assume a tap on the left or right third of the screen, and touching a card or tile opens the page it leads to.
- Whether the splash, which stays dark, needs a Latte version. That needs a wordmark source, and only the PNG exists.
- `touch-min` is 48 px. A 64 px target is kinder to a finger and costs space.
- What the ambient LEDs show, if anything. The proposal is the verdict colour, dim and steady.

## Licence

The design system is MIT licensed, like the rest of Miasma. The two fonts are converted from pimoroni-pico's glyph data, which is MIT licensed too. `design-system/fonts/LICENSE-pimoroni-pico.txt` keeps its notice.
