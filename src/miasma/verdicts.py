"""Whether the air is all right: each reading's own level, its advice, and the worst of them, which Home shows.

Four readings feed the verdict, in the order of the Verdicts page's tiles: CO2 from the SCD-41, PM2.5 from the
PMSA003I, the BME690's gas resistance and the light's blue share from the AS7343. Each takes one of five levels, fresh,
fair, stale, poor or foul, and a reading at stale or worse brings a line of advice. A reading that cannot be judged has
no level: a missing sensor, the PMSA003I while it settles, the gas resistance unless the config file gives it
boundaries, light under 10 lux, and the blue share outside the evening and the night. The worst level decides, and
when two readings share it the first in tile order names it.

The rules, each from docs/Verdicts.md, which gives the sources:

- CO2 is judged on the mean of the last CO2_AVERAGE_MINUTES one-minute means, against 800, 1000, 1500 and 2000 ppm.
  `poor` and `foul` also need every one of the last CO2_PERSIST_MINUTES minutes over the limit, Building Bulletin 101's
  test and the "consistently" of HSE's guidance.
- PM2.5 is judged on the mean of the last PARTICLES_AVERAGE_MINUTES minutes, against 15, 49, 73 and 100 ug/m3: the
  WHO's 24-hour guideline, then Defra's hourly triggers, "under 50", "under 74" and "under 101", in whole ug/m3.
  `poor` and `foul` also need the hour's mean over the same limit, as Defra's triggers do, so PM2.5 stops at `stale`
  until an hour of history confirms it.
- A level worsens at once, and improves only once the value is a margin inside the better level's limit, so that a
  reading on a boundary cannot make the card flicker. VerdictMemory keeps each reading's last level for that.
- The five-level boundaries of CO2 and PM2.5 are the limits above unless the config file's `verdicts` gives its own,
  which `Bands` holds. syn chose on 2026-12-18 to make them configurable, so the file's numbers are syn's, and the
  limits above, which rest on sources, are what a reading uses when the file says nothing. The margins, the averaging
  and confirming windows, the floors and the light's cap stay in code.
- The gas resistance has a level only when the config file's `gas_kohm` gives its boundaries, because no source maps a
  raw resistance to a level and each sensor reads differently. It reads `settling` for GAS_SETTLE_MS after its first
  reading, while the heated plate settles. Then it is judged on the mean of the last GAS_AVERAGE_MINUTES one-minute
  means, with no confirming window. A lower resistance is worse, so the boundaries are the lowest value of each level,
  and a level improves only once the value is GAS_MARGIN_FRACTION past the better level's boundary. These rules are
  Miasma's own choices, as docs/Verdicts.md says.
- The blue share counts only in `miasma.twilight`'s window, in the evening and at night, at 10 lux or more, against
  `miasma.light`'s limits. On Home and the Verdicts page it counts as LIGHT_LEVEL_CAP at worst, because no source sets
  a harm threshold for a blue share. The Light page keeps all five levels.
- When the config file's `light_kelvin` gives boundaries, the light is judged on its colour temperature against them, to
  the nearest 100 K as the screens show it, with the same window, floor and cap. A light too far from white to have a
  temperature is still judged on its blue share.
"""

from micropython import const

from miasma.layout import VERDICT_QUANTITIES
from miasma.light import (
    BLUE_SHARE_LIMITS,
    blue_share,
    cct_colour,
    describe_cct,
    format_cct,
    is_dark,
    shown_cct,
    visible_irradiance,
)
from miasma.twilight import blue_light_window, in_blue_light_window
from miasma.views import DECIMALS, NoticeView, View, format_value

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.conditions import Conditions
    from miasma.history import History
    from miasma.remote_config import VerdictLimits

LEVELS = ("fresh", "fair", "stale", "poor", "foul")
STALE_RANK = const(2)

# The highest value of each level; above the last, the level is foul.
CO2_LIMITS_PPM = (("fresh", 800), ("fair", 1000), ("stale", 1500), ("poor", 2000))
CO2_AVERAGE_MINUTES = const(5)
CO2_PERSIST_MINUTES = const(20)
CO2_MARGIN_PPM = const(50)

