"""Tests for miasma.verdicts: each reading's level and advice, the worst of them, and the light's own card."""

import fake_clock

from miasma.conditions import Conditions
from miasma.history import MINUTE_S, History
from miasma.local_time import epoch_from_civil
from miasma.sensors import as7343, bme690, pmsa003i, scd41
from miasma.verdicts import (
    ADVICE,
    CO2_LIMITS_PPM,
    CO2_MARGIN_PPM,
    CO2_PERSIST_MINUTES,
    GAS_SETTLE_MS,
    LIGHT_FLOOR_MW_PER_M2,
    LIGHT_LEVEL_CAP,
    PARTICLES_CONFIRM_MINUTES,
    PARTICLES_LIMITS_UG_PER_M3,
    VerdictMemory,
    card_view,
    level_for,
    light_card,
    light_well,
    reading_verdicts,
    worst,
)
from miasma.views import NoticeView

# 21:00 in December is inside the blue-light window, and 12:00 outside it.
EVENING_S = epoch_from_civil(2026, 12, 16, 21, 0, 10)
NOON_S = epoch_from_civil(2026, 12, 16, 12, 0, 10)


def particles(pm2_5: int) -> pmsa003i.Pmsa003iReading:
    return pmsa003i.Pmsa003iReading((0, 0, 0, 0, pm2_5, 0, 0, 0, 0, 0, 0, 0, 0))


def light_reading(blue_share: float, total: float = 1000.0) -> as7343.As7343Reading:
    """A reading whose visible bands total `total` mW/m², with `blue_share` of it in the two blue bands."""
    visible = ("F1", "F2", "FZ", "F3", "F4", "F5", "FY", "FXL", "F6", "F7")
    other_each = total * (1 - blue_share) / 8
    irradiance = {name: other_each for name in visible}
    irradiance["FZ"] = irradiance["F3"] = total * blue_share / 2
    irradiance["F8"] = 10.0
    irradiance["NIR"] = 10.0
    return as7343.As7343Reading({}, irradiance, irradiance, False, as7343.DEFAULT_GAIN, 100.0)


class Room:
    """Conditions and a history, with helpers that fill the history minute by minute up to `now_s`."""

    def __init__(self, now_s: int = EVENING_S):
        self.now_s = now_s
        self.conditions = Conditions()
        self.history = History()
        self.memory = VerdictMemory()

    def series(self, quantity: str, values_oldest_first: "list[int]"):
        """One reading a minute, the last in the running minute. The history ignores a reading older than its newest
        minute, so readings go in oldest first."""
        for index, value in enumerate(values_oldest_first):
            minutes_ago = len(values_oldest_first) - 1 - index
            self.history.add(quantity, value, self.now_s - minutes_ago * MINUTE_S)

    def later(self, minutes: int):
        """Move the room's clock on, so that the next readings land in new minutes."""
        self.now_s += minutes * MINUTE_S

    def co2(self, ppm: float, minutes: int = 1):
        self.series("co2", [round(ppm)] * minutes)
        self.conditions.note_scd41(scd41.Scd41Reading(round(ppm), 21.0, 40.0))

    def pm2_5(self, ug_per_m3: int, minutes: int = 1):
        self.series("particles", [ug_per_m3] * minutes)
        self.conditions.note_pmsa003i(particles(ug_per_m3), 0)

    def verdicts(self, clock_set: bool = True) -> dict:
        verdicts = reading_verdicts(self.conditions, self.history, self.now_s, clock_set, self.memory)
        return {verdict.quantity: verdict for verdict in verdicts}


def limit(limits: "tuple[tuple[str, float], ...]", level: str) -> float:
    return dict(limits)[level]


def test_a_value_takes_the_first_level_whose_limit_holds_it():
    limits = (("fresh", 10), ("fair", 20), ("stale", 30), ("poor", 40))
    assert level_for(10, limits) == "fresh"
    assert level_for(10.5, limits) == "fair"
    assert level_for(40, limits) == "poor"
    assert level_for(41, limits) == "foul"


