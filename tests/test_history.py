"""Tests for miasma.history: the readings' history, and the file that keeps it across a reboot.

Time is plain integer seconds that each test passes in, so none of these tests needs the fake clock. Values are whole
numbers or halves wherever a test compares for equality, because the rings hold single-precision floats, which hold
those exactly. Other values go through `close_to()`.
"""

import gc
import json
import math
import os

from assertions import close_to, expect_error
from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.history import (
    HISTORY_PATH,
    MINUTE_S,
    MINUTE_SLOTS,
    MOST_SAVED_CHARACTERS,
    QUANTITIES,
    QUARTER_S,
    QUARTER_SLOTS,
    SAVE_DECIMALS,
    SAVE_FORMAT,
    History,
    HistoryStore,
)
from miasma.storage import TEMPORARY_SUFFIX

SCRATCH_FOLDER_NAME = "miasma-history-test"

# A moment that opens both a minute and a quarter hour: 1800000000 is 2000000 quarters after the epoch exactly.
START_S = 1800000000
# The last whole minute that history_with_data() fills, and a moment 30 s into it.
FILLED_MINUTES = 120
SAVED_NOW_S = START_S + (FILLED_MINUTES - 1) * MINUTE_S + 30


def empty_test_folder() -> str:
    """Return a folder for one test's files, created if missing and emptied if not."""
    return empty_scratch_folder(SCRATCH_FOLDER_NAME)


def history_with_data() -> "History":
    """Return a History with one reading a minute for two hours, of 100 plus the minute's number, for every quantity.

    The last reading is at minute 119, at `START_S + 119 * MINUTE_S`, and holds 219.
    """
    history = History()
    for minute_index in range(FILLED_MINUTES):
        now_s = START_S + minute_index * MINUTE_S
        for quantity in QUANTITIES:
            history.add(quantity, 100.0 + minute_index, now_s)
    return history


def assert_empty(history: "History", now_s: int):
    """Check that `history` holds no sample of any quantity and has no quarter close waiting."""
    for quantity in history.quantities:
        assert history.hour_samples(quantity, now_s) == [None] * MINUTE_SLOTS
        assert history.day_samples(quantity, now_s) == [None] * QUARTER_SLOTS
    assert not history.take_quarter_closed()


# ─── The constants ───────────────────────────────────────────────────────────


def test_the_constants_match_the_design():
    assert QUANTITIES == ("pressure", "temperature", "humidity", "co2", "particles", "gas")
    assert MINUTE_S == 60
    assert QUARTER_S == 900
    assert MINUTE_SLOTS == 60
    assert QUARTER_SLOTS == 96
    assert HISTORY_PATH == "/sd/miasma-history.json"
    assert SAVE_FORMAT == 1


def test_every_quantity_has_a_number_of_decimals_to_save_with():
    assert SAVE_DECIMALS == {
        "pressure": 2,
        "temperature": 2,
        "humidity": 1,
        "co2": 0,
        "particles": 1,
        "gas": 2,
    }


def test_a_new_history_tracks_every_quantity_and_holds_nothing():
    history = History()
    assert history.quantities == QUANTITIES
    assert_empty(history, START_S)


def test_the_samples_are_always_a_full_hour_and_a_full_day():
    history = History()
    history.add("co2", 400.0, START_S)
    assert len(history.hour_samples("co2", START_S)) == 60
    assert len(history.day_samples("co2", START_S)) == 96


def test_a_history_may_track_a_subset_of_the_quantities():
    history = History(("co2", "gas"))
    history.add("co2", 400.0, START_S)
    assert history.quantities == ("co2", "gas")
    expect_error(ValueError, lambda: history.add("pressure", 1013.0, START_S))


def test_a_history_refuses_no_quantities_a_repeat_or_one_it_cannot_save():
    expect_error(ValueError, lambda: History(()))
    expect_error(ValueError, lambda: History(("co2", "co2")))
    expect_error(ValueError, lambda: History(("co2", "radon")))


# ─── Adding readings ─────────────────────────────────────────────────────────


def test_buckets_line_up_with_wall_clock_minutes():
    history = History()
    history.add("co2", 10.0, START_S + 59)
    history.add("co2", 20.0, START_S + 60)
    samples = history.hour_samples("co2", START_S + 60)
    assert samples[-2:] == [10.0, 20.0]
    assert samples[:-2] == [None] * 58


def test_buckets_line_up_with_wall_clock_quarter_hours():
    history = History()
    history.add("co2", 10.0, START_S + QUARTER_S - 1)
    history.add("co2", 20.0, START_S + QUARTER_S)
    samples = history.day_samples("co2", START_S + QUARTER_S)
    assert samples[-2:] == [10.0, 20.0]
    assert samples[:-2] == [None] * 94


def test_a_minute_holds_the_mean_of_its_readings():
    history = History()
    for reading in (1.0, 2.0, 6.0):
        history.add("co2", reading, START_S + 5)
    assert history.hour_samples("co2", START_S + 5)[-1] == 3.0


def test_a_quarter_holds_the_mean_of_every_reading_not_the_mean_of_the_minute_means():
    history = History()
    history.add("co2", 10.0, START_S)
    for second in (60, 70, 80):
        history.add("co2", 0.0, START_S + second)
    # The minute means are 10 and 0, which average 5. All four readings average 2.5.
    assert history.hour_samples("co2", START_S + 80)[-2:] == [10.0, 0.0]
    assert history.day_samples("co2", START_S + 80)[-1] == 2.5


def test_a_closed_quarter_keeps_the_mean_of_every_reading_in_it():
    history = History()
    history.add("co2", 10.0, START_S)
    for second in (60, 70, 80):
        history.add("co2", 0.0, START_S + second)
    history.add("co2", 100.0, START_S + QUARTER_S)
    assert history.day_samples("co2", START_S + QUARTER_S)[-2:] == [2.5, 100.0]


def test_the_quantities_are_independent():
    history = History()
    history.add("pressure", 1013.5, START_S)
    assert history.hour_samples("pressure", START_S)[-1] == 1013.5
    assert history.hour_samples("temperature", START_S) == [None] * MINUTE_SLOTS
    assert history.day_samples("humidity", START_S) == [None] * QUARTER_SLOTS


