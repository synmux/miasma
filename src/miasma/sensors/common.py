"""Errors and route handling that every sensor module shares.

Miasma must keep running with any sensor missing, so the wrappers turn every bus or driver failure into a SensorError.
The application catches SensorError and carries on. Errors that mean a programming mistake, such as ValueError for an
out-of-range setting, pass through unchanged.

Pimoroni's firmware drivers raise RuntimeError when a breakout does not answer, and `machine.I2C` raises OSError, so
both count as sensor failures. The new error's message carries the original one. The raises use `from None` because
MicroPython prints a warning for `raise ... from error`, since it does not support exception chaining.
"""

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, TypeVar

    from miasma.multiplexer import Route

    DriverResult = TypeVar("DriverResult")


class SensorError(Exception):
    """A sensor could not be reached or read."""


class SensorNotFoundError(SensorError):
    """Nothing answered where the sensor should be, so its wrapper was not built."""


class DriverMissingError(SensorNotFoundError):
    """The sensor's driver module is not on the device. `just mip` installs third-party drivers into /lib."""


class SensorReadError(SensorError):
    """The sensor was there once, but an operation on it failed or returned data that failed its checks."""


def open_on_route(route: "Route", sensor_name: str, open_driver: "Callable[[], DriverResult]") -> "DriverResult":
    """Select `route`, then call `open_driver()` and return what it builds.

    Raises DriverMissingError if the driver module will not import, and SensorNotFoundError if the bus or the driver
    reports a failure.
    """
    try:
        route.select()
        return open_driver()
    except ImportError as error:
        raise DriverMissingError(f"{sensor_name} driver is not installed: {error}") from None
    except (OSError, RuntimeError) as error:
        raise SensorNotFoundError(f"{sensor_name} not found on {route}: {error}") from None


def run_on_route(
    route: "Route", sensor_name: str, action: str, operation: "Callable[[], DriverResult]"
) -> "DriverResult":
    """Select `route`, then call `operation()` and return its result. `action` names the step in the error message.

    Raises SensorReadError if the bus, the multiplexer, or the driver reports a failure.
    """
    try:
        route.select()
        return operation()
    except (OSError, RuntimeError) as error:
        raise SensorReadError(f"{sensor_name} failed while {action} on {route}: {error}") from None
