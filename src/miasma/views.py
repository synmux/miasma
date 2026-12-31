"""What each part of the four pages shows, worked out from the conditions, the history and the clock: text, levels and
numbers, with no display.

Each function returns a small view object. Two views of the same part compare equal when they would draw the same
pixels, so the screen redraws a part only when its view changes. The verdicts live in `miasma.verdicts`.

Home's precision follows the design system's "Content" rules: whole hectopascals for pressure, a tenth of a degree for
temperature, whole numbers for the rest. Pressure's trend compares with three hours ago, as forecasters do, and stays
flat under a change of 0.1 hPa, where the Met Office's "rising slowly" and "falling slowly" begin. The others compare
with the minute fifteen minutes ago, and stay flat inside a dead band a little wider than the sensor's own noise.
"""

from micropython import const

from miasma.light import describe_cct, is_dark, shown_cct
from miasma.local_time import date_text, time_text, uk_local
from miasma.sensors import pmsa003i

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.conditions import Conditions
    from miasma.history import History

LABELS = {
    "pressure": "Pressure",
    "temperature": "Temp",
    "humidity": "Humidity",
    "co2": "CO2",
    "particles": "PM2.5",
    "gas": "Gas",
}
UNITS = {
    "pressure": "hPa",
    "temperature": "\u00b0C",
    "humidity": "%RH",
    "co2": "ppm",
    "particles": "ug/m3",
    "gas": "kohm",
}
# Decimal places on Home and History.
DECIMALS = {"pressure": 0, "temperature": 1, "humidity": 0, "co2": 0, "particles": 0, "gas": 1}

PRESSURE_TREND_QUARTERS = const(12)
PRESSURE_FLAT_BELOW_HPA = 0.1
TREND_MINUTES = const(15)
# Changes over TREND_MINUTES smaller than these read as flat: a little over each sensor's noise and resolution. The
# PMSA003I's noise grows with the reading, so its band is the larger of 3 ug/m3 and PARTICLES_DEAD_BAND_FRACTION of it.
TREND_DEAD_BANDS = {"temperature": 0.3, "humidity": 2.0, "co2": 50.0, "particles": 3.0, "gas": 5.0}
PARTICLES_DEAD_BAND_FRACTION = 0.15

# The interference notice: this many AS3935 disturbers within the window. With the sensor right against the Presto it
# saw about 4.5 a second; away from it, none for hours.
INTERFERENCE_DISTURBERS = const(30)
INTERFERENCE_WINDOW_MS = const(600_000)
# A strike stays on Home's notice this long.
LIGHTNING_NOTICE_MS = const(900_000)
# Home's notice takes the light tile's place for the first NOTICE_SHOW_S seconds of every NOTICE_PERIOD_S, so the light
# tile can still be read the rest of the time. syn asked for 5 s in every 60 s on 2026-12-17.
NOTICE_SHOW_S = const(5)
NOTICE_PERIOD_S = const(60)

# Charts keep a fixed scale per quantity, so the same height always means the same reading. Pressure varies too little
# for one scale to suit every day, so its chart keeps a fixed span of PRESSURE_SPAN_HPA, placed on a 5 hPa grid to hold
# the window, and doubles the span when the window is wider. Gas resistance has no fixed meaning, so its scale runs from
# 0 to the next round number above the window's highest value.
FIXED_CHART_SCALES = {
    "temperature": (10.0, 30.0),
    "humidity": (0.0, 100.0),
    "co2": (400.0, 2000.0),
    "particles": (0.0, 50.0),
}
CHART_GRIDLINES = {
    "temperature": (15.0, 20.0, 25.0),
    "humidity": (40.0, 60.0),
    "co2": (1000.0, 1500.0),
    "particles": (15.0, 35.0),
}
PRESSURE_SPAN_HPA = const(30)
PRESSURE_GRID_HPA = const(5)
GAS_SCALE_STEPS = (10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0, 2000.0, 5000.0)

HOUR_RANGE = "hour"
DAY_RANGE = "day"


class View:
    """A view compares equal to another of the same class with the same fields."""

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and self.__dict__ == other.__dict__

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)


class HeaderView(View):
    def __init__(self, title: str, aside: "str | None"):
        self.title = title
        self.aside = aside