def test_a_reading_that_needs_single_precision_still_reads_back_close():
    history = History()
    history.add("temperature", 21.2, START_S)
    history.add("temperature", 21.2, START_S + 10)
    history.add("temperature", 21.2, START_S + 20)
    hour_mean = history.hour_samples("temperature", START_S + 20)[-1]
    day_mean = history.day_samples("temperature", START_S + 20)[-1]
    assert hour_mean is not None and close_to(hour_mean, 21.2)
    assert day_mean is not None and close_to(day_mean, 21.2)
    # Once the minute and the quarter have closed, the ring holds the mean as a single-precision float.
    closed_hour_mean = history.hour_samples("temperature", START_S + QUARTER_S)[-16]
    closed_day_mean = history.day_samples("temperature", START_S + QUARTER_S)[-2]
    assert closed_hour_mean is not None and close_to(closed_hour_mean, 21.2)
    assert closed_day_mean is not None and close_to(closed_day_mean, 21.2)


def test_samples_are_floats_or_none_and_never_nan():
    history = History()
    history.add("co2", 400.0, START_S)
    history.add("co2", 500.0, START_S + 5 * MINUTE_S)
    for sample in history.hour_samples("co2", START_S + 5 * MINUTE_S) + history.day_samples("co2", START_S):
        assert sample is None or not math.isnan(sample)


def test_an_unknown_quantity_raises_value_error_in_every_call():
    history = History()
    expect_error(ValueError, lambda: history.add("radon", 1.0, START_S))
    expect_error(ValueError, lambda: history.hour_samples("radon", START_S))
    expect_error(ValueError, lambda: history.day_samples("radon", START_S))
    expect_error(ValueError, lambda: history.minute_mean("radon", 0, START_S))
    expect_error(ValueError, lambda: history.quarter_mean("radon", 0, START_S))


def test_a_reading_that_is_not_a_finite_number_raises_value_error_and_is_not_kept():
    history = History()
    for bad_reading in (float("nan"), float("inf"), float("-inf")):
        expect_error(ValueError, lambda bad=bad_reading: history.add("co2", bad, START_S))
    assert_empty(history, START_S)
    history.add("co2", 400.0, START_S)
    assert history.hour_samples("co2", START_S)[-1] == 400.0


# ─── Gaps ────────────────────────────────────────────────────────────────────


def test_minutes_without_readings_are_missing_samples():
    history = History()
    history.add("co2", 100.0, START_S)
    history.add("co2", 400.0, START_S + 3 * MINUTE_S)
    samples = history.hour_samples("co2", START_S + 3 * MINUTE_S)
    assert samples[-4:] == [100.0, None, None, 400.0]
    assert samples[:-4] == [None] * 56


def test_advance_makes_the_time_since_the_last_reading_missing_samples():
    history = History()
    history.add("co2", 400.0, START_S)
    history.advance(START_S + 5 * MINUTE_S)
    samples = history.hour_samples("co2", START_S + 5 * MINUTE_S)
    assert samples[-6] == 400.0
    assert samples[-5:] == [None] * 5
    assert samples[:-6] == [None] * 54


def test_quarters_without_readings_are_missing_samples():
    history = History()
    history.add("co2", 400.0, START_S)
    history.advance(START_S + 3 * QUARTER_S + 10)
    samples = history.day_samples("co2", START_S + 3 * QUARTER_S + 10)
    assert samples[-4:] == [400.0, None, None, None]


def test_a_gap_longer_than_the_hour_empties_the_hour_and_keeps_the_day():
    history = History()
    history.add("co2", 400.0, START_S)
    later_s = START_S + 10 * 3600
    assert history.hour_samples("co2", later_s) == [None] * MINUTE_SLOTS
    day_samples = history.day_samples("co2", later_s)
    # Ten hours is 40 quarters, so the reading sits 40 quarters before the current one.
    assert day_samples[-41] == 400.0
    assert day_samples[-40:] == [None] * 40
    assert day_samples[:-41] == [None] * 55


def test_a_gap_longer_than_the_day_empties_everything():
    history = History()
    history.add("co2", 400.0, START_S)
    later_s = START_S + 30 * 3600
    assert history.hour_samples("co2", later_s) == [None] * MINUTE_SLOTS
    assert history.day_samples("co2", later_s) == [None] * QUARTER_SLOTS


def test_a_gap_of_exactly_the_ring_length_drops_the_oldest_sample():
    history = History()
    history.add("co2", 400.0, START_S)
    # 59 minutes later the reading is the oldest in the hour. One more minute and it is gone.
    assert history.hour_samples("co2", START_S + 59 * MINUTE_S)[0] == 400.0
    assert history.hour_samples("co2", START_S + 60 * MINUTE_S) == [None] * MINUTE_SLOTS
    history = History()
    history.add("co2", 400.0, START_S)
    assert history.day_samples("co2", START_S + 95 * QUARTER_S)[0] == 400.0
    assert history.day_samples("co2", START_S + 96 * QUARTER_S) == [None] * QUARTER_SLOTS


def test_a_gap_of_centuries_costs_no_more_than_one_of_a_day_and_new_readings_still_land():
    history = History()
    history.add("co2", 400.0, START_S)
    far_future_s = START_S + 10000000000
    history.advance(far_future_s)
    assert history.hour_samples("co2", far_future_s) == [None] * MINUTE_SLOTS
    history.add("co2", 500.0, far_future_s)
    assert history.hour_samples("co2", far_future_s)[-1] == 500.0
    assert history.day_samples("co2", far_future_s)[-1] == 500.0


def test_the_first_advance_on_a_new_history_closes_nothing():
    history = History()
    history.advance(START_S + 3 * MINUTE_S)
    assert_empty(history, START_S + 3 * MINUTE_S)


# ─── The running bucket ──────────────────────────────────────────────────────


