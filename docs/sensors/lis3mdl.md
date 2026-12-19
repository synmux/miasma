# LIS3MDL

`miasma.sensors.lis3mdl` reads the LIS3MDL magnetometer from ST on Adafruit's 9-DoF board, through jposada202020's `micropython_lis3mdl` driver. The chip shares `IMU_CHANNEL` with the LSM6DSOX, and answers at `0x1C`, or at `0x1E` with the board's address pin pulled high.

| Name                                                     | Kind      | Meaning                                                                                                                                                                                                                                                                                                |
| -------------------------------------------------------- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `LIS3MDL_ADDRESS`, `LIS3MDL_ADDRESSES`, `SENSOR_NAME`    | constant  | `0x1C`, `(0x1C, 0x1E)`, and `"LIS3MDL"`                                                                                                                                                                                                                                                                |
| `FIELD_RANGES_GAUSS`, `DEFAULT_FIELD_RANGE_GAUSS`        | constant  | `(4, 8, 12, 16)`, the full scales, and `4`                                                                                                                                                                                                                                                             |
| `COUNTS_PER_GAUSS`                                       | constant  | ST's sensitivity in counts per gauss, `6842` at ±4 gauss down to `1711` at ±16 gauss                                                                                                                                                                                                                   |
| `MICROTESLA_PER_GAUSS`                                   | constant  | `100`                                                                                                                                                                                                                                                                                                  |
| `DATA_RATE_HZ`, `SAMPLE_PERIOD_MS`                       | constant  | `10` and `100`, the fixed sample rate                                                                                                                                                                                                                                                                  |
| `TURN_ON_MS`                                             | constant  | `7`, how long ultra-high-performance mode takes to deliver its first sample after the start command                                                                                                                                                                                                    |
| `CONVERSION_MS`                                          | constant  | `7`, the length of one conversion in ultra-high-performance mode. Every other mode takes less.                                                                                                                                                                                                         |
| `SAMPLE_TIMEOUT_MS`                                      | constant  | `207`, the longest the wrapper waits for a sample                                                                                                                                                                                                                                                      |
| `field_microtesla(counts, range_gauss)`                  | function  | Converts a magnetometer count to µT                                                                                                                                                                                                                                                                    |
| `Lis3mdlReading`                                         | class     | `field_microtesla`, as `(x, y, z)`                                                                                                                                                                                                                                                                     |
| `Lis3mdl(route, address=LIS3MDL_ADDRESS, range_gauss=4)` | class     | Writes the configuration and waits for the first sample, about 14 ms. Raises `ValueError` for an address or range that the constants above leave out, before it touches the bus.                                                                                                                       |
| `Lis3mdl.address`, `.range_gauss`                        | attribute | The address and full scale that construction checked. Changing one does not reconfigure the chip.                                                                                                                                                                                                      |
| `Lis3mdl.read()`                                         | method    | Returns a sample that no read has returned, as an `Lis3mdlReading`. When none has arrived, it waits for the next, which a converting chip delivers within 100 ms. Raises `SensorReadError` while the chip sleeps, once it has lost its settings, or when no sample arrives within `SAMPLE_TIMEOUT_MS`. |
| `Lis3mdl.sleep()`                                        | method    | Powers the chip down, to about 1 µA                                                                                                                                                                                                                                                                    |
| `Lis3mdl.wake()`                                         | method    | Writes the whole configuration again and waits for the first sample                                                                                                                                                                                                                                    |

```python
from miasma.console import log
from miasma.multiplexer import IMU_CHANNEL
from miasma.sensors.lis3mdl import Lis3mdl

imu_route = Route(i2c, multiplexer, IMU_CHANNEL)
magnetometer = Lis3mdl(imu_route)
log(f"{magnetometer.read().field_microtesla}")
magnetometer.sleep()
```

The wrapper uses the driver for its identity check. It writes the configuration and reads the data through the chip's registers because the driver gets these wrong:

- The driver reads the six output bytes from register `0x28`. The datasheet promises that the LIS3MDL steps through its registers in one transfer only when bit 7 of the register address is set (DS9463, section 5.1.1). The chip on the development Presto steps through them without it as well, so the driver's read works there, but the wrapper reads from `0xA8`, as the datasheet asks.
- The driver's data rate setter writes one 6-bit field that spans the operating mode, the rate, and the fast-rate bit, so every rate up to 80 Hz also puts the X and Y axes in low-power mode. Its names for the fast rates are mirrored: `RATE_1000_HZ` selects 155 Hz, `RATE_155_HZ` selects 1000 Hz, and `RATE_300_HZ` and `RATE_560_HZ` swap places. Its data rate getter calls the power-on 10 Hz `RATE_155_HZ` and raises `IndexError` in any mode but low-power.
- The driver's operation mode getter raises `IndexError` while the chip is powered down, which is its state at power-on.
- The driver's `reset()` keeps the scale factor from before the reset, so after a reset from any range but ±4 gauss, its `magnetic` scales by the wrong sensitivity.
- The driver leaves block data update off, so a read can take an axis's low byte from one sample and its high byte from the next. It also never waits for a new sample.

The wrapper runs the chip continuously at 10 Hz in ultra-high-performance mode, its lowest-noise mode, on all three axes. ST quotes 270 µA for that mode at 20 Hz (DS9463, Table 4), and 10 Hz runs half as many conversions. `sleep()` cuts the current to about 1 µA.

`read()` never returns a sample twice. When a sample has arrived since the last read, `read()` returns it at once. Otherwise, it waits for the next one, which arrives within `SAMPLE_PERIOD_MS` while the chip converts, and gives up after `SAMPLE_TIMEOUT_MS`. It reads the sample as soon as the chip flags it, which leaves the transfer 100 ms before the sample after.

The wrapper turns block data update on, which keeps each axis's two bytes together. A sample that lands during a transfer can still give it X and Y from one sample and Z from the next (AN4602, section 3.2.3). Only a read that finds a sample waiting runs that risk. Its transfer of 9 bytes takes about 2 ms at 50 kHz, so about 1 in 50 such reads overlaps a new sample, and its axes then come from samples 100 ms apart.

Building the driver starts the chip at its power-on settings. Construction and `wake()` first power the chip down and wait out any conversion under way. They write the whole configuration and read the output once, which clears the data-ready flag, then start the chip and wait for its first sample. A `read()` straight after construction or `wake()` therefore returns a sample at the new settings without waiting.

Construction and `wake()` wait about 14 ms for a conversion and the first sample, and their transfers add about 10 ms at 50 kHz.

Each `read()` first compares the five control registers with the configuration. A board that lost power starts again powered down with its default settings, so `read()` then raises `SensorReadError` until `wake()` writes the configuration again, instead of waiting for a sample that never comes.

The field is along the chip's axes, and it includes the offsets that the board and its surroundings add. A compass heading needs calibration for those offsets, and the LSM6DSOX's accelerometer to correct for a board that is not level. The wrapper leaves both to the application. It also leaves the chip's temperature sensor off because the LSM6DSOX reports its own temperature with every sample.