def test_the_limits_are_the_sourced_ones():
    assert CO2_LIMITS_PPM == (("fresh", 800), ("fair", 1000), ("stale", 1500), ("poor", 2000))
    assert PARTICLES_LIMITS_UG_PER_M3 == (("fresh", 15), ("fair", 49), ("stale", 73), ("poor", 100))


def test_advice_is_short_and_only_for_stale_or_worse():
    for quantity, advice_by_level in ADVICE.items():
        assert set(advice_by_level) == {"stale", "poor", "foul"}, quantity
        for advice in advice_by_level.values():
            assert 0 < len(advice) <= 24, advice


def test_there_is_a_verdict_for_each_reading_in_tile_order():
    verdicts = reading_verdicts(Conditions(), History(), EVENING_S, True, VerdictMemory())
    assert [verdict.quantity for verdict in verdicts] == ["co2", "particles", "gas", "light"]
    assert all(verdict.level is None for verdict in verdicts)
    assert worst(verdicts) is None


def test_co2_is_judged_on_its_five_minute_mean():
    room = Room()
    room.series("co2", [1600, 1600, 1600, 1600, 600])
    room.conditions.note_scd41(scd41.Scd41Reading(600, 21.0, 40.0))
    verdict = room.verdicts()["co2"]
    assert verdict.reading == "1400 ppm"
    assert verdict.level == "stale"
    assert verdict.reason == "CO2 1400 ppm over 5 min"
    assert verdict.advice == ADVICE["co2"]["stale"]


def test_fresh_air_has_no_advice():
    room = Room()
    room.co2(450, minutes=5)
    verdict = room.verdicts()["co2"]
    assert verdict.level == "fresh"
    assert verdict.advice is None


def test_co2_is_poor_only_after_twenty_minutes_over_the_limit():
    room = Room()
    room.co2(1800, minutes=CO2_PERSIST_MINUTES - 1)
    assert room.verdicts()["co2"].level == "stale"
    room = Room()
    room.co2(1800, minutes=CO2_PERSIST_MINUTES)
    assert room.verdicts()["co2"].level == "poor"
    room = Room()
    room.series("co2", [1800] * (CO2_PERSIST_MINUTES - 5) + [2500] * 5)
    room.conditions.note_scd41(scd41.Scd41Reading(2500, 21.0, 40.0))
    assert room.verdicts()["co2"].level == "poor"


def test_a_level_improves_only_once_the_value_is_a_margin_inside_the_limit():
    room = Room()
    room.co2(1100, minutes=5)
    assert room.verdicts()["co2"].level == "stale"
    fair_limit = limit(CO2_LIMITS_PPM, "fair")
    room.later(5)
    room.co2(fair_limit - CO2_MARGIN_PPM + 10, minutes=5)
    assert room.verdicts()["co2"].level == "stale"
    room.later(5)
    room.co2(fair_limit - CO2_MARGIN_PPM, minutes=5)
    assert room.verdicts()["co2"].level == "fair"


def test_a_level_worsens_at_once():
    room = Room()
    room.co2(700, minutes=5)
    assert room.verdicts()["co2"].level == "fresh"
    room.later(5)
    room.co2(1001, minutes=5)
    assert room.verdicts()["co2"].level == "stale"


def test_particles_are_not_judged_while_the_sensor_settles():
    room = Room()
    room.conditions.note_pmsa003i(particles(200), 20)
    verdict = room.verdicts()["particles"]
    assert verdict.level is None
    assert verdict.reading == "settling"


def test_particles_are_judged_on_their_fifteen_minute_mean():
    room = Room()
    room.series("particles", [80] * 3 + [20] * 12)
    room.conditions.note_pmsa003i(particles(20), 0)
    verdict = room.verdicts()["particles"]
    assert verdict.reading == "32 ug/m3"
    assert verdict.level == "fair"
    assert verdict.reason == "PM2.5 32 ug/m3 over 15 min"


def test_particles_stop_at_stale_until_the_hour_confirms():
    room = Room()
    room.pm2_5(90, minutes=15)
    assert room.verdicts()["particles"].level == "stale"
    room = Room()
    room.pm2_5(90, minutes=PARTICLES_CONFIRM_MINUTES)
    assert room.verdicts()["particles"].level == "poor"
    room = Room()
    room.series("particles", [5] * (PARTICLES_CONFIRM_MINUTES - 15) + [150] * 15)
    room.conditions.note_pmsa003i(particles(150), 0)
    assert room.verdicts()["particles"].level == "stale"


