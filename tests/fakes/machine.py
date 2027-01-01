"""Stand-in for the firmware's `machine` module on the Unix port, whose own `machine` has no I2C or Pin.

tests/run_tests.py puts tests/fakes first on sys.path, and the Unix port lets this file shadow the built-in module.

A pin reads high and drives nothing until a test joins wires to it with `connect_lines()`, which
tests/fake_bus_lines.py does. Then the pins behave as rp2's do, from `ports/rp2/machine_pin.c` at MicroPython v1.29.0:

- `Pin(number)` with no mode leaves the pin's function alone, and `value()` reads the wire whatever that function is.
- `init(Pin.OPEN_DRAIN, ...)` makes the pin a GPIO that either pulls its wire low or lets it go.
- Building an `I2C` hands its two pins back to the I2C controller, which lets go of both wires.

The chip's reset, its watchdog and its scratch registers are here for the boot stage. `reset()` raises FakeReset, which
no `except Exception` catches, because the real one never returns. The watchdog goes off, as FakeWatchdogReset, when
the fake clock shows that a feed came too late. tests/fake_chip.py starts each test with a cold chip.
"""

import array
import time

from micropython import const

PWRON_RESET = const(1)
WDT_RESET = const(3)

# WDT_TIMEOUT_MAX for the RP2350 in `ports/rp2/machine_wdt.c` at MicroPython v1.29.0.
MAX_WATCHDOG_TIMEOUT_MS = const(16_777)
# The address of the RP2350's watchdog control register through the alias that clears the bits written to it, and the
# bit that enables the watchdog, from pico-sdk 2.2.0: WATCHDOG_BASE, REG_ALIAS_CLR_BITS and WATCHDOG_CTRL_ENABLE_BITS.
WATCHDOG_CTRL_CLEAR_ADDRESS = 0x400D_8000 + 0x3000
WATCHDOG_ENABLE_BIT = 1 << 30

# The microSD card's clock and data pins, which `miasma.storage.mount_sd_card()` makes outputs, and its chip select.
SD_CARD_SPI_PINS = (34, 35, 36)
SD_CHIP_SELECT_PIN = 39
# The card in the slot, a fake_sd_card.FakeSdCard, or None.
sd_card_slot = None

# The chip's unique ID, made up. The last six digits are the Presto's identifier in `miasma.device_identity`.
UNIQUE_ID = b"\x4f\x1c\x2a\x7b\xe9\x0a\xbb\x01"

_lines = None
_open_drain_pins = set()
# Every I2C built since the test started, as (bus_id, sda, scl, freq), so a test can count how often the bus reopened.
i2c_constructions = []


