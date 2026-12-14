"""Stand-in for the firmware's `machine` module on the Unix port, whose own `machine` has no I2C or Pin.

tests/run_tests.py puts tests/fakes first on sys.path, and the Unix port lets this file shadow the built-in module.
"""


class Pin:
    def __init__(self, number: int):
        self.number = number


class I2C:
    """Records how it was built. Tests that need a working bus use tests/fake_i2c.py instead."""

    def __init__(self, bus_id: int, sda: Pin, scl: Pin, freq: int = 400_000):
        self.construction = (bus_id, sda.number, scl.number, freq)


class RTC:
    """The system clock. Every RTC() shares one date and time, as every instance on the chip does.

    It starts at 2021-01-01 00:00:00, where rp2's clock starts after a reset, and `datetime()` takes and returns
    (year, month, day, weekday, hours, minutes, seconds, subseconds).
    """

    _datetime = (2021, 1, 1, 4, 0, 0, 0, 0)

    def datetime(self, datetime_tuple: "tuple | None" = None):
        if datetime_tuple is None:
            return RTC._datetime
        RTC._datetime = tuple(datetime_tuple)
        return None
