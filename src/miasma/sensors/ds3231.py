"""The DS3231 real-time clock on Adafruit's STEMMA QT board, through Peter Hinch's ds3231_gen driver.

The wrapper keeps the driver for its presence check, its time read, and its temperature, and adds what it lacks:

- The driver never reads the oscillator stop flag (OSF), which the chip sets at its first power-up and whenever its
  oscillator stops, such as after losing both supply and battery. The time is meaningless while OSF is set, so
  `read_time()` returns None then, and `set_time()` clears OSF.
- The driver's `set_time()` writes the seven time registers in seven transfers, so a bus failure part-way leaves a
  half-written time that looks valid. The wrapper writes all seven in one transfer.
- The driver decodes whatever the registers hold. The wrapper checks every field and raises SensorReadError for an
  impossible date or a clock that another tool left in 12-hour mode.
- The chip's day-of-week register follows whatever convention set it, so the wrapper works out the weekday and the
  day of the year from the date.

`read_time()` returns the tuple that `time.localtime()` does: (year, month, day, hour, minute, second, weekday,
yearday), with Monday as weekday 0. The chip keeps whatever time it was given, so keep it on UTC, as `ntptime` does.

The temperature comes from the chip's own sensor, for its crystal compensation. It has 0.25 °C steps but is accurate
only to ±3 °C, and the chip converts it once every 64 s.

The chip has no sleep mode, since it must keep counting. It draws up to 110 µA from the bus supply while idle, and
about 1 µA to 3 µA from its coin cell when the supply is off. Its only power setting is the 32 kHz output, which the
Presto does not use and which `set_32khz_output(False)` turns off.
"""

import machine
from micropython import const

from miasma.sensors.common import open_on_route, read_register, run_on_route, write_register

TYPE_CHECKING = False
if TYPE_CHECKING:
    from ds3231_gen import DS3231

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "DS3231"
DS3231_ADDRESS = const(0x68)
# The chip's years register holds two digits, which the driver and the wrapper read as 2000 to 2099.
MIN_YEAR = const(2000)
MAX_YEAR = const(2099)
TEMPERATURE_RESOLUTION_CELSIUS = 0.25
TEMPERATURE_ACCURACY_CELSIUS = const(3)
TEMPERATURE_CONVERSION_INTERVAL_S = const(64)

_SECONDS = const(0x00)
_STATUS = const(0x0F)
_OSCILLATOR_STOP_FLAG = const(0x80)
_ENABLE_32KHZ = const(0x08)
# The driver reads the hours register's 12-hour bit as a tens digit of 4, so 12-hour mode decodes as 40 or more.
_TWELVE_HOUR_DECODED = const(40)
_SATURDAY = const(5)
_DAYS_IN_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_DAYS_BEFORE_MONTH = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)


