"""Tests for miasma.local_time: UTC seconds to UK civil time, and the header's time and date text."""

from miasma.local_time import (
    BST_OFFSET_S,
    UNKNOWN_UTC_STAMP,
    civil_from_epoch,
    date_text,
    epoch_from_civil,
    last_sunday,
    time_text,
    uk_local,
    uk_offset_s,
    utc_stamp,
)

MONDAY = 0
THURSDAY = 3
WEDNESDAY = 2


def test_the_epoch_starts_on_a_thursday_at_midnight():
    assert civil_from_epoch(0) == (1970, 1, 1, 0, 0, 0, THURSDAY)


def test_a_known_moment_converts_both_ways():
    epoch_s = epoch_from_civil(2026, 12, 16, 23, 10, 47)
    assert epoch_s == 1797462647
    assert civil_from_epoch(epoch_s) == (2026, 12, 16, 23, 10, 47, WEDNESDAY)


def test_a_leap_day_converts_both_ways():
    epoch_s = epoch_from_civil(2028, 2, 29, 12)
    assert civil_from_epoch(epoch_s)[:3] == (2028, 2, 29)
    assert civil_from_epoch(epoch_s + 86_400)[:3] == (2028, 3, 1)


def test_the_last_sunday_of_a_month_can_be_its_last_day():
    assert last_sunday(2026, 3) == 29
    assert last_sunday(2026, 10) == 25
    assert last_sunday(2027, 10) == 31


def test_summer_time_starts_at_one_in_the_morning_utc_on_the_last_sunday_of_march():
    starts_s = epoch_from_civil(2026, 3, 29, 1)
    assert uk_offset_s(starts_s - 1) == 0
    assert uk_offset_s(starts_s) == BST_OFFSET_S


def test_summer_time_ends_at_one_in_the_morning_utc_on_the_last_sunday_of_october():
    ends_s = epoch_from_civil(2026, 10, 25, 1)
    assert uk_offset_s(ends_s - 1) == BST_OFFSET_S
    assert uk_offset_s(ends_s) == 0


def test_winter_and_summer_dates_take_their_offsets():
    assert uk_offset_s(epoch_from_civil(2026, 12, 16, 12)) == 0
    assert uk_offset_s(epoch_from_civil(2026, 7, 1, 12)) == BST_OFFSET_S


def test_uk_local_time_adds_the_offset():
    assert uk_local(epoch_from_civil(2026, 7, 1, 23, 30))[:5] == (2026, 7, 2, 0, 30)
    assert uk_local(epoch_from_civil(2026, 12, 16, 23, 30))[:5] == (2026, 12, 16, 23, 30)


def test_the_time_is_twenty_four_hour_with_two_digit_fields():
    assert time_text((2026, 12, 16, 9, 5, 0, WEDNESDAY)) == "09:05"
    assert time_text((2026, 12, 16, 23, 59, 59, WEDNESDAY)) == "23:59"


def test_the_date_is_short_with_the_day_unpadded():
    assert date_text((2026, 12, 16, 9, 5, 0, WEDNESDAY)) == "Wed 16 Dec"
    assert date_text((2026, 6, 1, 9, 5, 0, MONDAY)) == "Mon 1 Jun"


def test_a_utc_stamp_is_iso_8601_to_the_second():
    assert utc_stamp(epoch_from_civil(2026, 12, 17, 3, 15, 44)) == "2026-12-17T03:15:44Z"
    assert utc_stamp(0) == "1970-01-01T00:00:00Z"
    assert len(UNKNOWN_UTC_STAMP) == len(utc_stamp(0))
