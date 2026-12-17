"""Tests for miasma.twilight: civil dusk and dawn at a nominal mid-Britain point, and the hours when blue light counts
against the verdict."""

from miasma.local_time import epoch_from_civil, uk_offset_s
from miasma.twilight import (
    BLUE_LIGHT_CLOSES_BY_MINUTE,
    BLUE_LIGHT_OPENS_FROM_MINUTE,
    blue_light_window,
    civil_twilight_utc_minutes,
    in_blue_light_window,
)

# Minutes either way that the device's single-precision floats and the formula's own error may move a time.
TOLERANCE_MINUTES = 5


def local_minute(epoch_s: int) -> int:
    """The minute of the UK day for a UTC moment."""
    return ((epoch_s + uk_offset_s(epoch_s)) // 60) % 1440


def close(actual: "int | None", expected: int) -> bool:
    return actual is not None and abs(actual - expected) <= TOLERANCE_MINUTES


def test_civil_dusk_and_dawn_in_midwinter_and_midsummer():
    # Mid-December at 54 N, 2.5 W: civil dawn about 07:39 and civil dusk about 16:32, both GMT. York, at 1.1 W,
    # publishes about 07:38 and 16:27 for the same day.
    dawn_minutes, dusk_minutes = civil_twilight_utc_minutes(epoch_from_civil(2026, 12, 15, 12))
    assert close(dawn_minutes, 7 * 60 + 39), dawn_minutes
    assert close(dusk_minutes, 16 * 60 + 32), dusk_minutes
    # Mid-June: civil dawn about 02:43 UTC (03:43 BST) and civil dusk about 21:37 UTC (22:37 BST).
    dawn_minutes, dusk_minutes = civil_twilight_utc_minutes(epoch_from_civil(2027, 6, 15, 12))
    assert close(dawn_minutes, 2 * 60 + 43), dawn_minutes
    assert close(dusk_minutes, 21 * 60 + 37), dusk_minutes


def test_in_winter_the_window_runs_from_half_past_eight_to_six():
    opens, closes = blue_light_window(epoch_from_civil(2026, 12, 16, 12))
    assert (opens, closes) == (BLUE_LIGHT_OPENS_FROM_MINUTE, BLUE_LIGHT_CLOSES_BY_MINUTE)


def test_in_midsummer_the_window_follows_dusk_and_dawn():
    opens, closes = blue_light_window(epoch_from_civil(2027, 6, 15, 12))
    assert close(opens, 22 * 60 + 37), opens
    assert close(closes, 3 * 60 + 43), closes


def test_blue_light_counts_inside_the_window_only():
    winter_evening = epoch_from_civil(2026, 12, 16, 21, 0)
    winter_afternoon = epoch_from_civil(2026, 12, 16, 15, 0)
    winter_small_hours = epoch_from_civil(2026, 12, 17, 3, 0)
    winter_breakfast = epoch_from_civil(2026, 12, 17, 7, 30)
    assert in_blue_light_window(winter_evening)
    assert in_blue_light_window(winter_small_hours)
    assert not in_blue_light_window(winter_afternoon)
    assert not in_blue_light_window(winter_breakfast)
    # 21:30 BST in mid-June is still civil twilight at 54 N, so blue light does not count yet.
    june_evening = epoch_from_civil(2027, 6, 15, 20, 30)
    assert local_minute(june_evening) == 21 * 60 + 30
    assert not in_blue_light_window(june_evening)
    assert in_blue_light_window(epoch_from_civil(2027, 6, 15, 23, 0))


def test_without_a_clock_blue_light_never_counts():
    assert not in_blue_light_window(None)
