"""The four pages as regions: each an opaque rectangle with the view it shows, drawn by one component.

`page_regions()` works out every region of the page on show, from the conditions, the history, the verdicts and the
navigator. `draw_region()` draws one. The screen draws a whole page by drawing each region in turn, and keeps a page up
to date by drawing again only the regions whose `key` changed, sending each to the panel with `partial_update()`.

A region that a tap can land on carries the targets of `miasma.navigation.target_at()` that lie inside it, so the
screen can draw it pressed while a finger is on it.

Nothing here imports the firmware's `presto` or `pngdec`, so a smoke test draws every page on a fake display.
"""

from micropython import const

from miasma.components import (
    NO_WRAP_WIDTH,
    draw_history_chart,
    draw_light_tile,
    draw_metric_tile,
    draw_notice,
    draw_paw_dots,
    draw_quantity_chip,
    draw_screen_header,
    draw_segmented_control,
    draw_short_verdict_tile,
    draw_spectrum_chart,
    draw_tile_notice,
    draw_verdict_card,
    draw_verdict_tile,
    pen_named,
)
from miasma.draw import rounded_rectangle
from miasma.layout import (
    CARD,
    CHIPS_TOP,
    CONTENT_WIDTH,
    HEADER_CENTRE_Y,
    HEADER_HEIGHT,
    HISTORY_QUANTITIES,
    HISTORY_RANGE_CONTROL,
    HOME_TILES,
    MARGIN,
    NOTICE,
    PAGE_COUNT,
    SCREEN,
    TILES_TOP,
    VERDICT_TILE_HEIGHT,
    history_chip_rect,
    home_light_tile_rect,
    home_tile_rect,
    verdict_tile_rect,
)
from miasma.navigation import (
    DAY,
    HISTORY,
    HOME,
    LIGHT,
    OPENS_HISTORY,
    OPENS_PAGE,
    PICKS_QUANTITY,
    PICKS_RANGE,
    RANGES,
    VERDICTS,
)
from miasma.theme import BODY_SCALE, DISPLAY_SCALE, HEADING_SCALE, NUMERAL_SCALE, RADIUS_MD
from miasma.verdicts import CardView, LightWellView, ReadingVerdict, card_view, light_card, light_well, reading_verdicts
from miasma.views import (
    LABELS,
    HeaderView,
    HistoryView,
    LightTileView,
    NoticeView,
    TileView,
    history_view,
    home_header,
    home_notice,
    light_tile,
    metric_tile,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

    from miasma.monitor import Monitor
    from miasma.navigation import Navigator
    from miasma.theme import Pens

HEADER_RECT = (0, 0, SCREEN, HEADER_HEIGHT)
HISTORY_VALUE_RECT = (MARGIN, 64, CONTENT_WIDTH, 78)
HISTORY_VALUE_TOP = const(76)
HISTORY_SUMMARY_TOP = const(124)
HISTORY_CHART_AREA = (MARGIN, 142, CONTENT_WIDTH, CHIPS_TOP - 142 - 12)
HISTORY_CHART_RECT = (MARGIN, 164, CONTENT_WIDTH, 186)
LIGHT_WELL_RECT = (MARGIN, TILES_TOP, CONTENT_WIDTH, SCREEN - MARGIN - TILES_TOP)
LIGHT_WELL_PADDING = const(16)
RANGE_LABELS = ("1 h", "24 h")

HEADER = "header"
CARD_KIND = "card"
NOTICE_KIND = "notice"
TILE = "tile"
LIGHT_TILE = "light tile"
VERDICT_TILE = "verdict tile"
HISTORY_VALUE = "history value"
HISTORY_CHART = "history chart"
CHIP = "chip"
RANGE = "range"
LIGHT_WELL = "light well"


class Region:
    """One opaque rectangle of a page. `view` is what it draws, and `key` what the screen compares to decide whether to
    draw it again, which defaults to the view. `targets` are what a tap inside it lands on."""

    def __init__(
        self,
        kind: str,
        rect: "tuple[int, int, int, int]",
        view: object,
        key: object = None,
        targets: "tuple[tuple[str, object], ...]" = (),
    ):
        self.kind = kind
        self.rect = rect
        self.view = view
        self.key = view if key is None else key
        self.targets = targets


class PageHeaderView(HeaderView):
    """A page's header: its title and aside, an optional quantity icon, and which page dot is the paw."""

    def __init__(self, title: str, aside: "str | None", icon: "str | None", page: int):
        super().__init__(title, aside)
        self.icon = icon
        self.page = page


class ChipView:
    def __init__(self, quantity: str, selected: bool, available: bool):
        self.quantity = quantity
        self.selected = selected
        self.available = available

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and self.__dict__ == other.__dict__


def page_regions(page: int, navigator: "Navigator", monitor: "Monitor") -> "list[Region]":
    """Every region of `page`, in drawing order, as the conditions stand now."""
    conditions = monitor.conditions
    history = monitor.history
    now_s = monitor.now_s()
    if page == HOME:
        header = home_header(monitor.clock_set, now_s)
        regions = [Region(HEADER, HEADER_RECT, PageHeaderView(header.title, header.aside, None, HOME))]
        verdicts = reading_verdicts(
            conditions, history, now_s, monitor.clock_set, monitor.verdict_memory, monitor.bands
        )
        regions.append(Region(CARD_KIND, CARD, card_view(verdicts, monitor.bands), targets=((OPENS_PAGE, VERDICTS),)))
        notice = home_notice(conditions, now_s)
        for quantity, column, row in HOME_TILES:
            view = metric_tile(quantity, conditions, history, now_s)
            regions.append(Region(TILE, home_tile_rect(column, row), view, targets=((OPENS_HISTORY, quantity),)))
        # The notice and the light tile share one region, so the notice comes and goes by redrawing that tile alone.
        if notice is None:
            regions.append(
                Region(LIGHT_TILE, home_light_tile_rect(), light_tile(conditions), targets=((OPENS_PAGE, LIGHT),))
            )
        else:
            regions.append(Region(LIGHT_TILE, NOTICE, notice))
        return regions
    if page == VERDICTS:
        regions = [Region(HEADER, HEADER_RECT, PageHeaderView("Verdicts", "worst decides", None, VERDICTS))]
        verdicts = reading_verdicts(
            conditions, history, now_s, monitor.clock_set, monitor.verdict_memory, monitor.bands
        )
        regions.append(Region(CARD_KIND, CARD, card_view(verdicts, monitor.bands)))
        for index, verdict in enumerate(verdicts):
            quantity = verdict.quantity
            target = (OPENS_PAGE, LIGHT) if quantity == "light" else (OPENS_HISTORY, quantity)
            regions.append(Region(VERDICT_TILE, verdict_tile_rect(index, len(verdicts)), verdict, targets=(target,)))
        return regions
    if page == HISTORY:
        quantity = navigator.history_quantity
        regions = [Region(HEADER, HEADER_RECT, PageHeaderView(LABELS[quantity], None, quantity, HISTORY))]
        range_index = RANGES.index(navigator.history_range)
        regions.append(
            Region(
                RANGE,
                HISTORY_RANGE_CONTROL,
                range_index,
                targets=tuple((PICKS_RANGE, range_name) for range_name in RANGES),
            )
        )
        view = history_view(quantity, navigator.history_range, conditions, history, now_s)
        regions.append(Region(HISTORY_VALUE, HISTORY_VALUE_RECT, view, key=(view.value, view.unit, view.summary)))
        chart_key = (view.samples, view.minimum, view.maximum, navigator.history_range == DAY)
        regions.append(Region(HISTORY_CHART, HISTORY_CHART_AREA, view, key=chart_key))
        for index, chip_quantity in enumerate(HISTORY_QUANTITIES):
            available = conditions.latest(chip_quantity) is not None or any(
                sample is not None for sample in history.hour_samples(chip_quantity, now_s)
            )
            regions.append(
                Region(
                    CHIP,
                    history_chip_rect(index),
                    ChipView(chip_quantity, chip_quantity == quantity, available),
                    targets=((PICKS_QUANTITY, chip_quantity),),
                )
            )
        return regions
    regions = [Region(HEADER, HEADER_RECT, PageHeaderView("Light", None, "light", LIGHT))]
    card = light_card(conditions, now_s, monitor.clock_set, monitor.verdict_memory, monitor.bands)
    regions.append(Region(NOTICE_KIND if isinstance(card, NoticeView) else CARD_KIND, CARD, card))
    regions.append(Region(LIGHT_WELL, LIGHT_WELL_RECT, light_well(conditions)))
    return regions


def structure(regions: "list[Region]") -> "list[tuple[str, tuple[int, int, int, int]]]":
    """The kinds and rectangles of some regions: when this changes, the page must be drawn again in full."""
    return [(region.kind, region.rect) for region in regions]


def region_for_target(regions: "list[Region]", target: "tuple[str, object]") -> "Region | None":
    for region in regions:
        if target in region.targets:
            return region
    return None


def draw_region(
    display: "PicoGraphics", pens: "Pens", region: Region, pressed_target: "tuple[str, object] | None" = None
):
    """Draw one region over whatever was there. Raises ValueError for a region whose kind and view do not match, which
    is a bug in `page_regions()`."""
    kind = region.kind
    view = region.view
    rect = region.rect
    pressed = pressed_target is not None and pressed_target in region.targets
    if kind == HEADER and isinstance(view, PageHeaderView):
        _draw_header(display, pens, view)
        return
    _fill_surface(display, pens, rect)
    if kind == CARD_KIND and isinstance(view, CardView):
        draw_verdict_card(display, pens, rect, view.level, view.reason, view.advice)
    elif kind == NOTICE_KIND and isinstance(view, NoticeView):
        icon_pen = pens.series_lightning if view.icon == "lightning" else None
        draw_notice(display, pens, rect, view.text, view.warn, view.icon, icon_pen)
    elif kind == TILE and isinstance(view, TileView):
        draw_metric_tile(
            display,
            pens,
            rect,
            view.quantity,
            view.label,
            view.value,
            view.unit,
            view.trend,
            view.change,
            view.stale,
            view.settling,
            pressed,
        )
    elif kind == LIGHT_TILE and isinstance(view, NoticeView):
        icon_pen = pens.series_lightning if view.icon == "lightning" else None
        draw_tile_notice(display, pens, rect, view.label or "", view.text, view.warn, view.icon, icon_pen)
    elif kind == LIGHT_TILE and isinstance(view, LightTileView):
        draw_light_tile(display, pens, rect, view.state, view.kelvin, view.word, view.colour, pressed)
    elif kind == VERDICT_TILE and isinstance(view, ReadingVerdict):
        if rect[3] < VERDICT_TILE_HEIGHT:
            draw_short_verdict_tile(display, pens, rect, view.quantity, view.label, view.reading, view.level, pressed)
        else:
            draw_verdict_tile(
                display, pens, rect, view.quantity, view.label, view.reading, view.level, view.advice, pressed
            )
    elif kind == RANGE and isinstance(view, int):
        pressed_index = None
        if pressed_target is not None and pressed_target[0] == PICKS_RANGE and pressed_target[1] in RANGES:
            pressed_index = RANGES.index(str(pressed_target[1]))
        draw_segmented_control(display, pens, rect, RANGE_LABELS, view, pressed_index)
    elif kind == HISTORY_VALUE and isinstance(view, HistoryView):
        _draw_history_value(display, pens, view)
    elif kind == HISTORY_CHART and isinstance(view, HistoryView):
        draw_history_chart(
            display,
            pens,
            HISTORY_CHART_RECT,
            view.quantity,
            list(view.samples),
            view.minimum,
            view.maximum,
            view.gridlines,
            tuple(_gridline_text(value) for value in view.gridlines),
            view.start_label,
            view.end_label,
        )
    elif kind == CHIP and isinstance(view, ChipView):
        draw_quantity_chip(display, pens, rect, view.quantity, view.selected, view.available, pressed)
    elif kind == LIGHT_WELL and isinstance(view, LightWellView):
        _draw_light_well(display, pens, rect, view)
    else:
        raise ValueError(f"no drawing for a {kind} region holding a {type(view).__name__}")


def _fill_surface(display: "PicoGraphics", pens: "Pens", rect: "tuple[int, int, int, int]"):
    display.set_pen(pens.surface)
    display.rectangle(*rect)


def _draw_header(display: "PicoGraphics", pens: "Pens", view: PageHeaderView):
    _fill_surface(display, pens, HEADER_RECT)
    icon_pen = None if view.icon is None else pen_named(pens, "series_" + view.icon)
    draw_screen_header(display, pens, MARGIN, HEADER_CENTRE_Y, view.title, view.aside, view.icon, icon_pen)
    draw_paw_dots(display, pens, SCREEN - MARGIN, HEADER_CENTRE_Y, PAGE_COUNT, view.page)


def _gridline_text(value: float) -> str:
    return str(round(value))


def _draw_history_value(display: "PicoGraphics", pens: "Pens", view: HistoryView):
    value = view.value
    display.set_pen(pens.ink if value != "--" else pens.ink_muted)
    display.text(value, MARGIN, HISTORY_VALUE_TOP, NO_WRAP_WIDTH, NUMERAL_SCALE)
    display.set_pen(pens.ink_muted)
    unit_x = MARGIN + display.measure_text(value, NUMERAL_SCALE) + 8
    unit_y = HISTORY_VALUE_TOP + 6 * NUMERAL_SCALE - 6 * BODY_SCALE
    display.text(view.unit, unit_x, unit_y, NO_WRAP_WIDTH, BODY_SCALE)
    display.set_pen(pens.ink_faint)
    display.text(view.summary, MARGIN, HISTORY_SUMMARY_TOP, NO_WRAP_WIDTH, BODY_SCALE)


def _draw_light_well(display: "PicoGraphics", pens: "Pens", rect: "tuple[int, int, int, int]", view: LightWellView):
    x, y, width, height = rect
    display.set_pen(pens.spectrum_well)
    rounded_rectangle(display, x, y, width, height, RADIUS_MD)
    value_x = x + LIGHT_WELL_PADDING
    value_y = y + LIGHT_WELL_PADDING
    colour = view.colour
    display.set_pen(pens.spectrum_ink_faint if colour is None else display.create_pen(*colour))
    display.text(view.value, value_x, value_y, NO_WRAP_WIDTH, DISPLAY_SCALE)
    display.set_pen(pens.spectrum_ink_muted)
    unit_x = value_x + display.measure_text(view.value, DISPLAY_SCALE) + 8
    display.text("K", unit_x, value_y + 6 * DISPLAY_SCALE - 6 * HEADING_SCALE, NO_WRAP_WIDTH, HEADING_SCALE)
    if view.word:
        display.set_pen(pens.spectrum_ink)
        word_x = x + width - LIGHT_WELL_PADDING - display.measure_text(view.word, HEADING_SCALE)
        display.text(view.word, word_x, value_y, NO_WRAP_WIDTH, HEADING_SCALE)
    if view.share_text:
        display.set_pen(pens.spectrum_ink_muted)
        share_x = x + width - LIGHT_WELL_PADDING - display.measure_text(view.share_text, BODY_SCALE)
        share_y = value_y + 6 * DISPLAY_SCALE - 6 * BODY_SCALE
        display.text(view.share_text, share_x, share_y, NO_WRAP_WIDTH, BODY_SCALE)
    chart_top = value_y + 6 * DISPLAY_SCALE + 20
    chart_rect = (
        x + LIGHT_WELL_PADDING,
        chart_top,
        width - 2 * LIGHT_WELL_PADDING,
        y + height - LIGHT_WELL_PADDING - chart_top,
    )
    irradiance = None if view.irradiance is None else dict(view.irradiance)
    draw_spectrum_chart(display, pens, chart_rect, irradiance, view.message)
