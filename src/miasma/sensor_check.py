"""Checks, run once at start-up, of which modules on the Qw/ST bus answer and respond, for the sensor check screen.

`sensor_checks()` returns one check per row of the screen, in channel order: the PCA9548 first, then each sensor
behind it. `run()` on a check returns a `CheckResult` and never raises SensorError, so one failed module cannot stop
the rest. A ValueError or another programming mistake still passes through, as everywhere else in Miasma.

A sensor passes when its wrapper builds and then answers one quick operation that changes nothing it measures next.
Building the wrapper resets the chip to the wrapper's settings, as the application does at every start.

| Sensor    | Operation after the wrapper builds                                                    |
| --------- | ------------------------------------------------------------------------------------- |
| ICP-10125 | `read()`, one measurement of about 6 ms                                               |
| BME690    | `read()`, one forced-mode cycle of about 143 ms                                       |
| SCD-41    | `temperature_offset()`, because a measurement takes 5 s and a burst of 175 mA         |
| LSM6DSOX  | `read()`                                                                              |
| LIS3MDL   | `read()`, which takes the sample that construction waited for                         |
| PMSA003I  | `read()`, one frame of 3.2 ms, after the one that construction read                   |
| AS7343    | `read()`, one measurement of about 160 ms                                             |
| DS3231    | `temperature_celsius()`, which answers even while the clock is unset                  |
| AS3935    | `storm_distance_km()`, because `poll()` could swallow a real event                    |

The PCA9548 passes when `Multiplexer.present` is True.

While a board holds the bus's SDA or SCL wire low, every check reports NOT_FOUND and names the wire in its message.
No driver runs on such a bus, because the route refuses first. `miasma.bus` explains why that matters.
"""

from miasma.console import log
from miasma.multiplexer import (
    AS3935_CHANNEL,
    AS7343_CHANNEL,
    BME690_CHANNEL,
    DS3231_CHANNEL,
    ICP10125_CHANNEL,
    IMU_CHANNEL,
    PMSA003I_CHANNEL,
    SCD41_CHANNEL,
    Route,
)
from miasma.sensors import as3935, as7343, bme690, ds3231, icp10125, lis3mdl, lsm6dsox, pmsa003i, scd41
from miasma.sensors.common import DriverMissingError, SensorError, SensorNotFoundError, open_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Callable

    from miasma.bus import I2CBus
    from miasma.multiplexer import Multiplexer

MULTIPLEXER_NAME = "PCA9548"

# What a check found. Each one is also the label that the sensor check screen shows.
PASSED = "OK"
NOT_FOUND = "not found"
DRIVER_MISSING = "no driver"
NOT_RESPONDING = "no response"
NO_CODE = "no code yet"
OUTCOMES = (PASSED, NOT_FOUND, DRIVER_MISSING, NOT_RESPONDING, NO_CODE)


def outcome_for_error(error: SensorError) -> str:
    """Return the outcome that a SensorError from a wrapper means: DRIVER_MISSING, NOT_FOUND, or NOT_RESPONDING.

    No wrapper's constructor raises anything but SensorNotFoundError or DriverMissingError yet, but any other
    SensorError counts as NOT_RESPONDING, so that it cannot escape and stop the application.
    """
    if isinstance(error, DriverMissingError):
        return DRIVER_MISSING
    if isinstance(error, SensorNotFoundError):
        return NOT_FOUND
    return NOT_RESPONDING


class CheckResult:
    """What the check of the module called `name` found. `outcome` is one of OUTCOMES, and `message` explains it for
    the serial console."""

    def __init__(self, name: str, outcome: str, message: str):
        self.name = name
        self.outcome = outcome
        self.message = message

    @property
    def passed(self) -> bool:
        """True only when the module answered and responded. NO_CODE fails, because Miasma cannot use the module."""
        return self.outcome == PASSED


class ModuleCheck:
    """The check behind one row of the sensor check screen. Subclasses set `name` and implement `run()`."""

    name = ""

    def run(self) -> CheckResult:
        raise NotImplementedError


