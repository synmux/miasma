"""The design system's components, drawn with PicoGraphics: the recipes in `frontend/design-system/components/`.

Each function draws one component as an opaque rectangle with the display's pens, so a component can redraw alone and
go to the panel with `presto.partial_update()`. None of them decides what to show: the pages pass in the text, levels and
values that `miasma.views` works out.

As UI code, these have no logic tests beyond a smoke test that draws each state on a fake display. Check how they look
on the Presto, with the screenshot method in AGENTS.md.
"""

from micropython import const

from miasma.draw import draw_icon, icon_size, rounded_rectangle
from miasma.light import BANDS, BLUE_CHANNELS, cct_colour, spectral_density
from miasma.theme import (
    BADGE_HEIGHT,
    BODY_SCALE,
    FONT,
    HEADING_SCALE,
    LINE_PITCH,
    NUMERAL_SCALE,
    PROSE_FONT,
    PROSE_PITCH,
    PROSE_SCALE,
    RADIUS_LG,
    RADIUS_MD,
    RADIUS_SM,
    STROKE_BOLD,
    STROKE_THIN,
    TITLE_SCALE,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

    from miasma.theme import Pens

# Wider than the screen, so that PicoGraphics never wraps a line that should stay on one line.
NO_WRAP_WIDTH = const(4096)
# A bitmap6 capital fills rows one to five of its glyph, so it ends 6 * scale pixels below the y passed to text().
CAPITAL_ROWS = const(6)

LEVELS = ("fresh", "fair", "stale", "poor", "foul")
VERDICT_WORDS = {"fresh": "Fresh", "fair": "Fair", "stale": "Stale", "poor": "Poor", "foul": "Foul"}

PAW_SIZE = const(14)
DOT_GAP = const(8)
SCALE_STEP_GAP = const(6)
CARD_CAT_SCALE = const(3)
CARD_SCALE_WIDTH = const(160)
TILE_PADDING = const(12)
SHORT_TILE_PADDING = const(8)
ICON_SIZE = const(26)
BADGE_PADDING = const(10)
CHART_LABEL_GAP = const(10)
SPECTRUM_BAR_WIDTH = const(24)
SPECTRUM_BAR_GAP = const(8)
SPECTRUM_INFRARED_GAP = const(18)


def pen_named(pens: "Pens", name: str) -> int:
    """The pen for a token named with underscores, such as `verdict_fresh` or `series_co2`."""
    return getattr(pens, name)


def capitals_top(centre_y: int, scale: int) -> int:
    """The y to pass to text() so that bitmap6 capitals at `scale` sit centred on `centre_y`."""
    return centre_y - (7 * scale + 1) // 2


def draw_paw_dots(display: "PicoGraphics", pens: "Pens", right_x: int, centre_y: int, pages: int, current: int):
    """A paw for the current page and a pip for each other, right-aligned to `right_x`."""
    total_width = pages * PAW_SIZE + (pages - 1) * DOT_GAP
    start_x = right_x - total_width
    for page in range(pages):
        display.set_pen(pens.lime_ink if page == current else pens.ink_faint)
        draw_icon(display, "paw" if page == current else "pip", start_x + page * (PAW_SIZE + DOT_GAP), centre_y - 7, 2)


def draw_screen_header(
    display: "PicoGraphics",
    pens: "Pens",
    left: int,
    centre_y: int,
    title: str,
    aside: "str | None" = None,
    icon: "str | None" = None,
    icon_pen: "int | None" = None,
):
    """The title row: an optional quantity icon, the title in `heading`, and an optional aside in `body` with the
    bottoms of their capitals level. The page dots are drawn separately."""
    x = left
    if icon is not None:
        display.set_pen(pens.ink if icon_pen is None else icon_pen)
        draw_icon(display, icon, x, centre_y - 13, 2)
        x += ICON_SIZE + 12
    title_top = capitals_top(centre_y, HEADING_SCALE)
    display.set_pen(pens.ink)
    display.text(title, x, title_top, NO_WRAP_WIDTH, HEADING_SCALE)
    if aside:
        x += display.measure_text(title, HEADING_SCALE) + 12
        display.set_pen(pens.ink_muted)
        aside_top = title_top + CAPITAL_ROWS * HEADING_SCALE - CAPITAL_ROWS * BODY_SCALE
        display.text(aside, x, aside_top, NO_WRAP_WIDTH, BODY_SCALE)


def draw_verdict_scale(display: "PicoGraphics", pens: "Pens", x: int, y: int, width: int, level: "str | None"):
    """Five steps, fresh on the left, with the current one raised, coloured and marked with a paw. No level, no paw."""
    step_width = (width - SCALE_STEP_GAP * (len(LEVELS) - 1)) // len(LEVELS)
    for index, step_level in enumerate(LEVELS):
        step_x = x + index * (step_width + SCALE_STEP_GAP)
        if step_level == level:
            display.set_pen(pen_named(pens, "verdict_" + step_level))
            display.rectangle(step_x, y + 16, step_width, 8)
            draw_icon(display, "paw", step_x + (step_width - PAW_SIZE) // 2, y, 2)
        else:
            display.set_pen(pens.line_strong)
            display.rectangle(step_x, y + 18, step_width, 4)


def draw_verdict_card(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    level: "str | None",
    reason: str,
    advice: "str | None" = None,
):
    """Whether the air is all right: a cat, a word, the reading that decided it, what to do, and the scale. With no
    level, a sleeping cat and `Waiting`."""
    x, y, width, height = rect
    if level is None:
        display.set_pen(pens.surface_tile)
        rounded_rectangle(display, x, y, width, height, RADIUS_LG)
        mood_pen = pens.ink_muted
        cat_name = "cat-asleep"
        word = "Waiting"
    else:
        display.set_pen(pen_named(pens, "verdict_" + level + "_wash"))
        rounded_rectangle(display, x, y, width, height, RADIUS_LG)
        mood_pen = pen_named(pens, "verdict_" + level)
        cat_name = "cat-" + level
        word = VERDICT_WORDS[level]
    display.set_pen(mood_pen)
    cat_width, cat_height = icon_size(cat_name, CARD_CAT_SCALE)
    draw_icon(display, cat_name, x + 20, y + (height - cat_height) // 2, CARD_CAT_SCALE)
    text_x = x + 20 + cat_width + 20
    display.text(word, text_x, y + 12, NO_WRAP_WIDTH, TITLE_SCALE)
    if level is not None:
        draw_verdict_scale(display, pens, x + width - 20 - CARD_SCALE_WIDTH, y + 15, CARD_SCALE_WIDTH, level)
    display.set_pen(pens.ink)
    display.text(reason, text_x, y + 50, NO_WRAP_WIDTH, BODY_SCALE)
    if advice:
        display.set_pen(pens.ink_muted)
        display.set_font(PROSE_FONT)
        display.text(advice, text_x, y + 66, NO_WRAP_WIDTH, PROSE_SCALE)
        display.set_font(FONT)


def draw_settling_meter(
    display: "PicoGraphics", pens: "Pens", x: int, y: int, width: int, seconds_left: int, seconds_total: int
):
    """A countdown for a reading that is not ready yet, with a paw walking along a track. 36 px tall."""
    display.set_pen(pens.ink_muted)
    display.text(f"settling, {seconds_left} s left", x, y, NO_WRAP_WIDTH, BODY_SCALE)
    track_y = y + 22
    elapsed = max(0, min(seconds_total, seconds_total - seconds_left))
    done = (width - PAW_SIZE) * elapsed // seconds_total
    display.set_pen(pens.line)
    display.rectangle(x, track_y + 5, width, 4)
    display.set_pen(pens.ink_muted)
    display.rectangle(x, track_y + 5, done, 4)
    draw_icon(display, "paw", x + done, track_y, 2)


def _tile_label(display: "PicoGraphics", x: int, y: int, label: str):
    display.text(label, x + TILE_PADDING + ICON_SIZE + 8, y + TILE_PADDING + 13 - 7, NO_WRAP_WIDTH, BODY_SCALE)


def draw_metric_tile(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    quantity: str,
    label: str,
    value: str,
    unit: str,
    trend: "str | None" = None,
    change: "str | None" = None,
    stale: bool = False,
    settling: "tuple[int, int] | None" = None,
    pressed: bool = False,
):
    """One quantity at a glance: icon, name, value, unit, and which way it is heading. `value` is `--` for a missing
    sensor. `settling` is (seconds left, seconds in all), which replaces the value with a settling meter."""
    x, y, width, height = rect
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pen_named(pens, "series_" + quantity))
    draw_icon(display, quantity, x + TILE_PADDING, y + TILE_PADDING, 2)
    display.set_pen(pens.ink_muted)
    _tile_label(display, x, y, label)
    if trend:
        draw_icon(display, "trend-" + trend, x + width - TILE_PADDING - PAW_SIZE, y + 18, 2)
    if change:
        change_x = x + width - TILE_PADDING - PAW_SIZE - 6 - display.measure_text(change, BODY_SCALE)
        display.text(change, change_x, y + TILE_PADDING + 13 - 7, NO_WRAP_WIDTH, BODY_SCALE)
    if settling is not None:
        seconds_left, seconds_total = settling
        meter_y = y + height - TILE_PADDING - 36
        draw_settling_meter(
            display, pens, x + TILE_PADDING, meter_y, width - 2 * TILE_PADDING, seconds_left, seconds_total
        )
        return
    value_y = y + height - TILE_PADDING - CAPITAL_ROWS * NUMERAL_SCALE
    display.set_pen(pens.ink_muted if stale or value == "--" else pens.ink)
    display.text(value, x + TILE_PADDING, value_y, NO_WRAP_WIDTH, NUMERAL_SCALE)
    unit_x = x + TILE_PADDING + display.measure_text(value, NUMERAL_SCALE) + 8
    display.set_pen(pens.ink_muted)
    unit_y = value_y + CAPITAL_ROWS * NUMERAL_SCALE - CAPITAL_ROWS * BODY_SCALE
    display.text(unit, unit_x, unit_y, NO_WRAP_WIDTH, BODY_SCALE)


LIGHT_STATE_WORDS = {"dark": "dark", "bright": "bright", "coloured": "coloured", "missing": "", "unmeasured": ""}


def draw_light_tile(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    state: str,
    kelvin: "float | None" = None,
    word: str = "",
    colour: "tuple[int, int, int] | None" = None,
    pressed: bool = False,
):
    """The room's light on a well that stays dark in both themes: its colour temperature in its own colour. `state` is
    `reading`, `dark`, `bright`, `coloured`, `missing`, or `unmeasured` without a matrix for the temperature.
    """
    x, y, width, height = rect
    display.set_pen(pens.spectrum_pressed if pressed else pens.spectrum_well)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    light_pen = pens.spectrum_ink_faint
    if state == "reading" and kelvin is not None:
        light_pen = display.create_pen(*cct_colour(kelvin))
    elif state == "coloured" and colour is not None:
        light_pen = display.create_pen(*colour)
    display.set_pen(light_pen)
    draw_icon(display, "light", x + TILE_PADDING, y + TILE_PADDING, 2)
    display.set_pen(pens.spectrum_ink_muted)
    _tile_label(display, x, y, "Light")
    shown_word = word if state == "reading" else LIGHT_STATE_WORDS.get(state, "")
    if shown_word:
        word_x = x + width - TILE_PADDING - display.measure_text(shown_word, BODY_SCALE)
        display.text(shown_word, word_x, y + TILE_PADDING + 13 - 7, NO_WRAP_WIDTH, BODY_SCALE)
    value = "--"
    if state == "reading" and kelvin is not None:
        value = str(round(kelvin / 100) * 100)
    value_y = y + height - TILE_PADDING - CAPITAL_ROWS * NUMERAL_SCALE
    display.set_pen(light_pen if value != "--" else pens.spectrum_ink_faint)
    display.text(value, x + TILE_PADDING, value_y, NO_WRAP_WIDTH, NUMERAL_SCALE)
    unit_x = x + TILE_PADDING + display.measure_text(value, NUMERAL_SCALE) + 8
    display.set_pen(pens.spectrum_ink_muted)
    unit_y = value_y + CAPITAL_ROWS * NUMERAL_SCALE - CAPITAL_ROWS * BODY_SCALE
    display.text("K", unit_x, unit_y, NO_WRAP_WIDTH, BODY_SCALE)


def draw_verdict_tile(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    quantity: str,
    label: str,
    reading: str,
    level: "str | None",
    advice: "str | None" = None,
    pressed: bool = False,
):
    """One reading's own verdict: what it reads, its level, what to do at stale or worse, and the scale."""
    x, y, width, height = rect
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pen_named(pens, "series_" + quantity))
    draw_icon(display, quantity, x + TILE_PADDING, y + TILE_PADDING, 2)
    display.set_pen(pens.ink_muted)
    _tile_label(display, x, y, label)
    word = VERDICT_WORDS[level] if level else "--"
    display.set_pen(pens.ink if level else pens.ink_muted)
    word_x = x + width - TILE_PADDING - display.measure_text(word, HEADING_SCALE)
    display.text(word, word_x, y + TILE_PADDING + 13 - 11, NO_WRAP_WIDTH, HEADING_SCALE)
    display.set_pen(pens.ink)
    display.text(reading, x + TILE_PADDING, y + 46, NO_WRAP_WIDTH, HEADING_SCALE)
    if advice:
        display.set_font(PROSE_FONT)
        display.text(advice, x + TILE_PADDING, y + 70, width - 2 * TILE_PADDING, PROSE_SCALE)
        display.set_font(FONT)
    draw_verdict_scale(display, pens, x + TILE_PADDING, y + height - TILE_PADDING - 24, width - 2 * TILE_PADDING, level)


def draw_short_verdict_tile(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    quantity: str,
    label: str,
    reading: str,
    level: "str | None",
    pressed: bool = False,
):
    """A verdict tile at a metric tile's height, for a page of six: the reading, its level and the scale, with no room
    for the advice. The level's word is at body size, because `Pressure` and a heading-size word would meet."""
    x, y, width, height = rect
    display.set_pen(pens.surface_pressed if pressed else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pen_named(pens, "series_" + quantity))
    draw_icon(display, quantity, x + TILE_PADDING, y + SHORT_TILE_PADDING, 2)
    display.set_pen(pens.ink_muted)
    text_y = y + SHORT_TILE_PADDING + 13 - 7
    display.text(label, x + TILE_PADDING + ICON_SIZE + 8, text_y, NO_WRAP_WIDTH, BODY_SCALE)
    word = VERDICT_WORDS[level] if level else "--"
    display.set_pen(pens.ink if level else pens.ink_muted)
    word_x = x + width - TILE_PADDING - display.measure_text(word, BODY_SCALE)
    display.text(word, word_x, text_y, NO_WRAP_WIDTH, BODY_SCALE)
    display.set_pen(pens.ink)
    display.text(reading, x + TILE_PADDING, y + 36, NO_WRAP_WIDTH, HEADING_SCALE)
    scale_y = y + height - SHORT_TILE_PADDING - 24
    draw_verdict_scale(display, pens, x + TILE_PADDING, scale_y, width - 2 * TILE_PADDING, level)


def draw_segmented_control(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    labels: "tuple[str, ...]",
    selected: int,
    pressed: "int | None" = None,
):
    """One choice of two to four: the chosen segment a lime fill, the track `surface-tile`."""
    x, y, width, height = rect
    display.set_pen(pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    segment_width = width // len(labels)
    for index, label in enumerate(labels):
        segment_x = x + index * segment_width
        if index in (selected, pressed):
            display.set_pen(pens.lime if index == selected else pens.surface_pressed)
            rounded_rectangle(display, segment_x + 4, y + 4, segment_width - 8, height - 8, RADIUS_SM)
        display.set_pen(pens.on_lime if index == selected else pens.ink_muted)
        label_x = segment_x + (segment_width - display.measure_text(label, BODY_SCALE)) // 2
        display.text(label, label_x, y + height // 2 - 7, NO_WRAP_WIDTH, BODY_SCALE)


def draw_quantity_picker(
    display: "PicoGraphics",
    pens: "Pens",
    rects: "list[tuple[int, int, int, int]]",
    quantities: "tuple[str, ...]",
    selected: int,
    available: "tuple[bool, ...]",
    pressed: "int | None" = None,
):
    """A row of chips, one per quantity, the chosen one framed in `lime-ink`. A quantity with no sensor keeps its chip,
    with its icon in `ink-faint`."""
    for index, quantity in enumerate(quantities):
        draw_quantity_chip(display, pens, rects[index], quantity, index == selected, available[index], index == pressed)


def draw_quantity_chip(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    quantity: str,
    selected: bool,
    available: bool,
    pressed: bool = False,
):
    x, y, width, height = rect
    fill = pens.surface_pressed if pressed else pens.surface_tile
    if selected:
        display.set_pen(pens.lime_ink)
        rounded_rectangle(display, x, y, width, height, RADIUS_MD)
        display.set_pen(fill)
        inset = STROKE_BOLD
        rounded_rectangle(display, x + inset, y + inset, width - 2 * inset, height - 2 * inset, RADIUS_MD - inset)
    else:
        display.set_pen(fill)
        rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pen_named(pens, "series_" + quantity) if available else pens.ink_faint)
    draw_icon(display, quantity, x + (width - ICON_SIZE) // 2, y + (height - ICON_SIZE) // 2, 2)


def draw_history_chart(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    quantity: str,
    samples: "list[float | None]",
    minimum: float,
    maximum: float,
    gridlines: "tuple[float, ...]",
    gridline_texts: "tuple[str, ...]",
    start_label: str,
    end_label: str,
    message: "str | None" = None,
):
    """One bar per sample, the newest on the right in `ink`. The labels sit under the baseline. With `message`, or no
    samples at all, the bars give way to the message."""
    x, y, width, height = rect
    span = maximum - minimum
    for value, text in zip(gridlines, gridline_texts):
        line_y = y + height - int((value - minimum) * height / span)
        display.set_pen(pens.line)
        display.rectangle(x, line_y, width, STROKE_THIN)
        display.set_pen(pens.ink_faint)
        display.text(text, x, line_y - 16, NO_WRAP_WIDTH, BODY_SCALE)
    count = len(samples)
    has_sample = any(sample is not None for sample in samples)
    if message is None and has_sample:
        bar_width = (width - (count - 1)) // count
        left = x + width - (count * bar_width + count - 1)
        series_pen = pen_named(pens, "series_" + quantity)
        for index, sample in enumerate(samples):
            if sample is None:
                continue
            clamped = min(max(sample, minimum), maximum)
            bar_height = max(2, int((clamped - minimum) * height / span))
            display.set_pen(pens.ink if index == count - 1 else series_pen)
            display.rectangle(left + index * (bar_width + 1), y + height - bar_height, bar_width, bar_height)
    else:
        text = message or "No readings yet"
        display.set_pen(pens.ink_muted)
        display.set_font(PROSE_FONT)
        text_x = x + (width - display.measure_text(text, PROSE_SCALE)) // 2
        display.text(text, text_x, y + (height - 16) // 2, NO_WRAP_WIDTH, PROSE_SCALE)
        display.set_font(FONT)
    display.set_pen(pens.line_strong)
    display.rectangle(x, y + height, width, STROKE_THIN)
    display.set_pen(pens.ink_faint)
    display.text(start_label, x, y + height + CHART_LABEL_GAP, NO_WRAP_WIDTH, BODY_SCALE)
    end_x = x + width - display.measure_text(end_label, BODY_SCALE)
    display.text(end_label, end_x, y + height + CHART_LABEL_GAP, NO_WRAP_WIDTH, BODY_SCALE)


def _spectrum_bar_x(left: int, index: int) -> int:
    extra = SPECTRUM_INFRARED_GAP - SPECTRUM_BAR_GAP if index == len(BANDS) - 1 else 0
    return left + index * (SPECTRUM_BAR_WIDTH + SPECTRUM_BAR_GAP) + extra


def draw_spectrum_chart(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    irradiance: "dict[str, float] | None",
    message: "str | None" = None,
):
    """A bar per AS7343 band, each in its own light's colour, scaled to the brightest visible band, with the blue
    bands bracketed. Draws on `spectrum-well`, which the caller fills."""
    x, y, width, height = rect
    band_count = len(BANDS)
    chart_width = band_count * SPECTRUM_BAR_WIDTH + (band_count - 2) * SPECTRUM_BAR_GAP + SPECTRUM_INFRARED_GAP
    left = x + (width - chart_width) // 2
    blue_label_top = y + height - 12
    bracket_y = blue_label_top - 10
    label_rows = (bracket_y - 36, bracket_y - 20)
    baseline_y = label_rows[0] - 8
    bars_height = baseline_y - y
    density = None
    if irradiance is not None and message is None and all(name in irradiance for name, _, _ in BANDS):
        density = spectral_density(irradiance)
    brightest = 0.0
    if density is not None:
        brightest = max(density[name] for name, _, _ in BANDS[:-1])
    for index, (name, peak, _) in enumerate(BANDS):
        band_x = _spectrum_bar_x(left, index)
        if density is not None and brightest > 0:
            share = density[name] / brightest
            bar_height = max(2, round(min(1.0, share) * bars_height))
            top = baseline_y - bar_height
            display.set_pen(pen_named(pens, f"band_{peak}"))
            if index == band_count - 1:
                display.rectangle(band_x, top, 2, bar_height)
                display.rectangle(band_x + SPECTRUM_BAR_WIDTH - 2, top, 2, bar_height)
                if share > 1:
                    draw_icon(display, "trend-up", band_x + 5, top + 4, 2)
                else:
                    display.rectangle(band_x, top, SPECTRUM_BAR_WIDTH, 2)
            else:
                display.rectangle(band_x, top, SPECTRUM_BAR_WIDTH, bar_height)
                display.set_pen(pens.spectrum_ink)
                display.rectangle(band_x, top, SPECTRUM_BAR_WIDTH, 2)
        display.set_pen(pens.spectrum_ink_muted)
        label = str(peak)
        label_x = band_x + (SPECTRUM_BAR_WIDTH - display.measure_text(label, BODY_SCALE)) // 2
        display.text(label, label_x, label_rows[index % 2], NO_WRAP_WIDTH, BODY_SCALE)
    display.set_pen(pens.spectrum_ink_muted)
    display.rectangle(left, baseline_y, chart_width, 2)
    if density is None or brightest <= 0:
        text = message or "No light to read"
        display.set_font(PROSE_FONT)
        text_x = left + (chart_width - display.measure_text(text, PROSE_SCALE)) // 2
        display.text(text, text_x, y + (bars_height - 16) // 2, NO_WRAP_WIDTH, PROSE_SCALE)
        display.set_font(FONT)
    blue_indices = [index for index, (name, _, _) in enumerate(BANDS) if name in BLUE_CHANNELS]
    bracket_left = _spectrum_bar_x(left, blue_indices[0])
    bracket_right = _spectrum_bar_x(left, blue_indices[-1]) + SPECTRUM_BAR_WIDTH
    display.rectangle(bracket_left, bracket_y, bracket_right - bracket_left, 2)
    display.rectangle(bracket_left, bracket_y - 6, 2, 6)
    display.rectangle(bracket_right - 2, bracket_y - 6, 2, 6)
    label_x = bracket_left + (bracket_right - bracket_left - display.measure_text("Blue", BODY_SCALE)) // 2
    display.text("Blue", label_x, blue_label_top, NO_WRAP_WIDTH, BODY_SCALE)


def count_prose_lines(display: "PicoGraphics", text: str, wrap_width: int) -> int:
    """How many lines `text` takes in `prose` wrapped at `wrap_width`, the way PicoGraphics wraps it. Set the prose
    font first."""
    lines = 1
    offset = 0
    space = display.measure_text(" ", PROSE_SCALE) + PROSE_SCALE
    for word in text.split(" "):
        word_width = display.measure_text(word, PROSE_SCALE) + PROSE_SCALE
        if offset != 0 and offset + word_width > wrap_width:
            lines += 1
            offset = 0
        offset += word_width + space
    return lines


def draw_notice(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    text: str,
    warn: bool,
    icon: str,
    icon_pen: "int | None" = None,
):
    """A sentence or two in `prose` beside an icon: on `warn-wash` for a warning, or `surface-tile` for news. The
    text centres in the rectangle's height."""
    x, y, width, height = rect
    display.set_pen(pens.warn_wash if warn else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    icon_width, icon_height = icon_size(icon, 2)
    display.set_pen(pens.warn_ink if warn else (pens.ink_muted if icon_pen is None else icon_pen))
    draw_icon(display, icon, x + 16, y + (height - icon_height) // 2, 2)
    text_x = x + 16 + icon_width + 12
    wrap_width = x + width - 16 - text_x
    display.set_font(PROSE_FONT)
    line_count = count_prose_lines(display, text, wrap_width)
    display.set_pen(pens.ink)
    display.text(text, text_x, y + (height - (line_count * PROSE_PITCH - 2)) // 2, wrap_width, PROSE_SCALE)
    display.set_font(FONT)


def draw_tile_notice(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    label: str,
    text: str,
    warn: bool,
    icon: str,
    icon_pen: "int | None" = None,
):
    """A notice the size of a tile: an icon and a short label along the top, as on a reading's tile, and one short line
    of `prose` below. On `warn-wash` for a warning, or `surface-tile` for news. The line wraps to the tile's width."""
    x, y, width, height = rect
    display.set_pen(pens.warn_wash if warn else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    icon_width, icon_height = icon_size(icon, 2)
    display.set_pen(pens.warn_ink if warn else (pens.ink_muted if icon_pen is None else icon_pen))
    draw_icon(display, icon, x + TILE_PADDING, y + TILE_PADDING + (ICON_SIZE - icon_height) // 2, 2)
    display.set_pen(pens.ink)
    label_x = x + TILE_PADDING + icon_width + 8
    display.text(label, label_x, y + TILE_PADDING + 13 - 7, NO_WRAP_WIDTH, BODY_SCALE)
    display.set_font(PROSE_FONT)
    display.text(text, x + TILE_PADDING, y + TILE_PADDING + ICON_SIZE + 10, width - 2 * TILE_PADDING, PROSE_SCALE)
    display.set_font(FONT)


STATUS_PENS = {
    "ok": ("ok", "on_ok"),
    "fail": ("fail", "on_fail"),
    "pending": ("pending", "on_pending"),
    "warn": ("warn", "on_warn"),
}


def badge_width(display: "PicoGraphics", labels: "tuple[str, ...]") -> int:
    """The width that fits the widest of `labels`, so that badges line up in a column."""
    return max(display.measure_text(label, BODY_SCALE) for label in labels) + 2 * BADGE_PADDING


def draw_status_badge(display: "PicoGraphics", pens: "Pens", x: int, y: int, label: str, status: str, width: int):
    """A fixed-width badge whose word and fill both say the state: `ok`, `fail`, `pending` or `warn`."""
    fill_name, text_name = STATUS_PENS[status]
    display.set_pen(pen_named(pens, fill_name))
    rounded_rectangle(display, x, y, width, BADGE_HEIGHT, RADIUS_SM)
    display.set_pen(pen_named(pens, text_name))
    label_x = x + (width - display.measure_text(label, BODY_SCALE)) // 2
    display.text(label, label_x, y + (BADGE_HEIGHT - BODY_SCALE * CAPITAL_ROWS) // 2, NO_WRAP_WIDTH, BODY_SCALE)


def draw_button(display: "PicoGraphics", pens: "Pens", rect: "tuple[int, int, int, int]", label: str, primary: bool):
    """A labelled action. A primary button is the lime one, the thing that its screen is for."""
    x, y, width, height = rect
    display.set_pen(pens.lime if primary else pens.surface_tile)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    display.set_pen(pens.on_lime if primary else pens.ink)
    label_x = x + (width - display.measure_text(label, BODY_SCALE)) // 2
    display.text(label, label_x, capitals_top(y + height // 2, BODY_SCALE), NO_WRAP_WIDTH, BODY_SCALE)


def draw_numeral(
    display: "PicoGraphics", pens: "Pens", rect: "tuple[int, int, int, int]", value: str, unit: str, value_pen: int
):
    """A large number and its unit on `surface`, centred on the height of `rect`, with the bottoms of their capitals
    level."""
    x, y, width, height = rect
    display.set_clip(x, y, width, height)
    display.set_pen(pens.surface)
    display.rectangle(x, y, width, height)
    value_y = capitals_top(y + height // 2, NUMERAL_SCALE)
    display.set_pen(value_pen)
    display.text(value, x, value_y, NO_WRAP_WIDTH, NUMERAL_SCALE)
    display.set_pen(pens.ink_muted)
    unit_x = x + display.measure_text(value, NUMERAL_SCALE) + 8
    unit_y = value_y + CAPITAL_ROWS * NUMERAL_SCALE - CAPITAL_ROWS * BODY_SCALE
    display.text(unit, unit_x, unit_y, NO_WRAP_WIDTH, BODY_SCALE)
    display.remove_clip()


def draw_readout_panel(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    name_x: int,
    value_x: int,
    name: str,
    lines: "list[str]",
    name_pen: int,
    lines_pen: int,
    padding: int,
):
    """One row of the engineering screen on its own `surface-well` panel, clipped to it."""
    x, y, width, height = rect
    display.set_clip(x, y, width, height)
    display.set_pen(pens.surface_well)
    display.rectangle(x, y, width, height)
    text_offset = (LINE_PITCH - BODY_SCALE * CAPITAL_ROWS) // 2
    display.set_pen(name_pen)
    display.text(name, name_x, y + padding + text_offset, NO_WRAP_WIDTH, BODY_SCALE)
    display.set_pen(lines_pen)
    for line_index, line in enumerate(lines):
        display.text(line, value_x, y + padding + line_index * LINE_PITCH + text_offset, NO_WRAP_WIDTH, BODY_SCALE)
    display.remove_clip()


def draw_info_row(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    label_x: int,
    value_x: int,
    label: str,
    value: str,
    value_pen: int,
    heading: bool,
):
    """One row of an engineering tab, an opaque strip clipped to `rect`: a heading in `lime-ink` on `surface`, or a
    label in `ink-muted` and its value in `value_pen` on `surface-well`. The value starts at `value_x`."""
    x, y, width, height = rect
    display.set_clip(x, y, width, height)
    display.set_pen(pens.surface if heading else pens.surface_well)
    display.rectangle(x, y, width, height)
    text_y = y + (height - BODY_SCALE * CAPITAL_ROWS) // 2
    if heading:
        display.set_pen(pens.lime_ink)
        display.text(label, label_x, text_y, NO_WRAP_WIDTH, BODY_SCALE)
    else:
        if label:
            display.set_pen(pens.ink_muted)
            display.text(label, label_x, text_y, NO_WRAP_WIDTH, BODY_SCALE)
        display.set_pen(value_pen)
        display.text(value, value_x, text_y, NO_WRAP_WIDTH, BODY_SCALE)
    display.remove_clip()


def draw_log_rows(
    display: "PicoGraphics",
    pens: "Pens",
    rect: "tuple[int, int, int, int]",
    text_x: int,
    rows: "list[str]",
    pitch: int,
):
    """The engineering screen's log on one opaque `surface-well` panel: each row in `ink`, in the prose font, which
    has lower case, `pitch` apart from the top."""
    x, y, width, height = rect
    display.set_clip(x, y, width, height)
    display.set_pen(pens.surface_well)
    display.rectangle(x, y, width, height)
    display.set_font(PROSE_FONT)
    display.set_pen(pens.ink)
    for index, row in enumerate(rows):
        display.text(row, text_x, y + 2 + index * pitch, NO_WRAP_WIDTH, PROSE_SCALE)
    display.set_font(FONT)
    display.remove_clip()
