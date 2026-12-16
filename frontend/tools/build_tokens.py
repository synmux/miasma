"""Build Miasma's tokens (colour for Latte and Mocha, type, spacing, sizes, radii, strokes) and check every colour pair.

Run it on the computer, not the Presto, from the repository root:

    uv run --no-project python frontend/tools/build_tokens.py

It writes frontend/design-system/tokens.json, frontend/design-system/tokens.css, frontend/design-system/contrast.md,
and src/miasma/theme.py, and exits with status 1 if any colour pair falls below its floor.

Every colour is a Catppuccin colour except the lime, which comes from the middle of the gradient in the splash
wordmark (src/images/splash.png). Where a Latte accent cannot carry small text or a mark on the Presto, the script
keeps its hue and chroma and lowers only its OKLCH lightness, one small step at a time, until every pair passes.
Contrast is measured after RGB565 quantisation, because that is what the panel shows.

The spectrum tokens are the exception to theming: light is shown on a dark well in both themes, as it would look in a
dark room, so they hold the same values in Latte and Mocha. Each band colour is the most saturated sRGB colour with
the OKLab hue of monochromatic light at that band's peak, from the CIE 1931 colour matching functions.
"""

import json
import math
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
DESIGN_SYSTEM_DIRECTORY = REPOSITORY_ROOT / "frontend" / "design-system"
PACKAGE_DIRECTORY = REPOSITORY_ROOT / "src" / "miasma"

# The midpoint of the wordmark's top-to-bottom gradient (#81e14e to #edef47), sampled from src/images/splash.png.
WORDMARK_LIME = "#b5e84c"

# How far past each floor a deepened colour must land, so that rounding never tips a pair back under it.
DEEPEN_MARGIN = 0.15
DEEPEN_STEP = 0.004

# CIE 1931 2-degree colour matching functions (x-bar, y-bar, z-bar) at the AS7343's visible band peaks, in nm.
BAND_COLOUR_MATCHING = {
    405: (0.023190, 0.000640, 0.110200),
    425: (0.214770, 0.007300, 1.039050),
    450: (0.336200, 0.038000, 1.772110),
    475: (0.142100, 0.112600, 1.041900),
    515: (0.029100, 0.608200, 0.111700),
    550: (0.433450, 0.994950, 0.008750),
    555: (0.512050, 1.000000, 0.005750),
    600: (1.062200, 0.631000, 0.000800),
    640: (0.447900, 0.175000, 0.000020),
    690: (0.022700, 0.008210, 0.000000),
    745: (0.000476, 0.000172, 0.000000),
}
# The near-infrared band, which no one can see. Drawn as an outline, never a fill.
INFRARED_BAND_NM = 855

CATPPUCCIN = {
    "mocha": {
        "rosewater": "#f5e0dc",
        "flamingo": "#f2cdcd",
        "pink": "#f5c2e7",
        "mauve": "#cba6f7",
        "red": "#f38ba8",
        "maroon": "#eba0ac",
        "peach": "#fab387",
        "yellow": "#f9e2af",
        "green": "#a6e3a1",
        "teal": "#94e2d5",
        "sky": "#89dceb",
        "sapphire": "#74c7ec",
        "blue": "#89b4fa",
        "lavender": "#b4befe",
        "text": "#cdd6f4",
        "subtext1": "#bac2de",
        "subtext0": "#a6adc8",
        "overlay2": "#9399b2",
        "overlay1": "#7f849c",
        "overlay0": "#6c7086",
        "surface2": "#585b70",
        "surface1": "#45475a",
        "surface0": "#313244",
        "base": "#1e1e2e",
        "mantle": "#181825",
        "crust": "#11111b",
    },
    "latte": {
        "rosewater": "#dc8a78",
        "flamingo": "#dd7878",
        "pink": "#ea76cb",
        "mauve": "#8839ef",
        "red": "#d20f39",
        "maroon": "#e64553",
        "peach": "#fe640b",
        "yellow": "#df8e1d",
        "green": "#40a02b",
        "teal": "#179299",
        "sky": "#04a5e5",
        "sapphire": "#209fb5",
        "blue": "#1e66f5",
        "lavender": "#7287fd",
        "text": "#4c4f69",
        "subtext1": "#5c5f77",
        "subtext0": "#6c6f85",
        "overlay2": "#7c7f93",
        "overlay1": "#8c8fa1",
        "overlay0": "#9ca0b0",
        "surface2": "#acb0be",
        "surface1": "#bcc0cc",
        "surface0": "#ccd0da",
        "base": "#eff1f5",
        "mantle": "#e6e9ef",
        "crust": "#dce0e8",
    },
}

THEMES = [("mocha", "Mocha"), ("latte", "Latte")]

