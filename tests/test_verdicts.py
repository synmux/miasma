"""Tests for miasma.verdicts: each reading's level and advice, the worst of them, and the light's own card."""

import json

import fake_clock
from sample_light import ONE_BAND_EACH, reading_at, reading_of_colour

from miasma.conditions import LIGHT_AVERAGE_MS, Conditions
from miasma.history import MINUTE_S, History
from miasma.light import cct_colour
from miasma.local_time import epoch_from_civil
from miasma.remote_config import BOUNDARY_LEVELS, HIGHER_IS_BETTER, VerdictLimits, parse_config
from miasma.sensors import as7343, bme690, icp10125, pmsa003i, scd41
from miasma.verdicts import (
    ADVICE,
    ADVICE_HIGHER_IS_BETTER,
    CO2_LIMITS_PPM,
    CO2_MARGIN_PPM,
    CO2_PERSIST_MINUTES,
    DEFAULT_BANDS,
    GAS_AVERAGE_MINUTES,
    GAS_MARGIN_FRACTION,
    GAS_SETTLE_MS,
    HUMIDITY_AVERAGE_MINUTES,
    HUMIDITY_MARGIN_PERCENT,
    LEVELS,
    LIGHT_FLOOR_MW_PER_M2,
    LIGHT_LEVEL_CAP,
    PARTICLES_CONFIRM_MINUTES,
    PARTICLES_LIMITS_UG_PER_M3,
    PRESSURE_AVERAGE_MINUTES,
    PRESSURE_MARGIN_HPA,
    TILE_ONLY_QUANTITIES,
    Bands,
    ReadingVerdict,
    VerdictMemory,
    bands_from_config,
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

    def series(self, quantity: str, values_oldest_first: "list[int] | list[float]"):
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

    def gas(self, kohm: float, minutes: int = 1, settled: bool = True):
        """A gas resistance of `kohm` for the last `minutes`, noted through the BME690's reading as the sensor reports
        it. The first call lets the gas plate settle, unless `settled` is False, which advances the fake clock by
        GAS_SETTLE_MS."""
        self.series("gas", [kohm] * minutes)
        reading = bme690.Bme690Reading(21.0, 101_300.0, 45.0, kohm * 1000, True, True)
        self.conditions.note_bme690(reading)
        first_age_ms = self.conditions.first_reading_age_ms("gas")
        if settled and first_age_ms is not None and first_age_ms < GAS_SETTLE_MS:
            fake_clock.advance(GAS_SETTLE_MS)
            self.conditions.note_bme690(reading)

    def humidity(self, percent: float, minutes: int = HUMIDITY_AVERAGE_MINUTES):
        """A humidity of `percent` for the last `minutes`, which by default fill the whole averaging window."""
        self.series("humidity", [percent] * minutes)
        self.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, percent, 52_340.0, True, True))

    def pressure(self, hpa: float, minutes: int = PRESSURE_AVERAGE_MINUTES):
        self.series("pressure", [hpa] * minutes)
        self.conditions.note_icp10125(icp10125.Icp10125Reading(hpa * 100, 19.5))

    def verdicts(self, clock_set: bool = True, bands: Bands = DEFAULT_BANDS) -> dict:
        verdicts = reading_verdicts(self.conditions, self.history, self.now_s, clock_set, self.memory, bands)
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
    room.conditions.note_as7343(light_reading(0.30))
    verdict = room.verdicts()["light"]
    assert verdict.level == LIGHT_LEVEL_CAP == "stale"
    assert verdict.reading == "30% blue"
    assert verdict.reason == "Blue light 30%"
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
    conditions.note_as7343(light_reading(0.34))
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


# Boundaries that differ from the defaults, so that a verdict that used the wrong limits would read another level.
STRICT_CO2_PPM = (700, 900, 1200, 1800)
STRICT_PM2_5_UG_PER_M3 = (10, 20, 40, 60)


def strict_bands() -> Bands:
    return bands_from_config(VerdictLimits(co2_ppm=STRICT_CO2_PPM, pm2_5_ug_per_m3=STRICT_PM2_5_UG_PER_M3))


STRICT_CO2_PPM_LIMITS = strict_bands().co2
STRICT_PM2_5_UG_PER_M3_LIMITS = strict_bands().particles


def test_the_config_files_levels_are_the_first_four_of_the_verdict_levels():
    assert LEVELS[:4] == BOUNDARY_LEVELS


def test_the_default_bands_are_the_sourced_limits_and_nothing_else():
    assert DEFAULT_BANDS.co2 == CO2_LIMITS_PPM
    assert DEFAULT_BANDS.particles == PARTICLES_LIMITS_UG_PER_M3
    assert DEFAULT_BANDS.gas_kohm is None  # the gas resistance has no limits of its own
    assert DEFAULT_BANDS.light_kelvin is None
    assert Bands() == DEFAULT_BANDS


def test_a_config_without_limits_gives_the_default_bands():
    assert bands_from_config(None) == DEFAULT_BANDS
    assert bands_from_config(VerdictLimits()) == DEFAULT_BANDS


def test_bands_from_config_pairs_each_boundary_with_its_level_and_keeps_a_default_where_the_file_is_silent():
    bands = bands_from_config(VerdictLimits(co2_ppm=STRICT_CO2_PPM))
    assert bands.co2 == (("fresh", 700), ("fair", 900), ("stale", 1200), ("poor", 1800))
    assert bands.particles == PARTICLES_LIMITS_UG_PER_M3
    bands = bands_from_config(VerdictLimits(pm2_5_ug_per_m3=STRICT_PM2_5_UG_PER_M3))
    assert bands.co2 == CO2_LIMITS_PPM
    assert bands.particles == (("fresh", 10), ("fair", 20), ("stale", 40), ("poor", 60))


def test_the_light_boundaries_pair_each_with_its_level_and_leave_the_others():
    bands = bands_from_config(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))
    assert bands.light_kelvin == (("fresh", 2700), ("fair", 3500), ("stale", 4500), ("poor", 5500))
    assert bands.co2 == CO2_LIMITS_PPM and bands.particles == PARTICLES_LIMITS_UG_PER_M3
    assert bands != DEFAULT_BANDS