def test_the_last_sample_is_the_running_mean_and_none_before_the_first_reading():
    history = History()
    history.add("co2", 400.0, START_S)
    assert history.hour_samples("co2", START_S + MINUTE_S)[-1] is None
    history.add("co2", 600.0, START_S + MINUTE_S)
    assert history.hour_samples("co2", START_S + MINUTE_S)[-1] == 600.0
    history.add("co2", 800.0, START_S + MINUTE_S + 20)
    assert history.hour_samples("co2", START_S + MINUTE_S + 20)[-1] == 700.0


def test_reading_the_samples_changes_nothing_but_the_roll_forward():
    history = History()
    history.add("co2", 400.0, START_S)
    first_hour = history.hour_samples("co2", START_S)
    first_day = history.day_samples("co2", START_S)
    assert history.hour_samples("co2", START_S) == first_hour
    assert history.day_samples("co2", START_S) == first_day
    history.add("co2", 600.0, START_S + 10)
    assert history.hour_samples("co2", START_S + 10)[-1] == 500.0


def test_reading_at_an_earlier_time_than_the_history_has_reached_does_not_roll_it_back():
    history = History()
    history.add("co2", 400.0, START_S + 5 * MINUTE_S)
    assert history.hour_samples("co2", START_S) == history.hour_samples("co2", START_S + 5 * MINUTE_S)
    assert history.hour_samples("co2", START_S)[-1] == 400.0


def test_a_later_reading_in_the_same_minute_from_an_earlier_second_still_counts():
    history = History()
    history.add("co2", 100.0, START_S + 30)
    history.add("co2", 200.0, START_S + 10)
    assert history.hour_samples("co2", START_S + 30)[-1] == 150.0


# ─── minute_mean and quarter_mean ────────────────────────────────────────────


def test_minute_mean_counts_back_from_the_current_minute():
    history = History()
    for minute_index in range(5):
        history.add("co2", 100.0 * (minute_index + 1), START_S + minute_index * MINUTE_S)
    now_s = START_S + 4 * MINUTE_S
    assert history.minute_mean("co2", 0, now_s) == 500.0
    assert history.minute_mean("co2", 1, now_s) == 400.0
    assert history.minute_mean("co2", 4, now_s) == 100.0
    assert history.minute_mean("co2", 5, now_s) is None
    assert history.minute_mean("co2", 30, now_s) is None


def test_minute_mean_reads_the_running_mean_at_zero_and_none_when_that_minute_has_no_reading():
    history = History()
    history.add("co2", 100.0, START_S)
    history.add("co2", 300.0, START_S + 10)
    assert history.minute_mean("co2", 0, START_S + 10) == 200.0
    assert history.minute_mean("co2", 0, START_S + 2 * MINUTE_S) is None
    assert history.minute_mean("co2", 2, START_S + 2 * MINUTE_S) == 200.0


def test_minute_mean_holds_59_closed_minutes_and_nothing_older():
    history = History()
    history.add("co2", 400.0, START_S)
    assert history.minute_mean("co2", 59, START_S + 59 * MINUTE_S) == 400.0
    assert history.minute_mean("co2", 59, START_S + 60 * MINUTE_S) is None
    assert history.minute_mean("co2", 60, START_S + 60 * MINUTE_S) is None
    assert history.minute_mean("co2", 100000, START_S + 60 * MINUTE_S) is None


def test_minute_mean_agrees_with_hour_samples():
    history = history_with_data()
    samples = history.hour_samples("pressure", SAVED_NOW_S)
    for minutes_ago in range(MINUTE_SLOTS):
        assert history.minute_mean("pressure", minutes_ago, SAVED_NOW_S) == samples[MINUTE_SLOTS - 1 - minutes_ago]


def test_quarter_mean_counts_back_from_the_current_quarter():
    history = History()
    for quarter_index in range(13):
        history.add("pressure", 1000.0 + quarter_index, START_S + quarter_index * QUARTER_S)
    now_s = START_S + 12 * QUARTER_S
    assert history.quarter_mean("pressure", 0, now_s) == 1012.0
    # Three hours is 12 quarters, which is how far back the pressure tile looks.
    assert history.quarter_mean("pressure", 12, now_s) == 1000.0
    assert history.quarter_mean("pressure", 13, now_s) is None


def test_quarter_mean_holds_95_closed_quarters_and_nothing_older():
    history = History()
    history.add("co2", 400.0, START_S)
    assert history.quarter_mean("co2", 95, START_S + 95 * QUARTER_S) == 400.0
    assert history.quarter_mean("co2", 95, START_S + 96 * QUARTER_S) is None
    assert history.quarter_mean("co2", 96, START_S + 96 * QUARTER_S) is None


def test_quarter_mean_agrees_with_day_samples():
    history = history_with_data()
    samples = history.day_samples("pressure", SAVED_NOW_S)
    for quarters_ago in range(QUARTER_SLOTS):
        assert history.quarter_mean("pressure", quarters_ago, SAVED_NOW_S) == samples[QUARTER_SLOTS - 1 - quarters_ago]


def test_a_negative_age_raises_value_error_instead_of_wrapping_round_the_ring():
    history = history_with_data()
    expect_error(ValueError, lambda: history.minute_mean("pressure", -1, SAVED_NOW_S))
    expect_error(ValueError, lambda: history.quarter_mean("pressure", -1, SAVED_NOW_S))


# ─── Readings from the past ──────────────────────────────────────────────────


def test_a_reading_from_an_earlier_minute_is_ignored_without_raising():
    history = History()
    history.add("co2", 100.0, START_S + 5 * MINUTE_S)
    history.add("co2", 999.0, START_S)
    samples = history.hour_samples("co2", START_S + 5 * MINUTE_S)
    assert samples[-1] == 100.0
    assert samples[-6] is None
    assert 999.0 not in samples


def test_a_reading_from_an_earlier_minute_of_the_same_quarter_is_left_out_of_the_quarter_too():
    history = History()
    history.add("co2", 10.0, START_S + 2 * MINUTE_S)
    history.add("co2", 100.0, START_S + MINUTE_S)
    assert history.day_samples("co2", START_S + 2 * MINUTE_S)[-1] == 10.0


