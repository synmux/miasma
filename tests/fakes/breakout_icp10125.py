"""Stand-in for Pimoroni's `breakout_icp10125` firmware module, matching pimoroni-pico v1.29.0's binding.

As in the real driver, `measure()` waits out the conversion time for its command, ignores bus errors, and reports a
CRC failure with zeroed values when the reply does not check out. A sensor that stops answering produces a reply of
stale memory, so it reports a CRC failure too.
"""

import time

from c_binding import as_c_int

ICP10125_ADDRESS = 0x63
STATUS_OK = 0
STATUS_CRC_FAIL = 1

# The driver's wait after each measurement command, in ms.
CONVERSION_WAIT_MS = {0x609C: 2, 0x6825: 7, 0x70DF: 24, 0x7866: 95}


class BreakoutICP10125:
    LOW_POWER = 0x609C
    NORMAL = 0x6825
    LOW_NOISE = 0x70DF
    ULTRA_LOW_NOISE = 0x7866
    STATUS_OK = STATUS_OK
    STATUS_CRC_FAIL = STATUS_CRC_FAIL

    def __init__(self, i2c):
        self._i2c = i2c
        try:
            self._i2c.device_at(ICP10125_ADDRESS)
        except OSError:
            raise RuntimeError("BreakoutICP10125: breakout not found when initialising") from None

    def measure(self, command=NORMAL) -> "tuple[float, float, int]":
        measurement_command = as_c_int(command)
        time.sleep_ms(CONVERSION_WAIT_MS.get(measurement_command, 0))
        try:
            device = self._i2c.device_at(ICP10125_ADDRESS)
        except OSError:
            return 0.0, 0.0, STATUS_CRC_FAIL
        temperature_celsius, pressure_pa, crc_ok = device.measure(measurement_command)
        if not crc_ok:
            return 0.0, 0.0, STATUS_CRC_FAIL
        return temperature_celsius, pressure_pa, STATUS_OK

    def soft_reset(self):
        self._i2c.device_at(ICP10125_ADDRESS)