def test_bands_compare_by_value():
    assert strict_bands() == strict_bands()
    # MicroPython does not derive != from ==, so Bands defines both.
    assert (strict_bands() != strict_bands()) is False
    assert strict_bands() != DEFAULT_BANDS and strict_bands() != DEFAULT_BANDS
    assert (strict_bands() == DEFAULT_BANDS) is False
    assert bands_from_config(VerdictLimits(co2_ppm=(1, 2, 3, 4))) != bands_from_config(
        VerdictLimits(co2_ppm=(1, 2, 3, 5))
    )
    assert DEFAULT_BANDS != "not bands"


def test_co2_takes_its_levels_from_the_bands():
    room = Room()
    room.co2(950, minutes=5)
    assert room.verdicts()["co2"].level == "fair"
    assert room.verdicts(bands=strict_bands())["co2"].level == "stale"
    verdict = room.verdicts(bands=strict_bands())["co2"]
    assert verdict.advice == ADVICE["co2"]["stale"]
    assert verdict.reading == "950 ppm"


def test_the_co2_confirming_window_uses_the_bands_too():
    room = Room()
    room.co2(1300, minutes=CO2_PERSIST_MINUTES)
    assert room.verdicts()["co2"].level == "stale"
    memory_room = Room()
    memory_room.co2(1300, minutes=CO2_PERSIST_MINUTES)
    assert memory_room.verdicts(bands=strict_bands())["co2"].level == "poor"
    unconfirmed = Room()
    unconfirmed.co2(1300, minutes=CO2_PERSIST_MINUTES - 1)
    assert unconfirmed.verdicts(bands=strict_bands())["co2"].level == "stale"


def test_the_co2_margin_is_taken_inside_the_bands_limit():
    room = Room()
    room.co2(1000, minutes=5)
    assert room.verdicts(bands=strict_bands())["co2"].level == "stale"
    room.later(5)
    room.co2(limit(STRICT_CO2_PPM_LIMITS, "fair") - CO2_MARGIN_PPM + 10, minutes=5)
    assert room.verdicts(bands=strict_bands())["co2"].level == "stale"
    room.later(5)
    room.co2(limit(STRICT_CO2_PPM_LIMITS, "fair") - CO2_MARGIN_PPM, minutes=5)
    assert room.verdicts(bands=strict_bands())["co2"].level == "fair"


def test_particles_take_their_levels_from_the_bands():
    room = Room()
    room.pm2_5(30, minutes=15)
    assert room.verdicts()["particles"].level == "fair"
    verdict = room.verdicts(bands=strict_bands())["particles"]
    assert verdict.level == "stale"
    assert verdict.advice == ADVICE["particles"]["stale"]


def test_the_particles_confirming_hour_uses_the_bands_too():
    room = Room()
    room.pm2_5(50, minutes=PARTICLES_CONFIRM_MINUTES)
    assert room.verdicts()["particles"].level == "stale"
    confirmed = Room()
    confirmed.pm2_5(50, minutes=PARTICLES_CONFIRM_MINUTES)
    assert confirmed.verdicts(bands=strict_bands())["particles"].level == "poor"
    quarter = Room()
    quarter.series("particles", [5] * (PARTICLES_CONFIRM_MINUTES - 15) + [50] * 15)
    quarter.conditions.note_pmsa003i(particles(50), 0)
    assert quarter.verdicts(bands=strict_bands())["particles"].level == "stale"


def test_the_particles_margin_is_a_tenth_of_the_bands_limit():
    room = Room()
    room.pm2_5(30, minutes=15)
    assert room.verdicts(bands=strict_bands())["particles"].level == "stale"
    fair_limit = limit(STRICT_PM2_5_UG_PER_M3_LIMITS, "fair")
    room.later(15)
    room.pm2_5(round(fair_limit * 0.9) + 1, minutes=15)
    assert room.verdicts(bands=strict_bands())["particles"].level == "stale"
    room.later(15)
    room.pm2_5(round(fair_limit * 0.9), minutes=15)
    assert room.verdicts(bands=strict_bands())["particles"].level == "fair"


def test_bands_for_one_reading_leave_the_other_alone():
    room = Room()
    room.co2(950, minutes=5)
    room.pm2_5(30, minutes=15)
    only_co2 = bands_from_config(VerdictLimits(co2_ppm=STRICT_CO2_PPM))
    verdicts = room.verdicts(bands=only_co2)
    assert verdicts["co2"].level == "stale"
    assert verdicts["particles"].level == "fair"


KELVIN_BANDS = bands_from_config(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))


def lit_room(reading: as7343.As7343Reading, now_s: int = EVENING_S) -> Room:
    """A room with a matrix, so that `reading` has a colour temperature."""
    room = Room(now_s)
    room.conditions.light_matrix = ONE_BAND_EACH
    room.conditions.note_as7343(reading)
    return room


def test_the_light_is_judged_on_its_temperature_when_the_config_gives_boundaries():
    # Every reading is 30% blue, which is poor by the share, so the level can only come from the temperature.
    for kelvin, level in ((2600, "fresh"), (3400, "fair"), (4400, "stale")):
        verdict = lit_room(reading_at(kelvin, blue_share=0.30)).verdicts(bands=KELVIN_BANDS)["light"]
        assert (verdict.level, verdict.reading, verdict.reason) == (level, f"{kelvin} K", f"Light {kelvin} K"), kelvin
    capped = lit_room(reading_at(6500, blue_share=0.1)).verdicts(bands=KELVIN_BANDS)["light"]
    assert capped.level == LIGHT_LEVEL_CAP and capped.advice == ADVICE["light"][LIGHT_LEVEL_CAP]


def test_the_shown_temperature_is_the_one_judged():
    assert lit_room(reading_at(2740)).verdicts(bands=KELVIN_BANDS)["light"].level == "fresh"
    assert lit_room(reading_at(2760)).verdicts(bands=KELVIN_BANDS)["light"].level == "fair"


def test_the_temperature_keeps_the_evening_window_and_the_ten_lux_floor():
    by_day = lit_room(reading_at(6500), now_s=NOON_S).verdicts(bands=KELVIN_BANDS)["light"]
    assert by_day.level is None and by_day.reading == "6500 K"
    dim = lit_room(reading_at(6500, total=LIGHT_FLOOR_MW_PER_M2 - 1)).verdicts(bands=KELVIN_BANDS)["light"]
    assert dim.level is None and dim.reading == "too dark"