PARTICLES_LIMITS_UG_PER_M3 = (("fresh", 15), ("fair", 49), ("stale", 73), ("poor", 100))
PARTICLES_AVERAGE_MINUTES = const(15)
PARTICLES_CONFIRM_MINUTES = const(60)
# The hour confirms a level only when it has at least this many minutes of readings.
PARTICLES_CONFIRM_MIN_MINUTES = const(45)
PARTICLES_MARGIN_FRACTION = 0.1

GAS_SETTLE_MS = const(30 * 60_000)
GAS_AVERAGE_MINUTES = const(5)
GAS_MARGIN_FRACTION = 0.1

# 10 lux of daylight-like light, at about 7 mW/m2 over the visible bands per lux. Below it there is no light verdict.
LIGHT_FLOOR_MW_PER_M2 = 70.0
LIGHT_MARGIN = 0.01
# The same step in mired (1e6 / kelvin), the scale on which equal steps of a lamp's temperature look equal. syn's lamp
# goes from its warmest to its coolest in about 11 points of blue share and 220 mired, so one point is 20 mired.
LIGHT_MARGIN_MIRED = const(20)
LIGHT_LEVEL_CAP = "stale"

ADVICE = {
    "co2": {"stale": "Open a window", "poor": "Open windows wide", "foul": "Air the whole room now"},
    "particles": {
        "stale": "Find the smoke or dust",
        "poor": "Find and stop the source",
        "foul": "Stop the source, air out",
    },
    "gas": {"stale": "Open a window", "poor": "Find the smell, air out", "foul": "Air the whole room now"},
    "light": {"stale": "Use a warmer lamp", "poor": "Switch to a warm lamp", "foul": "Dim or warm the lights"},
}
# The light card's own lines at fresh and fair, where the other cards say nothing.
LIGHT_CARD_ADVICE = {"fresh": "Warm light, little blue", "fair": "Some blue in the light"}
LABELS = {"co2": "CO2", "particles": "PM2.5", "gas": "Gas", "light": "Light"}


class Bands:
    """The boundaries between the five levels that judging uses. `co2` and `particles` are level-limit tuples, as
    `level_for()` takes them, holding the highest value of each level, in ppm and ug/m3. `gas_kohm` is None unless the
    config file gives it, and then the gas resistance has a level. Its tuple holds the lowest value of each level in
    kohm, the unit of `Conditions` and `History`, because a lower resistance means more VOCs. `light_kelvin` is None
    unless the config file gives it, and then the light is judged on its colour temperature instead of its blue share.
    Its tuple holds the highest value of each level in kelvin."""

    def __init__(
        self,
        co2: "tuple[tuple[str, float], ...]" = CO2_LIMITS_PPM,
        particles: "tuple[tuple[str, float], ...]" = PARTICLES_LIMITS_UG_PER_M3,
        gas_kohm: "tuple[tuple[str, float], ...] | None" = None,
        light_kelvin: "tuple[tuple[str, float], ...] | None" = None,
    ):
        self.co2 = co2
        self.particles = particles
        self.gas_kohm = gas_kohm
        self.light_kelvin = light_kelvin

    def _fields(self) -> tuple:
        return (self.co2, self.particles, self.gas_kohm, self.light_kelvin)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Bands) and self._fields() == other._fields()

    def __ne__(self, other: object) -> bool:
        return not self == other


# What judging uses when the config file gives no boundaries.
DEFAULT_BANDS = Bands()


def _limits(boundaries: tuple) -> "tuple[tuple[str, float], ...]":
    """The level-limit tuple for `boundaries`, four numbers in level order."""
    return tuple(zip(LEVELS, boundaries))


