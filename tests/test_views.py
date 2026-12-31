"""Tests for miasma.views: what each tile, header, notice and chart shows, worked out from the conditions and the
history, with no display."""

import fake_clock
from sample_light import ONE_BAND_EACH, reading_at, reading_of_colour

from miasma.conditions import LIGHT_AVERAGE_MS, MISSING_AFTER_MS, Conditions
from miasma.history import History
from miasma.local_time import epoch_from_civil
from miasma.sensors import as3935, as7343, bme690, icp10125, pmsa003i, scd41
from miasma.views import (
    INTERFERENCE_DISTURBERS,
    INTERFERENCE_WINDOW_MS,
    LIGHTNING_NOTICE_MS,
    NOTICE_PERIOD_S,
    NOTICE_SHOW_S,
    chart_scale,
    history_view,
    home_header,
    home_notice,
    light_tile,
    metric_tile,
)

NOW_S = epoch_from_civil(2026, 12, 16, 14, 32, 10)


def visible_irradiance(each_band: float) -> "dict[str, float]":
    return {name: each_band for name in as7343.CHANNELS_BY_WAVELENGTH}


def as7343_reading(irradiance: "dict[str, float] | None") -> as7343.As7343Reading:
    return as7343.As7343Reading({}, irradiance, irradiance, irradiance is None, as7343.DEFAULT_GAIN, 100.0)


def test_the_home_header_shows_uk_time_and_the_date():
    header = home_header(True, NOW_S)
    assert (header.title, header.aside) == ("14:32", "Wed 16 Dec")
    summer = home_header(True, epoch_from_civil(2026, 7, 1, 14, 32))
    assert summer.title == "15:32"


def test_the_home_header_shows_dashes_and_no_status_while_the_clock_is_not_set():
    header = home_header(False, 1000)
    assert header.title == "--:--"
    assert header.aside is None


def test_a_missing_quantity_shows_dashes_and_its_unit():
    tile = metric_tile("co2", Conditions(), History(), NOW_S)
    assert (tile.label, tile.value, tile.unit, tile.trend, tile.stale) == ("CO2", "--", "ppm", None, False)


def test_each_quantity_has_its_home_precision():
    conditions = Conditions()
    conditions.note_icp10125(icp10125.Icp10125Reading(101_362.0, 19.0))
    conditions.note_bme690(bme690.Bme690Reading(21.44, 101_300.0, 47.6, 52_300.0, True, True))
    conditions.note_scd41(scd41.Scd41Reading(612, 22.0, 40.0))
    history = History()
    assert metric_tile("pressure", conditions, history, NOW_S).value == "1014"
    assert metric_tile("temperature", conditions, history, NOW_S).value == "21.4"
    assert metric_tile("temperature", conditions, history, NOW_S).unit == "\u00b0C"
    assert metric_tile("humidity", conditions, history, NOW_S).value == "48"
    assert metric_tile("co2", conditions, history, NOW_S).value == "612"


def test_a_stale_reading_keeps_its_value_but_says_so():
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(612, 22.0, 40.0))
    fake_clock.advance(30_000)
    tile = metric_tile("co2", conditions, History(), NOW_S)
    assert tile.value == "612"
    assert tile.stale
    fake_clock.advance(MISSING_AFTER_MS)
    assert metric_tile("co2", conditions, History(), NOW_S).value == "--"


def test_pressure_shows_its_change_over_three_hours():
    history = History()
    three_hours_ago_s = NOW_S - 3 * 3600
    history.add("pressure", 1012.6, three_hours_ago_s)
    conditions = Conditions()
    conditions.note_icp10125(icp10125.Icp10125Reading(101_301.0, 19.0))
    tile = metric_tile("pressure", conditions, history, NOW_S)
    assert tile.change == "+0.4"
    assert tile.trend == "up"


def test_a_pressure_change_under_a_tenth_is_flat():
    history = History()
    history.add("pressure", 1013.04, NOW_S - 3 * 3600)
    conditions = Conditions()
    conditions.note_icp10125(icp10125.Icp10125Reading(101_300.0, 19.0))
    tile = metric_tile("pressure", conditions, history, NOW_S)
    assert tile.trend == "flat"
    assert tile.change == "+0.0"