def test_a_warmer_light_improves_the_level_only_once_it_is_twenty_mired_inside():
    room = lit_room(reading_at(3600))
    assert room.verdicts(bands=KELVIN_BANDS)["light"].level == "stale"
    # 3500 K is 286 mired, and 20 mired warmer is 3271 K.
    fake_clock.advance(LIGHT_AVERAGE_MS)
    room.conditions.note_as7343(reading_at(3300))
    assert room.verdicts(bands=KELVIN_BANDS)["light"].level == "stale"
    fake_clock.advance(LIGHT_AVERAGE_MS)
    room.conditions.note_as7343(reading_at(3200))
    assert room.verdicts(bands=KELVIN_BANDS)["light"].level == "fair"


def test_a_light_with_no_temperature_is_still_judged_on_its_blue_share():
    coloured = lit_room(reading_of_colour(0.30, 0.60, blue_share=0.25)).verdicts(bands=KELVIN_BANDS)["light"]
    assert (coloured.level, coloured.reading) == ("fair", "25% blue")


def test_a_level_from_the_temperature_never_holds_one_from_the_blue_share_or_the_other_way_round():
    # 27% blue is fair and 2700 K is fresh, but each is too near its limit to improve on a worse level of its own kind.
    coloured = reading_of_colour(0.30, 0.60, blue_share=0.27)
    warm = reading_at(2700, blue_share=0.30)
    room = Room(EVENING_S)
    room.conditions.light_matrix = ONE_BAND_EACH
    for reading, level in ((reading_at(4400), "stale"), (coloured, "fair"), (warm, "fresh")):
        fake_clock.advance(LIGHT_AVERAGE_MS)
        room.conditions.note_as7343(reading)
        card = light_card(room.conditions, EVENING_S, True, room.memory, KELVIN_BANDS)
        assert not isinstance(card, NoticeView)
        assert (room.verdicts(bands=KELVIN_BANDS)["light"].level, card.level) == (level, level)


def test_the_light_card_judges_as_home_does_but_keeps_all_five_levels():
    conditions = lit_room(reading_at(6500, blue_share=0.1)).conditions
    card = light_card(conditions, EVENING_S, True, VerdictMemory(), KELVIN_BANDS)
    assert not isinstance(card, NoticeView)
    assert (card.level, card.reason, card.advice) == ("foul", "Light 6500 K", ADVICE["light"]["foul"])
    by_share = light_card(conditions, EVENING_S, True, VerdictMemory())
    assert not isinstance(by_share, NoticeView)
    assert (by_share.level, by_share.reason) == ("fresh", "Blue light 10%")


def test_the_light_well_shows_the_temperature_in_its_own_colour():
    well = light_well(lit_room(reading_at(2720)).conditions)
    assert (well.value, well.word, well.colour) == ("2700", "warm", cct_colour(2700))
    assert well.irradiance is not None and well.message is None


def test_the_light_well_shows_a_coloured_light_without_a_temperature():
    well = light_well(lit_room(reading_of_colour(0.30, 0.60)).conditions)
    assert (well.value, well.word) == ("--", "coloured")
    assert well.colour is not None and well.colour[1] == 255


def test_the_light_boundaries_do_not_change_the_verdict_without_a_temperature():
    plain = Room(EVENING_S)
    plain.conditions.note_as7343(light_reading(0.30))
    with_kelvin = Room(EVENING_S)
    with_kelvin.conditions.note_as7343(light_reading(0.30))
    bands = bands_from_config(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))
    assert with_kelvin.verdicts(bands=bands)["light"] == plain.verdicts()["light"]


def test_a_boundary_too_large_for_a_float_judges_without_raising():
    bands = bands_from_config(VerdictLimits(co2_ppm=(1, 2, 3, 10**400), pm2_5_ug_per_m3=(1, 2, 3, 10**400)))
    # The history ignores a reading older than its newest minute, so each reading gets a room of its own.
    co2_room = Room()
    co2_room.co2(5000, minutes=CO2_PERSIST_MINUTES)
    assert co2_room.verdicts(bands=bands)["co2"].level == "poor"
    co2_room.later(CO2_PERSIST_MINUTES)
    co2_room.co2(0, minutes=5)
    assert co2_room.verdicts(bands=bands)["co2"].level in LEVELS
    particles_room = Room()
    particles_room.pm2_5(500, minutes=PARTICLES_CONFIRM_MINUTES)
    assert particles_room.verdicts(bands=bands)["particles"].level == "poor"
    particles_room.later(PARTICLES_CONFIRM_MINUTES)
    particles_room.pm2_5(0, minutes=15)
    assert particles_room.verdicts(bands=bands)["particles"].level in LEVELS


def example_config_text() -> str:
    # The tests run from the repository root, as `just test` does.
    with open("config/config.example.json") as example_file:
        return example_file.read()


def test_the_example_config_file_keeps_the_sourced_limits_and_gives_the_other_readings_some():
    limits = parse_config(example_config_text()).verdict_limits
    bands = bands_from_config(limits)
    assert limits.co2_ppm is not None and limits.pm2_5_ug_per_m3 is not None
    assert (bands.co2, bands.particles) == (CO2_LIMITS_PPM, PARTICLES_LIMITS_UG_PER_M3)
    for boundaries in (limits.gas_kohm, limits.light_kelvin, limits.humidity_percent, limits.pressure_hpa):
        assert boundaries is not None


def test_the_example_config_file_says_which_way_each_reading_goes_as_it_does_by_default():
    verdicts = json.loads(example_config_text())["verdicts"]
    ways = {key: section["higher_is_better"] for key, section in verdicts.items() if key != "humidity_percent"}
    assert ways == HIGHER_IS_BETTER


def test_advice_is_written_for_the_way_each_reading_goes_by_default():
    keys = {"co2": "co2_ppm", "particles": "pm2_5_ug_per_m3", "gas": "gas_kohm", "light": "light_kelvin"}
    assert {quantity: HIGHER_IS_BETTER[key] for quantity, key in keys.items()} == ADVICE_HIGHER_IS_BETTER