def bands_from_config(verdict_limits: "VerdictLimits | None") -> Bands:
    """The bands that `verdict_limits`, the config file's `verdicts`, ask for. A reading that it leaves out keeps its
    default, and None asks for the defaults. Raises AttributeError or TypeError for anything else that is not a
    `VerdictLimits`."""
    if verdict_limits is None:
        return DEFAULT_BANDS
    co2 = CO2_LIMITS_PPM if verdict_limits.co2_ppm is None else _limits(verdict_limits.co2_ppm)
    particles = (
        PARTICLES_LIMITS_UG_PER_M3
        if verdict_limits.pm2_5_ug_per_m3 is None
        else _limits(verdict_limits.pm2_5_ug_per_m3)
    )
    gas_kohm = None if verdict_limits.gas_kohm is None else _limits(verdict_limits.gas_kohm)
    light_kelvin = None if verdict_limits.light_kelvin is None else _limits(verdict_limits.light_kelvin)
    return Bands(co2=co2, particles=particles, gas_kohm=gas_kohm, light_kelvin=light_kelvin)


class ReadingVerdict(View):
    """One reading's verdict: its tile's short `reading` text, its `level` or None, its `advice` at stale or worse,
    and the `reason` that names it on a card."""

    def __init__(
        self,
        quantity: str,
        reading: str,
        level: "str | None" = None,
        advice: "str | None" = None,
        reason: str = "",
    ):
        self.quantity = quantity
        self.label = LABELS[quantity]
        self.reading = reading
        self.level = level
        self.advice = advice
        self.reason = reason


class CardView(View):
    """A verdict card: the level, or None to wait, the reading that decided it, and the advice."""

    def __init__(self, level: "str | None", reason: str, advice: "str | None" = None):
        self.level = level
        self.reason = reason
        self.advice = advice


class LightWellView(View):
    """The Light page's well: the colour temperature as text, its colour, its word, and the spectrum or a message."""

    def __init__(
        self,
        value: str = "--",
        colour: "tuple[int, int, int] | None" = None,
        word: str = "",
        share_text: str = "",
        irradiance: "tuple | None" = None,
        message: "str | None" = None,
    ):
        self.value = value
        self.colour = colour
        self.word = word
        self.share_text = share_text
        self.irradiance = irradiance
        self.message = message


class VerdictMemory:
    """Each reading's last level, so that a level improves only once its value is a margin inside the better limit. The
    limits that gave a level are kept with it, because a level from other limits, such as the light's from its
    temperature while its blue share is being judged, says nothing about how near this value is to improving."""

    def __init__(self):
        self._levels = {}

    def settle(
        self,
        key: str,
        level: str,
        value: float,
        limits: "tuple[tuple[str, float], ...]",
        margin_for_limit: "Callable[[float], float]",
    ) -> str:
        """Return the level to show for `key`, given the level that `value` reaches now. `margin_for_limit(limit)`
        gives the margin below a limit that the value must reach before the level improves past it."""
        previous, previous_limits = self._levels.get(key, (None, None))
        if previous is not None and previous_limits == limits and _rank(level) < _rank(previous):
            settled = previous
            for candidate, upper in limits:
                if _rank(candidate) >= _rank(previous):
                    break
                if _rank(candidate) >= _rank(level) and value <= upper - margin_for_limit(upper):
                    settled = candidate
                    break
            level = settled
        self._levels[key] = (level, limits)
        return level

    def forget(self, key: str):
        """Drop `key`'s level, when its reading has gone, so that its next level stands on its own."""
        self._levels.pop(key, None)


def _rank(level: str) -> int:
    return LEVELS.index(level)


def level_for(value: float, limits: "tuple[tuple[str, float], ...]") -> str:
    """The first level whose limit holds `value`, or foul above them all."""
    for level, upper in limits:
        if value <= upper:
            return level
    return "foul"


def _confirmed(level: str, confirming_level: "str | None") -> str:
    """`level`, held at `stale` unless `confirming_level` reaches poor or foul too, and at most `confirming_level`."""
    if _rank(level) <= STALE_RANK:
        return level
    if confirming_level is None or _rank(confirming_level) <= STALE_RANK:
        return "stale"
    return LEVELS[min(_rank(level), _rank(confirming_level))]


def _minute_means(history: "History", quantity: str, minutes: int, now_s: int) -> "list[float | None]":
    return [history.minute_mean(quantity, minutes_ago, now_s) for minutes_ago in range(minutes)]


