"""Stand-in for Pimoroni's `breakout_bme69x` firmware module, matching pimoroni-pico v1.29.0's binding.

As in the real driver, construction applies Bosch's forced-mode example configuration, `configure()` ignores bus
errors and takes the binding's own defaults for any argument left out, and `read()` raises RuntimeError when the
forced reading fails. Integer arguments get `mp_obj_get_int`'s conversion.
"""

import time

from c_binding import as_c_int

I2C_ADDRESS_DEFAULT = 0x76
I2C_ADDRESS_ALT = 0x77
FILTER_COEFF_OFF = 0
FILTER_COEFF_3 = 2
OVERSAMPLING_1X = 1
OVERSAMPLING_2X = 2
OVERSAMPLING_16X = 5
STANDBY_TIME_0_59_MS = 0
STANDBY_TIME_OFF = 8
STATUS_GAS_VALID = 0x20
STATUS_HEATER_STABLE = 0x10


class BreakoutBME69X:
    def __init__(self, i2c, address=I2C_ADDRESS_DEFAULT, interrupt=-1):
        self._i2c = i2c
        self._address = as_c_int(address)
        self._measurement_index = 0
        try:
            device = self._i2c.device_for_firmware_driver(self._address)
        except OSError:
            raise RuntimeError("BreakoutBME69X: breakout not found when initialising") from None
        device.configure(FILTER_COEFF_OFF, STANDBY_TIME_OFF, OVERSAMPLING_16X, OVERSAMPLING_1X, OVERSAMPLING_2X)

    def configure(
        self,
        filter=FILTER_COEFF_3,
        standby_time=STANDBY_TIME_0_59_MS,
        os_pressure=OVERSAMPLING_16X,
        os_temp=OVERSAMPLING_2X,
        os_humidity=OVERSAMPLING_1X,
    ):
        arguments = [as_c_int(value) for value in (filter, standby_time, os_humidity, os_pressure, os_temp)]
        try:
            self._i2c.device_for_firmware_driver(self._address).configure(*arguments)
        except OSError:
            pass  # The driver never checks bme69x_set_conf's result.

    def read(self, heater_temp=300, heater_duration=100):
        heater_temperature = as_c_int(heater_temp)
        heater_duration_ms = as_c_int(heater_duration)
        time.sleep_ms(heater_duration_ms)
        try:
            device = self._i2c.device_for_firmware_driver(self._address)
        except OSError:
            raise RuntimeError("BreakoutBME69X: failed read_forced") from None
        temperature, pressure, humidity, gas_resistance, status = device.read_forced(
            heater_temperature, heater_duration_ms
        )
        self._measurement_index += 1
        return temperature, pressure, humidity, gas_resistance, status, 0, self._measurement_index
