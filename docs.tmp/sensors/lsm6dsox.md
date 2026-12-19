# LSM6DSOX

`miasma.sensors.lsm6dsox` reads the LSM6DSOX accelerometer and gyroscope from STMicroelectronics (ST) on Adafruit's 9-DoF board, through micropython-lib's `lsm6dsox` driver. The chip shares `IMU_CHANNEL` with the LIS3MDL, and answers at `0x6A`, or at `0x6B` with the board's address pin pulled high.

| Name                                                                                                           | Kind      | Meaning                                                                                                                                                                     |
| -------------------------------------------------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LSM6DSOX_ADDRESS`, `LSM6DSOX_ADDRESSES`, `SENSOR_NAME`                                                        | constant  | `0x6A`, `(0x6A, 0x6B)`, and `"LSM6DSOX"`                                                                                                                                    |
| `ACCELERATION_RANGES_G`, `ROTATION_RANGES_DPS`                                                                 | constant  | `(2, 4, 8, 16)` and `(250, 500, 1000, 2000)`, the full scales                                                                                                               |
| `DATA_RATES_HZ`                                                                                                | constant  | `(12.5, 26, 52, 104, 208, 416, 833)`, for both sensors                                                                                                                      |
| `DEFAULT_ACCELERATION_RANGE_G`, `DEFAULT_ROTATION_RANGE_DPS`, `DEFAULT_DATA_RATE_HZ`                           | constant  | `4`, `2000`, and `104`                                                                                                                                                      |
| `ACCELERATION_SENSITIVITY_MG`, `ROTATION_SENSITIVITY_MDPS`                                                     | constant  | ST's sensitivity at each full scale, in milli-g or millidegrees per second per count                                                                                        |
| `STANDARD_GRAVITY_M_PER_S2`                                                                                    | constant  | `9.80665`                                                                                                                                                                   |
| `TEMPERATURE_COUNTS_PER_CELSIUS`, `TEMPERATURE_ZERO_CELSIUS`, `TEMPERATURE_OFFSET_CELSIUS`                     | constant  | `256` counts per degree, `25` °C at zero counts, and an offset of up to `15` °C                                                                                             |
| `GYROSCOPE_TURN_ON_MS`, `SETTLING_SAMPLES`                                                                     | constant  | `70` and `3`, the parts of `settling_time_ms()`                                                                                                                             |
| `acceleration_m_per_s2(counts, range_g)`                                                                       | function  | Converts an accelerometer count to m/s²                                                                                                                                     |
| `rotation_dps(counts, range_dps)`                                                                              | function  | Converts a gyroscope count to degrees per second                                                                                                                            |
| `temperature_celsius(counts)`                                                                                  | function  | Converts a temperature count to °C                                                                                                                                          |
| `settling_time_ms(data_rate_hz)`                                                                               | function  | The time from power-down to settled data, 99 ms at 104 Hz                                                                                                                   |
| `Lsm6dsoxReading`                                                                                              | class     | `acceleration_m_per_s2` and `rotation_dps`, each `(x, y, z)`, and `temperature_celsius`                                                                                     |
| `Lsm6dsox(route, address=LSM6DSOX_ADDRESS, acceleration_range_g=4, rotation_range_dps=2000, data_rate_hz=104)` | class     | Resets the chip, writes the configuration, and waits `settling_time_ms()`. Raises `ValueError` for a setting that the constants above leave out, before it touches the bus. |
| `Lsm6dsox.address`, `.acceleration_range_g`, `.rotation_range_dps`, `.data_rate_hz`                            | attribute | The address and settings that construction checked. Changing one does not reconfigure the chip.                                                                             |
| `Lsm6dsox.read()`                                                                                              | method    | Returns an `Lsm6dsoxReading` from one transfer. Raises `SensorReadError` while the chip sleeps, or once it has lost its settings.                                           |
| `Lsm6dsox.sleep()`                                                                                             | method    | Powers both sensors down, to about 3 µA                                                                                                                                     |
| `Lsm6dsox.wake()`                                                                                              | method    | Writes the whole configuration again and waits `settling_time_ms()`                                                                                                         |

```python
from miasma.console import log
from miasma.multiplexer import IMU_CHANNEL
from miasma.sensors.lsm6dsox import Lsm6dsox

imu_route = Route(i2c, multiplexer, IMU_CHANNEL)
accelerometer_gyroscope = Lsm6dsox(imu_route)
reading = accelerometer_gyroscope.read()
log(f"{reading.acceleration_m_per_s2} {reading.rotation_dps}")
accelerometer_gyroscope.sleep()
```

The wrapper uses the driver for its identity check and its soft reset. It writes the configuration and reads the data through the chip's registers because the driver gets these wrong or leaves them out:

- The driver turns gyroscope counts into degrees per second by dividing by 32768 / full scale. ST gives 70 mdps per count at ±2000 dps, in the same ratio at every range, so the driver's rotation reads 12.8% low. The wrapper uses ST's figures for both sensors. For the accelerometer, the driver's figure is within 0.06% of ST's.
- The driver's rate keys 1.6, 3.33, and 6.66 select 1.66 kHz, 3.33 kHz, and 6.66 kHz, and its key 888 selects 833 Hz. The wrapper takes the rates in `DATA_RATES_HZ` and writes their codes itself.
- The driver leaves block data update off. That setting holds each output's two bytes together until both have been read, so without it a read can take the low byte of one sample and the high byte of the next. ST recommends it for reads that do not wait for the data-ready flags (AN5272, section 4.4), so the wrapper turns it on.
- The driver returns as soon as it turns the sensors on. AN5272 gives the gyroscope 70 ms to start from power-down and then up to three samples to discard, so the wrapper waits `settling_time_ms()` after construction and after `wake()`. The accelerometer settles sooner.
- The driver cannot sleep the chip or read its temperature.

Each `read()` first compares the three control registers with the configuration that the wrapper wrote. A board that lost power, as when someone unplugs it and plugs it back in, starts again powered down with its default settings. `read()` then raises `SensorReadError` until `wake()` writes the configuration again, instead of returning data from a chip that has stopped measuring.

The temperature comes from the chip's own sensor, which can be off by up to ±15 °C (DS12814, Table 4). It shows changes, not the room's temperature. It arrives in the same transfer as the motion data, so it costs nothing to read.

The chip draws about 0.55 mA with both sensors on in high-performance mode, which the driver and the wrapper leave selected. `sleep()` cuts that to about 3 µA.