def _mean_of(values: "list[float | None]") -> "float | None":
    present = [value for value in values if value is not None]
    return sum(present) / len(present) if present else None


def _advice(quantity: str, level: "str | None") -> "str | None":
    if level is None:
        return None
    return ADVICE.get(quantity, {}).get(level)


def _co2_verdict(
    conditions: "Conditions",
    history: "History",
    now_s: int,
    memory: VerdictMemory,
    limits: "tuple[tuple[str, float], ...]",
) -> ReadingVerdict:
    latest = conditions.latest("co2")
    if latest is None:
        memory.forget("co2")
        return ReadingVerdict("co2", "--")
    mean = _mean_of(_minute_means(history, "co2", CO2_AVERAGE_MINUTES, now_s))
    value = round(latest.value if mean is None else mean)
    level = level_for(value, limits)
    persisted = [mean for mean in _minute_means(history, "co2", CO2_PERSIST_MINUTES, now_s) if mean is not None]
    # Every minute of the last CO2_PERSIST_MINUTES must be over a limit, so a missing minute confirms nothing.
    confirming = level_for(min(persisted), limits) if len(persisted) == CO2_PERSIST_MINUTES else None
    level = _confirmed(level, confirming)
    level = memory.settle("co2", level, value, limits, lambda upper: CO2_MARGIN_PPM)
    text = f"{value} ppm"
    return ReadingVerdict("co2", text, level, _advice("co2", level), f"CO2 {text} over {CO2_AVERAGE_MINUTES} min")


def _particles_verdict(
    conditions: "Conditions",
    history: "History",
    now_s: int,
    memory: VerdictMemory,
    limits: "tuple[tuple[str, float], ...]",
) -> ReadingVerdict:
    if conditions.particles_settling_seconds() > 0:
        return ReadingVerdict("particles", "settling")
    latest = conditions.latest("particles")
    if latest is None:
        memory.forget("particles")
        return ReadingVerdict("particles", "--")
    mean = _mean_of(_minute_means(history, "particles", PARTICLES_AVERAGE_MINUTES, now_s))
    value = round(latest.value if mean is None else mean)
    level = level_for(value, limits)
    hour = [mean for mean in _minute_means(history, "particles", PARTICLES_CONFIRM_MINUTES, now_s) if mean is not None]
    confirming = None
    if len(hour) >= PARTICLES_CONFIRM_MIN_MINUTES:
        confirming = level_for(round(sum(hour) / len(hour)), limits)
    level = _confirmed(level, confirming)
    level = memory.settle("particles", level, value, limits, lambda upper: upper * PARTICLES_MARGIN_FRACTION)
    text = f"{value} ug/m3"
    reason = f"PM2.5 {text} over {PARTICLES_AVERAGE_MINUTES} min"
    return ReadingVerdict("particles", text, level, _advice("particles", level), reason)


def _gas_verdict(
    conditions: "Conditions",
    history: "History",
    now_s: int,
    memory: VerdictMemory,
    limits_kohm: "tuple[tuple[str, float], ...] | None",
) -> ReadingVerdict:
    """The gas resistance in kohm. It has a level only when the config file gave `limits_kohm`, which hold the lowest
    value of each level, because a lower resistance means more VOCs. Without them it shows the latest reading and no
    level, as docs/Verdicts.md explains. With them, the level follows CO2's rules without a confirming window: the
    mean of the last GAS_AVERAGE_MINUTES one-minute means, which worsens at once and improves only once it is
    GAS_MARGIN_FRACTION past the better level's boundary. The mean is rounded to the tile's decimals first, because
    the history keeps single-precision floats, and a mean of readings that equal a boundary would otherwise fall just
    under it."""
    value = conditions.latest_value("gas")
    if value is None:
        memory.forget("gas")
        return ReadingVerdict("gas", "--")
    first_age_ms = conditions.first_reading_age_ms("gas")
    if first_age_ms is not None and first_age_ms < GAS_SETTLE_MS:
        return ReadingVerdict("gas", "settling")
    latest_text = f"{format_value('gas', value)} kohm"
    if limits_kohm is None:
        return ReadingVerdict("gas", latest_text)
    mean = _mean_of(_minute_means(history, "gas", GAS_AVERAGE_MINUTES, now_s))
    if mean is None:
        memory.forget("gas")
        return ReadingVerdict("gas", latest_text)
    mean = round(mean, DECIMALS["gas"])
    # The helpers that judge a value take limits that rise, so judge the resistance's negative against the negative
    # boundaries. A lower resistance is then a higher value, the margin is a fraction of the boundary's size, and
    # `settle()` improves a level only once the resistance is that fraction above the better level's boundary.
    negated = tuple((level, -lowest) for level, lowest in limits_kohm)
    level = level_for(-mean, negated)
    level = memory.settle("gas", level, -mean, negated, lambda limit: abs(limit) * GAS_MARGIN_FRACTION)
    text = f"{format_value('gas', mean)} kohm"
    return ReadingVerdict("gas", text, level, _advice("gas", level), f"Gas {text} over {GAS_AVERAGE_MINUTES} min")