def test_the_example_config_file_lists_each_readings_levels_from_best_to_worst():
    # MicroPython's dictionaries keep no order, so this reads the text.
    stanza = example_config_text().split('"verdicts": {', 1)[1]
    listed = [word for word in stanza.split('"') if word in LEVELS]
    assert listed == list(BOUNDARY_LEVELS) * 6, listed


GAS_KOHM = (50, 30, 15, 8)


def gas_bands(boundaries: tuple = GAS_KOHM) -> Bands:
    return bands_from_config(VerdictLimits(gas_kohm=boundaries))


def gas_verdict(room: Room, bands: Bands) -> ReadingVerdict:
    return room.verdicts(bands=bands)["gas"]


def test_gas_advice_names_the_smell_and_the_fresh_air():
    assert ADVICE["gas"] == {
        "stale": "Open a window",
        "poor": "Find the smell, air out",
        "foul": "Air the whole room now",
    }


def test_the_gas_boundaries_are_kohm_as_given_the_lowest_value_of_each_level():
    assert gas_bands().gas_kohm == (("fresh", 50), ("fair", 30), ("stale", 15), ("poor", 8))
    assert gas_bands((50, 30, 15, 7.5)).gas_kohm == (("fresh", 50), ("fair", 30), ("stale", 15), ("poor", 7.5))
    assert gas_bands().co2 == CO2_LIMITS_PPM and gas_bands().particles == PARTICLES_LIMITS_UG_PER_M3
    assert gas_bands() != DEFAULT_BANDS and gas_bands() == gas_bands() and gas_bands() != gas_bands((50, 30, 15, 7))


def test_a_lower_gas_resistance_is_a_worse_level():
    expected = (
        (60, "fresh"),
        (50, "fresh"),
        (49.9, "fair"),
        (30, "fair"),
        (29.9, "stale"),
        (15, "stale"),
        (14.9, "poor"),
        (8, "poor"),
        (7.9, "foul"),
        (1, "foul"),
    )
    for kohm, level in expected:
        room = Room()
        room.gas(kohm, minutes=GAS_AVERAGE_MINUTES)
        assert gas_verdict(room, gas_bands()).level == level, (kohm, level)


def test_a_boundary_in_kohm_compares_directly_with_a_reading_in_kohm():
    bands = gas_bands((50, 20, 15, 8))
    at_boundary = Room()
    at_boundary.gas(20.0, minutes=GAS_AVERAGE_MINUTES)
    # Conditions keeps the gas resistance in kohm, so a boundary of 20 sits on a reading of 20.0 kohm.
    assert at_boundary.conditions.latest_value("gas") == 20.0
    assert gas_verdict(at_boundary, bands).level == "fair"
    below = Room()
    below.gas(19.9, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(below, bands).level == "stale"
    thousand_times_too_big = Room()
    thousand_times_too_big.gas(20_000.0, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(thousand_times_too_big, bands).level == "fresh"


def test_a_mean_that_the_history_keeps_just_under_a_boundary_still_counts_as_on_it():
    # The history keeps single-precision floats, so five minutes of 20.3 average 20.2999994.
    for boundary in (20.3, 33.7, 50.1, 19.9):
        bands = gas_bands((boundary + 20, boundary, boundary - 5, boundary - 10))
        room = Room()
        room.gas(boundary, minutes=GAS_AVERAGE_MINUTES)
        assert gas_verdict(room, bands).level == "fair", boundary


def test_gas_is_judged_on_its_five_minute_mean_and_names_it_in_kohm():
    room = Room()
    room.series("gas", [60, 60, 60, 60, 5])
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 5000.0, True, True))
    fake_clock.advance(GAS_SETTLE_MS)
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 5000.0, True, True))
    verdict = gas_verdict(room, gas_bands())
    assert verdict.reading == "49.0 kohm"
    assert verdict.level == "fair"
    assert verdict.reason == "Gas 49.0 kohm over 5 min"
    assert verdict.advice is None


def test_gas_advice_comes_with_stale_or_worse():
    for kohm, level, advice in (
        (20, "stale", ADVICE["gas"]["stale"]),
        (10, "poor", ADVICE["gas"]["poor"]),
        (5, "foul", ADVICE["gas"]["foul"]),
        (40, "fair", None),
        (80, "fresh", None),
    ):
        room = Room()
        room.gas(kohm, minutes=GAS_AVERAGE_MINUTES)
        verdict = gas_verdict(room, gas_bands())
        assert (verdict.level, verdict.advice) == (level, advice), kohm


def test_without_gas_boundaries_the_gas_has_no_level_however_much_history_there_is():
    room = Room()
    room.gas(5, minutes=GAS_AVERAGE_MINUTES)
    verdict = room.verdicts()["gas"]
    assert verdict.level is None and verdict.advice is None
    assert verdict.reading == "5.0 kohm"
    assert room.verdicts(bands=bands_from_config(VerdictLimits(co2_ppm=STRICT_CO2_PPM)))["gas"].level is None


def test_gas_settles_for_thirty_minutes_even_with_boundaries():
    room = Room()
    room.gas(5, minutes=GAS_AVERAGE_MINUTES, settled=False)
    verdict = gas_verdict(room, gas_bands())
    assert verdict.reading == "settling" and verdict.level is None
    # The first note has gone by then, so each check notes the reading again, which leaves the first age alone.
    fake_clock.advance(GAS_SETTLE_MS - 1)
    room.gas(5, minutes=GAS_AVERAGE_MINUTES, settled=False)
    verdict = gas_verdict(room, gas_bands())
    assert verdict.reading == "settling" and verdict.level is None
    fake_clock.advance(1)
    room.gas(5, minutes=GAS_AVERAGE_MINUTES, settled=False)
    assert gas_verdict(room, gas_bands()).level == "foul"


def test_gas_with_no_minute_mean_yet_shows_the_reading_and_no_level():
    room = Room()
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 52_340.0, True, True))
    fake_clock.advance(GAS_SETTLE_MS)
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 45.0, 52_340.0, True, True))
    verdict = gas_verdict(room, gas_bands())
    assert verdict.reading == "52.3 kohm"
    assert verdict.level is None