def test_a_reading_from_an_earlier_quarter_is_ignored_without_raising():
    history = History()
    history.add("co2", 10.0, START_S + QUARTER_S)
    history.add("co2", 999.0, START_S)
    assert history.day_samples("co2", START_S + QUARTER_S)[-2:] == [None, 10.0]


def test_advancing_to_an_earlier_time_does_nothing():
    history = History()
    history.add("co2", 100.0, START_S + 5 * MINUTE_S)
    history.advance(START_S)
    history.advance(START_S - 10 * QUARTER_S)
    assert history.hour_samples("co2", START_S + 5 * MINUTE_S)[-1] == 100.0


# ─── The quarter-closed flag ─────────────────────────────────────────────────


def test_no_quarter_has_closed_in_a_new_history_or_at_its_first_reading():
    history = History()
    assert not history.take_quarter_closed()
    history.add("co2", 400.0, START_S + 100)
    assert not history.take_quarter_closed()


def test_the_flag_rises_when_a_quarter_closes_and_falls_once_taken():
    history = History()
    history.add("co2", 400.0, START_S)
    history.add("co2", 400.0, START_S + QUARTER_S - 1)
    assert not history.take_quarter_closed()
    history.add("co2", 400.0, START_S + QUARTER_S)
    assert history.take_quarter_closed()
    assert not history.take_quarter_closed()


def test_a_minute_rolling_over_inside_a_quarter_does_not_raise_the_flag():
    history = History()
    history.add("co2", 400.0, START_S)
    history.advance(START_S + 10 * MINUTE_S)
    assert not history.take_quarter_closed()


def test_advance_alone_raises_the_flag_when_it_closes_a_quarter():
    history = History()
    history.add("co2", 400.0, START_S)
    history.advance(START_S + QUARTER_S + 1)
    assert history.take_quarter_closed()


def test_a_long_gap_raises_the_flag_once_however_many_quarters_it_skips():
    history = History()
    history.add("co2", 400.0, START_S)
    history.advance(START_S + 20 * 3600)
    assert history.take_quarter_closed()
    assert not history.take_quarter_closed()


def test_two_quarters_closing_before_the_flag_is_taken_raise_it_once():
    history = History()
    history.add("co2", 400.0, START_S)
    history.add("co2", 400.0, START_S + QUARTER_S)
    history.add("co2", 400.0, START_S + 2 * QUARTER_S)
    assert history.take_quarter_closed()
    assert not history.take_quarter_closed()


def test_an_ignored_reading_from_the_past_raises_no_flag():
    history = History()
    history.add("co2", 400.0, START_S + QUARTER_S)
    history.add("co2", 400.0, START_S)
    assert not history.take_quarter_closed()


# ─── clear ───────────────────────────────────────────────────────────────────


def test_clear_forgets_every_sample_the_flag_and_the_time_base():
    history = history_with_data()
    history.advance(SAVED_NOW_S + QUARTER_S)
    history.clear()
    assert not history.take_quarter_closed()
    # The clock may now be set to an earlier time than the history had reached, and readings must land again.
    earlier_s = START_S - 5 * 3600
    history.add("co2", 400.0, earlier_s)
    assert history.hour_samples("co2", earlier_s) == [None] * (MINUTE_SLOTS - 1) + [400.0]
    assert history.day_samples("co2", earlier_s) == [None] * (QUARTER_SLOTS - 1) + [400.0]
    assert history.hour_samples("pressure", earlier_s) == [None] * MINUTE_SLOTS
    assert history.day_samples("pressure", earlier_s) == [None] * QUARTER_SLOTS


def test_clear_drops_the_running_sums_too():
    history = History()
    history.add("co2", 1000.0, START_S)
    history.clear()
    history.add("co2", 200.0, START_S)
    assert history.hour_samples("co2", START_S)[-1] == 200.0
    assert history.day_samples("co2", START_S)[-1] == 200.0


# ─── to_text ─────────────────────────────────────────────────────────────────


def test_to_text_is_json_with_the_format_the_newest_buckets_and_every_quantity():
    saved = json.loads(history_with_data().to_text())
    assert saved["format"] == SAVE_FORMAT
    assert saved["minute"] == SAVED_NOW_S // MINUTE_S
    assert saved["quarter"] == SAVED_NOW_S // QUARTER_S
    assert sorted(saved["series"]) == sorted(QUANTITIES)


def test_to_text_holds_the_closed_buckets_oldest_first_and_the_running_means_apart():
    saved = json.loads(history_with_data().to_text())
    co2 = saved["series"]["co2"]
    assert len(co2["minutes"]) == MINUTE_SLOTS - 1
    assert len(co2["quarters"]) == QUARTER_SLOTS - 1
    # Minute 119 is running, with its one reading of 219. The closed minutes before it are 218 down to 160.
    assert co2["minutes"][-1] == 218
    assert co2["minutes"][0] == 160
    assert co2["minute_now"] == [219, 1]
    # Quarter 7 is running: minutes 105 to 119 hold 205 to 219, which average 212. Quarter 6 holds 190 to 204, which
    # average 197, and so on back to quarter 0, which holds 100 to 114 and averages 107.
    assert co2["quarter_now"] == [212, 15]
    assert co2["quarters"][-1] == 197
    assert co2["quarters"][-2] == 182
    assert co2["quarters"][-7] == 107
    assert co2["quarters"][:-7] == [None] * (QUARTER_SLOTS - 1 - 7)


def test_to_text_writes_a_missing_sample_as_null_and_never_as_nan():
    history = History()
    history.add("co2", 400.0, START_S)
    history.add("co2", 500.0, START_S + 3 * MINUTE_S)
    text = history.to_text()
    assert "nan" not in text.lower()
    assert "inf" not in text.lower()
    co2 = json.loads(text)["series"]["co2"]
    assert co2["minutes"][-3:] == [400, None, None]
    assert co2["minute_now"] == [500, 1]
    assert json.loads(text)["series"]["pressure"]["minute_now"] == [None, 0]