def unique_id() -> bytes:
    """The RP2350's unique ID, 8 bytes."""
    return UNIQUE_ID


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
            # The SPI below stands in for these pins.
            return
        if mode == Pin.OUT and self.number == SD_CHIP_SELECT_PIN:
            _select_sd_card(value)
            return
        if mode != Pin.OPEN_DRAIN:
            raise AssertionError("the fake Pin models only an open-drain output, and the microSD card's SPI pins")
        _open_drain_pins.add(self.number)
        if _lines is not None and _lines.carries(self.number):
            _lines.pins_on_i2c = False
            # rp2's open-drain pin lets its wire go unless it is given a value of 0.
            _lines.presto_pulls(self.number, value is not None and not value)

    def value(self, level: "int | None" = None) -> "int | None":
        if self.number == SD_CHIP_SELECT_PIN:
            _select_sd_card(level)
            return None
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
    """The microSD card's bus. It passes each byte to the card in `sd_card_slot`, and moves the fake clock on by the
    time that the bytes take. An empty slot reads as ones."""

    def __init__(self, bus_id: int, *, sck: Pin, mosi: Pin, miso: Pin):
        if (bus_id, sck.number, mosi.number, miso.number) != (0,) + SD_CARD_SPI_PINS:
            raise AssertionError("the microSD card is on SPI0, on GPIO 34 to 36")
        self._baudrate = 1_000_000

    def init(self, *, baudrate: int, phase: int, polarity: int):
        if phase != 0 or polarity != 0:
            raise AssertionError("the microSD card takes SPI mode 0")
        self._baudrate = baudrate

    def write_readinto(self, sent, received):
        for index in range(len(sent)):
            received[index] = 0xFF if sd_card_slot is None else sd_card_slot.exchange(sent[index])
        time.sleep_us(len(sent) * 8_000_000 // self._baudrate)

    def write(self, sent):
        self.write_readinto(sent, bytearray(len(sent)))

    def readinto(self, received, sent_byte: int = 0):
        self.write_readinto(bytes((sent_byte,)) * len(received), received)

    def read(self, count: int, sent_byte: int = 0) -> bytes:
        received = bytearray(count)
        self.readinto(received, sent_byte)
        return bytes(received)


def _select_sd_card(level: "int | None"):
    """Chip select is active low."""
    if sd_card_slot is not None:
        sd_card_slot.select(not level)


class FakeReset(BaseException):
    """The chip has reset: `machine.reset()` never returns on the Presto."""


class FakeWatchdogReset(BaseException):
    """The watchdog has reset the chip, because nothing fed it in time."""


_reset_cause = PWRON_RESET
# The watchdog's timeout while it runs, or None, and when it was last fed.
watchdog_timeout_ms = None
_fed_at_ms = 0
# The three regions that `mem_backup()` gives on the RP2350: the watchdog's scratch registers 0 to 3 and 5 to 7, and
# the power manager's eight, from `ports/rp2/machine_mem_backup.c` at MicroPython v1.29.0.
_backup_regions = tuple(memoryview(array.array("I", [0] * length)) for length in (4, 3, 8))


def start_chip(reset_cause: int, keep_backup: bool):
    """Start the chip again, as a test asks: `mem_backup()` keeps its contents through every reset but a power cut."""
    global _reset_cause, watchdog_timeout_ms
    _reset_cause = reset_cause
    watchdog_timeout_ms = None
    if not keep_backup:
        for region in _backup_regions:
            for index in range(len(region)):
                region[index] = 0


def reset_cause() -> int:
    return _reset_cause


def reset():
    raise FakeReset()


def mem_backup(region: int = 0):
    return _backup_regions if region == -1 else _backup_regions[region]


class WDT:
    def __init__(self, id: int = 0, timeout: int = 5000):
        global watchdog_timeout_ms, _fed_at_ms
        if id != 0:
            raise ValueError(f"WDT({id}) doesn't exist")
        if timeout > MAX_WATCHDOG_TIMEOUT_MS:
            raise ValueError(f"timeout exceeds {MAX_WATCHDOG_TIMEOUT_MS}")
        watchdog_timeout_ms = timeout
        _fed_at_ms = time.ticks_ms()

    def feed(self):
        """Real hardware resets in the middle of whatever comes too late. This raises at the feed after it, and
        `check_watchdog()` anywhere else that a test calls it."""
        global _fed_at_ms
        check_watchdog()
        _fed_at_ms = time.ticks_ms()


def check_watchdog():
    """Raise FakeWatchdogReset if the watchdog runs, and nothing has fed it for longer than its timeout."""
    if watchdog_timeout_ms is not None and time.ticks_diff(time.ticks_ms(), _fed_at_ms) > watchdog_timeout_ms:
        raise FakeWatchdogReset()


class _Memory32:
    """`mem32`, for the one write that the boot stage makes: clearing the watchdog's enable bit."""

    def __setitem__(self, address: int, value: int):
        global watchdog_timeout_ms
        if address != WATCHDOG_CTRL_CLEAR_ADDRESS or value != WATCHDOG_ENABLE_BIT:
            raise AssertionError(f"the fake mem32 models no write of {value:#x} to {address:#x}")
        watchdog_timeout_ms = None


mem32 = _Memory32()