def test_pressure_has_no_trend_without_three_hours_of_history():
    conditions = Conditions()
    conditions.note_icp10125(icp10125.Icp10125Reading(101_300.0, 19.0))
    tile = metric_tile("pressure", conditions, History(), NOW_S)
    assert tile.trend is None
    assert tile.change is None


def test_other_quantities_compare_with_fifteen_minutes_ago():
    history = History()
    history.add("co2", 600, NOW_S - 15 * 60)
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(900, 22.0, 40.0))
    assert metric_tile("co2", conditions, history, NOW_S).trend == "up"
    conditions.note_scd41(scd41.Scd41Reading(300, 22.0, 40.0))
    assert metric_tile("co2", conditions, history, NOW_S).trend == "down"
    conditions.note_scd41(scd41.Scd41Reading(601, 22.0, 40.0))
    assert metric_tile("co2", conditions, history, NOW_S).trend == "flat"


def test_settling_particles_show_a_countdown_in_place_of_a_value():
    conditions = Conditions()
    conditions.note_pmsa003i(pmsa003i.Pmsa003iReading((0, 0, 0, 0, 7, 0, 0, 0, 0, 0, 0, 0, 0)), 23)
    tile = metric_tile("particles", conditions, History(), NOW_S)
    assert tile.settling == (23, pmsa003i.WARM_UP_MS // 1000)
    conditions.note_pmsa003i(pmsa003i.Pmsa003iReading((0, 0, 0, 0, 7, 0, 0, 0, 0, 0, 0, 0, 0)), 0)
    tile = metric_tile("particles", conditions, History(), NOW_S)
    assert tile.settling is None
    assert (tile.value, tile.unit) == ("7", "ug/m3")


def test_the_light_tile_shows_the_temperature_to_the_nearest_hundred_with_its_word():
    conditions = Conditions()
    conditions.light_matrix = ONE_BAND_EACH
    for kelvin, shown_kelvin, word in ((2720, 2700, "warm"), (4180, 4200, "neutral"), (6460, 6500, "cool")):
        fake_clock.advance(LIGHT_AVERAGE_MS)
        conditions.note_as7343(reading_at(kelvin))
        view = light_tile(conditions)
        assert (view.state, view.kelvin, view.word) == ("reading", shown_kelvin, word), (kelvin, view.kelvin, view.word)
    fake_clock.advance(LIGHT_AVERAGE_MS)
    conditions.note_as7343(reading_at(2690))
    warm_view = light_tile(conditions)
    fake_clock.advance(LIGHT_AVERAGE_MS)
    conditions.note_as7343(reading_at(2720))
    assert light_tile(conditions) == warm_view, "the same pixels, so no redraw"


def test_the_light_tile_shows_a_coloured_light_in_its_own_colour():
    conditions = Conditions()
    conditions.light_matrix = ONE_BAND_EACH
    conditions.note_as7343(reading_of_colour(0.30, 0.60))
    view = light_tile(conditions)
    assert view.state == "coloured" and view.kelvin is None
    assert view.colour is not None and view.colour[1] == 255


def test_the_light_tile_names_its_state():
    conditions = Conditions()
    assert light_tile(conditions).state == "missing"
    conditions.note_as7343(as7343_reading(None))
    assert light_tile(conditions).state == "bright"
    conditions.note_as7343(as7343_reading(visible_irradiance(1.0)))
    assert light_tile(conditions).state == "dark"
    conditions.note_as7343(as7343_reading(visible_irradiance(100.0)))
    assert light_tile(conditions).state == "unmeasured"


# The first second of a minute, when a notice shows, and the middle of one, when it does not.
NOTICE_SHOWN_S = epoch_from_civil(2026, 12, 16, 14, 33, 1)
NOTICE_HIDDEN_S = epoch_from_civil(2026, 12, 16, 14, 33, 30)


def test_interference_raises_a_short_warning():
    conditions = Conditions()
    assert home_notice(conditions, NOTICE_SHOWN_S) is None
    disturber = as3935.As3935Event(as3935.INTERRUPT_DISTURBER)
    for _ in range(INTERFERENCE_DISTURBERS):
        conditions.note_as3935_event(disturber)
    notice = home_notice(conditions, NOTICE_SHOWN_S)
    assert notice is not None and notice.warn
    assert notice.label == "Interference"
    assert notice.text == "Move the sensors away"
    fake_clock.advance(INTERFERENCE_WINDOW_MS + 1)
    assert home_notice(conditions, NOTICE_SHOWN_S) is None


def test_a_notice_shows_for_the_first_seconds_of_each_minute_only():
    conditions = Conditions()
    for _ in range(INTERFERENCE_DISTURBERS):
        conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_DISTURBER))
    minute_start_s = NOTICE_SHOWN_S - 1
    assert home_notice(conditions, minute_start_s) is not None
    assert home_notice(conditions, minute_start_s + NOTICE_SHOW_S - 1) is not None
    assert home_notice(conditions, minute_start_s + NOTICE_SHOW_S) is None
    assert home_notice(conditions, NOTICE_HIDDEN_S) is None
    assert home_notice(conditions, minute_start_s + NOTICE_PERIOD_S) is not None