def test_to_text_rounds_each_quantity_to_its_decimals_and_writes_whole_numbers_without_a_point():
    history = History()
    history.add("pressure", 1013.256789, START_S)
    history.add("temperature", 21.456789, START_S)
    history.add("humidity", 45.678, START_S)
    history.add("co2", 412.4, START_S)
    history.add("particles", 5.678, START_S)
    history.add("gas", 123.456789, START_S)
    history.advance(START_S + MINUTE_S)
    text = history.to_text()
    series = json.loads(text)["series"]
    assert series["pressure"]["minutes"][-1] == 1013.26
    assert series["temperature"]["minutes"][-1] == 21.46
    assert series["humidity"]["minutes"][-1] == 45.7
    assert series["co2"]["minutes"][-1] == 412
    assert type(series["co2"]["minutes"][-1]) is int
    assert series["particles"]["minutes"][-1] == 5.7
    assert series["gas"]["minutes"][-1] == 123.46
    assert "412.0" not in text


def test_to_text_stays_well_under_ten_kilobytes_with_every_slot_of_every_quantity_full():
    history = History()
    for minute_index in range(1600):
        now_s = START_S + minute_index * MINUTE_S
        history.add("pressure", 1013.2567 + minute_index * 0.00123, now_s)
        history.add("temperature", 21.4567 + minute_index * 0.0031, now_s)
        history.add("humidity", 45.6789 + minute_index * 0.0051, now_s)
        history.add("co2", 412.3 + minute_index * 0.3, now_s)
        history.add("particles", 5.6789 + minute_index * 0.0037, now_s)
        history.add("gas", 123.4567 + minute_index * 0.0713, now_s)
    text = history.to_text()
    for quantity_series in json.loads(text)["series"].values():
        assert None not in quantity_series["minutes"]
        assert None not in quantity_series["quarters"]
    assert len(text) < 10000


def test_to_text_refuses_a_history_that_has_not_yet_met_the_time():
    expect_error(ValueError, lambda: History().to_text())


# ─── load_text ───────────────────────────────────────────────────────────────


def test_a_history_loads_back_what_it_saved_at_the_same_moment():
    saved = history_with_data()
    restored = History()
    restored.load_text(saved.to_text(), SAVED_NOW_S)
    for quantity in QUANTITIES:
        assert restored.hour_samples(quantity, SAVED_NOW_S) == saved.hour_samples(quantity, SAVED_NOW_S)
        assert restored.day_samples(quantity, SAVED_NOW_S) == saved.day_samples(quantity, SAVED_NOW_S)


def test_a_loaded_history_carries_on_the_running_minute_and_quarter():
    original = History()
    original.add("co2", 400.0, START_S)
    original.add("co2", 500.0, START_S + 10)
    restored = History()
    restored.load_text(original.to_text(), START_S + 30)
    restored.add("co2", 600.0, START_S + 40)
    assert restored.hour_samples("co2", START_S + 40)[-1] == 500.0
    assert restored.day_samples("co2", START_S + 40)[-1] == 500.0


def test_time_passing_between_save_and_load_shifts_the_hour_left_one_place_per_minute():
    saved = history_with_data()
    hour_before = saved.hour_samples("pressure", SAVED_NOW_S)
    restored = History()
    restored.load_text(saved.to_text(), SAVED_NOW_S + 7 * MINUTE_S)
    hour_after = restored.hour_samples("pressure", SAVED_NOW_S + 7 * MINUTE_S)
    # Minute 119 closes with its mean, then six minutes pass with no reading, and the new minute is empty.
    assert hour_after[: MINUTE_SLOTS - 7] == hour_before[7:]
    assert hour_after[MINUTE_SLOTS - 7 :] == [None] * 7


def test_time_passing_between_save_and_load_shifts_the_day_left_one_place_per_quarter():
    saved = history_with_data()
    day_before = saved.day_samples("pressure", SAVED_NOW_S)
    restored = History()
    # Minute 119 ends quarter 7, so seven minutes on opens quarter 8, and quarter 7 closes with all 15 of its readings.
    restored.load_text(saved.to_text(), SAVED_NOW_S + 7 * MINUTE_S)
    day_after = restored.day_samples("pressure", SAVED_NOW_S + 7 * MINUTE_S)
    assert day_before[-1] == 212.0
    assert day_after[-2] == 212.0
    assert day_after[:-2] == day_before[1:-1]
    assert day_after[-1] is None


def test_data_older_than_the_rings_hold_drops_out_on_load():
    saved = history_with_data()
    text = saved.to_text()
    restored = History()
    restored.load_text(text, SAVED_NOW_S + 61 * MINUTE_S)
    assert restored.hour_samples("pressure", SAVED_NOW_S + 61 * MINUTE_S) == [None] * MINUTE_SLOTS
    assert restored.day_samples("pressure", SAVED_NOW_S + 61 * MINUTE_S) != [None] * QUARTER_SLOTS
    restored.load_text(text, SAVED_NOW_S + 30 * 3600)
    assert_empty(restored, SAVED_NOW_S + 30 * 3600)


def test_loading_does_not_raise_the_quarter_flag_even_when_quarters_passed():
    restored = History()
    restored.load_text(history_with_data().to_text(), SAVED_NOW_S + 2 * QUARTER_S)
    assert not restored.take_quarter_closed()


def test_loading_replaces_whatever_the_history_held():
    other = History()
    other.add("co2", 999.0, START_S - 3 * QUARTER_S)
    other.add("pressure", 999.0, START_S - 3 * QUARTER_S)
    saved = history_with_data()
    other.load_text(saved.to_text(), SAVED_NOW_S)
    for quantity in QUANTITIES:
        assert other.hour_samples(quantity, SAVED_NOW_S) == saved.hour_samples(quantity, SAVED_NOW_S)
        assert other.day_samples(quantity, SAVED_NOW_S) == saved.day_samples(quantity, SAVED_NOW_S)


def test_a_history_loaded_from_a_save_of_a_subset_accepts_only_that_subset():
    subset = History(("co2", "gas"))
    subset.add("co2", 400.0, START_S)
    text = subset.to_text()
    restored = History(("co2", "gas"))
    restored.load_text(text, START_S)
    assert restored.hour_samples("co2", START_S)[-1] == 400.0
    expect_error(ValueError, lambda: History().load_text(text, START_S))