def test_gas_worsens_at_once():
    room = Room()
    room.gas(60, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "fresh"
    room.later(GAS_AVERAGE_MINUTES)
    room.gas(14, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "poor"


def test_gas_improves_only_once_ten_per_cent_past_the_better_levels_boundary():
    fair_boundary = GAS_KOHM[1]
    room = Room()
    room.gas(20, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "stale"
    # Just over the boundary of fair is not enough, and neither is a hair under a tenth past it.
    for kohm in (fair_boundary + 0.5, fair_boundary * (1 + GAS_MARGIN_FRACTION) - 0.5):
        room.later(GAS_AVERAGE_MINUTES)
        room.gas(kohm, minutes=GAS_AVERAGE_MINUTES)
        assert gas_verdict(room, gas_bands()).level == "stale", kohm
    room.later(GAS_AVERAGE_MINUTES)
    room.gas(fair_boundary * (1 + GAS_MARGIN_FRACTION) + 0.5, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "fair"


def test_a_gas_level_improves_one_step_to_the_best_level_that_the_margin_allows():
    room = Room()
    room.gas(5, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "foul"
    room.later(GAS_AVERAGE_MINUTES)
    room.gas(70, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, gas_bands()).level == "fresh"


def test_the_gas_memory_is_dropped_when_the_reading_goes():
    negated = (("fresh", -50), ("fair", -30), ("stale", -15), ("poor", -8))
    room = Room()
    room.memory.settle("gas", "stale", -20, negated, lambda boundary: 3)
    assert room.memory.settle("gas", "fair", -29, negated, lambda boundary: 3) == "stale", "held by the margin"
    gas_verdict(room, gas_bands())  # no gas reading at all
    assert room.memory.settle("gas", "fair", -29, negated, lambda boundary: 3) == "fair"


def test_the_gas_memory_is_dropped_when_there_is_no_mean_to_judge():
    negated = (("fresh", -50), ("fair", -30), ("stale", -15), ("poor", -8))
    room = Room()
    room.memory.settle("gas", "stale", -20, negated, lambda boundary: 3)
    reading = bme690.Bme690Reading(21.0, 101_300.0, 45.0, 52_340.0, True, True)
    room.conditions.note_bme690(reading)
    fake_clock.advance(GAS_SETTLE_MS)
    room.conditions.note_bme690(reading)
    assert gas_verdict(room, gas_bands()).level is None, "a reading with no minute means has no level"
    assert room.memory.settle("gas", "fair", -29, negated, lambda boundary: 3) == "fair"


def test_the_worst_gas_decides_home_and_names_itself_on_the_card():
    room = Room()
    room.gas(5, minutes=GAS_AVERAGE_MINUTES)
    room.co2(450, minutes=1)
    room.pm2_5(3, minutes=1)
    verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, gas_bands())
    chosen = worst(verdicts)
    assert chosen is not None and chosen.quantity == "gas"
    card = card_view(verdicts)
    assert (card.level, card.reason, card.advice) == ("foul", "Gas 5.0 kohm over 5 min", ADVICE["gas"]["foul"])


def test_a_tie_with_gas_goes_to_the_reading_first_in_tile_order():
    room = Room()
    room.gas(20, minutes=GAS_AVERAGE_MINUTES)
    room.co2(1200, minutes=1)
    verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, gas_bands())
    chosen = worst(verdicts)
    assert chosen is not None and chosen.level == "stale" and chosen.quantity == "co2"


def test_gas_boundaries_too_large_for_a_float_judge_without_raising():
    bands = gas_bands((10**400, 30, 15, 8))
    room = Room()
    room.gas(20, minutes=GAS_AVERAGE_MINUTES)
    assert gas_verdict(room, bands).level in LEVELS


HUMIDITY_PERCENT = ((40, 60), (30, 65), (25, 75), (20, 85))
PRESSURE_HPA = (1000, 1010, 1020, 1030)
FALLING_PRESSURE_HPA = (1020, 1000, 980, 960)


def humidity_bands(ranges: tuple = HUMIDITY_PERCENT) -> Bands:
    return bands_from_config(VerdictLimits(humidity_percent=ranges))


def pressure_bands(boundaries: tuple = PRESSURE_HPA) -> Bands:
    return bands_from_config(VerdictLimits(pressure_hpa=boundaries))


def humidity_verdict(room: Room, bands: "Bands | None" = None) -> ReadingVerdict:
    return room.verdicts(bands=bands or humidity_bands())["humidity"]


def pressure_verdict(room: Room, bands: "Bands | None" = None) -> ReadingVerdict:
    return room.verdicts(bands=bands or pressure_bands())["pressure"]


def test_the_humidity_and_pressure_boundaries_pair_each_with_its_level_and_leave_the_others():
    bands = humidity_bands()
    assert bands.humidity_percent == (("fresh", (40, 60)), ("fair", (30, 65)), ("stale", (25, 75)), ("poor", (20, 85)))
    assert bands.pressure_hpa is None and bands.co2 == CO2_LIMITS_PPM
    bands = pressure_bands()
    assert bands.pressure_hpa == (("fresh", 1000), ("fair", 1010), ("stale", 1020), ("poor", 1030))
    assert bands.humidity_percent is None
    assert DEFAULT_BANDS.humidity_percent is None and DEFAULT_BANDS.pressure_hpa is None
    assert humidity_bands() != DEFAULT_BANDS and pressure_bands() != DEFAULT_BANDS


def test_boundaries_for_the_humidity_or_the_pressure_bring_both_after_the_others():
    room = Room()
    room.humidity(47)
    room.pressure(1013)
    assert set(room.verdicts()) == {"co2", "particles", "gas", "light"}
    for bands, judged, unjudged in (
        (humidity_bands(), "humidity", "pressure"),
        (pressure_bands(), "pressure", "humidity"),
    ):
        verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, bands)
        quantities = [verdict.quantity for verdict in verdicts]
        assert quantities == ["co2", "particles", "gas", "light", "humidity", "pressure"]
        by_quantity = {verdict.quantity: verdict for verdict in verdicts}
        assert by_quantity[judged].level is not None and by_quantity[unjudged].level is None
        assert (by_quantity["humidity"].reading, by_quantity["pressure"].reading) == ("47 %RH", "1013 hPa")


def test_humidity_is_judged_against_both_ends_of_each_range():
    for percent, level in (
        (50, "fresh"),
        (40, "fresh"),
        (60, "fresh"),
        (39, "fair"),
        (61, "fair"),
        (30, "fair"),
        (65, "fair"),
        (29, "stale"),
        (66, "stale"),
        (24, "poor"),
        (76, "poor"),
        (19, "foul"),
        (86, "foul"),
    ):
        room = Room()
        room.humidity(percent)
        assert humidity_verdict(room).level == level, (percent, level)


def test_dry_air_and_damp_air_bring_different_advice():
    for percent, advice in (
        (29, "Turn the heating down"),
        (24, "Use a humidifier"),
        (19, "Use a humidifier now"),
        (66, "Open a window"),
        (76, "Open windows wide"),
        (86, "Air the whole room now"),
        (35, None),
        (62, None),
        (50, None),
    ):
        room = Room()
        room.humidity(percent)
        assert humidity_verdict(room).advice == advice, percent


def test_humidity_improves_only_once_it_is_a_margin_inside_the_better_range():
    for worse, on_the_edge, inside in (
        (66, 65 - HUMIDITY_MARGIN_PERCENT + 1, 65 - HUMIDITY_MARGIN_PERCENT),
        (29, 30 + HUMIDITY_MARGIN_PERCENT - 1, 30 + HUMIDITY_MARGIN_PERCENT),
    ):
        room = Room()
        for percent, level in ((worse, "stale"), (on_the_edge, "stale"), (inside, "fair")):
            room.humidity(percent)
            assert humidity_verdict(room).level == level, percent
            room.later(HUMIDITY_AVERAGE_MINUTES)


def test_air_that_goes_from_damp_to_dry_takes_the_dry_level_at_once():
    room = Room()
    room.humidity(90)
    assert humidity_verdict(room).level == "foul"
    room.later(HUMIDITY_AVERAGE_MINUTES)
    room.humidity(35)
    assert humidity_verdict(room).level == "fair"
    room.later(HUMIDITY_AVERAGE_MINUTES)
    room.humidity(28)
    verdict = humidity_verdict(room)
    assert (verdict.level, verdict.advice) == ("stale", "Turn the heating down")


def test_ranges_left_open_on_the_dry_side_judge_damp_alone():
    bands = humidity_bands(((0, 60), (0, 65), (0, 75), (0, 85)))
    for percent, level in ((3, "fresh"), (60, "fresh"), (66, "stale")):
        room = Room()
        room.humidity(percent)
        assert humidity_verdict(room, bands).level == level, percent


def test_humidity_and_pressure_are_judged_on_their_five_minute_means():
    room = Room()
    room.humidity(50)
    room.series("humidity", [70, 70, 70, 70, 50])
    room.later(HUMIDITY_AVERAGE_MINUTES)
    room.series("humidity", [70, 70, 70, 70, 50])
    verdict = humidity_verdict(room)
    assert (verdict.reading, verdict.level) == ("66 %RH", "stale")
    assert verdict.reason == "Humidity 66 %RH over 5 min"
    room.pressure(1010)
    room.later(PRESSURE_AVERAGE_MINUTES)
    room.series("pressure", [1025, 1025, 1025, 1025, 1000])
    verdict = pressure_verdict(room)
    assert (verdict.reading, verdict.level) == ("1020 hPa", "stale")
    assert verdict.reason == "Pressure 1020 hPa over 5 min"


def test_the_pressure_goes_the_way_its_boundaries_do_and_brings_no_advice():
    for boundaries, expected in (
        (
            PRESSURE_HPA,
            (
                (960, "fresh"),
                (1000, "fresh"),
                (1001, "fair"),
                (1010, "fair"),
                (1011, "stale"),
                (1030, "poor"),
                (1031, "foul"),
            ),
        ),
        (
            FALLING_PRESSURE_HPA,
            (
                (1035, "fresh"),
                (1020, "fresh"),
                (1019, "fair"),
                (1000, "fair"),
                (999, "stale"),
                (960, "poor"),
                (959, "foul"),
            ),
        ),
    ):
        for hpa, level in expected:
            room = Room()
            room.pressure(hpa)
            verdict = pressure_verdict(room, pressure_bands(boundaries))
            assert (verdict.level, verdict.advice) == (level, None), (boundaries, hpa)


def test_the_pressure_judged_is_the_one_on_the_tile():
    room = Room()
    room.pressure(1000.4)
    verdict = pressure_verdict(room)
    assert (verdict.reading, verdict.level) == ("1000 hPa", "fresh")


def test_pressure_improves_only_once_it_is_a_margin_past_the_better_boundary():
    for boundaries, worse, better_boundary, towards_better in (
        (PRESSURE_HPA, 1011, 1010, -1),
        (FALLING_PRESSURE_HPA, 999, 1000, 1),
    ):
        room = Room()
        on_the_edge = better_boundary + towards_better * (PRESSURE_MARGIN_HPA - 1)
        inside = better_boundary + towards_better * PRESSURE_MARGIN_HPA
        for hpa, level in ((worse, "stale"), (on_the_edge, "stale"), (inside, "fair")):
            room.pressure(hpa)
            assert pressure_verdict(room, pressure_bands(boundaries)).level == level, hpa
            room.later(PRESSURE_AVERAGE_MINUTES)


def test_humidity_and_pressure_with_no_minute_mean_show_the_reading_and_no_level():
    room = Room()
    room.conditions.note_bme690(bme690.Bme690Reading(21.0, 101_300.0, 90.0, 52_340.0, True, True))
    humidity = humidity_verdict(room)
    assert (humidity.reading, humidity.level, humidity.advice) == ("90 %RH", None, None)
    pressure = pressure_verdict(room)
    assert (pressure.reading, pressure.level) == ("1013 hPa", None)


def test_a_humidity_or_pressure_that_goes_leaves_no_level_to_hold_the_next_one():
    bands = bands_from_config(VerdictLimits(humidity_percent=HUMIDITY_PERCENT, pressure_hpa=PRESSURE_HPA))
    damp = tuple((level, ends[1]) for level, ends in humidity_bands().humidity_percent or ())
    dry = tuple((level, -ends[0]) for level, ends in humidity_bands().humidity_percent or ())
    high = pressure_bands().pressure_hpa or ()
    room = Room()
    held = (("humidity damp", 64, damp), ("humidity dry", -31, dry), ("pressure", 1010, high))
    for key, value, limits in held:
        room.memory.settle(key, "stale", value, limits, lambda limit: 2)
        assert room.memory.settle(key, "fair", value, limits, lambda limit: 2) == "stale", key
    verdicts = room.verdicts(bands=bands)
    assert (verdicts["humidity"].reading, verdicts["pressure"].reading) == ("--", "--")
    for key, value, limits in held:
        assert room.memory.settle(key, "fair", value, limits, lambda limit: 2) == "fair", key


def test_humidity_can_decide_the_card_and_pressure_never_does():
    room = Room()
    room.humidity(70)
    room.pressure(1040)
    room.co2(450, minutes=1)
    bands = bands_from_config(VerdictLimits(humidity_percent=HUMIDITY_PERCENT, pressure_hpa=PRESSURE_HPA))
    verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, bands)
    assert room.verdicts(bands=bands)["pressure"].level == "foul"
    card = card_view(verdicts)
    assert (card.level, card.reason, card.advice) == ("stale", "Humidity 70 %RH over 5 min", "Open a window")


# For each reading, its key in the config file and boundaries that put the room of `room_with_every_reading()` at `stale`.
STALE_LIMITS = {
    "co2": ("co2_ppm", (400, 800, 1500, 2000)),
    "particles": ("pm2_5_ug_per_m3", (5, 10, 40, 60)),
    "gas": ("gas_kohm", (50, 30, 15, 8)),
    "light": ("light_kelvin", (2700, 3500, 20_000, 30_000)),
    "humidity": ("humidity_percent", HUMIDITY_PERCENT),
    "pressure": ("pressure_hpa", PRESSURE_HPA),
}


def room_with_every_reading() -> Room:
    room = Room()
    room.conditions.light_matrix = ONE_BAND_EACH
    # The gas comes first, because its plate settles for half an hour, after which the other readings would be stale.
    room.gas(20, minutes=GAS_AVERAGE_MINUTES)
    room.co2(1200, minutes=5)
    room.pm2_5(20, minutes=15)
    room.humidity(70)
    room.pressure(1015)
    room.conditions.note_as7343(reading_at(6500))
    return room


def test_a_reading_that_the_file_switches_off_keeps_its_level_and_never_decides():
    for quantity, (key, boundaries) in STALE_LIMITS.items():
        for decides, card_level in (({key: True}, "stale"), ({key: False}, None)):
            room = room_with_every_reading()
            bands = bands_from_config(VerdictLimits(decides=decides, **{key: boundaries}))
            verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, bands)
            verdict = next(verdict for verdict in verdicts if verdict.quantity == quantity)
            assert verdict.level == "stale", (quantity, verdict.level, verdict.reading)
            card = card_view([verdict], bands)
            assert card.level == card_level, (quantity, decides, card.level)