class TileView(View):
    def __init__(
        self,
        quantity: str,
        label: str,
        value: str,
        unit: str,
        trend: "str | None" = None,
        change: "str | None" = None,
        stale: bool = False,
        settling: "tuple[int, int] | None" = None,
    ):
        self.quantity = quantity
        self.label = label
        self.value = value
        self.unit = unit
        self.trend = trend
        self.change = change
        self.stale = stale
        self.settling = settling


class LightTileView(View):
    """Home's light tile. `kelvin` is the temperature as shown, to the nearest 100 K, and `colour` is the light's own
    when it is too far from white to have one."""

    def __init__(
        self,
        state: str,
        kelvin: "int | None" = None,
        word: str = "",
        colour: "tuple[int, int, int] | None" = None,
    ):
        self.state = state
        self.kelvin = kelvin
        self.word = word
        self.colour = colour


class NoticeView(View):
    """A notice: its text, whether it warns, its icon, and, for Home's tile-sized notice, a short label."""

    def __init__(self, text: str, warn: bool, icon: str, label: "str | None" = None):
        self.text = text
        self.warn = warn
        self.icon = icon
        self.label = label


class HistoryView(View):
    def __init__(
        self,
        quantity: str,
        title: str,
        value: str,
        unit: str,
        summary: str,
        samples: "tuple[float | None, ...]",
        minimum: float,
        maximum: float,
        gridlines: "tuple[float, ...]",
        start_label: str,
        end_label: str,
    ):
        self.quantity = quantity
        self.title = title
        self.value = value
        self.unit = unit
        self.summary = summary
        self.samples = samples
        self.minimum = minimum
        self.maximum = maximum
        self.gridlines = gridlines
        self.start_label = start_label
        self.end_label = end_label


def format_value(quantity: str, value: float) -> str:
    """A value at its quantity's precision, as Home and History show it."""
    decimals = DECIMALS[quantity]
    if decimals == 0:
        return str(round(value))
    return f"{value:.{decimals}f}"


def home_header(clock_set: bool, epoch_s: int) -> HeaderView:
    """Home's header: the UK time and the date, or dashes while the clock is not set. A status never goes in the
    header, so the reason, `clock not set`, shows on the engineering screen's DS3231 row."""
    if not clock_set:
        return HeaderView("--:--", None)
    local = uk_local(epoch_s)
    return HeaderView(time_text(local), date_text(local))


def _trend(change: float, flat_below: float) -> str:
    if abs(change) < flat_below:
        return "flat"
    return "up" if change > 0 else "down"