def test_gas_shows_its_resistance_without_a_level_once_settled():
    room = Room()
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 52_340.0, True, True))
    assert room.verdicts()["gas"].reading == "settling"
    fake_clock.advance(GAS_SETTLE_MS)
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 52_340.0, True, True))
    verdict = room.verdicts()["gas"]
    assert verdict.reading == "52.3 kohm"
    assert verdict.level is None


def test_blue_light_counts_in_the_evening_capped_at_stale():
    room = Room(EVENING_S)
    room.conditions.note_as7343(light_reading(0.23))
    verdict = room.verdicts()["light"]
    assert verdict.level == LIGHT_LEVEL_CAP == "stale"
    assert verdict.reading == "23% blue"
    assert verdict.reason == "Blue light 23%"
    assert verdict.advice == ADVICE["light"]["stale"]


def test_blue_light_does_not_count_by_day_or_without_a_clock():
    room = Room(NOON_S)
    room.conditions.note_as7343(light_reading(0.23))
    daytime = room.verdicts()["light"]
    assert daytime.level is None
    assert daytime.reading == "23% blue"
    night = Room(EVENING_S)
    night.conditions.note_as7343(light_reading(0.23))
    assert night.verdicts(clock_set=False)["light"].level is None


def test_light_under_ten_lux_has_no_level():
    room = Room()
    room.conditions.note_as7343(light_reading(0.23, total=LIGHT_FLOOR_MW_PER_M2 - 1))
    verdict = room.verdicts()["light"]
    assert verdict.level is None
    assert verdict.reading == "too dark"


def test_the_worst_reading_decides_and_the_first_wins_a_tie():
    room = Room()
    room.co2(1200, minutes=5)
    room.pm2_5(60, minutes=15)
    verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory)
    chosen = worst(verdicts)
    assert chosen is not None and chosen.quantity == "co2"
    card = card_view(verdicts)
    assert (card.level, card.reason, card.advice) == ("stale", chosen.reason, chosen.advice)


def test_with_nothing_to_judge_the_card_waits():
    card = card_view(reading_verdicts(Conditions(), History(), EVENING_S, True, VerdictMemory()))
    assert card.level is None
    assert card.reason


def test_the_light_card_keeps_all_five_levels():
    conditions = Conditions()
    conditions.note_as7343(light_reading(0.30))
    card = light_card(conditions, EVENING_S, True, VerdictMemory())
    assert not isinstance(card, NoticeView)
    assert card.level == "foul"
    assert card.advice == ADVICE["light"]["foul"]


def test_by_day_the_light_card_says_when_blue_starts_to_count():
    conditions = Conditions()
    conditions.note_as7343(light_reading(0.08))
    card = light_card(conditions, NOON_S, True, VerdictMemory())
    assert not isinstance(card, NoticeView)
    assert card.level == "fresh"
    assert card.advice == "Counts from 20:30"


def test_the_light_card_gives_way_to_a_notice_in_the_dark_and_when_saturated():
    conditions = Conditions()
    assert isinstance(light_card(conditions, EVENING_S, True, VerdictMemory()), NoticeView)
    conditions.note_as7343(light_reading(0.1, total=10.0))
    assert isinstance(light_card(conditions, EVENING_S, True, VerdictMemory()), NoticeView)
    conditions.note_as7343(as7343.As7343Reading({}, None, None, True, as7343.DEFAULT_GAIN, 100.0))
    notice = light_card(conditions, EVENING_S, True, VerdictMemory())
    assert isinstance(notice, NoticeView) and notice.warn


def test_the_light_well_has_no_temperature_until_there_is_a_matrix():
    conditions = Conditions()
    conditions.note_as7343(light_reading(0.1))
    well = light_well(conditions)
    assert well.value == "--"
    assert well.message is None
    assert well.irradiance is not None
    dark = Conditions()
    dark.note_as7343(light_reading(0.1, total=10.0))
    assert light_well(dark).message == "Too dark to read"