def test_the_next_worst_reading_decides_when_the_worst_is_switched_off():
    room = Room()
    room.co2(1800, minutes=CO2_PERSIST_MINUTES)
    room.humidity(64)
    for decides, decided_by in ((None, "co2"), ({"co2_ppm": False}, "humidity")):
        bands = bands_from_config(VerdictLimits(humidity_percent=HUMIDITY_PERCENT, decides=decides))
        verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, bands)
        chosen = worst(verdicts, bands)
        assert chosen is not None and chosen.quantity == decided_by, decided_by


def test_without_a_verdict_key_every_reading_decides_but_the_pressure():
    assert TILE_ONLY_QUANTITIES == ("pressure",)
    assert DEFAULT_BANDS.tile_only == TILE_ONLY_QUANTITIES
    every_key = {key: boundaries for key, boundaries in STALE_LIMITS.values()}
    assert bands_from_config(VerdictLimits(**every_key)).tile_only == TILE_ONLY_QUANTITIES
    spelt_out = {key: quantity != "pressure" for quantity, (key, _boundaries) in STALE_LIMITS.items()}
    assert bands_from_config(VerdictLimits(decides=spelt_out)) == DEFAULT_BANDS


def test_bands_that_differ_only_in_what_may_decide_are_not_equal():
    assert bands_from_config(VerdictLimits(decides={"co2_ppm": False})) != DEFAULT_BANDS
    assert bands_from_config(VerdictLimits(decides={"pressure_hpa": True})).tile_only == ()