def _share_text(share: float) -> str:
    return f"{round(share * 100)}%"


def _light_level(share: float, memory: VerdictMemory, key: str) -> str:
    level = "foul"
    for candidate, upper in BLUE_SHARE_LIMITS:
        if share <= upper:
            level = candidate
            break
    return memory.settle(key, level, share, BLUE_SHARE_LIMITS, lambda upper: LIGHT_MARGIN)


def _kelvin_margin(upper: float) -> float:
    """The kelvins between `upper` and the light that is LIGHT_MARGIN_MIRED warmer."""
    return upper - 1e6 / (1e6 / upper + LIGHT_MARGIN_MIRED)


def _judged_kelvin(conditions: "Conditions", light_kelvin: "tuple[tuple[str, float], ...] | None") -> "int | None":
    """The colour temperature to judge the light on, as the screens show it, or None to judge it on its blue share."""
    light = conditions.latest_light_colour()
    if light_kelvin is None or light is None or light.kelvin is None:
        return None
    return shown_cct(light.kelvin)


def _light_level_and_reason(
    conditions: "Conditions",
    share: float,
    light_kelvin: "tuple[tuple[str, float], ...] | None",
    memory: VerdictMemory,
    key: str,
) -> "tuple[str, str]":
    """The light's level, on its temperature or its blue share, and what a card says about it. `key` is the memory's."""
    kelvin = _judged_kelvin(conditions, light_kelvin)
    if light_kelvin is None or kelvin is None:
        return _light_level(share, memory, key), f"Blue light {_share_text(share)}"
    level = memory.settle(key, level_for(kelvin, light_kelvin), kelvin, light_kelvin, _kelvin_margin)
    return level, f"Light {kelvin} K"


def _light_verdict(
    conditions: "Conditions",
    now_s: int,
    clock_set: bool,
    memory: VerdictMemory,
    light_kelvin: "tuple[tuple[str, float], ...] | None",
) -> ReadingVerdict:
    reading = conditions.latest_light()
    if reading is None:
        memory.forget("light")
        return ReadingVerdict("light", "--")
    irradiance = reading.irradiance_mw_per_m2
    if reading.saturated or irradiance is None:
        return ReadingVerdict("light", "too bright")
    total = visible_irradiance(irradiance)
    share = blue_share(irradiance)
    if total is None or total < LIGHT_FLOOR_MW_PER_M2 or share is None:
        memory.forget("light")
        return ReadingVerdict("light", "too dark")
    kelvin = _judged_kelvin(conditions, light_kelvin)
    text = f"{_share_text(share)} blue" if kelvin is None else f"{kelvin} K"
    if not in_blue_light_window(now_s if clock_set else None):
        memory.forget("light")
        return ReadingVerdict("light", text)
    level, reason = _light_level_and_reason(conditions, share, light_kelvin, memory, "light")
    if _rank(level) > _rank(LIGHT_LEVEL_CAP):
        level = LIGHT_LEVEL_CAP
    return ReadingVerdict("light", text, level, _advice("light", level), reason)


