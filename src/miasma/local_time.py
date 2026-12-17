"""UK civil time from UTC seconds, and the header's time and date text.

The DS3231 keeps UTC, and `Ds3231.restore_system_clock()` copies it into the Presto's clock, so `time.time()` gives UTC
seconds since 1970 once the clock is set. Home's header shows UK time: GMT in winter and British Summer Time, an hour
ahead, from 01:00 UTC on the last Sunday of March to 01:00 UTC on the last Sunday of October. That rule needs no network
and no time zone database.

The calendar arithmetic is Howard Hinnant's `days_from_civil` and `civil_from_days`, so the module depends on no port's
`time.gmtime()` and the logic tests run it on the fake clock.
"""

from micropython import const

SECONDS_PER_DAY = const(86_400)
BST_OFFSET_S = const(3600)
# Summer time starts and ends at this hour, UTC.
SUMMER_TIME_CHANGE_HOUR_UTC = const(1)
SUMMER_TIME_START_MONTH = const(3)
SUMMER_TIME_END_MONTH = const(10)

DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTH_NAMES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# 1970-01-01 was a Thursday, and weekdays count from Monday as 0, as `time.gmtime()` counts them.
_EPOCH_WEEKDAY = const(3)
_SUNDAY = const(6)
_DAYS_PER_ERA = const(146_097)


def _days_from_civil(year: int, month: int, day: int) -> int:
    """Days from 1970-01-01 to a date in the proleptic Gregorian calendar."""
    if month <= 2:
        year -= 1
    era = (year if year >= 0 else year - 399) // 400
    year_of_era = year - era * 400
    shifted_month = month - 3 if month > 2 else month + 9
    day_of_year = (153 * shifted_month + 2) // 5 + day - 1
    day_of_era = year_of_era * 365 + year_of_era // 4 - year_of_era // 100 + day_of_year
    return era * _DAYS_PER_ERA + day_of_era - 719_468


def _civil_from_days(days: int) -> "tuple[int, int, int]":
    """The (year, month, day) that falls `days` after 1970-01-01."""
    days += 719_468
    era = (days if days >= 0 else days - _DAYS_PER_ERA + 1) // _DAYS_PER_ERA
    day_of_era = days - era * _DAYS_PER_ERA
    year_of_era = (day_of_era - day_of_era // 1460 + day_of_era // 36_524 - day_of_era // 146_096) // 365
    day_of_year = day_of_era - (365 * year_of_era + year_of_era // 4 - year_of_era // 100)
    shifted_month = (5 * day_of_year + 2) // 153
    day = day_of_year - (153 * shifted_month + 2) // 5 + 1
    month = shifted_month + 3 if shifted_month < 10 else shifted_month - 9
    year = year_of_era + era * 400 + (1 if month <= 2 else 0)
    return year, month, day


def epoch_from_civil(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> int:
    """Seconds since 1970-01-01 00:00:00 for a civil date and time in the same zone."""
    return _days_from_civil(year, month, day) * SECONDS_PER_DAY + hour * 3600 + minute * 60 + second


def civil_from_epoch(epoch_s: int) -> "tuple[int, int, int, int, int, int, int]":
    """(year, month, day, hour, minute, second, weekday) for seconds since 1970, with Monday as weekday 0."""
    days, seconds_of_day = divmod(int(epoch_s), SECONDS_PER_DAY)
    year, month, day = _civil_from_days(days)
    hour, remainder = divmod(seconds_of_day, 3600)
    minute, second = divmod(remainder, 60)
    return year, month, day, hour, minute, second, (days + _EPOCH_WEEKDAY) % 7


# What stands in for the time in a stamp made before the clock was set: as wide as "2026-12-17T03:15:44Z".
UNKNOWN_UTC_STAMP = "----------T--:--:--Z"


def utc_stamp(epoch_s: int) -> str:
    """`epoch_s` as an ISO 8601 UTC time to the second, such as 2026-12-17T03:15:44Z, as the card log and the MQTT
    log relay stamp each line."""
    year, month, day, hour, minute, second, _ = civil_from_epoch(epoch_s)
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}Z"


def last_sunday(year: int, month: int) -> int:
    """The day of the month of the month's last Sunday."""
    next_month_days = _days_from_civil(year + 1, 1, 1) if month == 12 else _days_from_civil(year, month + 1, 1)
    last_day_days = next_month_days - 1
    last_day_weekday = (last_day_days + _EPOCH_WEEKDAY) % 7
    last_day = _civil_from_days(last_day_days)[2]
    return last_day - (last_day_weekday - _SUNDAY) % 7


def uk_offset_s(epoch_s: int) -> int:
    """The UK's offset from UTC at a moment: BST_OFFSET_S during summer time, otherwise 0."""
    year = civil_from_epoch(epoch_s)[0]
    starts_s = epoch_from_civil(
        year, SUMMER_TIME_START_MONTH, last_sunday(year, SUMMER_TIME_START_MONTH), SUMMER_TIME_CHANGE_HOUR_UTC
    )
    ends_s = epoch_from_civil(
        year, SUMMER_TIME_END_MONTH, last_sunday(year, SUMMER_TIME_END_MONTH), SUMMER_TIME_CHANGE_HOUR_UTC
    )
    return BST_OFFSET_S if starts_s <= epoch_s < ends_s else 0


def uk_local(epoch_s: int) -> "tuple[int, int, int, int, int, int, int]":
    """UK civil time for UTC seconds since 1970, as `civil_from_epoch()` lays it out."""
    return civil_from_epoch(epoch_s + uk_offset_s(epoch_s))


def time_text(local: "tuple[int, ...]") -> str:
    """The 24-hour time, as the header shows it: "14:32"."""
    return f"{local[3]:02d}:{local[4]:02d}"


def date_text(local: "tuple[int, ...]") -> str:
    """The short date, as the header shows it: "Wed 16 Dec"."""
    return f"{DAY_NAMES[local[6]]} {local[2]} {MONTH_NAMES[local[1] - 1]}"