def test_the_clock_may_be_a_few_seconds_behind_the_save_within_the_same_minute():
    restored = History()
    restored.load_text(history_with_data().to_text(), SAVED_NOW_S - 29)
    assert restored.hour_samples("co2", SAVED_NOW_S - 29)[-1] == 219.0


GOOD_TEXT_CACHE = []


def good_text() -> str:
    """Return one valid saved history, built once, for the tests that damage a copy of it."""
    if not GOOD_TEXT_CACHE:
        GOOD_TEXT_CACHE.append(history_with_data().to_text())
    return GOOD_TEXT_CACHE[0]


DELETE = object()


def saved_with(path: "tuple[str, ...]", value) -> str:
    """Return `good_text()` with the value at `path` replaced by `value`, or removed when `value` is DELETE."""
    saved = json.loads(good_text())
    container = saved
    for key in path[:-1]:
        container = container[key]
    if value is DELETE:
        del container[path[-1]]
    else:
        container[path[-1]] = value
    return json.dumps(saved)


def assert_load_rejected(text: str, now_s: int = SAVED_NOW_S):
    """Check that loading `text` raises ValueError and leaves a History that held data completely empty."""
    history = History()
    for quantity in QUANTITIES:
        history.add(quantity, 400.0, SAVED_NOW_S - 5 * MINUTE_S)
        history.add(quantity, 500.0, SAVED_NOW_S)
    expect_error(ValueError, lambda: history.load_text(text, now_s))
    assert_empty(history, now_s)


def test_malformed_json_is_rejected_and_leaves_the_history_empty():
    for bad_text in ("", "{", "not json", '{"format": 1,', "NaN", '{"format": NaN}'):
        assert_load_rejected(bad_text)


def test_a_save_that_is_not_an_object_is_rejected():
    for bad_text in ("[]", "5", "null", '"text"', "true"):
        assert_load_rejected(bad_text)


def test_a_different_format_is_rejected():
    assert_load_rejected(saved_with(("format",), SAVE_FORMAT + 1))
    assert_load_rejected(saved_with(("format",), 0))
    assert_load_rejected(saved_with(("format",), "1"))
    assert_load_rejected(saved_with(("format",), True))
    assert_load_rejected(saved_with(("format",), DELETE))


def test_ring_lengths_other_than_the_right_ones_are_rejected():
    co2_minutes = ("series", "co2", "minutes")
    co2_quarters = ("series", "co2", "quarters")
    assert_load_rejected(saved_with(co2_minutes, [1] * (MINUTE_SLOTS - 2)))
    assert_load_rejected(saved_with(co2_minutes, [1] * MINUTE_SLOTS))
    assert_load_rejected(saved_with(co2_minutes, []))
    assert_load_rejected(saved_with(co2_quarters, [1] * (QUARTER_SLOTS - 2)))
    assert_load_rejected(saved_with(co2_quarters, [1] * QUARTER_SLOTS))
    assert_load_rejected(saved_with(co2_quarters, None))


def test_an_unknown_quantity_in_the_save_is_rejected():
    saved = json.loads(good_text())
    saved["series"]["radon"] = saved["series"]["co2"]
    assert_load_rejected(json.dumps(saved))


def test_a_quantity_missing_from_the_save_is_rejected():
    assert_load_rejected(saved_with(("series", "co2"), DELETE))
    assert_load_rejected(saved_with(("series",), DELETE))
    assert_load_rejected(saved_with(("series",), []))
    assert_load_rejected(saved_with(("series", "co2", "minutes"), DELETE))
    assert_load_rejected(saved_with(("series", "co2", "minute_now"), DELETE))


def test_bucket_numbers_ahead_of_the_clock_are_rejected():
    # The clock went backwards, past the minute that the history had reached.
    assert_load_rejected(good_text(), SAVED_NOW_S - 2 * MINUTE_S)
    assert_load_rejected(good_text(), START_S)
    assert_load_rejected(good_text(), SAVED_NOW_S - QUARTER_S)


def test_bucket_numbers_that_are_not_whole_numbers_are_rejected():
    for bad_value in (1.5, "30000119", True, None, [30000119], -1):
        assert_load_rejected(saved_with(("minute",), bad_value))
        assert_load_rejected(saved_with(("quarter",), bad_value))
    assert_load_rejected(saved_with(("minute",), DELETE))
    assert_load_rejected(saved_with(("quarter",), DELETE))


def test_minute_and_quarter_numbers_that_disagree_are_rejected():
    saved = json.loads(good_text())
    assert_load_rejected(saved_with(("quarter",), saved["quarter"] - 1))
    assert_load_rejected(saved_with(("quarter",), saved["quarter"] + 1))
    assert_load_rejected(saved_with(("minute",), saved["minute"] - 15))


def test_samples_that_are_not_numbers_or_null_are_rejected():
    co2_minutes = json.loads(good_text())["series"]["co2"]["minutes"]
    for bad_value in ("412", True, False, [412], {"a": 1}):
        damaged = list(co2_minutes)
        damaged[10] = bad_value
        assert_load_rejected(saved_with(("series", "co2", "minutes"), damaged))
    quarters = json.loads(good_text())["series"]["co2"]["quarters"]
    damaged_quarters = list(quarters)
    damaged_quarters[-1] = "412"
    assert_load_rejected(saved_with(("series", "co2", "quarters"), damaged_quarters))


def test_a_sample_that_is_not_finite_is_rejected():
    co2_minutes = json.loads(good_text())["series"]["co2"]["minutes"]
    damaged = list(co2_minutes)
    damaged[10] = 123456789
    text = saved_with(("series", "co2", "minutes"), damaged).replace("123456789", "1e999")
    assert "1e999" in text
    assert_load_rejected(text)