# The grounds that text and marks land on. Every surface token is one of these.
TEXT_GROUNDS = ["surface", "surface-well", "surface-tile"]
SCREEN_GROUNDS = ["surface", "surface-well"]


# ---------------------------------------------------------------------------------------------------------------------
# Colour arithmetic


def parse_hex(colour_hex):
    digits = colour_hex.lstrip("#")
    return tuple(int(digits[index : index + 2], 16) for index in (0, 2, 4))


def format_hex(red, green, blue):
    return f"#{red:02x}{green:02x}{blue:02x}"


def quantise_rgb565(colour_hex):
    """The colour that the Presto's RGB565 framebuffer holds, with each channel widened back to 8 bits."""
    red, green, blue = parse_hex(colour_hex)
    red_five, green_six, blue_five = red >> 3, green >> 2, blue >> 3
    return format_hex(
        (red_five << 3) | (red_five >> 2), (green_six << 2) | (green_six >> 4), (blue_five << 3) | (blue_five >> 2)
    )


def rgb565_word(colour_hex):
    red, green, blue = parse_hex(colour_hex)
    return ((red & 0b11111000) << 8) | ((green & 0b11111100) << 3) | (blue >> 3)


def channel_to_linear(channel):
    scaled = channel / 255
    return scaled / 12.92 if scaled <= 0.04045 else ((scaled + 0.055) / 1.055) ** 2.4


def linear_to_channel(linear):
    linear = min(max(linear, 0.0), 1.0)
    scaled = linear * 12.92 if linear <= 0.0031308 else 1.055 * linear ** (1 / 2.4) - 0.055
    return round(scaled * 255)


