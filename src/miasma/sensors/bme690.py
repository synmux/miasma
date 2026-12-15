"""The Bosch BME690 gas, temperature, pressure, and humidity sensor, through the firmware's `breakout_bme69x` driver.

The driver runs Bosch's BME69x API, which compensates each reading into °C, pascals, % relative humidity, and the gas
sensor's resistance in ohms, so the wrapper converts nothing. It reads the status bits the driver returns: a gas
resistance counts only when the gas measurement was valid and the heater reached its target, and is None otherwise.

Every `read()` is one forced-mode cycle. The sensor measures temperature, pressure, and humidity, then heats its gas
plate and measures the gas, then goes back to sleep at about 0.11 µA by itself, so it has no sleep or wake. The heater
draws about 12 mA while it runs. `read()` blocks for the whole cycle, about 143 ms with the defaults;
`read_duration_ms()` gives the figure for the current settings.

The driver starts with Bosch's forced-mode example configuration: temperature oversampled 2×, pressure 1×,
humidity 16×, and the IIR filter off. `configure()` with no arguments restores it. The binding's own `configure()`
defaults differ, so the wrapper always passes every setting. The driver ignores errors from `configure()`, so a
missing sensor shows up only at the next `read()`.

The driver sets the ambient temperature in Bosch's API to a fixed 20 °C, which the API uses when it converts the
heater's target temperature into a resistance, and the binding cannot change that. The plate's real temperature therefore drifts a little from the
target as the room warms or cools.
"""

from micropython import const

from miasma.sensors.common import open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from breakout_bme69x import BreakoutBME69X

    from miasma.bus import I2CBus
    from miasma.multiplexer import Route

SENSOR_NAME = "BME690"
BME690_ADDRESS = const(0x76)
BME690_ALTERNATE_ADDRESS = const(0x77)

# Oversampling settings, as the driver's values. NO_OVERSAMPLING, which skips a measurement, is left out on purpose.
OVERSAMPLING_1X = const(1)
OVERSAMPLING_2X = const(2)
OVERSAMPLING_4X = const(3)
OVERSAMPLING_8X = const(4)
OVERSAMPLING_16X = const(5)
OVERSAMPLING_SETTINGS = (OVERSAMPLING_1X, OVERSAMPLING_2X, OVERSAMPLING_4X, OVERSAMPLING_8X, OVERSAMPLING_16X)

# IIR filter coefficients, as the driver's values.
FILTER_COEFF_OFF = const(0)
FILTER_COEFF_1 = const(1)
FILTER_COEFF_3 = const(2)
FILTER_COEFF_7 = const(3)
FILTER_COEFF_15 = const(4)
FILTER_COEFF_31 = const(5)
FILTER_COEFF_63 = const(6)
FILTER_COEFF_127 = const(7)
FILTER_COEFFICIENTS = (
    FILTER_COEFF_OFF,
    FILTER_COEFF_1,
    FILTER_COEFF_3,
    FILTER_COEFF_7,
    FILTER_COEFF_15,
    FILTER_COEFF_31,
    FILTER_COEFF_63,
    FILTER_COEFF_127,
)

# The output data rate setting for "no standby", which forced mode uses and the driver starts with.
STANDBY_TIME_OFF = const(8)

STATUS_GAS_VALID = const(0x20)
STATUS_HEATER_STABLE = const(0x10)

DEFAULT_HEATER_TEMPERATURE_C = const(300)
DEFAULT_HEATER_DURATION_MS = const(100)
MAX_HEATER_TEMPERATURE_C = const(400)
MAX_HEATER_DURATION_MS = const(4032)

# Bosch's measurement time model, from bme69x_get_meas_dur: microseconds per oversampling cycle, plus fixed overheads.
_MEASUREMENT_CYCLE_US = const(1963)
_SWITCHING_AND_GAS_US = const(477 * 9)
_WAKE_UP_US = const(1000)
_OVERSAMPLING_CYCLES = {
    OVERSAMPLING_1X: 1,
    OVERSAMPLING_2X: 2,
    OVERSAMPLING_4X: 4,
    OVERSAMPLING_8X: 8,
    OVERSAMPLING_16X: 16,
}


class Bme690Reading:
    """One BME690 measurement.

    `gas_resistance_ohms` is None unless both `gas_valid` and `heater_stable` are True. A heater that never reaches
    its target needs a longer heater duration.
    """

    def __init__(
        self,
        temperature_celsius: float,
        pressure_pa: float,
        relative_humidity_percent: float,
        gas_resistance_ohms: "float | None",
        gas_valid: bool,
        heater_stable: bool,
    ):
        self.temperature_celsius = temperature_celsius
        self.pressure_pa = pressure_pa
        self.relative_humidity_percent = relative_humidity_percent
        self.gas_resistance_ohms = gas_resistance_ohms
        self.gas_valid = gas_valid
        self.heater_stable = heater_stable


def _check_setting(name: str, value: int, allowed: "tuple[int, ...]"):
    if value not in allowed:
        raise ValueError(f"{value} is not a BME690 {name} setting; use one of the module's constants")


def _build_driver(i2c: "I2CBus", address: int) -> "BreakoutBME69X":
    from breakout_bme69x import BreakoutBME69X

    return BreakoutBME69X(i2c, address=address)