def test_a_bad_sample_is_named_by_its_quantity_ring_and_position():
    saved_series = json.loads(good_text())["series"]["co2"]
    for ring_name, position, expected_name in (
        ("minutes", 10, "co2 minutes[10]"),
        ("quarters", -1, "co2 quarters[94]"),
    ):
        damaged = list(saved_series[ring_name])
        damaged[position] = "412"
        damaged_text = saved_with(("series", "co2", ring_name), damaged)
        error = expect_error(
            ValueError, lambda damaged_text=damaged_text: History().load_text(damaged_text, SAVED_NOW_S)
        )
        assert expected_name in str(error), str(error)


def allocated_bytes(operation) -> int:
    """Return how many bytes of heap `operation()` allocates, with collection held off so that none is freed."""
    gc.collect()
    gc.disable()
    try:
        free_before = gc.mem_free()
        operation()
        return free_before - gc.mem_free()
    finally:
        gc.enable()


def test_loading_a_good_save_builds_no_text_for_its_samples():
    # Building the name that a bad sample's error would need, for each of the 924 samples in case one was bad, took
    # about 190 ms of a 290 ms load on the Presto on 2026-12-19, and most of the 170 KB that the load allocated. A load
    # runs inside the DS3231 row's first run, which RUN_BUDGET_MS bounds. On the Unix port a load that built those names
    # allocated about 12 times what parsing the same text does, and one that builds none about 4.5 times, for its rings.
    text = good_text()
    History().load_text(text, SAVED_NOW_S)
    parse_bytes = allocated_bytes(lambda: json.loads(text))
    load_bytes = allocated_bytes(lambda: History().load_text(text, SAVED_NOW_S))
    assert load_bytes < 6 * parse_bytes, f"loading allocated {load_bytes} bytes; parsing alone {parse_bytes}"


def test_a_running_pair_of_the_wrong_shape_or_values_is_rejected():
    for key in ("minute_now", "quarter_now"):
        path = ("series", "co2", key)
        for bad_value in (
            [],
            [400],
            [400, 1, 1],
            400,
            None,
            [400, -1],
            [400, 1.5],
            [400, True],
            ["400", 1],
            [True, 1],
            [None, 1],
            [400, 0],
            [None, "1"],
        ):
            assert_load_rejected(saved_with(path, bad_value))


def test_a_failed_load_leaves_the_history_usable():
    history = history_with_data()
    expect_error(ValueError, lambda: history.load_text("{", SAVED_NOW_S))
    history.add("co2", 400.0, START_S)
    assert history.hour_samples("co2", START_S)[-1] == 400.0


# ─── A saved history that turns up late ──────────────────────────────────────


def test_an_older_history_fills_the_gaps_and_changes_nothing_else():
    older = History()
    older.add("pressure", 1010, START_S)
    older.add("co2", 500, START_S)
    older.add("co2", 510, START_S + MINUTE_S)
    newer = History()
    restarted_s = START_S + QUARTER_S
    newer.add("co2", 600, restarted_s)
    newer.add("co2", 620, restarted_s + MINUTE_S)
    now_s = restarted_s + 2 * MINUTE_S
    newer.fill_gaps_from(older, now_s)
    assert newer.minute_mean("co2", 17, now_s) == 500
    assert newer.minute_mean("co2", 16, now_s) == 510
    assert newer.minute_mean("co2", 2, now_s) == 600
    assert newer.minute_mean("co2", 1, now_s) == 620
    assert newer.minute_mean("co2", 5, now_s) is None
    assert newer.quarter_mean("co2", 1, now_s) == 505
    assert newer.quarter_mean("co2", 0, now_s) == 610
    assert newer.quarter_mean("pressure", 1, now_s) == 1010
    assert newer.quarter_mean("gas", 1, now_s) is None


def test_where_both_histories_closed_a_bucket_the_newer_one_wins():
    older = History()
    newer = History()
    older.add("co2", 500, START_S)
    newer.add("co2", 600, START_S + 5)
    now_s = START_S + QUARTER_S
    newer.fill_gaps_from(older, now_s)
    assert newer.minute_mean("co2", 15, now_s) == 600
    assert newer.quarter_mean("co2", 1, now_s) == 600


def test_a_bucket_that_is_open_in_both_histories_counts_every_reading():
    """After a restart in the middle of a quarter hour, each history holds its own part of it."""
    older = History()
    older.add("co2", 500, START_S)
    older.add("co2", 500, START_S + 10)
    newer = History()
    newer.add("co2", 800, START_S + 2 * MINUTE_S)
    now_s = START_S + 2 * MINUTE_S + 10
    newer.fill_gaps_from(older, now_s)
    assert newer.quarter_mean("co2", 0, now_s) == 600
    assert newer.minute_mean("co2", 0, now_s) == 800


def test_filling_gaps_works_when_the_clock_went_back_a_little_meanwhile():
    older = History()
    older.add("co2", 500, START_S)
    newer = History()
    newer.add("co2", 600, START_S + 3 * MINUTE_S)
    newer.fill_gaps_from(older, START_S + 2 * MINUTE_S + 59)
    now_s = START_S + 3 * MINUTE_S
    assert newer.minute_mean("co2", 3, now_s) == 500
    assert newer.minute_mean("co2", 0, now_s) == 600


def test_a_history_that_was_never_used_takes_the_other_ones_time():
    older = History()
    older.add("co2", 500, START_S)
    newer = History()
    newer.fill_gaps_from(older, START_S + MINUTE_S)
    assert newer.minute_mean("co2", 1, START_S + MINUTE_S) == 500


# ─── HistoryStore ────────────────────────────────────────────────────────────


def test_the_store_defaults_to_the_history_path_on_the_card_and_to_disabled():
    store = HistoryStore()
    assert store.path == HISTORY_PATH
    assert store.enabled is False
    assert HistoryStore(enabled=True).enabled is True


def test_the_store_can_be_forced_on_or_off():
    assert HistoryStore(enabled=True).enabled is True
    assert HistoryStore(enabled=False).enabled is False