def relative_luminance(colour_hex):
    red, green, blue = (channel_to_linear(channel) for channel in parse_hex(colour_hex))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(first_hex, second_hex):
    lighter, darker = sorted((relative_luminance(first_hex), relative_luminance(second_hex)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def panel_contrast(first_hex, second_hex):
    return contrast_ratio(quantise_rgb565(first_hex), quantise_rgb565(second_hex))


def hex_to_oklch(colour_hex):
    red, green, blue = (channel_to_linear(channel) for channel in parse_hex(colour_hex))
    long_cone = 0.4122214708 * red + 0.5363325363 * green + 0.0514459929 * blue
    medium_cone = 0.2119034982 * red + 0.6806995451 * green + 0.1073969566 * blue
    short_cone = 0.0883024619 * red + 0.2817188376 * green + 0.6299787005 * blue
    long_root, medium_root, short_root = (
        math.copysign(abs(value) ** (1 / 3), value) for value in (long_cone, medium_cone, short_cone)
    )
    lightness = 0.2104542553 * long_root + 0.7936177850 * medium_root - 0.0040720468 * short_root
    axis_a = 1.9779984951 * long_root - 2.4285922050 * medium_root + 0.4505937099 * short_root
    axis_b = 0.0259040371 * long_root + 0.7827717662 * medium_root - 0.8086757660 * short_root
    return lightness, math.hypot(axis_a, axis_b), math.degrees(math.atan2(axis_b, axis_a)) % 360


def oklch_to_linear(lightness, chroma, hue_degrees):
    axis_a = chroma * math.cos(math.radians(hue_degrees))
    axis_b = chroma * math.sin(math.radians(hue_degrees))
    long_root = lightness + 0.3963377774 * axis_a + 0.2158037573 * axis_b
    medium_root = lightness - 0.1055613458 * axis_a - 0.0638541728 * axis_b
    short_root = lightness - 0.0894841775 * axis_a - 1.2914855480 * axis_b
    long_cone, medium_cone, short_cone = long_root**3, medium_root**3, short_root**3
    return (
        4.0767416621 * long_cone - 3.3077115913 * medium_cone + 0.2309699292 * short_cone,
        -1.2684380046 * long_cone + 2.6097574011 * medium_cone - 0.3413193965 * short_cone,
        -0.0041960863 * long_cone - 0.7034186147 * medium_cone + 1.7076147010 * short_cone,
    )


def oklch_to_hex(lightness, chroma, hue_degrees):
    """Convert to sRGB, lowering chroma until the colour is inside the gamut, so the hue never shifts."""
    while chroma > 0:
        linear_channels = oklch_to_linear(lightness, chroma, hue_degrees)
        if all(-0.0005 <= channel <= 1.0005 for channel in linear_channels):
            break
        chroma -= 0.002
    return format_hex(
        *(linear_to_channel(channel) for channel in oklch_to_linear(lightness, max(chroma, 0), hue_degrees))
    )


def deepen(colour_hex, floors):
    """Lower the OKLCH lightness of a colour until it holds every (ground_hex, ratio) floor on the panel."""
    lightness, chroma, hue_degrees = hex_to_oklch(colour_hex)
    candidate = colour_hex
    while lightness > 0.05:
        if all(panel_contrast(candidate, ground) >= ratio + DEEPEN_MARGIN for ground, ratio in floors):
            return candidate
        lightness -= DEEPEN_STEP
        candidate = oklch_to_hex(lightness, chroma, hue_degrees)
    raise ValueError(f"{colour_hex} cannot reach {floors} by darkening")


def xyz_hue_degrees(xyz):
    """The OKLab hue of a colour given as CIE XYZ, which may lie outside sRGB, as monochromatic light does."""
    x_value, y_value, z_value = xyz
    long_cone = 0.8189330101 * x_value + 0.3618667424 * y_value - 0.1288597137 * z_value
    medium_cone = 0.0329845436 * x_value + 0.9293118715 * y_value + 0.0361456387 * z_value
    short_cone = 0.0482003018 * x_value + 0.2643662691 * y_value + 0.6338517070 * z_value
    long_root, medium_root, short_root = (
        math.copysign(abs(value) ** (1 / 3), value) for value in (long_cone, medium_cone, short_cone)
    )
    axis_a = 1.9779984951 * long_root - 2.4285922050 * medium_root + 0.4505937099 * short_root
    axis_b = 0.0259040371 * long_root + 0.7827717662 * medium_root - 0.8086757660 * short_root
    return math.degrees(math.atan2(axis_b, axis_a)) % 360


def most_saturated_hex(hue_degrees):
    """The sRGB colour with the most OKLCH chroma at this hue: the gamut's cusp."""
    best_lightness, best_chroma = 0.0, -1.0
    for step in range(200, 1001):
        lightness = step / 1000
        low, high = 0.0, 0.5
        for _ in range(30):
            chroma = (low + high) / 2
            if all(-1e-9 <= channel <= 1 + 1e-9 for channel in oklch_to_linear(lightness, chroma, hue_degrees)):
                low = chroma
            else:
                high = chroma
        if low > best_chroma:
            best_lightness, best_chroma = lightness, low
    return format_hex(
        *(linear_to_channel(channel) for channel in oklch_to_linear(best_lightness, best_chroma, hue_degrees))
    )


def band_colours():
    """One colour per visible band, named band-<peak nm>, and the infrared band as an alias of the muted ink."""
    colours = {
        f"band-{peak}": most_saturated_hex(xyz_hue_degrees(matching)) for peak, matching in BAND_COLOUR_MATCHING.items()
    }
    colours[f"band-{INFRARED_BAND_NM}"] = "{spectrum-ink-muted}"
    return colours


def blend(base_hex, top_hex, top_share):
    """Mix two colours in sRGB, as a solid wash drawn without alpha on the Presto would look."""
    return format_hex(
        *(round(base * (1 - top_share) + top * top_share) for base, top in zip(parse_hex(base_hex), parse_hex(top_hex)))
    )


# ---------------------------------------------------------------------------------------------------------------------
# The tokens


BAND_COLOURS = band_colours()


def build_theme(theme_id):
    palette = CATPPUCCIN[theme_id]
    is_latte = theme_id == "latte"
    values = {}

    values["surface"] = palette["base"]
    values["surface-well"] = palette["mantle"]
    # Latte has nothing lighter than base, and surface0 is too dark for subtext to read on, so its tiles take crust.
    values["surface-tile"] = palette["crust"] if is_latte else palette["surface0"]
    values["surface-pressed"] = palette["surface0"] if is_latte else palette["surface1"]
    values["line"] = palette["surface1"]
    values["line-strong"] = palette["subtext0"] if is_latte else palette["overlay1"]

    values["ink"] = palette["text"]
    values["ink-muted"] = palette["subtext1"] if is_latte else palette["subtext0"]
    text_grounds = [values[name] for name in TEXT_GROUNDS]
    screen_grounds = [values[name] for name in SCREEN_GROUNDS]
    values["ink-faint"] = (
        deepen(palette["subtext0"], [(ground, 4.5) for ground in screen_grounds]) if is_latte else palette["overlay2"]
    )

    # How much of an accent goes into a wash: enough to tint the ground, little enough for `ink` to hold 4.5:1.
    wash_share = 0.24 if is_latte else 0.14
    values["lime"] = WORDMARK_LIME
    values["on-lime"] = palette["text"] if is_latte else palette["base"]
    values["lime-ink"] = (
        deepen(WORDMARK_LIME, [(ground, 4.5) for ground in text_grounds]) if is_latte else WORDMARK_LIME
    )
    values["lime-wash"] = blend(values["surface"], WORDMARK_LIME, wash_share)

    values["ok"] = "{lime}"
    values["on-ok"] = "{on-lime}"
    values["ok-ink"] = "{lime-ink}"

    on_dark_fill = palette["base"]
    for status, source in (("warn", "peach"), ("fail", "red")):
        if is_latte:
            ink = deepen(palette[source], [(ground, 4.5) for ground in text_grounds] + [(on_dark_fill, 4.5)])
            values[status] = ink
            values[f"on-{status}"] = on_dark_fill
            values[f"{status}-ink"] = ink
        else:
            values[status] = palette[source]
            values[f"on-{status}"] = palette["base"]
            values[f"{status}-ink"] = palette[source]
    values["warn-wash"] = blend(values["surface"], palette["peach"], wash_share)
    values["pending"] = palette["surface0"] if is_latte else palette["surface1"]
    values["on-pending"] = palette["text"] if is_latte else palette["subtext1"]

    verdict_sources = (("fresh", None), ("fair", "yellow"), ("stale", "peach"), ("poor", "red"), ("foul", "mauve"))
    for level, source in verdict_sources:
        source_hex = WORDMARK_LIME if source is None else palette[source]
        wash = blend(values["surface"], source_hex, wash_share)
        # Verdict colours are marks and large text (the verdict word is 36 px), so their floor is 3:1.
        mark = (
            deepen(source_hex, [(ground, 3.0) for ground in text_grounds] + [(wash, 3.0)]) if is_latte else source_hex
        )
        values[f"verdict-{level}"] = mark
        values[f"verdict-{level}-wash"] = wash

    series_sources = (
        ("temperature", "peach"),
        ("humidity", "sapphire"),
        ("pressure", "lavender"),
        ("co2", "teal"),
        ("particles", "maroon"),
        ("gas", "pink"),
        ("light", "yellow"),
        ("lightning", "blue"),
    )
    for quantity, source in series_sources:
        series_floors = [(ground, 3.0) for ground in text_grounds]
        values[f"series-{quantity}"] = deepen(palette[source], series_floors) if is_latte else palette[source]

    # Light is shown on a dark well in both themes, so these are Mocha's colours in Latte too.
    mocha = CATPPUCCIN["mocha"]
    values["spectrum-well"] = mocha["crust"]
    values["spectrum-pressed"] = mocha["surface0"]
    values["spectrum-ink"] = mocha["text"]
    values["spectrum-ink-muted"] = mocha["subtext0"]
    values["spectrum-ink-faint"] = mocha["overlay2"]
    values.update(BAND_COLOURS)
    return values


def resolve(values, name):
    value = values[name]
    seen = set()
    while value.startswith("{"):
        alias = value.strip("{}")
        if alias in seen:
            raise ValueError(f"alias cycle at {name}")
        seen.add(alias)
        value = values[alias]
    return value


USAGE = {
    "surface": "The screen background on every screen, in place of BACKGROUND_RGB and the wallpaper.",
    "surface-well": "Sunken panels: the live readout's row panels and any list well. Reads as one step below `surface`.",
    "surface-tile": "Raised areas: metric tiles, the history chart's frame, segmented-control tracks, idle buttons.",
    "surface-pressed": "A tile, button or segment while a finger is on it. Never a resting state.",
    "line": "Decorative only: chart gridlines and the rule under a header. Carries no meaning, so it has no floor.",
    "line-strong": "Marks that carry meaning: chart axes, a control's outline, the selected-row frame. 3:1 on `surface`, `surface-well` and `surface-tile` in both themes.",
    "ink": "Primary text and icons on `surface`, `surface-well`, `surface-tile` and every `-wash`. The default pen for words.",
    "ink-muted": "Secondary text on `surface`, `surface-well` and `surface-tile`: units, labels, sensor names at rest, footers.",
    "ink-faint": "Tertiary text on `surface` and `surface-well` only: the version, timestamps, the starting/waiting lines. Never on `surface-tile`.",
    "lime": "Miasma's accent, the wordmark's own lime and the only colour outside Catppuccin. Fills: the primary button, the selected segment, the live pip, the OK badge. Text on it is `on-lime`.",
    "on-lime": "Text and icons on a `lime` fill.",
    "lime-ink": "Lime as text, outline or small mark on `surface`, `surface-well` and `surface-tile`: the selected frame, a live sensor's name, the pip at small sizes.",
    "lime-wash": "A lime-tinted ground for a selected row. `ink` and `lime-ink` both read on it.",
    "ok": "Badge fill for a module that answered (the sensor check's OK). Alias of `lime`.",
    "on-ok": "Badge text on `ok`. Alias of `on-lime`.",
    "ok-ink": "The name of a live sensor in the readout. Alias of `lime-ink`.",
    "warn": "Badge and notice fill for something to look at soon: the PMSA003I settling, disturbers climbing, the clock not set.",
    "on-warn": "Text and icons on `warn`.",
    "warn-ink": "Warning text on `surface`, `surface-well` and `surface-tile`, and a notice's icon on `warn-wash`.",
    "warn-wash": "A notice's ground: a sentence that wants attention soon. `ink` reads on it; its icon is `warn-ink`.",
    "fail": "Badge fill for a module that failed: not found, no driver, no response.",
    "on-fail": "Text and icons on `fail`.",
    "fail-ink": "A failed row's name and lines on `surface-well`, and any error text on `surface` or `surface-tile`.",
    "pending": "Badge fill while a check runs (checking) or a sensor starts.",
    "on-pending": "Text on `pending`.",
    "spectrum-well": "The dark ground under anything that shows light: the light tile and the Light screen's spectrum. The same in both themes.",
    "spectrum-pressed": "The light tile while a finger is on it.",
    "spectrum-ink": "Text, value caps and the chart baseline on `spectrum-well`.",
    "spectrum-ink-muted": "Labels, units and wavelengths on `spectrum-well`, and the infrared bar's outline.",
    "spectrum-ink-faint": "A missing reading's `--` on `spectrum-well`.",
}

VERDICT_USAGE = {
    "fresh": "Air is good. The verdict word, the cat and the scale marker for the best level. Large text and marks on `surface`, `surface-tile` and `verdict-fresh-wash`; in Latte it is also safe as small text.",
    "fair": "Air is fine but drifting. Verdict word, cat and marks.",
    "stale": "Air wants changing: open a window. Verdict word, cat and marks.",
    "poor": "Air is bad. Verdict word, cat and marks.",
    "foul": "The miasma level, the worst. Verdict word, cat and marks.",
}

SERIES_USAGE = {
    "temperature": "Temperature: the chart line, the tile icon and the chip in the history picker.",
    "humidity": "Relative humidity: chart line, tile icon and picker chip.",
    "pressure": "Air pressure: chart line, tile icon and picker chip.",
    "co2": "CO2 from the SCD-41: chart line, tile icon and picker chip.",
    "particles": "Particulate matter from the PMSA003I: chart line, tile icon and picker chip.",
    "gas": "The BME690's gas resistance (or its baseline excursion): chart line, tile icon and picker chip.",
    "light": "Light from the AS7343: chart line, tile icon and picker chip.",
    "lightning": "Lightning from the AS3935: strike marks, the notice icon and picker chip.",
}


def usage_for(name):
    if name in USAGE:
        return USAGE[name]
    if name.startswith("verdict-"):
        level = name.removeprefix("verdict-").removesuffix("-wash")
        if name.endswith("-wash"):
            return f"The verdict card's ground at the {level} level. `ink` reads on it, and `verdict-{level}` as large text and marks."
        return VERDICT_USAGE[level]
    if name.startswith("band-"):
        peak = int(name.removeprefix("band-"))
        if peak == INFRARED_BAND_NM:
            return "The AS7343's near-infrared band, 855 nm, which no one can see: an outline in `spectrum-ink-muted`, never a fill. Alias of `spectrum-ink-muted`."
        return f"The {peak} nm band's bar on the Light screen: the most saturated sRGB colour with the hue of {peak} nm light. Fill only, on `spectrum-well`; a `spectrum-ink` cap carries the value."
    if name.startswith("series-"):
        return SERIES_USAGE[name.removeprefix("series-")] + " 3:1 on `surface`, `surface-well` and `surface-tile`."
    raise KeyError(name)


# (token, grounds, floor). Each pair is checked in both themes.
CHECKS = (
    [("ink", ground, 4.5) for ground in TEXT_GROUNDS]
    + [("ink-muted", ground, 4.5) for ground in TEXT_GROUNDS]
    + [("ink-faint", ground, 4.5) for ground in SCREEN_GROUNDS]
    + [("line-strong", ground, 3.0) for ground in TEXT_GROUNDS]
    + [("on-lime", "lime", 4.5), ("lime-ink", "surface", 4.5), ("lime-ink", "surface-well", 4.5)]
    + [("lime-ink", "surface-tile", 4.5), ("ink", "lime-wash", 4.5), ("lime-ink", "lime-wash", 4.5)]
    + [("on-warn", "warn", 4.5), ("on-fail", "fail", 4.5), ("on-pending", "pending", 4.5)]
    + [("ink", "warn-wash", 4.5), ("warn-ink", "warn-wash", 3.0)]
    + [(f"{status}-ink", ground, 4.5) for status in ("warn", "fail") for ground in TEXT_GROUNDS]
    + [
        (f"verdict-{level}", ground, 3.0)
        for level in ("fresh", "fair", "stale", "poor", "foul")
        for ground in ("surface", "surface-tile")
    ]
    + [(f"verdict-{level}", f"verdict-{level}-wash", 3.0) for level in ("fresh", "fair", "stale", "poor", "foul")]
    + [("ink", f"verdict-{level}-wash", 4.5) for level in ("fresh", "fair", "stale", "poor", "foul")]
    + [
        (f"series-{quantity}", ground, 3.0)
        for quantity in ("temperature", "humidity", "pressure", "co2", "particles", "gas", "light", "lightning")
        for ground in TEXT_GROUNDS
    ]
    + [
        (f"spectrum-{ink}", ground, 4.5)
        for ink in ("ink", "ink-muted", "ink-faint")
        for ground in ("spectrum-well", "spectrum-pressed")
    ]
)


# ---------------------------------------------------------------------------------------------------------------------
# Type, spacing, sizes, radii and strokes. On the Presto every size is a whole multiple of a bitmap font's pixel.

BITMAP6_STYLES = [
    # (name, scale, line pitch in pixels, sample, usage)
    (
        "display",
        10,
        70,
        "4200",
        "The colour temperature on the Light screen. bitmap6 at scale 10. One number, never a sentence.",
    ),
    (
        "numeral",
        6,
        42,
        "21.4",
        "A tile's reading. bitmap6 at scale 6. Numbers and their sign only; the unit goes beside it in `body`.",
    ),
    (
        "title",
        5,
        36,
        "Sensor check",
        "The verdict word on the verdict card, and a screen's title where the screen has room for one, as on the sensor check. bitmap6 at scale 5.",
    ),
    (
        "heading",
        3,
        24,
        "Live readout",
        "Compact screen titles, sensor names on the sensor check, tile labels on the history screen. bitmap6 at scale 3.",
    ),
    (
        "body",
        2,
        16,
        "1013.25 hPa  21.4 C",
        "Readings, badge labels, units, footers: every small line. bitmap6 at scale 2, the smallest size Miasma draws.",
    ),
]
BITMAP8_STYLES = [
    (
        "prose",
        2,
        18,
        "Move the sensor box away from the Presto.",
        "Sentences that need lowercase: notices and advice. bitmap8 at scale 2.",
    ),
]

TYPE = {
    "fonts": [
        {"family": "Bitmap6", "file": "fonts/Bitmap6.woff2", "weight": "400", "style": "normal"},
        {"family": "Bitmap8", "file": "fonts/Bitmap8.woff2", "weight": "400", "style": "normal"},
    ],
    "families": {"pixel": '"Bitmap6", ui-monospace, monospace', "pixel8": '"Bitmap8", ui-monospace, monospace'},
    "groups": [
        {
            "name": "bitmap6 (the house face)",
            "family": "pixel",
            "styles": [
                {
                    "name": name,
                    "fontSize": f"{6 * scale}px",
                    "lineHeight": f"{pitch}px",
                    "fontWeight": 400,
                    "sample": sample,
                    "usage": usage,
                }
                for name, scale, pitch, sample, usage in BITMAP6_STYLES
            ],
        },
        {
            "name": "bitmap8 (sentences)",
            "family": "pixel8",
            "styles": [
                {
                    "name": name,
                    "fontSize": f"{8 * scale}px",
                    "lineHeight": f"{pitch}px",
                    "fontWeight": 400,
                    "sample": sample,
                    "usage": usage,
                }
                for name, scale, pitch, sample, usage in BITMAP8_STYLES
            ],
        },
    ],
}

SPACING = [
    {"name": "space-1", "value": "4px", "usage": "The base step. Gap between an icon and its label at scale 2."},
    {
        "name": "space-2",
        "value": "8px",
        "usage": "Padding inside badges and chips; gap between stacked lines of different styles.",
    },
    {
        "name": "space-3",
        "value": "12px",
        "usage": "The live readout's margin; padding inside a tile's corners and the verdict card; the gutter between Home's tiles.",
    },
    {"name": "space-4", "value": "16px", "usage": "Padding inside notices and the spectrum well."},
    {"name": "space-6", "value": "24px", "usage": "The screen margin on every screen that has room for it."},
    {"name": "space-8", "value": "32px", "usage": "Gap between a screen's header and its first block."},
    {"name": "space-12", "value": "48px", "usage": "Header band height: the space a screen's title row takes."},
]

SIZE_NOTE = "Fixed sizes on the Presto's 480 by 480 panel, about 170 pixels to the inch, so 1 px is about 0.15 mm."
SIZES = [
    {"name": "screen", "value": "480px", "usage": "The panel's width and height with Presto(full_res=True)."},
    {
        "name": "touch-min",
        "value": "48px",
        "usage": "The smallest side of anything a finger presses: about 7.2 mm on the glass. Buttons and segmented controls are this tall.",
    },
    {"name": "badge-height", "value": "26px", "usage": "A status badge, as the sensor check draws it (BADGE_HEIGHT)."},
    {"name": "row-pitch", "value": "34px", "usage": "One row of the sensor check (ROW_PITCH)."},
    {"name": "line-pitch", "value": "16px", "usage": "One line of `body` in the live readout (LINE_PITCH)."},
    {
        "name": "tile-width",
        "value": "210px",
        "usage": "A Home screen tile: half the screen inside the margins, less half a gutter.",
    },
    {
        "name": "tile-height",
        "value": "90px",
        "usage": "A Home screen tile: an icon row and a numeral row. Three rows of tiles and the verdict card fill Home.",
    },
]

RADII = [
    {
        "name": "radius-none",
        "value": "0px",
        "usage": "Readout row panels and the screen itself: square, as the live readout draws them.",
    },
    {
        "name": "radius-sm",
        "value": "4px",
        "usage": "Badges, chips, chart bars' caps. On the Presto a 4 px corner is a cut corner, like bitmap6's letters.",
    },
    {"name": "radius-md", "value": "8px", "usage": "Tiles, buttons, notices, segmented controls."},
    {"name": "radius-lg", "value": "16px", "usage": "The verdict card, the one hero surface."},
]

STROKE_NOTE = (
    "PicoGraphics draws 1 px lines; anything thicker is a filled rectangle. Nothing thinner than 2 px carries meaning."
)
STROKES = [
    {
        "name": "stroke-thin",
        "value": "2px",
        "usage": "Gridlines in `line`, control outlines in `line-strong`, the rule under a header.",
    },
    {
        "name": "stroke-bold",
        "value": "4px",
        "usage": "The selected frame in `lime-ink`, the scale marker on the verdict bar.",
    },
]


def tokens_css(themes, token_names):
    first_theme = THEMES[0][0]
    lines = ["/* Miasma design system — generated from tokens.json */"]

    def colour_value(theme_id, name):
        value = themes[theme_id][name]
        return f"var(--{value.strip('{}')})" if value.startswith("{") else value

    lines.append(f':root, [data-theme="{first_theme}"] {{')
    lines.extend(f"  --{name}: {colour_value(first_theme, name)};" for name in token_names)
    lines.append("}")
    for theme_id, _ in THEMES[1:]:
        lines.append(f'[data-theme="{theme_id}"] {{')
        lines.extend(f"  --{name}: {colour_value(theme_id, name)};" for name in token_names)
        lines.append("}")
    lines.append(":root {")
    for family in (SPACING, SIZES, RADII, STROKES):
        lines.extend(f"  --{token['name']}: {token['value']};" for token in family)
    lines.extend(f"  --font-{key}: {stack};" for key, stack in TYPE["families"].items())
    lines.append("}")
    for group in TYPE["groups"]:
        for style in group["styles"]:
            lines.append(
                f".{style['name']} {{ font-family: var(--font-{group['family']}); font-size: {style['fontSize']}; "
                f"line-height: {style['lineHeight']}; font-weight: {style['fontWeight']}; }}"
            )
    for font in TYPE["fonts"]:
        lines.append(
            f'@font-face {{ font-family: "{font["family"]}"; src: url("{font["file"]}") format("woff2"); '
            f"font-weight: {font['weight']}; font-style: {font['style']}; font-display: block; }}"
        )
    return "\n".join(lines) + "\n"


def theme_module(resolved, token_names):
    lines = [
        '"""Miasma\'s colours, type scale and sizes for the Presto, from the design system.',
        "",
        "Generated by frontend/tools/build_tokens.py, so change the tokens there, not here. Every colour is an (r, g, b) tuple",
        "for `display.create_pen()`. `Pens(display, theme)` makes one pen per token, named with underscores for hyphens:",
        "`pens.surface`, `pens.ink_muted`, `pens.lime_ink`. Each pen is an explicit attribute, so the type checker sees it.",
        '"""',
        "",
        "from micropython import const",
        "",
        "TYPE_CHECKING = False",
        "if TYPE_CHECKING:",
        "    from picographics import PicoGraphics",
        "",
        'MOCHA = "mocha"',
        'LATTE = "latte"',
        "THEMES = (MOCHA, LATTE)",
        "",
        "COLOURS = {",
    ]
    for theme_id, _ in THEMES:
        theme_constant = theme_id.upper()
        lines.append(f"    {theme_constant}: {{")
        for name in token_names:
            red, green, blue = parse_hex(resolved[theme_id][name])
            lines.append(f'        "{name}": ({red}, {green}, {blue}),')
        lines.append("    },")
    lines.append("}")
    lines.append("")
    lines.append('FONT = "bitmap6"')
    lines.append('PROSE_FONT = "bitmap8"')
    lines.append("")
    lines.append("# Scales for display.text(). A bitmap6 glyph is 6 px tall at scale 1 and bitmap8's is 8 px.")
    for name, scale, pitch, _sample, _usage in BITMAP6_STYLES + BITMAP8_STYLES:
        constant = name.upper()
        lines.append(f"{constant}_SCALE = const({scale})")
        lines.append(f"{constant}_PITCH = const({pitch})")
    lines.append("")
    for family in (SPACING, SIZES, RADII, STROKES):
        for token in family:
            constant = token["name"].upper().replace("-", "_")
            lines.append(f"{constant} = const({int(token['value'].removesuffix('px'))})")
    lines.extend(
        [
            "",
            "",
            "class Pens:",
            '    """One pen per colour token for one theme, created once. Build a new one to switch themes."""',
            "",
            '    def __init__(self, display: "PicoGraphics", theme: str = MOCHA):',
            "        colours = COLOURS[theme]",
            "        self.theme = theme",
        ]
    )
    # One explicit assignment per token, in token order, so that the type checker sees every attribute.
    for name in token_names:
        lines.append(f'        self.{name.replace("-", "_")} = display.create_pen(*colours["{name}"])')
    lines.append("")
    return "\n".join(lines)


def main():
    themes = {theme_id: build_theme(theme_id) for theme_id, _ in THEMES}
    token_names = list(themes["mocha"])

    failures = []
    report_lines = [
        "# Contrast on the Presto",
        "",
        "Every pair below is measured after RGB565 quantisation, the colour the panel actually shows. Floors: 4.5:1 for",
        "text, 3:1 for large text (24 px and up), marks, and outlines.",
        "",
        "| Pair | Floor | Mocha | Latte |",
        "| --- | --- | --- | --- |",
    ]
    for token, ground, floor in CHECKS:
        ratios = {}
        for theme_id, _ in THEMES:
            values = themes[theme_id]
            ratio = panel_contrast(resolve(values, token), resolve(values, ground))
            ratios[theme_id] = ratio
            if ratio < floor:
                failures.append(f"{theme_id}: {token} on {ground} is {ratio:.2f}, under {floor}")
        report_lines.append(f"| `{token}` on `{ground}` | {floor}:1 | {ratios['mocha']:.2f} | {ratios['latte']:.2f} |")

    report_lines.extend(
        [
            "",
            "## Band colours on the spectrum well",
            "",
            "For information, with no floor. A band's fill is its identity, the colour of its light, and a 2 px",
            "`spectrum-ink` cap carries its value, so a dark violet bar still has an edge that reads.",
            "",
            "| Band | Colour | On `spectrum-well` |",
            "| --- | --- | --- |",
        ]
    )
    for peak in BAND_COLOUR_MATCHING:
        band_hex = resolve(themes["mocha"], f"band-{peak}")
        well_ratio = panel_contrast(band_hex, resolve(themes["mocha"], "spectrum-well"))
        report_lines.append(f"| `band-{peak}` | `{band_hex}` | {well_ratio:.2f} |")

    # Two tokens that must look different on the panel must not quantise to the same RGB565 word.
    for theme_id, _ in THEMES:
        values = themes[theme_id]
        for first, second in (
            ("surface", "surface-well"),
            ("surface", "surface-tile"),
            ("surface-tile", "surface-pressed"),
        ):
            if rgb565_word(resolve(values, first)) == rgb565_word(resolve(values, second)):
                failures.append(f"{theme_id}: {first} and {second} are the same colour on the panel")

    colour_tokens = [
        {"name": name, "value": {theme_id: themes[theme_id][name] for theme_id, _ in THEMES}, "usage": usage_for(name)}
        for name in token_names
    ]
    tokens = {
        "name": "Miasma",
        "version": 1,
        "color": {
            "themes": [{"id": theme_id, "name": theme_name} for theme_id, theme_name in THEMES],
            "tokens": colour_tokens,
        },
        "type": TYPE,
        "spacing": {"tokens": SPACING},
        "size": {"note": SIZE_NOTE, "tokens": SIZES},
        "radius": {"tokens": RADII},
        "stroke": {"note": STROKE_NOTE, "tokens": STROKES},
    }
    DESIGN_SYSTEM_DIRECTORY.mkdir(parents=True, exist_ok=True)
    (DESIGN_SYSTEM_DIRECTORY / "tokens.json").write_text(json.dumps(tokens, indent=2, ensure_ascii=False) + "\n")
    (DESIGN_SYSTEM_DIRECTORY / "tokens.css").write_text(tokens_css(themes, token_names))
    (DESIGN_SYSTEM_DIRECTORY / "contrast.md").write_text("\n".join(report_lines) + "\n")
    resolved = {theme_id: {name: resolve(themes[theme_id], name) for name in token_names} for theme_id, _ in THEMES}
    (PACKAGE_DIRECTORY / "theme.py").write_text(theme_module(resolved, token_names))

    for theme_id, _ in THEMES:
        print(theme_id)
        for name in token_names:
            value = resolve(themes[theme_id], name)
            print(f"  {name:24} {value}  panel {quantise_rgb565(value)}")
    if failures:
        print("\n".join(failures), file=sys.stderr)
        sys.exit(1)
    print(f"{len(CHECKS) * len(THEMES)} pairs pass")


if __name__ == "__main__":
    main()