def metric_tile(quantity: str, conditions: "Conditions", history: "History", now_s: int) -> TileView:
    """One of Home's reading tiles: the latest value at Home's precision, its trend, and whether it is stale, missing
    or settling."""
    label = LABELS[quantity]
    unit = UNITS[quantity]
    if quantity == "particles":
        seconds_left = conditions.particles_settling_seconds()
        if seconds_left > 0:
            return TileView(quantity, label, "--", unit, settling=(seconds_left, pmsa003i.WARM_UP_MS // 1000))
    latest = conditions.latest(quantity)
    if latest is None:
        return TileView(quantity, label, "--", unit)
    value = latest.value
    trend = None
    change_text = None
    if quantity == "pressure":
        before = history.quarter_mean(quantity, PRESSURE_TREND_QUARTERS, now_s)
        if before is not None:
            # Adding 0.0 turns a rounded -0.0 into 0.0, which formats as "+0.0".
            change = round(value - before, 1) + 0.0
            change_text = f"{change:+.1f}"
            trend = _trend(change, PRESSURE_FLAT_BELOW_HPA)
    else:
        before = history.minute_mean(quantity, TREND_MINUTES, now_s)
        if before is not None:
            dead_band = TREND_DEAD_BANDS[quantity]
            if quantity == "particles":
                dead_band = max(dead_band, abs(before) * PARTICLES_DEAD_BAND_FRACTION)
            trend = _trend(value - before, dead_band)
    return TileView(quantity, label, format_value(quantity, value), unit, trend, change_text, latest.stale)


def light_tile(conditions: "Conditions") -> LightTileView:
    """The light's tile: missing with no sensor, bright when saturated, dark under about 5 lux, unmeasured without a
    matrix, coloured when the light has no temperature, and otherwise its temperature."""
    reading = conditions.latest_light()
    if reading is None:
        return LightTileView("missing")
    irradiance = reading.irradiance_mw_per_m2
    if reading.saturated or irradiance is None:
        return LightTileView("bright")
    if is_dark(irradiance):
        return LightTileView("dark")
    light = conditions.latest_light_colour()
    if light is None:
        return LightTileView("unmeasured")
    if light.kelvin is None:
        return LightTileView("coloured", colour=light.rgb)
    kelvin = shown_cct(light.kelvin)
    return LightTileView("reading", kelvin, describe_cct(kelvin))


def home_notice(conditions: "Conditions", now_s: int) -> "NoticeView | None":
    """The notice that Home shows in place of the light tile, if any, during the first NOTICE_SHOW_S seconds of each
    minute: interference first, then a recent strike. Its label and its line fit the tile."""
    if now_s % NOTICE_PERIOD_S >= NOTICE_SHOW_S:
        return None
    if conditions.disturbers_within(INTERFERENCE_WINDOW_MS) >= INTERFERENCE_DISTURBERS:
        return NoticeView("Move the sensors away", True, "cat-alert", "Interference")
    strike = conditions.latest_strike()
    strike_age_ms = conditions.latest_strike_age_ms()
    if strike is None or strike_age_ms is None or strike_age_ms > LIGHTNING_NOTICE_MS:
        return None
    if strike.storm_overhead or strike.distance_km == 0:
        return NoticeView("Overhead", False, "lightning", "Lightning")
    if strike.distance_km is None:
        return NoticeView("Too far to place", False, "lightning", "Lightning")
    return NoticeView(f"{strike.distance_km} km away", False, "lightning", "Lightning")


def _round_down(value: float, step: float) -> float:
    return (value // step) * step


def chart_scale(quantity: str, samples: "list[float | None]") -> "tuple[float, float]":
    """The (minimum, maximum) a chart of `quantity` covers, as the module's docstring describes."""
    fixed = FIXED_CHART_SCALES.get(quantity)
    if fixed is not None:
        return fixed
    values = [sample for sample in samples if sample is not None]
    if quantity == "gas":
        highest = max(values) if values else GAS_SCALE_STEPS[0]
        for step in GAS_SCALE_STEPS:
            if highest <= step:
                return 0.0, step
        return 0.0, GAS_SCALE_STEPS[-1]
    if not values:
        return 995.0, 995.0 + PRESSURE_SPAN_HPA
    lowest = min(values)
    highest = max(values)
    span = float(PRESSURE_SPAN_HPA)
    while highest - lowest > span - PRESSURE_GRID_HPA:
        span *= 2
    middle = (lowest + highest) / 2
    minimum = _round_down(middle - span / 2 + PRESSURE_GRID_HPA / 2, PRESSURE_GRID_HPA)
    if minimum > lowest:
        minimum -= PRESSURE_GRID_HPA
    if minimum + span < highest:
        minimum += PRESSURE_GRID_HPA
    return minimum, minimum + span


def chart_gridlines(quantity: str, minimum: float, maximum: float) -> "tuple[float, ...]":
    """Up to three round values to read off a chart."""
    fixed = CHART_GRIDLINES.get(quantity)
    if fixed is not None:
        return fixed
    if quantity == "gas":
        return (maximum / 2,)
    step = 10.0 if maximum - minimum <= PRESSURE_SPAN_HPA else 20.0
    first = _round_down(minimum, step) + step
    gridlines = []
    value = first
    while value < maximum and len(gridlines) < 3:
        gridlines.append(value)
        value += step
    return tuple(gridlines)


def history_view(
    quantity: str, range_name: str, conditions: "Conditions", history: "History", now_s: int
) -> HistoryView:
    """The History page for one quantity over the last hour or the last 24 hours."""
    if range_name == DAY_RANGE:
        samples = history.day_samples(quantity, now_s)
        window_text = "last 24 h"
        start_label = "-24 h"
    else:
        samples = history.hour_samples(quantity, now_s)
        window_text = "last hour"
        start_label = "-60 min"
    values = [sample for sample in samples if sample is not None]
    if values:
        summary = f"min {format_value(quantity, min(values))}  max {format_value(quantity, max(values))}  {window_text}"
    else:
        summary = "no readings yet"
    latest = conditions.latest(quantity)
    value = "--" if latest is None else format_value(quantity, latest.value)
    minimum, maximum = chart_scale(quantity, samples)
    return HistoryView(
        quantity,
        LABELS[quantity],
        value,
        UNITS[quantity],
        summary,
        tuple(samples),
        minimum,
        maximum,
        chart_gridlines(quantity, minimum, maximum),
        start_label,
        "now",
    )