def test_the_example_config_file_gives_every_reading_a_verdict_and_switches_off_gas_and_pressure():
    decides = parse_config(example_config_text()).verdict_limits.decides
    off = {"gas_kohm", "pressure_hpa"}
    assert decides == {key: key not in off for key, _boundaries in STALE_LIMITS.values()}


def test_with_only_the_pressure_to_judge_the_card_waits():
    room = Room()
    room.pressure(1040)
    verdicts = reading_verdicts(room.conditions, room.history, room.now_s, True, room.memory, pressure_bands())
    assert worst(verdicts) is None and card_view(verdicts).level is None


# The config file's `higher_is_better` turns a reading round, and its boundaries then run the other way.
HIGHER_IS_BETTER_CO2_PPM = (1800, 1200, 900, 700)


def test_co2_can_go_the_other_way_with_its_confirming_window_and_margin():
    bands = bands_from_config(VerdictLimits(co2_ppm=HIGHER_IS_BETTER_CO2_PPM))
    for ppm, level in ((1800, "fresh"), (1799, "fair"), (1199, "stale"), (899, "poor"), (699, "foul")):
        room = Room()
        room.co2(ppm, minutes=CO2_PERSIST_MINUTES)
        assert room.verdicts(bands=bands)["co2"].level == level, ppm
    # One better minute in the window keeps the level at stale.
    room = Room()
    room.series("co2", [2000] + [800] * (CO2_PERSIST_MINUTES - 1))
    room.conditions.note_scd41(scd41.Scd41Reading(800, 21.0, 40.0))
    assert room.verdicts(bands=bands)["co2"].level == "stale"
    for ppm, level in ((1200 + CO2_MARGIN_PPM - 10, "stale"), (1200 + CO2_MARGIN_PPM, "fair")):
        room.later(5)
        room.co2(ppm, minutes=5)
        assert room.verdicts(bands=bands)["co2"].level == level, ppm