def reading_verdicts(
    conditions: "Conditions",
    history: "History",
    now_s: int,
    clock_set: bool,
    memory: VerdictMemory,
    bands: Bands = DEFAULT_BANDS,
) -> "list[ReadingVerdict]":
    """Every reading's verdict, in the order of VERDICT_QUANTITIES. `now_s` is the history's time, which is UTC when
    `clock_set` is True. `bands` holds the boundaries between the levels, which the sourced limits are unless the config
    file says otherwise."""
    verdicts = {
        "co2": _co2_verdict(conditions, history, now_s, memory, bands.co2),
        "particles": _particles_verdict(conditions, history, now_s, memory, bands.particles),
        "gas": _gas_verdict(conditions, history, now_s, memory, bands.gas_kohm),
        "light": _light_verdict(conditions, now_s, clock_set, memory, bands.light_kelvin),
    }
    return [verdicts[quantity] for quantity in VERDICT_QUANTITIES]


def worst(verdicts: "list[ReadingVerdict]") -> "ReadingVerdict | None":
    """The verdict with the worst level, the first of them in a tie, or None when none has a level."""
    chosen = None
    chosen_rank = -1
    for verdict in verdicts:
        if verdict.level is None:
            continue
        rank = _rank(verdict.level)
        if rank > chosen_rank:
            chosen = verdict
            chosen_rank = rank
    return chosen


def card_view(verdicts: "list[ReadingVerdict]") -> CardView:
    """Home's and the Verdicts page's card: the worst reading, or a wait while nothing can be judged."""
    chosen = worst(verdicts)
    if chosen is None:
        return CardView(None, "No reading to judge yet")
    return CardView(chosen.level, chosen.reason, chosen.advice)


def _window_opens_text(now_s: int, clock_set: bool) -> str:
    if not clock_set:
        return "Counts in the evening"
    opens = blue_light_window(now_s)[0]
    return f"Counts from {opens // 60:02d}:{opens % 60:02d}"


def light_card(
    conditions: "Conditions", now_s: int, clock_set: bool, memory: VerdictMemory, bands: Bands = DEFAULT_BANDS
) -> "CardView | NoticeView":
    """The Light page's card: the light's own level, all five of them, at any hour, or a notice when the light cannot
    be judged. Outside the blue-light window, the advice says when the light starts to count."""
    reading = conditions.latest_light()
    if reading is None:
        return NoticeView("No light reading. The AS7343 is not answering.", False, "cat-asleep")
    irradiance = reading.irradiance_mw_per_m2
    if reading.saturated or irradiance is None:
        return NoticeView("Too bright for the sensor at this gain.", True, "cat-alert")
    share = blue_share(irradiance)
    if is_dark(irradiance) or share is None:
        return NoticeView("Too dark to judge the light.", False, "cat-asleep")
    level, reason = _light_level_and_reason(conditions, share, bands.light_kelvin, memory, "light page")
    if in_blue_light_window(now_s if clock_set else None):
        advice = LIGHT_CARD_ADVICE.get(level) or _advice("light", level)
    else:
        advice = _window_opens_text(now_s, clock_set)
    return CardView(level, reason, advice)


def light_well(conditions: "Conditions") -> LightWellView:
    """The Light page's well: the temperature in its own colour above the spectrum. It is `--` when the light is
    coloured, dark or too bright, and when Miasma has no matrix from the bands to CIE XYZ."""
    reading = conditions.latest_light()
    if reading is None:
        return LightWellView(message="No light sensor")
    irradiance = reading.irradiance_mw_per_m2
    if reading.saturated or irradiance is None:
        return LightWellView(word="bright", message="Too bright to read")
    frozen = tuple(sorted(irradiance.items()))
    if is_dark(irradiance):
        return LightWellView(word="dark", irradiance=frozen, message="Too dark to read")
    light = conditions.latest_light_colour()
    if light is None:
        return LightWellView(irradiance=frozen)
    if light.kelvin is None:
        return LightWellView(colour=light.rgb, word="coloured", irradiance=frozen)
    kelvin = shown_cct(light.kelvin)
    return LightWellView(format_cct(kelvin), cct_colour(kelvin), describe_cct(kelvin), irradiance=frozen)
