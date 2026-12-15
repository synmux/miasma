"""Errors and route handling that every sensor module shares.

Miasma must keep running with any sensor missing, so the wrappers turn every bus or driver failure into a SensorError.
The application catches SensorError and carries on. Errors that mean a programming mistake, such as ValueError for an
out-of-range setting, pass through unchanged.

Pimoroni's firmware drivers raise RuntimeError when a breakout does not answer, and `machine.I2C` raises OSError, so
both count as sensor failures. The new error's message carries the original one. The raises use `from None` because
MicroPython prints a warning for `raise ... from error`, since it does not support exception chaining.

`route.select()` runs before every operation. With a bus guard on the route, it raises while a board holds SDA or SCL
low, so no driver starts a transfer on a stuck bus. That matters most for Pimoroni's C drivers, which have no timeout
and would never return. After each operation the route hears how it ended, and the guard names the last one when it
reports a stuck bus.
"""

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, TypeVar

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

    DriverResult = TypeVar("DriverResult")


# What `open_on_route` calls its operation when it tells the route about it.
OPENING = "opening"


class SensorError(Exception):
    """A sensor could not be reached or read."""


class SensorNotFoundError(SensorError):
    """Nothing answered where the sensor should be, so its wrapper was not built."""


class DriverMissingError(SensorNotFoundError):
    """The sensor's driver module is not on the device. `just mip` installs third-party drivers into /lib."""


class SensorReadError(SensorError):
    """The sensor was there once, but an operation on it failed or returned data that failed its checks."""


def open_on_route(
    route: "Route", sensor_name: str, open_driver: "Callable[[], DriverResult]", untimed: bool = False
) -> "DriverResult":
    """Select `route`, then call `open_driver()` and return what it builds.

    Raises DriverMissingError if the driver module will not import, and SensorNotFoundError if the bus or the driver
    reports a failure. Tells the route how the operation ended, for the bus guard's reports.

    Pass `untimed=True` when `open_driver` calls a driver whose transfers have no timeout, as Pimoroni's C drivers do.
    The route then announces the call on the serial console before it starts, because such a call never returns if
    the bus sticks during it.
    """
    try:
        route.select()
        if untimed:
            route.announce_untimed(sensor_name, OPENING)
        driver = open_driver()
    except ImportError as error:
        raise DriverMissingError(f"{sensor_name} driver is not installed: {error}") from None
    except (OSError, RuntimeError) as error:
        route.note(sensor_name, OPENING, error)
        raise SensorNotFoundError(f"{sensor_name} not found on {route}: {error}") from None
    route.note(sensor_name, OPENING)
    return driver


def run_on_route(
    route: "Route", sensor_name: str, action: str, operation: "Callable[[], DriverResult]", untimed: bool = False
) -> "DriverResult":
    """Select `route`, then call `operation()` and return its result. `action` names the step in the error message.

    Raises SensorReadError if the bus, the multiplexer, or the driver reports a failure. Tells the route how the
    operation ended, for the bus guard's reports. Pass `untimed=True` as for `open_on_route`.
    """
    try:
        route.select()
        if untimed:
            route.announce_untimed(sensor_name, action)
        result = operation()
    except (OSError, RuntimeError) as error:
        route.note(sensor_name, action, error)
        raise SensorReadError(f"{sensor_name} failed while {action} on {route}: {error}") from None
    route.note(sensor_name, action)
    return result


def read_register(i2c: "I2CBus", address: int, register: int) -> int:
    """Read one byte from `register` of the chip at `address`."""
    return i2c.readfrom_mem(address, register, 1)[0]


def write_register(i2c: "I2CBus", address: int, register: int, value: int):
    """Write the byte `value`, from 0 to 255, to `register` of the chip at `address`."""
    i2c.writeto_mem(address, register, bytes((value,)))


def ensure_awake(route: "Route", sensor_name: str, asleep: bool, action: str):
    """Raise SensorReadError if the sensor is asleep. `action` names the refused operation in the message, such as
    "a read"."""
    if asleep:
        raise SensorReadError(f"{sensor_name} on {route} refused {action} while asleep; call wake() first")


def check_settings(i2c: "I2CBus", address: int, register: int, expected: bytes):
    """Read as many bytes as `expected` holds, from `register` on, and raise RuntimeError if they differ from it.

    A chip that lost power, as when someone unplugs its board and plugs it back in, starts again with its default
    settings, and its data stops changing. Call this inside `run_on_route`, which turns the RuntimeError into
    SensorReadError.
    """
    if i2c.readfrom_mem(address, register, len(expected)) != expected:
        raise RuntimeError("the chip no longer holds its settings, as after a power cut; call wake() to restore them")