class Bme690:
    """A BME690 on `route` at `address`. Raises SensorNotFoundError, or DriverMissingError, if it cannot be reached,
    and ValueError for an address other than 0x76 or 0x77."""

    def __init__(self, route: "Route", address: int = BME690_ADDRESS):
        if address not in (BME690_ADDRESS, BME690_ALTERNATE_ADDRESS):
            raise ValueError(f"the BME690 answers at 0x76 or 0x77, not 0x{address:02x}")
        self.route = route
        self._heater_temperature_c = DEFAULT_HEATER_TEMPERATURE_C
        self._heater_duration_ms = DEFAULT_HEATER_DURATION_MS
        self._oversampling_cycles = (
            _OVERSAMPLING_CYCLES[OVERSAMPLING_2X]
            + _OVERSAMPLING_CYCLES[OVERSAMPLING_1X]
            + _OVERSAMPLING_CYCLES[OVERSAMPLING_16X]
        )
        # Every call into the firmware driver is untimed: it has no timeout, so the route announces it first.
        self._driver = open_on_route(route, SENSOR_NAME, lambda: _build_driver(route.i2c, address), untimed=True)

    def configure(
        self,
        temperature_oversampling: int = OVERSAMPLING_2X,
        pressure_oversampling: int = OVERSAMPLING_1X,
        humidity_oversampling: int = OVERSAMPLING_16X,
        filter_coefficient: int = FILTER_COEFF_OFF,
    ):
        """Set the oversampling for each measurement and the IIR filter. The defaults are the driver's start-up ones.

        More oversampling lowers the noise and lengthens `read()`. The filter smooths pressure and temperature across
        readings, which also delays their response. Raises ValueError for a value that is not one of the module's
        OVERSAMPLING_ or FILTER_COEFF_ constants.
        """
        _check_setting("temperature oversampling", temperature_oversampling, OVERSAMPLING_SETTINGS)
        _check_setting("pressure oversampling", pressure_oversampling, OVERSAMPLING_SETTINGS)
        _check_setting("humidity oversampling", humidity_oversampling, OVERSAMPLING_SETTINGS)
        _check_setting("filter coefficient", filter_coefficient, FILTER_COEFFICIENTS)
        run_on_route(
            self.route,
            SENSOR_NAME,
            "configuring",
            lambda: self._driver.configure(
                filter=filter_coefficient,
                standby_time=STANDBY_TIME_OFF,
                os_pressure=pressure_oversampling,
                os_temp=temperature_oversampling,
                os_humidity=humidity_oversampling,
            ),
            untimed=True,
        )
        self._oversampling_cycles = (
            _OVERSAMPLING_CYCLES[temperature_oversampling]
            + _OVERSAMPLING_CYCLES[pressure_oversampling]
            + _OVERSAMPLING_CYCLES[humidity_oversampling]
        )

    def set_heater(self, temperature_celsius: float, duration_ms: float):
        """Heat the gas plate to `temperature_celsius` for `duration_ms` in every following `read()`.

        Bosch's API caps the target at 400 °C, and the sensor takes 1 ms to 4032 ms, so values outside those ranges
        raise ValueError. Bosch gives 200 °C to 400 °C as the typical targets, and says the plate needs about 20 ms
        to 30 ms to reach its temperature.
        """
        if not 1 <= temperature_celsius <= MAX_HEATER_TEMPERATURE_C:
            raise ValueError(
                f"the BME690 heater takes 1 to {MAX_HEATER_TEMPERATURE_C} °C, not {temperature_celsius} °C"
            )
        if not 1 <= duration_ms <= MAX_HEATER_DURATION_MS:
            raise ValueError(f"the BME690 heater runs for 1 to {MAX_HEATER_DURATION_MS} ms, not {duration_ms} ms")
        self._heater_temperature_c = int(temperature_celsius)
        self._heater_duration_ms = int(duration_ms)

    def read_duration_ms(self) -> float:
        """Return how long `read()` blocks with the current settings, by Bosch's measurement time model."""
        measurement_us = self._oversampling_cycles * _MEASUREMENT_CYCLE_US + _SWITCHING_AND_GAS_US + _WAKE_UP_US
        return (self._heater_duration_ms * 1000 + measurement_us) / 1000

    def read(self) -> Bme690Reading:
        """Run one forced-mode cycle and return the result. Blocks for `read_duration_ms()`.

        Raises SensorReadError if the cycle fails.
        """
        heater_temperature_c = self._heater_temperature_c
        heater_duration_ms = self._heater_duration_ms
        temperature_celsius, pressure_pa, relative_humidity_percent, gas_resistance_ohms, status, _, _ = run_on_route(
            self.route,
            SENSOR_NAME,
            "reading",
            lambda: self._driver.read(heater_temp=heater_temperature_c, heater_duration=heater_duration_ms),
            untimed=True,
        )
        gas_valid = bool(status & STATUS_GAS_VALID)
        heater_stable = bool(status & STATUS_HEATER_STABLE)
        return Bme690Reading(
            temperature_celsius,
            pressure_pa,
            relative_humidity_percent,
            gas_resistance_ohms if gas_valid and heater_stable else None,
            gas_valid,
            heater_stable,
        )