def test_a_disabled_store_writes_nothing_and_loads_nothing():
    folder = empty_test_folder()
    path = folder + "/history.json"
    HistoryStore(path, enabled=False).save(history_with_data())
    assert os.listdir(folder) == []
    # Even a file that is there is left unread.
    HistoryStore(path, enabled=True).save(history_with_data())
    restored = History()
    assert HistoryStore(path, enabled=False).load(restored, SAVED_NOW_S) is False
    assert_empty(restored, SAVED_NOW_S)


def test_an_enabled_store_saves_the_history_text_in_its_file_and_leaves_no_temporary_file():
    folder = empty_test_folder()
    path = folder + "/history.json"
    history = history_with_data()
    HistoryStore(path, enabled=True).save(history)
    assert read_text(path) == history.to_text()
    assert os.listdir(folder) == ["history.json"]


def test_a_second_save_replaces_the_first():
    folder = empty_test_folder()
    path = folder + "/history.json"
    store = HistoryStore(path, enabled=True)
    history = history_with_data()
    store.save(history)
    history.add("co2", 1.0, SAVED_NOW_S + 5 * MINUTE_S)
    store.save(history)
    assert read_text(path) == history.to_text()
    assert os.listdir(folder) == ["history.json"]


def test_an_enabled_store_loads_what_it_saved_and_says_so():
    path = empty_test_folder() + "/history.json"
    store = HistoryStore(path, enabled=True)
    saved = history_with_data()
    store.save(saved)
    restored = History()
    assert store.load(restored, SAVED_NOW_S) is True
    for quantity in QUANTITIES:
        assert restored.hour_samples(quantity, SAVED_NOW_S) == saved.hour_samples(quantity, SAVED_NOW_S)
        assert restored.day_samples(quantity, SAVED_NOW_S) == saved.day_samples(quantity, SAVED_NOW_S)


def test_a_missing_file_loads_as_false_and_leaves_the_history_alone():
    path = empty_test_folder() + "/history.json"
    history = History()
    history.add("co2", 400.0, START_S)
    assert HistoryStore(path, enabled=True).load(history, START_S) is False
    assert history.hour_samples("co2", START_S)[-1] == 400.0


def test_a_file_that_is_not_a_history_raises_value_error_and_leaves_the_history_empty():
    path = empty_test_folder() + "/history.json"
    for bad_text in ("", "garbage", "[]", '{"format": 99}'):
        write_text(path, bad_text)
        history = history_with_data()
        expect_error(ValueError, lambda target=history: HistoryStore(path, enabled=True).load(target, SAVED_NOW_S))
        assert_empty(history, SAVED_NOW_S)


def test_filling_gaps_lines_up_two_histories_when_the_older_one_reached_a_later_minute():
    """The clock can go back between the load of the older one and the merge."""
    older = History()
    older.add("co2", 500.0, START_S + 2 * MINUTE_S)
    newer = History()
    newer.add("co2", 900.0, START_S)
    newer.fill_gaps_from(older, START_S + MINUTE_S)
    now_s = START_S + 2 * MINUTE_S
    assert [newer.minute_mean("co2", minutes_ago, now_s) for minutes_ago in (0, 1, 2)] == [500, None, 900]


def test_a_file_far_larger_than_any_history_is_refused_unread():
    """A damaged card can claim any size for a file, and reading it all would leave Miasma without memory."""
    path = empty_test_folder() + "/history.json"
    store = HistoryStore(path, enabled=True)
    full = History()
    for minutes_ago in range(24 * 60, -1, -1):
        for quantity in QUANTITIES:
            full.add(quantity, 1234.56, SAVED_NOW_S - minutes_ago * MINUTE_S)
    store.save(full)
    assert os.stat(path)[6] < MOST_SAVED_CHARACTERS // 2, os.stat(path)[6]
    os.remove(path)
    for read_path in (path + TEMPORARY_SUFFIX, path):
        write_text(read_path, " " * MOST_SAVED_CHARACTERS + full.to_text())
        history = history_with_data()
        error = expect_error(ValueError, lambda target=history: store.load(target, SAVED_NOW_S))
        assert str(MOST_SAVED_CHARACTERS) in str(error), error
        assert_empty(history, SAVED_NOW_S)


def test_saving_where_the_file_system_fails_raises_os_error_instead_of_hiding_it():
    path = empty_test_folder() + "/no-such-folder/history.json"
    expect_error(OSError, lambda: HistoryStore(path, enabled=True).save(history_with_data()))


def test_a_save_cut_short_by_a_power_failure_leaves_the_old_file_loadable():
    # A power cut while the temporary file is being written leaves a partial temporary file beside the old, whole one.
    folder = empty_test_folder()
    path = folder + "/history.json"
    store = HistoryStore(path, enabled=True)
    saved = history_with_data()
    store.save(saved)
    write_text(path + ".new", saved.to_text()[:200])
    restored = History()
    assert store.load(restored, SAVED_NOW_S) is True
    assert restored.hour_samples("co2", SAVED_NOW_S) == saved.hour_samples("co2", SAVED_NOW_S)
    store.save(saved)
    assert os.listdir(folder) == ["history.json"]


def test_a_save_cut_off_between_its_delete_and_its_rename_still_loads():
    # On the card's FAT file system, MicroPython's rename deletes the old file and then renames the new one, so a power
    # cut between the two leaves only the new file, complete, under its temporary name.
    path = empty_test_folder() + "/history.json"
    store = HistoryStore(path, enabled=True)
    saved = history_with_data()
    store.save(saved)
    os.rename(path, path + TEMPORARY_SUFFIX)
    restored = History()
    assert store.load(restored, SAVED_NOW_S) is True
    assert restored.hour_samples("co2", SAVED_NOW_S) == saved.hour_samples("co2", SAVED_NOW_S)


def test_a_save_cut_off_while_writing_keeps_the_old_file():
    path = empty_test_folder() + "/history.json"
    store = HistoryStore(path, enabled=True)
    saved = history_with_data()
    store.save(saved)
    write_text(path + TEMPORARY_SUFFIX, '{"format": 1, "minu')
    restored = History()
    assert store.load(restored, SAVED_NOW_S) is True
    assert restored.hour_samples("co2", SAVED_NOW_S) == saved.hour_samples("co2", SAVED_NOW_S)
