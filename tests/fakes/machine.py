"""Stand-in for the firmware's `machine` module on the Unix port, whose own `machine` has no I2C or Pin.

tests/run_tests.py puts tests/fakes first on sys.path, and the Unix port lets this file shadow the built-in module.

A pin reads high and drives nothing until a test joins wires to it with `connect_lines()`, which
tests/fake_bus_lines.py does. Then the pins behave as rp2's do, from `ports/rp2/machine_pin.c` at MicroPython v1.29.0:

- `Pin(number)` with no mode leaves the pin's function alone, and `value()` reads the wire whatever that function is.
- `init(Pin.OPEN_DRAIN, ...)` makes the pin a GPIO that either pulls its wire low or lets it go.
- Building an `I2C` hands its two pins back to the I2C controller, which lets go of both wires.
"""

# The microSD card's clock and data pins, which `miasma.storage.mount_sd_card()` makes outputs.
SD_CARD_SPI_PINS = (34, 35, 36)

_lines = None
_open_drain_pins = set()
# Every I2C built since the test started, as (bus_id, sda, scl, freq), so a test can count how often the bus reopened.
i2c_constructions = []


def connect_lines(lines):
    """Join `lines`, a fake_bus_lines.BusLines, to the pins, or pass None to leave the pins unconnected again."""
    global _lines
    _lines = lines
    _open_drain_pins.clear()
    i2c_constructions.clear()


class Pin:
    IN = 0
    OUT = 1
    OPEN_DRAIN = 2
    PULL_UP = 1
    PULL_DOWN = 2

    def __init__(
        self, number: int, mode: "int | None" = None, pull: "int | None" = None, *, value: "int | None" = None
    ):
        self.number = number
        if mode is not None:
            self.init(mode, pull, value=value)

    def init(self, mode: "int | None" = None, pull: "int | None" = None, *, value: "int | None" = None):
        if mode == Pin.OUT and self.number in SD_CARD_SPI_PINS:
            # tests/fakes/sdcard.py stands in for everything behind these pins.
            return
        if mode != Pin.OPEN_DRAIN:
            raise AssertionError("the fake Pin models only an open-drain output, and the microSD card's SPI pins")
        _open_drain_pins.add(self.number)
        if _lines is not None and _lines.carries(self.number):
            _lines.pins_on_i2c = False
            # rp2's open-drain pin lets its wire go unless it is given a value of 0.
            _lines.presto_pulls(self.number, value is not None and not value)

    def value(self, level: "int | None" = None) -> "int | None":
        if level is None:
            if _lines is None or not _lines.carries(self.number):
                return 1
            return _lines.level(self.number)
        if self.number not in _open_drain_pins:
            raise AssertionError(f"pin {self.number} was driven while it was not an open-drain output")
        if _lines is not None and _lines.carries(self.number):
            _lines.presto_pulls(self.number, not level)
        return None

    def __call__(self, level: "int | None" = None) -> "int | None":
        return self.value(level)


class I2C:
    """Records how it was built. Tests that need a working bus use tests/fake_i2c.py instead."""

    def __init__(self, bus_id: int, sda: Pin, scl: Pin, freq: int = 400_000):
        self.construction = (bus_id, sda.number, scl.number, freq)
        i2c_constructions.append(self.construction)
        for pin in (sda, scl):
            _open_drain_pins.discard(pin.number)
        if _lines is not None and _lines.carries(sda.number) and _lines.carries(scl.number):
            _lines.release_by_presto()
            _lines.pins_on_i2c = True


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


class SPI:
    """The microSD card's bus. tests/fakes/sdcard.py never uses it, so it only takes the real one's arguments."""

    def __init__(self, bus_id: int, *, sck: Pin, mosi: Pin, miso: Pin):
        pass