def test_a_recent_strike_raises_news_with_its_distance():
    conditions = Conditions()
    conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_LIGHTNING, 0x0C, False, 1234))
    notice = home_notice(conditions, NOTICE_SHOWN_S)
    assert notice is not None and not notice.warn
    assert (notice.label, notice.text) == ("Lightning", "12 km away")
    fake_clock.advance(LIGHTNING_NOTICE_MS + 1)
    assert home_notice(conditions, NOTICE_SHOWN_S) is None


def test_an_overhead_strike_says_so():
    conditions = Conditions()
    conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_LIGHTNING, 0x01, True, 1234))
    notice = home_notice(conditions, NOTICE_SHOWN_S)
    assert notice is not None and notice.text == "Overhead"


def test_pressure_charts_keep_a_fixed_span_that_holds_the_window():
    minimum, maximum = chart_scale("pressure", [1012.0, 1014.6, None])
    assert maximum - minimum == 30
    assert minimum <= 1012.0 and maximum >= 1014.6
    minimum, maximum = chart_scale("pressure", [990.0, 1030.0])
    assert maximum - minimum == 60
    assert minimum <= 990.0 and maximum >= 1030.0


def test_fixed_quantities_keep_their_scale_whatever_the_window():
    assert chart_scale("co2", [600.0, 700.0]) == chart_scale("co2", [450.0, 1900.0])


def test_the_history_view_has_the_latest_value_and_the_windows_range():
    history = History()
    for minutes_ago, value in ((30, 598.0), (20, 731.0), (1, 650.0)):
        history.add("co2", value, NOW_S - minutes_ago * 60)
    conditions = Conditions()
    conditions.note_scd41(scd41.Scd41Reading(655, 22.0, 40.0))
    view = history_view("co2", "hour", conditions, history, NOW_S)
    assert (view.title, view.value, view.unit) == ("CO2", "655", "ppm")
    assert view.summary == "min 598  max 731  last hour"
    assert len(view.samples) == 60
    assert view.start_label == "-60 min"
    day = history_view("co2", "day", conditions, history, NOW_S)
    assert len(day.samples) == 96
    assert day.start_label == "-24 h"
    assert day.summary.endswith("last 24 h")


def test_an_empty_history_says_so():
    view = history_view("gas", "hour", Conditions(), History(), NOW_S)
    assert view.value == "--"
    assert view.summary == "no readings yet"


def test_the_particles_dead_band_grows_with_the_reading():
    history = History()
    history.add("particles", 60, NOW_S - 15 * 60)
    conditions = Conditions()
    conditions.note_pmsa003i(pmsa003i.Pmsa003iReading((0, 0, 0, 0, 68, 0, 0, 0, 0, 0, 0, 0, 0)), 0)
    assert metric_tile("particles", conditions, history, NOW_S).trend == "flat"
    conditions.note_pmsa003i(pmsa003i.Pmsa003iReading((0, 0, 0, 0, 70, 0, 0, 0, 0, 0, 0, 0, 0)), 0)
    assert metric_tile("particles", conditions, history, NOW_S).trend == "up"