def to_bcd(value: int) -> int:
    """Pack a number from 0 to 99 into binary-coded decimal, one digit per nibble."""
    if not 0 <= value <= 99:
        raise ValueError(f"binary-coded decimal holds 0 to 99, not {value}")
    return ((value // 10) << 4) | (value % 10)


def is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def days_in_month(year: int, month: int) -> int:
    if month == 2 and is_leap_year(year):
        return 29
    return _DAYS_IN_MONTH[month - 1]


def day_of_year(year: int, month: int, day: int) -> int:
    """Return the day of the year, from 1 on 1 January, as `time.localtime()` does."""
    leap_day = 1 if month > 2 and is_leap_year(year) else 0
    return _DAYS_BEFORE_MONTH[month - 1] + day + leap_day


def _leap_years_before(year: int) -> int:
    earlier = year - 1
    return earlier // 4 - earlier // 100 + earlier // 400


def day_of_week(year: int, month: int, day: int) -> int:
    """Return the weekday, from 0 on Monday to 6 on Sunday, as `time.localtime()` does. 1 January 2000 was a
    Saturday."""
    days_since_2000 = (
        365 * (year - 2000) + _leap_years_before(year) - _leap_years_before(2000) + day_of_year(year, month, day) - 1
    )
    return (_SATURDAY + days_since_2000) % 7


def _datetime_problem(year: int, month: int, day: int, hour: int, minute: int, second: int) -> "str | None":
    """Return why the clock cannot hold this time, or None when it can."""
    fields = (("year", year), ("month", month), ("day", day), ("hour", hour), ("minute", minute), ("second", second))
    for name, value in fields:
        if not isinstance(value, int):
            return f"{name} {value} is not a whole number"
    if not MIN_YEAR <= year <= MAX_YEAR:
        return f"year {year} is outside {MIN_YEAR} to {MAX_YEAR}"
    if not 1 <= month <= 12:
        return f"month {month} is outside 1 to 12"
    if not 1 <= day <= days_in_month(year, month):
        return f"day {day} is not in {year}-{month:02d}"
    if not 0 <= hour <= 23:
        return f"hour {hour} is outside 0 to 23"
    if not 0 <= minute <= 59:
        return f"minute {minute} is outside 0 to 59"
    if not 0 <= second <= 59:
        return f"second {second} is outside 0 to 59"
    return None


def _build_driver(i2c: "I2CBus") -> "DS3231":
    from ds3231_gen import DS3231

    return DS3231(i2c)


class Ds3231:
    """A DS3231 on `route`. Construction raises SensorNotFoundError when the chip does not answer at 0x68."""

    def __init__(self, route: "Route"):
        self.route = route
        self._driver = open_on_route(route, SENSOR_NAME, lambda: _build_driver(route.i2c))

    def _run(self, action: str, operation):
        return run_on_route(self.route, SENSOR_NAME, action, operation)

    def _status(self) -> int:
        return read_register(self.route.i2c, DS3231_ADDRESS, _STATUS)

    def _write_status(self, status: int):
        write_register(self.route.i2c, DS3231_ADDRESS, _STATUS, status)

    def read_time(self) -> "tuple[int, int, int, int, int, int, int, int] | None":
        """Return the time as `time.localtime()` gives it, or None if the oscillator has stopped since the clock was
        last set. Raises SensorReadError if the bus fails or the registers hold an impossible time."""
        return self._run("reading the time", self._read_time)

    def _read_time(self) -> "tuple[int, int, int, int, int, int, int, int] | None":
        if self._status() & _OSCILLATOR_STOP_FLAG:
            return None
        year, month, day, hour, minute, second, _, _ = self._driver.get_time()
        if hour >= _TWELVE_HOUR_DECODED:
            raise RuntimeError("the clock is in 12-hour mode, which set_time() replaces with 24-hour mode")
        problem = _datetime_problem(year, month, day, hour, minute, second)
        if problem is not None:
            raise RuntimeError(f"the clock holds an impossible time: {problem}")
        return (year, month, day, hour, minute, second, day_of_week(year, month, day), day_of_year(year, month, day))

    def set_time(self, datetime_tuple: tuple):
        """Set the clock from (year, month, day, hour, minute, second), ignoring anything after the seconds, so a
        `time.localtime()` tuple works. Clears the oscillator stop flag.

        Raises ValueError for a time the clock cannot hold, and SensorReadError if the bus fails or the oscillator
        will not run.
        """
        year, month, day, hour, minute, second = datetime_tuple[:6]
        problem = _datetime_problem(year, month, day, hour, minute, second)
        if problem is not None:
            raise ValueError(f"the DS3231 cannot hold that time: {problem}")
        # Hinch's driver numbers the days from 1 on Monday, so the wrapper writes the same.
        registers = bytes(
            (
                to_bcd(second),
                to_bcd(minute),
                to_bcd(hour),
                day_of_week(year, month, day) + 1,
                to_bcd(day),
                to_bcd(month),
                to_bcd(year - MIN_YEAR),
            )
        )
        self._run("setting the time", lambda: self._write_time(registers))

    def _write_time(self, registers: bytes):
        self.route.i2c.writeto_mem(DS3231_ADDRESS, _SECONDS, registers)
        self._write_status(self._status() & ~_OSCILLATOR_STOP_FLAG)
        if self._status() & _OSCILLATOR_STOP_FLAG:
            raise RuntimeError("the oscillator stop flag will not clear, so the oscillator is not running")

    def temperature_celsius(self) -> float:
        """Return the chip's temperature in °C, to ±3 °C, as of its last conversion."""
        return self._run("reading the temperature", self._driver.temperature)

    def restore_system_clock(self) -> bool:
        """Set the Presto's clock from this one and return True, or return False and leave it alone while the
        oscillator stop flag is set. Raises SensorReadError, as read_time() does, if the bus fails or the clock holds an
        impossible time or runs in 12-hour mode. Call it at start-up, before the network is up."""
        current = self.read_time()
        if current is None:
            return False
        year, month, day, hour, minute, second, weekday, _ = current
        machine.RTC().datetime((year, month, day, weekday, hour, minute, second, 0))
        return True

    def save_system_clock(self):
        """Set this clock from the Presto's. Call it only after `ntptime` or another source has set the Presto's
        clock, which otherwise starts at 2021-01-01 after power-up or a hard reset and would overwrite a good time."""
        year, month, day, _, hour, minute, second, _ = machine.RTC().datetime()
        self.set_time((year, month, day, hour, minute, second))

    def set_32khz_output(self, enabled: bool):
        """Turn the 32 kHz output pin on or off. It is on at power-up, and turning it off saves a little current."""

        def write():
            status = self._status()
            self._write_status(status | _ENABLE_32KHZ if enabled else status & ~_ENABLE_32KHZ)

        self._run("setting the 32 kHz output", write)
