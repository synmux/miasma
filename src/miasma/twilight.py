"""When blue light counts against the verdict: evening and night, from civil dusk and dawn at a nominal point.

Bright, blue-rich light by day is good for the body clock, and blue light in the evening is not. Brown and others' 2022
consensus (PLOS Biology 20(3) e3001571) asks for light "depleted in short wavelengths" from at least three hours
before bedtime. The blue share therefore counts only between the later of BLUE_LIGHT_OPENS_FROM_MINUTE (20:30) and
civil dusk, and the earlier of BLUE_LIGHT_CLOSES_BY_MINUTE (06:00) and civil dawn, in UK time. Daylight is about 20%
blue, and twilight bluer, and no lamp changes either, so a window fixed by the clock alone would judge June daylight.

Civil dusk and dawn, when the sun's centre is 6 degrees below the horizon, come from NOAA's solar equations at a
nominal 54 N, 2.5 W, the middle of Britain, so the repository holds no location. Across Britain the times differ by
about half an hour in midsummer, which the window's purpose tolerates. In winter the window is 20:30 to 06:00, and in
mid-June about 22:37 to 03:43.

The arithmetic needs only `math`, so the logic tests run it on the Unix port. The Presto computes in single-precision
floats, which moves a time by well under a minute.
"""

import math

from micropython import const

from miasma.local_time import civil_from_epoch, epoch_from_civil, uk_offset_s

LATITUDE_DEGREES = 54.0
LONGITUDE_DEGREES = -2.5
CIVIL_ZENITH_DEGREES = 96.0

# Minutes of the UK day: the window opens no earlier than 20:30 and closes no later than 06:00.
BLUE_LIGHT_OPENS_FROM_MINUTE = const(20 * 60 + 30)
BLUE_LIGHT_CLOSES_BY_MINUTE = const(6 * 60)
MINUTES_PER_DAY = const(1440)


def _day_of_year(epoch_s: int) -> int:
    year = civil_from_epoch(epoch_s)[0]
    return (epoch_s - epoch_from_civil(year, 1, 1)) // 86_400 + 1


def civil_twilight_utc_minutes(epoch_s: int) -> "tuple[int | None, int | None]":
    """Civil dawn and civil dusk, in minutes after midnight UTC, on the day of `epoch_s`. Either is None when the sun
    never gets 6 degrees below the horizon that day, which happens north of about 54.5 N around midsummer."""
    fractional_year = 2 * math.pi / 365 * (_day_of_year(epoch_s) - 1)
    equation_of_time_minutes = 229.18 * (
        0.000075
        + 0.001868 * math.cos(fractional_year)
        - 0.032077 * math.sin(fractional_year)
        - 0.014615 * math.cos(2 * fractional_year)
        - 0.040849 * math.sin(2 * fractional_year)
    )
    declination = (
        0.006918
        - 0.399912 * math.cos(fractional_year)
        + 0.070257 * math.sin(fractional_year)
        - 0.006758 * math.cos(2 * fractional_year)
        + 0.000907 * math.sin(2 * fractional_year)
        - 0.002697 * math.cos(3 * fractional_year)
        + 0.00148 * math.sin(3 * fractional_year)
    )
    latitude = math.radians(LATITUDE_DEGREES)
    cosine_hour_angle = math.cos(math.radians(CIVIL_ZENITH_DEGREES)) / (
        math.cos(latitude) * math.cos(declination)
    ) - math.tan(latitude) * math.tan(declination)
    if not -1 <= cosine_hour_angle <= 1:
        return None, None
    hour_angle_degrees = math.degrees(math.acos(cosine_hour_angle))
    noon_minutes = 720 - 4 * LONGITUDE_DEGREES - equation_of_time_minutes
    dawn = round(noon_minutes - 4 * hour_angle_degrees)
    dusk = round(noon_minutes + 4 * hour_angle_degrees)
    return dawn, dusk


def blue_light_window(epoch_s: int) -> "tuple[int, int]":
    """The minutes of the UK day when the window opens and closes, for the day of `epoch_s`."""
    offset_minutes = uk_offset_s(epoch_s) // 60
    dawn, dusk = civil_twilight_utc_minutes(epoch_s)
    opens = BLUE_LIGHT_OPENS_FROM_MINUTE if dusk is None else max(BLUE_LIGHT_OPENS_FROM_MINUTE, dusk + offset_minutes)
    closes = BLUE_LIGHT_CLOSES_BY_MINUTE if dawn is None else min(BLUE_LIGHT_CLOSES_BY_MINUTE, dawn + offset_minutes)
    return opens, closes


def in_blue_light_window(epoch_s: "int | None") -> bool:
    """Whether blue light counts at this UTC moment. Never without a clock."""
    if epoch_s is None:
        return False
    opens, closes = blue_light_window(epoch_s)
    local_minute = ((epoch_s + uk_offset_s(epoch_s)) // 60) % MINUTES_PER_DAY
    return local_minute >= opens or local_minute < closes
