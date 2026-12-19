# Sensor modules

The `miasma.sensors` package wraps each sensor that has a driver, one module per chip, so the 9-DoF board has two. Every wrapper reaches its board through a `Route` and selects the board's multiplexer channel before each access. It converts the driver's raw output into physical units, and it turns every bus or driver failure into a `SensorError`, so the application keeps running when a sensor is missing.

Each module's `SENSOR_NAME` names its sensor, as in `"SCD-41"`. The sensor check and the live readout take each row's name from it, and the wrapper's errors and the `BusGuard`'s reports name the sensor by it.

The SPH0645LM4H microphone is not connected.

On 2026-12-14 every wrapper in this section but the PMSA003I's read its sensor on the development Presto, through the channel map in `miasma.multiplexer`, and every reading was physically plausible. The PMSA003I's wrapper came on 2026-12-15, and it read its sensor that day. The logic tests in `tests/` run each wrapper against a fake bus, which covers the failure paths that real sensors rarely show.

Each wrapper imports its driver when you build the sensor class, never at module level. A missing third-party driver then raises `DriverMissingError` instead of stopping the import. The ICP-10125, AS7343, and PMSA003I wrappers use no driver, because they talk to their chips directly.

A wrapper converts each argument to the type that a C binding expects before it makes the call: `int()` where the binding reads the argument with `mp_obj_get_int`, and `bool()` where the binding compares it with `True`. A value of the wrong type raises `TypeError`, which no wrapper catches.

A wait that must last a minimum time, such as a conversion time, belongs in `time.sleep_us()`. MicroPython's documentation says that `time.sleep_ms(n)` waits at least n ms, but on the Presto it can return just over n − 1 ms after the call. The rp2 port's `mp_hal_delay_ms()` counts whole millisecond ticks from the tick in progress when it starts, and an interrupt can wake it before its deadline. `sleep_us()` busy-waits to a microsecond deadline, so it never returns early. On 2026-12-14 the development Presto's `sleep_ms(2)` was short in 2 calls of 400, the shortest 1.014 ms. Each call in a loop starts in the tick where the last one ended, so a loop of `sleep_ms()` calls loses under 1 ms in total. The early return matters only for a wait with less than 1 ms to spare, as the ICP-10125's `LOW_POWER` wait had. `fake_clock.with_sleep_ms_returning_early()` runs a test with the same behaviour, starting 1 µs before a tick.

Every wrapper waits with `sleep_us()` where a wait must last a minimum time. Poll loops, which have deadlines, the AS7343's first wait, which a poll follows, and the PMSA003I's 30 ms gap between attempts keep `sleep_ms()`.

```python
from miasma.bus import open_guarded_qwst_bus
from miasma.multiplexer import SCD41_CHANNEL, Multiplexer, Route
from miasma.sensors.common import SensorError

i2c, guard = open_guarded_qwst_bus()
multiplexer = Multiplexer(i2c, guard=guard)
scd41_route = Route(i2c, multiplexer, SCD41_CHANNEL)
```

The guard watches the bus's two wires, as [A stuck bus](../bus.md#a-stuck-bus) explains. `open_qwst_bus()`, `Multiplexer(i2c)`, and `Route(i2c)` still work without one, and `just set-clock` uses them that way.

## Errors

`miasma.sensors.common` holds the errors that every wrapper raises, the two helpers that raise them, and the register helpers that several wrappers share.

| Name                                                                 | Kind      | Meaning                                                                                                                                             |
| -------------------------------------------------------------------- | --------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `SensorError`                                                        | exception | The base class. Catch it to keep the application running.                                                                                           |
| `SensorNotFoundError`                                                | exception | A sensor class could not be built because nothing answered or the driver rejected the board.                                                        |
| `DriverMissingError`                                                 | exception | The driver module is not on the device. It subclasses `SensorNotFoundError`.                                                                        |
| `SensorReadError`                                                    | exception | An operation on a sensor failed, or its data failed a check.                                                                                        |
| `open_on_route(route, sensor_name, open_driver, untimed=False)`      | function  | Selects the route, then returns `open_driver()`. Converts `ImportError`, `OSError`, and `RuntimeError` into the errors above.                       |
| `run_on_route(route, sensor_name, action, operation, untimed=False)` | function  | Selects the route, then returns `operation()`. Converts `OSError` and `RuntimeError` into `SensorReadError`.                                        |
| `OPENING`                                                            | constant  | `"opening"`, the name that `open_on_route` gives its operation when it tells the route about it                                                     |
| `read_register(i2c, address, register)`                              | function  | Reads one byte from a register                                                                                                                      |
| `write_register(i2c, address, register, value)`                      | function  | Writes one byte, from 0 to 255, to a register                                                                                                       |
| `ensure_awake(route, sensor_name, asleep, action)`                   | function  | Raises `SensorReadError`, naming the refused `action`, when `asleep` is true                                                                        |
| `check_settings(i2c, address, register, expected)`                   | function  | Reads back as many bytes as `expected` holds and raises `RuntimeError` if they differ, as they do after a power cut. Call it inside `run_on_route`. |

Programming errors pass through. A `ValueError` for an out-of-range setting stays a `ValueError`.

Both helpers select the route first, and with a `BusGuard` that select refuses a stuck bus, so a driver never starts a transfer on one. Afterwards they tell the route how the operation ended, with `Route.note()`, and the guard names the last operation when it reports a stuck bus. They skip that when the driver module is missing, which means the driver made no transfer, and when a programming error passes through. They also skip it when the operation raises a `SensorError` of its own, as the AS7343's measurement timeout and the identity checks of the ICP-10125 and the AS7343 do. Keep every driver call inside one of the two helpers.

Pass `untimed=True` for a call into a driver that has no timeout, which today means Pimoroni's C drivers for the BME690 and the SCD-41. The route then announces the call on the serial console before it starts, as [A stuck bus](../bus.md#a-stuck-bus) explains.

## One page per sensor

- [SCD-41](scd41.md): CO2, temperature and humidity
- [ICP-10125](icp10125.md): pressure
- [BME690](bme690.md): gas resistance, temperature, pressure and humidity
- [AS7343](as7343.md): spectral light
- [AS3935](as3935.md): lightning
- [DS3231](ds3231.md): the clock
- [LSM6DSOX](lsm6dsox.md): acceleration and rotation
- [LIS3MDL](lis3mdl.md): magnetic field
- [PMSA003I](pmsa003i.md): particulate matter

The bus and the multiplexer that every sensor sits behind are in [The I2C bus](../bus.md).