def test_particles_can_go_the_other_way_with_their_confirming_hour_and_margin():
    bands = bands_from_config(VerdictLimits(pm2_5_ug_per_m3=(60, 40, 20, 10)))
    for ug_per_m3, level in ((60, "fresh"), (59, "fair"), (39, "stale"), (19, "poor"), (9, "foul")):
        room = Room()
        room.pm2_5(ug_per_m3, minutes=PARTICLES_CONFIRM_MINUTES)
        assert room.verdicts(bands=bands)["particles"].level == level, ug_per_m3
    room = Room()
    room.pm2_5(5, minutes=15)
    assert room.verdicts(bands=bands)["particles"].level == "stale", "no hour confirms it yet"
    for ug_per_m3, level in ((43, "stale"), (44, "fair")):
        room.later(15)
        room.pm2_5(ug_per_m3, minutes=15)
        assert room.verdicts(bands=bands)["particles"].level == level, ug_per_m3


def test_gas_can_go_the_other_way():
    bands = gas_bands((8, 15, 30, 50))
    for kohm, level in ((8, "fresh"), (8.1, "fair"), (30, "stale"), (50, "poor"), (50.1, "foul")):
        room = Room()
        room.gas(kohm, minutes=GAS_AVERAGE_MINUTES)
        assert gas_verdict(room, bands).level == level, kohm


COOL_IS_BETTER = bands_from_config(VerdictLimits(light_kelvin=(6000, 5000, 4000, 3000)))


def test_the_light_can_go_the_other_way():
    for kelvin, level in ((6100, "fresh"), (5100, "fair"), (4100, "stale")):
        verdict = lit_room(reading_at(kelvin)).verdicts(bands=COOL_IS_BETTER)["light"]
        assert (verdict.level, verdict.reason) == (level, f"Light {kelvin} K"), kelvin
    room = lit_room(reading_at(2800))
    assert room.verdicts(bands=COOL_IS_BETTER)["light"].level == LIGHT_LEVEL_CAP
    card = light_card(room.conditions, EVENING_S, True, room.memory, COOL_IS_BETTER)
    assert not isinstance(card, NoticeView) and card.level == "foul"


def test_a_cooler_light_improves_only_once_it_is_a_margin_past_the_boundary_when_cooler_is_better():
    room = lit_room(reading_at(4400))
    assert room.verdicts(bands=COOL_IS_BETTER)["light"].level == "stale"
    # 5000 K is 200 mired, and the light 20 mired cooler is 180 mired, which is 5556 K. The light 20 mired warmer is only
    # 455 K away, so the margin has to be measured towards cool.
    for kelvin, level in ((5300, "stale"), (5500, "stale"), (5600, "fair")):
        fake_clock.advance(LIGHT_AVERAGE_MS)
        room.conditions.note_as7343(reading_at(kelvin))
        assert room.verdicts(bands=COOL_IS_BETTER)["light"].level == level, kelvin


def test_a_light_with_no_temperature_has_no_level_when_cooler_is_better():
    # The blue share's limits say that less blue is better, which contradicts the file.
    room = lit_room(reading_of_colour(0.30, 0.60, blue_share=0.25))
    verdict = room.verdicts(bands=COOL_IS_BETTER)["light"]
    assert (verdict.level, verdict.advice, verdict.reading) == (None, None, "25% blue")
    card = light_card(room.conditions, EVENING_S, True, room.memory, COOL_IS_BETTER)
    assert not isinstance(card, NoticeView)
    assert (card.level, card.reason, card.advice) == (None, "No temperature to judge", None)
    by_day = light_card(room.conditions, NOON_S, True, room.memory, COOL_IS_BETTER)
    assert by_day == card, "a light with no level does not count from any hour"


def test_advice_written_for_one_direction_never_comes_with_the_other():
    bands = bands_from_config(
        VerdictLimits(
            co2_ppm=HIGHER_IS_BETTER_CO2_PPM,
            pm2_5_ug_per_m3=(60, 40, 20, 10),
            gas_kohm=(8, 15, 30, 50),
            light_kelvin=(6000, 5000, 4000, 3000),
        )
    )
    room = lit_room(reading_at(2800))
    # The gas goes first, because it moves the clock on by the time that its plate takes to settle.
    room.gas(60, minutes=GAS_AVERAGE_MINUTES)
    room.co2(500, minutes=CO2_PERSIST_MINUTES)
    room.pm2_5(5, minutes=PARTICLES_CONFIRM_MINUTES)
    room.conditions.note_as7343(reading_at(2800))
    for quantity, verdict in room.verdicts(bands=bands).items():
        assert verdict.level is not None and LEVELS.index(verdict.level) >= 2, quantity
        assert verdict.advice is None, quantity
    for kelvin in (2800, 5100, 6100):
        card = light_card(lit_room(reading_at(kelvin)).conditions, EVENING_S, True, VerdictMemory(), bands)
        assert not isinstance(card, NoticeView) and card.advice is None, kelvin


def test_boundaries_too_large_for_a_float_judge_either_way_without_raising():
    for boundaries in ((10**400, 30, 15, 8), (1, 2, 3, 10**400)):
        bands = bands_from_config(
            VerdictLimits(
                co2_ppm=boundaries,
                pm2_5_ug_per_m3=boundaries,
                gas_kohm=boundaries,
                light_kelvin=boundaries,
                pressure_hpa=boundaries,
            )
        )
        room = lit_room(reading_at(4400))
        for value in (20, 500):
            room.gas(value, minutes=GAS_AVERAGE_MINUTES)
            room.co2(value, minutes=CO2_PERSIST_MINUTES)
            room.pm2_5(value, minutes=PARTICLES_CONFIRM_MINUTES)
            room.pressure(value)
            room.conditions.note_as7343(reading_at(4400))
            for quantity, verdict in room.verdicts(bands=bands).items():
                assert quantity == "humidity" or verdict.level in LEVELS, (boundaries, quantity)
            room.later(PARTICLES_CONFIRM_MINUTES)
