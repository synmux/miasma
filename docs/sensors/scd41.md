# SCD-41

`miasma.sensors.scd41` wraps the firmware's `breakout_scd41` driver for the Sensirion SCD-41 at `0x62`. The driver already reports CO2 in ppm, temperature in °C, and relative humidity in %. The wrapper converts one value, the ambient pressure, which it takes in pascals and sends in hectopascals. It adds single-shot measurement, power-down, and wake-up, which the driver lacks, as raw commands on the shared bus.

| Name                                                                                  | Kind     | Meaning                                                                                                                                                                             |
| ------------------------------------------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SCD41_ADDRESS`, `SENSOR_NAME`                                                        | constant | `0x62`, and `"SCD-41"`                                                                                                                                                              |
| `SINGLE_SHOT_DURATION_MS`                                                             | constant | `5000`, how long a single shot takes                                                                                                                                                |
| `WAKE_UP_DURATION_MS`, `POWER_DOWN_DURATION_MS`                                       | constant | `30` and `1`                                                                                                                                                                        |
| `MIN_AMBIENT_PRESSURE_HPA`, `MAX_AMBIENT_PRESSURE_HPA`                                | constant | `700` and `1200`                                                                                                                                                                    |
| `MAX_ALTITUDE_M`                                                                      | constant | `3000`                                                                                                                                                                              |
| `MAX_CO2_PPM`                                                                         | constant | `40_000`, the top of the sensor's output range                                                                                                                                      |
| `ambient_pressure_hpa(pressure_pa)`                                                   | function | Converts pascals to the whole hectopascals that the sensor takes, rounding half up. Raises `ValueError` outside 700 to 1200 hPa.                                                    |
| `Scd41Reading`                                                                        | class    | `co2_ppm` (an integer), `temperature_celsius`, and `relative_humidity_percent`                                                                                                      |
| `Scd41(route)`                                                                        | class    | Wakes the sensor, stops any periodic measurement, and builds the driver. Blocks for about 560 ms.                                                                                   |
| `Scd41.start_periodic()`                                                              | method   | A measurement every 5 s, at about 15 mA                                                                                                                                             |
| `Scd41.start_low_power_periodic()`                                                    | method   | A measurement every 30 s, at about 3.2 mA                                                                                                                                           |
| `Scd41.stop_periodic()`                                                               | method   | Stops periodic measurement. Blocks for 500 ms. The driver ignores the sensor's errors, so it raises `SensorReadError` only during a single shot or when the route fails.            |
| `Scd41.start_single_shot()`                                                           | method   | Starts one measurement, ready 5 s later                                                                                                                                             |
| `Scd41.ready()`                                                                       | method   | True when a measurement is waiting. It stays off the bus during a single shot.                                                                                                      |
| `Scd41.read()`                                                                        | method   | Returns an `Scd41Reading`. Raises `SensorReadError` when no measurement is waiting.                                                                                                 |
| `Scd41.sleep()`                                                                       | method   | Stops periodic measurement if the wrapper started it, then powers the sensor down.                                                                                                  |
| `Scd41.wake()`                                                                        | method   | Wakes the sensor and checks that it answers. Blocks for about 31 ms, or about 41 ms on a guarded route, whose guard waits 5 ms after announcing each of its two calls.              |
| `Scd41.set_ambient_pressure(pressure_pa)`                                             | method   | Pressure compensation, from 70 000 to 120 000 Pa. Works during periodic measurement and overrides the altitude.                                                                     |
| `Scd41.set_altitude(altitude_m)`                                                      | method   | Altitude compensation, from 0 to 3000 m                                                                                                                                             |
| `Scd41.set_temperature_offset(offset_celsius)`, `Scd41.temperature_offset()`          | method   | The sensor's self-heating, 4 °C by default. It corrects temperature and humidity, not CO2. Sensirion recommends 0 to 20 °C, and the driver raises `ValueError` outside 0 to 175 °C. |
| `Scd41.set_automatic_self_calibration(enabled)`, `Scd41.automatic_self_calibration()` | method   | On by default. It assumes the sensor sees fresh air, about 400 ppm, at least once a week.                                                                                           |
| `Scd41.force_recalibration(target_co2_ppm)`                                           | method   | Recalibrates against air of a known CO2 level and returns the correction in ppm. Blocks for 400 ms. Raises `SensorReadError` if the sensor rejects it.                              |

`ready()` and `read()` return at once, so the main loop polls them:

```python
from miasma.sensors.scd41 import Scd41

scd41 = Scd41(scd41_route)
scd41.set_ambient_pressure(101_325)
scd41.start_single_shot()

# Later, on each pass of the main loop until the reading arrives:
if scd41.ready():
    reading = scd41.read()
    scd41.sleep()
```

A sleeping sensor answers nothing, so `ready()` and `read()` raise `SensorReadError` until `wake()`. Before the next shot, call `wake()`, send the settings again, and call `start_single_shot()`. The wrapper discards that shot too, so the reading takes 10 s.

On a guarded route, `ready()` and `read()` still wait 5 ms after the no-timeout announcement of each driver call that they make, as [A stuck bus](../bus.md#a-stuck-bus) explains, so "return at once" means that they never wait for a measurement.

Sensirion says to discard the first single-shot reading after a power cycle, and it counts `power_down` and `wake_up` as one. The wrapper does this itself. After construction or `wake()`, `ready()` reads the first finished shot, throws it away, starts another, and returns False, so that first result takes 10 s instead of 5 s.

The wrapper keeps the sensor's mode rules itself, instead of trusting the sensor to refuse a command. During periodic measurement, only `ready()`, `read()`, `stop_periodic()`, `set_ambient_pressure()`, `sleep()`, and `wake()` go ahead. During the 5 s of a single shot, only `ready()` and `read()` go ahead, and they stay off the bus. A refused command sends nothing and raises `SensorReadError`. The wrapper does not track sleep, so it refuses nothing after `sleep()`. Until `wake()`, every method that reaches the sleeping sensor raises `SensorReadError`. The exception is `stop_periodic()`, whose driver call ignores errors, so it returns as if it had worked.

The ambient pressure usually comes from another sensor, so `set_ambient_pressure()` treats an impossible value as bad data and raises `SensorReadError`. The other settings come from configuration, so an out-of-range altitude, temperature offset, or recalibration target raises `ValueError`.

Settings live in the sensor's RAM. A power cycle loses them, and so does building an `Scd41`, because its driver reloads the settings saved in the sensor's non-volatile memory (EEPROM). Sensirion lists `power_down` and `wake_up` as one way to power-cycle the sensor without saying whether settings survive, so send them again after `wake()` as a precaution.

Automatic self-calibration does not run while the sensor sleeps between shots. In idle single-shot use, Sensirion tunes it for one shot every 5 minutes. A sensor that sleeps between shots needs `force_recalibration()` from time to time. Run periodic measurement for at least 3 minutes in steady air with a known CO2 level, call `stop_periodic()`, and then call `force_recalibration()`.
