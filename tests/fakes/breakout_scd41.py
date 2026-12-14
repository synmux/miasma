"""Stand-in for Pimoroni's `breakout_scd41` firmware module, matching pimoroni-pico v1.29.0's binding.

Every method finds the FakeScd41 that answers at 0x62 on the fake bus, so a call fails unless the wrapper opened the
right multiplexer channel first. Bus failures become the RuntimeError messages the real binding raises. As in the real
binding, the constructor stops periodic measurement and reinitialises, and `stop()` ignores errors. Arguments get
the C conversions: `mp_obj_get_int` refuses a float, and automatic self-calibration is on only for `True` itself.
"""

SCD41_ADDRESS = 0x62
FAIL_MESSAGE = "SCD41: Error."
READ_FAIL_MESSAGE = "SCD41: Reading failed."


def as_c_int(value) -> int:
    """Convert `value` as `mp_obj_get_int` does, which accepts integers and booleans and refuses floats."""
    if not isinstance(value, int):
        raise TypeError(f"can't convert {type(value).__name__} to int")
    return value


class BreakoutSCD41:
    def __init__(self, i2c):
        self._i2c = i2c
        try:
            self._device().stop_periodic()
        except OSError:
            pass
        try:
            self._device().reinit()
        except OSError:
            raise RuntimeError("BreakoutSCD41: breakout not found when initialising") from None

    def _device(self):
        return self._i2c.device_at(SCD41_ADDRESS)

    def _call(self, operation, failure_message: str):
        try:
            return operation(self._device())
        except OSError:
            raise RuntimeError(failure_message) from None

    def start(self):
        self._call(lambda device: device.start_periodic("normal"), FAIL_MESSAGE)

    def start_low_power(self):
        self._call(lambda device: device.start_periodic("low power"), FAIL_MESSAGE)

    def stop(self):
        try:
            self._device().stop_periodic()
        except OSError:
            pass

    def ready(self) -> bool:
        return self._call(lambda device: device.get_data_ready(), READ_FAIL_MESSAGE)

    def measure(self) -> "tuple[float, float, float]":
        co2, temperature, humidity = self._call(lambda device: device.read_measurement(), READ_FAIL_MESSAGE)
        if co2 == 0:
            raise RuntimeError("SCD41: Read invalid sample.")
        return co2, temperature, humidity

    def set_temperature_offset(self, offset: float):
        if offset < 0.0 or offset > 175.0:
            raise ValueError("offset out of range. Expected 0.0 to 175.0 degrees C")
        self._call(lambda device: device.set_temperature_offset(offset), FAIL_MESSAGE)

    def get_temperature_offset(self) -> float:
        return self._call(lambda device: device.get_temperature_offset(), FAIL_MESSAGE)

    def set_sensor_altitude(self, altitude: int):
        altitude_m = as_c_int(altitude)
        self._call(lambda device: device.set_altitude(altitude_m), FAIL_MESSAGE)

    def set_ambient_pressure(self, pressure: int):
        pressure_hpa = as_c_int(pressure)
        self._call(lambda device: device.set_ambient_pressure(pressure_hpa), FAIL_MESSAGE)

    def perform_forced_recalibration(self, target: int) -> "int | None":
        target_ppm = as_c_int(target)
        return self._call(lambda device: device.perform_forced_recalibration(target_ppm), FAIL_MESSAGE)

    def set_automatic_self_calibration(self, enabled: bool):
        self._call(lambda device: device.set_automatic_self_calibration(enabled is True), FAIL_MESSAGE)

    def get_automatic_self_calibration(self) -> bool:
        return self._call(lambda device: device.get_automatic_self_calibration(), FAIL_MESSAGE)