class MultiplexerCheck(ModuleCheck):
    """Passes when `multiplexer` has answered. Without it, nothing behind it can be reached. The message of a failure
    ends with the error from the last attempt to find it, which says whether the bus was stuck."""

    def __init__(self, multiplexer: "Multiplexer"):
        self.name = MULTIPLEXER_NAME
        self.multiplexer = multiplexer

    def run(self) -> CheckResult:
        address = self.multiplexer.address
        if self.multiplexer.present:
            return CheckResult(self.name, PASSED, f"{self.name} answers at 0x{address:02x}")
        return CheckResult(
            self.name,
            NOT_FOUND,
            f"{self.name} not found at 0x{address:02x}, so the boards behind it are unreachable: "
            f"{self.multiplexer.probe_error}",
        )


class SensorCheck(ModuleCheck):
    """Builds a sensor wrapper with `open_sensor(route)`, then calls `exercise(sensor)` once.

    Pass the wrapper class as `open_sensor` and one of its methods, unbound, as `exercise`, as in
    `SensorCheck("SCD-41", route, Scd41, Scd41.temperature_offset)`.
    """

    def __init__(
        self, name: str, route: Route, open_sensor: "Callable[[Route], Any]", exercise: "Callable[[Any], object]"
    ):
        self.name = name
        self.route = route
        self.open_sensor = open_sensor
        self.exercise = exercise

    def run(self) -> CheckResult:
        try:
            sensor = self.open_sensor(self.route)
        except SensorError as error:
            return CheckResult(self.name, outcome_for_error(error), str(error))
        try:
            self.exercise(sensor)
        except SensorError as error:
            return CheckResult(self.name, NOT_RESPONDING, str(error))
        return CheckResult(self.name, PASSED, f"{self.name} answers and responds on {self.route}")


class BoardWithoutCodeCheck(ModuleCheck):
    """Looks for a board that Miasma has no wrapper for yet, by reading one byte from `address`. It never passes."""

    def __init__(self, name: str, route: Route, address: int):
        self.name = name
        self.route = route
        self.address = address

    def run(self) -> CheckResult:
        try:
            open_on_route(self.route, self.name, lambda: self.route.i2c.readfrom(self.address, 1))
        except SensorNotFoundError as error:
            return CheckResult(self.name, NOT_FOUND, str(error))
        return CheckResult(
            self.name,
            NO_CODE,
            f"{self.name} answers at 0x{self.address:02x} on {self.route}, but Miasma has no code for it yet",
        )


def sensor_checks(
    i2c: "I2CBus", multiplexer: "Multiplexer", report: "Callable[[str], object]" = log
) -> "list[ModuleCheck]":
    """Return the check for each row of the sensor check screen, in screen order: the PCA9548, then each board
    behind it in channel order. Nothing touches the bus until a check runs. The PMSA003I's wrapper sends its failed
    attempts and its version to `report`."""

    def channel(channel_number: int) -> Route:
        return Route(i2c, multiplexer, channel_number)

    pmsa003i_diagnostics = pmsa003i.Pmsa003iDiagnostics(report)

    def open_pmsa003i(route: Route) -> pmsa003i.Pmsa003i:
        return pmsa003i.Pmsa003i(route, pmsa003i_diagnostics)

    return [
        MultiplexerCheck(multiplexer),
        SensorCheck(icp10125.SENSOR_NAME, channel(ICP10125_CHANNEL), icp10125.Icp10125, icp10125.Icp10125.read),
        SensorCheck(bme690.SENSOR_NAME, channel(BME690_CHANNEL), bme690.Bme690, bme690.Bme690.read),
        SensorCheck(scd41.SENSOR_NAME, channel(SCD41_CHANNEL), scd41.Scd41, scd41.Scd41.temperature_offset),
        SensorCheck(lsm6dsox.SENSOR_NAME, channel(IMU_CHANNEL), lsm6dsox.Lsm6dsox, lsm6dsox.Lsm6dsox.read),
        SensorCheck(lis3mdl.SENSOR_NAME, channel(IMU_CHANNEL), lis3mdl.Lis3mdl, lis3mdl.Lis3mdl.read),
        SensorCheck(pmsa003i.SENSOR_NAME, channel(PMSA003I_CHANNEL), open_pmsa003i, pmsa003i.Pmsa003i.read),
        SensorCheck(as7343.SENSOR_NAME, channel(AS7343_CHANNEL), as7343.As7343, as7343.As7343.read),
        SensorCheck(ds3231.SENSOR_NAME, channel(DS3231_CHANNEL), ds3231.Ds3231, ds3231.Ds3231.temperature_celsius),
        SensorCheck(as3935.SENSOR_NAME, channel(AS3935_CHANNEL), as3935.As3935, as3935.As3935.storm_distance_km),
    ]
