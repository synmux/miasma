# AGENTS.md

Context for AI coding agents working on Miasma. Read [README.md](README.md) for the design, the hardware, and the development workflow. README.md is for humans. This file is for agents, so keep the two in step when either changes.

## Environment

If you are running inside the VS Code extension, the MicroPico extension may be connected to the Presto. syn will try to remember to disconnect it so that `just` recipes can fire, but if syn forgets, you may need to invoke `MicroPico: Disconnect` from the command palette or ask syn to.

## What this is

Miasma is an ambient conditions monitor for Mog. It runs on a Pimoroni Presto, an RP2350 board with a 480×480 touchscreen, and it is written in MicroPython. Every file in `src/` runs on the device under MicroPython 1.29, never under CPython.

The UI draws with PicoGraphics and its `bitmap6` font. It decodes PNG images with pngdec. The firmware also has PicoVector, which nothing uses yet. The stock Presto firmware has no LVGL, so ignore any LVGL references in older notes.

The design in README.md sets a hard requirement. The code must work when any or all sensors, and the PCA9548 I2C multiplexer, are missing, so a missing sensor must never crash the application. The development Presto has had every I2C board attached since 2026-12-14, so test the missing cases with the fakes in `tests/`, not on the device.

## Hardware

"Design", "Bill of materials", "Block diagram", "Power", "I2C addresses", and "Microphone and speaker" in README.md describe the hardware. These facts shape the code.

- The Presto's Qw/ST port feeds a 5-port passive hub. The PCA9548 (`0x70`) and the Qw/ST Pad (`0x21`) sit on the hub, which has two free ports. Nothing reads the Qw/ST Pad yet, and the sensor check does not list it. A board on the hub answers whatever channel is open, so it needs no channel selection.
- The other eight I2C boards sit behind the PCA9548, one per channel: the BME690, ICP-10125, AS7343, SCD-41, PMSA003I, DS3231, LSM6DSOX + LIS3MDL IMU, and AS3935. The channel map in `src/miasma/multiplexer.py` matches the wiring, which a scan of each channel confirmed on 2026-12-14. Keep the numbers there and nowhere else. Select a board's channel before you construct its driver and before every access, and open one channel at a time. A `Route` does both. The PCA9548 keeps its channel mask across a MicroPython soft reset (Ctrl-D or `machine.soft_reset()`), so set it at start-up.
- A board that holds SDA or SCL low stops every transfer, and one behind an open PCA9548 channel stops the whole bus, because the command that closes the channel needs the bus. The Presto's reset button resets only the RP2350, so the board keeps holding the wire and the PCA9548 keeps its mask, whose RESET pin is not wired. Only unplugging the Presto ended the stuck bus of 2026-12-15. "A stuck bus" in README.md has the log, what Miasma does about it, and the limits. Nobody knows which wire was held, which board held it, or why, though the PMSA003I's `EIO` came first both times. Later that day, 600 reads of the PMSA003I 30 ms apart, at 100 kHz, gave 4 `EIO`s, and after each one the sensor held SDA low until the guard's first clock pulse. So the PMSA003I can hold a wire by itself, but that night's cause is still unproven. Do not try to make the bus stick on the development Presto, and never read the PMSA003I faster than the live readout does, because each of those 4 held wires stuck the bus until the guard freed it. The hardware cures that section lists are syn's to choose, so wire nothing and write no code for them.
- The bus runs at 50 kHz, `BUS_FREQUENCY_HZ` in `src/miasma/bus.py`, half the top of standard mode. syn chose it on 2026-12-15 for the PMSA003I, a standard-mode sensor that tore frames and held SDA at 100 kHz, so that it gets twice as long for each clock edge. Whether that helps is for the soak tests to show. All ten modules passed the sensor check at 50 kHz, and Pimoroni's C drivers take their speed from the `machine.I2C` they are given. Change the speed only as the one change between two soak tests, measure the PMSA003I's read time again, and set `MEASURED_AT_BUS_FREQUENCY_HZ`, `READ_OVERHEAD_US`, and `READ_US_PER_BYTE` in `tests/fake_pmsa003i.py` from the new figures. `just test` fails until `MEASURED_AT_BUS_FREQUENCY_HZ` matches `BUS_FREQUENCY_HZ`, so never change that number alone. Then update every figure that names the speed.
- Every default address on the bill of materials is unique. Keep it that way when you add a part, and update the README table.
- `I2C.scan()` cannot see the AS3935, whose addresses are `0x01` to `0x03`. Probe it by reading a register.
- Every RP2350 pin but GPIO 0 already has a job, and GPIO 0 reaches only a bare test pad. GPIO 40 and 41 carry the Qw/ST bus (I2C0), GPIO 43 drives the piezo, and GPIO 34 to 39 serve the microSD slot. Add hardware over I2C, never on Presto pins.
- The SPH0645LM4H microphone and the 8 Ω speaker are not connected, so write no I2S code for them. The piezo on GPIO 43 is the only sound output. "Microphone and speaker" in README.md lists the I2C routes under consideration.
- Keep the AS3935 away from the Presto. Right up against it, the chip reported about 4.5 disturbers a second, and on 2026-12-15 syn moved it away and they stopped. Nobody knows which part of the Presto set them off, and syn does not need that investigated.
- The Presto runs from its own USB-C port and has no battery, so a power cut stops everything. The DS3231 keeps time across it on its coin cell.
- Every Qw/ST board shares the Presto's 3.3 V regulator with the RP2350, the wireless module, and the microSD card, and onsemi rates it for 300 mA ("Power" in README.md). The PMSA003I can take about 200 mA of that through its board's charge pump, and each SCD-41 measurement 175 mA, so the two together can pass the rating before the Presto's own load. Treat the rail as a budget, and measure it before you add a board. The SCD-41's mode (`start_periodic()`, `start_low_power_periodic()`, or single shots) and Wi-Fi change its load. `Presto()` activates the wireless module on every run, because its constructor builds an `EzWiFi`, which calls `network.WLAN(network.STA_IF).active(True)`, though Miasma never connects. The PMSA003I runs until its SET pin goes low, which nothing drives yet. "PMSA003I sleep mode" in README.md lists I2C GPIO expanders that could, but syn has not chosen one, so write no expander code. After waking, the PMSA003I needs 30 seconds before its readings are stable. The backlight (`Presto.set_backlight()`) and the ambient LEDs draw from the system rail instead. The ambient LEDs stay off unless something builds `Presto(ambient_light=True)`. `miasma.app` does, so they are on whenever Miasma runs.

## Commands

Run every command through `just`. Recipes run under bash, so they work from fish.

| Command                   | Use                                                                                                                                                           |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just setup`              | Install `.venv` and `typings/`. Run it first in a fresh checkout.                                                                                             |
| `just check`              | Runs the quality gate of ruff, basedpyright, an `mpy-cross` compile, the logic tests, and the host tests. It must pass before every commit.                   |
| `just fix`                | Apply ruff autofixes and formatting.                                                                                                                          |
| `just test`               | Run the logic tests on the MicroPython 1.29 Unix port (`brew install micropython`). `just check` runs it.                                                     |
| `just test-host`          | Run the `unittest` tests for `host/` under the CPython in `.venv`. `just check` runs it.                                                                      |
| `just run [script]`       | Run code on the Presto with `src/` mounted. It does not write to flash.                                                                                       |
| `just set-clock`          | Set the DS3231 to this computer's clock, in UTC, check it, and reset the Presto. It writes the clock chip, not the flash.                                     |
| `just backup`             | Copy the device file system into an age-encrypted archive in `backups/`.                                                                                      |
| `just deploy`             | Write `src/` to flash and replace the device's `main.py`. It does not ask for confirmation.                                                                   |
| `just cycle`              | Run `just backup`, then `just deploy`, as dependencies.                                                                                                       |
| `just reset`              | Hard-reset the Presto, which runs its `main.py`.                                                                                                              |
| `just restarts`           | Print the boot count in the device's `/RESTARTS.txt`, then reset the Presto so Miasma runs again. That reset counts one more boot.                            |
| `just zero-restarts`      | Set the boot count in the device's `/RESTARTS.txt` to 0, then reset the Presto. The boot that follows writes 0 and does not count itself. It writes to flash. |
| `just soak`               | Back up, deploy the current `src/`, reset the boot count, then run the serial logger until Ctrl-C. It writes to flash.                                        |
| `just logger [--hours N]` | Copy the Presto's serial console, with timestamps, to `logs/<start time>.log` until Ctrl-C or for N hours. It only reads, so Miasma keeps running.            |
| `just mip <package>`      | Install a micropython-lib or GitHub package into the device's `/lib`. It writes to flash.                                                                     |

## Device safety rules

- `just cycle` may run without checking with syn first. It backs up the Presto before running `just deploy`.
- Never run `just deploy`, `just mip`, `mpremote fs cp` to the device, or `mpremote fs rm` without explicit approval from syn in the current conversation. The development Presto boots Miasma from an earlier deploy, and it also holds `secrets.py`. `just deploy` does not ask for confirmation, so that approval is the only check.
- Run `just backup` before any write to the device's flash.
- Never publish a release for a Presto to download without explicit approval from syn in the current conversation. Publishing writes to the flash of a device that nobody can reach, so it needs more care than `just deploy`. No recipe for it exists yet, as "Over-the-air updates" explains.
- Never print, commit, or quote `secrets.py`. The archives in `backups/` are encrypted with age, and the repository tracks them. Never try to decrypt one.
- Never import `_boot`, `_boot_fat`, `boot`, or `main` on the device to inspect them. `_boot*` runs file system mount-or-format code at import time.
- After a device session, run `just reset` so the device's `main.py` runs again. The Presto takes a few seconds to reconnect over USB after `just reset` or `just set-clock`, so a recipe run straight afterwards can fail to reach it. Wait, then retry.
- Run `just set-clock` only when syn asks for it in the current conversation, because it replaces the DS3231's time.
- Run `just zero-restarts` only when syn asks for it in the current conversation, because it erases the boot count, which is the evidence of a brownout during a soak test. Make it the last device action before a soak, since any later reset counts a boot.
- Run `just soak` only when syn asks for a fresh soak test in the current conversation. It runs `backup`, `deploy`, `zero-restarts`, and then `logger` in that order, so it writes to flash, erases the previous boot-count evidence, and holds the serial port until Ctrl-C. Do not run another device recipe after the reset count reaches 0 and the logger starts.
- mpremote picks the first USB serial device. Set `PRESTO_PORT` when more than one is connected.
- If mpremote reports `failed to access` the port, the MicroPico extension in syn's Visual Studio Code probably holds it. Ask syn to disconnect it. Never stop the editor or its processes.

## Device code rules

- Put application code in the `src/miasma/` package. `src/main.py` stays a thin entry point. Do not use `src/lib/` because `/remote/lib` is not on `sys.path` during `just run`.
- Import only modules that exist on the Presto. Two checks share the job. basedpyright rejects modules missing from MicroPython's stdlib stubs, such as `pathlib` and `subprocess`. The stubs do ship `typing`, `abc`, `enum`, `types`, and `typing_extensions` for annotations, yet the firmware lacks all five, so ruff's TID253 rule bans them at module level, along with `__future__`.
- For type-only imports, define `TYPE_CHECKING = False` and import inside `if TYPE_CHECKING:`. Quote every annotation that names such an import, as in `value: "Optional[int]"`. MicroPython ignores annotations at run time, yet ruff's TC004 rule follows CPython, which evaluates them, and rejects the unquoted form. Never add `from __future__ import annotations`, which raises ImportError on the Presto. Quote unions such as `"int | None"` too, because basedpyright targets Python 3.9. ruff's UP037 unquotes them, so it is off.
- MicroPython has no built-in `contextlib`, so write `try`/`except`/`pass` where CPython code uses `contextlib.suppress`. ruff's SIM105 is off for that reason.
- Use `micropython.const()` for integer constants. ruff treats `const` and `micropython` as builtins, along with the types (`ptr`, `ptr8`, `ptr16`, `ptr32`, `uint`) of MicroPython's Viper code emitter, which compiles a decorated function to native machine code.
- f-strings work. Positional-only parameters (`/`) do not, and `just compile` catches them.
- Wait with `time.sleep_us()` when a wait must last a minimum time, such as a conversion time. On the Presto, `time.sleep_ms(n)` can return just over n − 1 ms after the call, despite MicroPython's documentation, because the rp2 port counts whole millisecond ticks and an interrupt can wake it early. `sleep_us()` busy-waits to its deadline. A loop of `sleep_ms()` calls loses under 1 ms in total, so only a wait with less than 1 ms to spare is at risk. Test such a wait under `fake_clock.with_sleep_ms_returning_early()`. A poll loop with a deadline can keep `sleep_ms()`.
- Before you write a sensor driver, check "Drivers for the bill of materials" in README.md. Six parts have firmware drivers, though one of them, the SPH0645LM4H microphone, is not connected. Four more have third-party drivers that `just mip` installs, and `miasma.sensors.pmsa003i` ports Adafruit's CircuitPython driver for the PMSA003I. Install each third-party driver at the commit that the `justfile` pins, in the `github:<path>@<commit>` form that the README shows, so the device runs the code that the tests ran. A new third-party driver needs an MIT-compatible licence, because this project is MIT licensed.
- Wi-Fi credentials come from `secrets.py` (see `src/secrets.example.py`). The firmware's `ezwifi` reads `WIFI_SSID` and `WIFI_PASSWORD`.
- Logic tests live in `tests/test_*.py` and run on the MicroPython 1.29 Unix port through `tests/run_tests.py`. Write the test first and watch it fail. `tests/fake_i2c.py` fakes the bus, the PCA9548, and boards at register level, and `tests/fakes/` holds stand-ins for firmware modules, which shadow the built-ins on the Unix port. Keep logic separate from hardware access so that it can be tested.
- Model each chip in `tests/fake_<chip>.py` from its datasheet, and fake each firmware driver in `tests/fakes/` from its pimoroni-pico v1.29.0 binding, argument conversions included. `tests/fakes/time.py` is a clock that counts microseconds and moves only when code sleeps or a test calls `fake_clock.advance()`. `missing_module.call_without_module()` makes a driver module, or a driver package and its submodules, unimportable. It empties `sys.path`, and MicroPython 1.29 then imports only built-in modules and ignores even those already in `sys.modules`, so inside it build only the sensor whose driver it hides. `assertions.expect_error()` checks for an exception, and `tests/fakes/c_binding.py` holds the C argument conversions that fake bindings share. `tests/fake_boards.py` builds the PCA9548 and every sensor behind it as wired, for the tests that run every module at once. It leaves out the Qw/ST Pad.
- `tests/fake_bus_lines.py` models the bus's two wires and the boards that hold one low: `BoardStuckSending`, `BoardHoldingData`, and `BoardHoldingClock`. `BusLines.connect()` joins the wires to the pins of the fake `machine`, and a `FakeI2C` built with `lines=` raises `OSError(ETIMEDOUT)` while a wire is low. The fake firmware drivers reach their boards through `FakeI2C.device_for_firmware_driver()`, which raises `FirmwareDriverHangError` on a stuck bus, where the real ones hang. No wrapper catches it, so a test fails if any code path lets a C driver start there. Give a new fake firmware driver the same call. To fail one PMSA003I read with `EIO` and leave a wire held, as the real sensor did on 2026-12-15, build `fake_pmsa003i.FakePmsa003i` with `lines=` and queue a `fake_pmsa003i.Nack(holder)`, where `holder` is one of those models.
- Open every binary file with `"rb"`. pngdec's `PNG.open_file()` opens files in text mode, which works on the Presto's flash but not over the `/remote` mount of `just run`, where mpremote decodes the bytes as UTF-8 and fails. `draw_centred_png()` reads each PNG itself for that reason and decodes it with `PNG.open_RAM()`, so never go back to `PNG.open_file()`.
- `raise ... from error` prints a warning on MicroPython, which lacks exception chaining. Use `from None` and put the original error in the new message.
- Write to the serial console only through `miasma.console.log()`, never with a bare `print()`. It stamps each line with the time since Miasma started, which `just logger` cannot do, because it stamps lines up to a second after they arrive. Take a `report` argument that defaults to `log` where a test needs to read the messages, as `count_boot()` and `BusGuard` do. A line leaves the Presto only when MicroPython's scheduler next runs, so call `miasma.console.drain()` after `log()` and before any call that may never return. On 2026-12-15, without it, a line printed before a call into a C driver arrived only when the call returned.
- Never call a driver, or `route.i2c`, on a bus that may be stuck. Pimoroni's C drivers (`breakout_bme69x` and `breakout_scd41`) use the pico-sdk's `i2c_write_blocking` and `i2c_read_blocking`, which have no timeout, so on a stuck bus they never return and Ctrl-C cannot stop them. `open_on_route` and `run_on_route` select the route first, and the route's `BusGuard` refuses a stuck bus, so keep every driver call inside one of them. Pass `untimed=True` for every call into a driver with no timeout. The guard then prints `bus: no-timeout call: ...` and calls `drain()` before the call, so that a hang inside the driver leaves its name as the last line in the log. Never remove those lines, or the 5 ms wait, to quieten or speed up the readout.
- For an `OSError` that needs both an error number and a readable message, subclass `miasma.bus.BusError`. MicroPython prints a plain `OSError(110, "text")` as `(110, 'text')`. Compare with `errno.ETIMEDOUT`, never with a number, because it is 110 on the Presto and 60 on the macOS Unix port that runs the tests.

## Sensor modules

"Sensor modules" in README.md documents every name below in full. Change both files together when a signature changes.

- Open the bus once with `i2c, guard = open_guarded_qwst_bus()`, then build one `Multiplexer(i2c, guard=guard)`. Give each board behind the PCA9548 a `Route(i2c, multiplexer, CHANNEL)`, which shares the multiplexer's guard, and give a board on the hub a `Route(i2c, guard=guard)`. `open_qwst_bus()`, `Multiplexer(i2c)`, and `Route(i2c)` still work without a guard, as in `host/set_clock.py` and many tests, but nothing then protects a C driver from a stuck bus.
- Every sensor class takes a `Route` as its first argument. Its constructor raises `SensorNotFoundError`, or its subclass `DriverMissingError`, and its other methods raise `SensorReadError`. Both derive from `SensorError`, which the application catches.
- Import a driver inside the function that builds it, never at module level. Wrap every driver call, and every register access through `route.i2c`, in `open_on_route` or `run_on_route`, which select the route first.
- Use `read_register()` and `write_register()` for one-byte register access, `ensure_awake()` to refuse an operation while the chip sleeps, and `check_settings()` to catch a chip that lost its settings.
- Keep conversions from raw values to units in module-level functions, so the tests can call them directly.
- Keep the chip's mode rules in the wrapper, and raise `SensorReadError` before sending a command the chip forbids. Test the rules against a fake chip that accepts every command.
- Convert arguments to what the C binding expects before the call, such as `int()` where it uses `mp_obj_get_int` and `bool()` where it compares with `True`. A wrong type raises TypeError, which no wrapper catches.
- An out-of-range value that comes from configuration raises ValueError. One that comes from another sensor, such as the SCD-41's ambient pressure, is bad data and raises `SensorReadError`.

`miasma.bus`:

- Constants: `QWST_I2C_ID`, `QWST_SDA_PIN`, `QWST_SCL_PIN`, `BUS_FREQUENCY_HZ`, `BUS_CLEAR_PULSES`, `BUS_CLEAR_STEP_US`, and `CLOCK_STRETCH_TIMEOUT_US`.
- `open_qwst_bus() -> machine.I2C`, `open_guarded_qwst_bus(report=log) -> (machine.I2C, BusGuard)`, `line_levels_text(sda_level, scl_level)`, and `I2CBus`, a protocol that exists only for the type checker.
- `BusError(error_number, message)`, an `OSError` that reads as its message, and its subclass `BusStuckError`, whose `errno` is `ETIMEDOUT`.
- `BusGuard(sda_pin=QWST_SDA_PIN, scl_pin=QWST_SCL_PIN, reopen_bus=open_qwst_bus, report=log)`, with `.lines()`, `.ensure_idle()`, `.recover(reason)`, `.clear(reason)`, `.note_operation(sensor_name, action, route, error=None)`, `.announce_untimed(sensor_name, action, route)`, `.status_text()`, `.freed_count`, and `.stuck_count`.
- `ensure_idle()` reads both pins, which took 19 µs on the development Presto, and calls `recover()` only when one is low. `clear()` takes GPIO 40 and 41 from the I2C controller as open-drain pins, which can pull a wire low or let it go, sends up to nine clock pulses with a STOP attempt after each, and always calls `reopen_bus()`, which hands the pins back. It never makes a START. On the healthy bus it took 3.5 ms, and drivers built before it kept working.
- `clear()` gives up without a pulse when SCL stays low for `CLOCK_STRETCH_TIMEOUT_US`. Software cannot free a held SCL, or an SDA that a board never lets go of.
- The guard reports a bus that stays stuck once, counts it in `stuck_count` every time, and reports again when the bus frees itself or a different wire is held. `note_operation()` does not record an operation that failed with `BusStuckError`, so a report names the last operation that reached the bus. It clears the bus after an operation that timed out, even when both wires read high again, and after any other failure that leaves a wire low.

`miasma.multiplexer`:

- Constants: `PCA9548_ADDRESS`, `CHANNEL_COUNT`, `ALL_CHANNELS_CLOSED`, and the channel map, channels 0 to 7 in this order: `ICP10125_CHANNEL`, `BME690_CHANNEL`, `SCD41_CHANNEL`, `IMU_CHANNEL`, `PMSA003I_CHANNEL`, `AS7343_CHANNEL`, `DS3231_CHANNEL`, and `AS3935_CHANNEL`.
- `Multiplexer(i2c, address=PCA9548_ADDRESS, guard=None)`, with `.i2c`, `.address`, `.present`, `.probe_error`, `.guard`, `.select(channel)`, and `.close_all()`.
- `Route(i2c, multiplexer=None, channel=None, guard=None)`, with `.select()`, `.note(sensor_name, action, error=None)`, `.announce_untimed(sensor_name, action)`, `.i2c`, `.guard`, `.multiplexer`, `.channel`, and `str()`, which reads `the hub` or `multiplexer channel N` in every error message and bus report. Passing a multiplexer without a channel, a channel without a multiplexer, or both a multiplexer and a guard raises ValueError.
- `MultiplexerError`, a `BusError` whose message names the step that failed.
- While `present` is False, `select()` looks for the multiplexer again. It returns without opening a channel only when nothing answers (`EIO`) or the mask does not read back, and raises when the transfer times out or the guard finds the bus stuck. Always make it raise on a timeout. On 2026-12-15 the old code took the stuck bus for a missing multiplexer, its `select()` then did nothing, and the BME690's C driver started on the stuck bus, so the sensor check hung.
- After a timeout from the PCA9548, `select()` calls `guard.recover()` and tries once more.

`miasma.sensors.common`: `SensorError`, `SensorNotFoundError`, `DriverMissingError`, `SensorReadError`, `OPENING`, `open_on_route(route, sensor_name, open_driver, untimed=False)`, `run_on_route(route, sensor_name, action, operation, untimed=False)`, `read_register(i2c, address, register)`, `write_register(i2c, address, register, value)`, `ensure_awake(route, sensor_name, asleep, action)`, and `check_settings(i2c, address, register, expected)`.

`miasma.sensors.scd41`, through the firmware's `breakout_scd41`:

- Constants: `SENSOR_NAME`, `SCD41_ADDRESS`, `SINGLE_SHOT_DURATION_MS`, `WAKE_UP_DURATION_MS`, `POWER_DOWN_DURATION_MS`, `MIN_AMBIENT_PRESSURE_HPA`, `MAX_AMBIENT_PRESSURE_HPA`, `MAX_ALTITUDE_M`, and `MAX_CO2_PPM`.
- `ambient_pressure_hpa(pressure_pa) -> int`, and `Scd41Reading` with `co2_ppm`, `temperature_celsius`, and `relative_humidity_percent`.
- `Scd41(route)`, with `start_periodic()`, `start_low_power_periodic()`, `stop_periodic()`, `start_single_shot()`, `ready()`, `read()`, `sleep()`, `wake()`, `set_ambient_pressure(pressure_pa)`, `set_altitude(altitude_m)`, `set_temperature_offset(offset_celsius)`, `temperature_offset()`, `set_automatic_self_calibration(enabled)`, `automatic_self_calibration()`, and `force_recalibration(target_co2_ppm)`.
- `ready()` and `read()` never wait for a measurement, though on a guarded route each driver call waits 5 ms after its no-timeout announcement. After `sleep()` they raise `SensorReadError` until `wake()`. Construction blocks for about 560 ms, `stop_periodic()` for 500 ms, and `force_recalibration()` for 400 ms. Keep the last two out of the live readout, whose reads must stay under about 250 ms. `ready()` discards the first single shot after construction or `wake()` and starts another. The driver's constructor reloads the saved settings, so send settings again after construction and after `wake()`.

`miasma.sensors.icp10125`, through the chip's own commands, without the firmware's `breakout_icp10125`:

- Constants: `SENSOR_NAME`, `ICP10125_ADDRESS`, `ICP10125_PRODUCT_CODE`, the modes `LOW_POWER`, `NORMAL`, `LOW_NOISE`, and `ULTRA_LOW_NOISE`, `MEASUREMENT_MODES`, and `CONVERSION_TIME_US`.
- `crc8(data)`, `temperature_celsius(raw_temperature)`, and `pressure_pa(raw_pressure, raw_temperature, calibration_constants)`.
- `Icp10125Reading` with `pressure_pa` and `temperature_celsius`, and `Icp10125(route, mode=NORMAL)` with `calibration_constants`, the `mode` property, `set_mode(mode)`, and `read()`.
- `read()` blocks for the mode's conversion time, 1.8 ms to 94.5 ms, plus its transfers. The sensor idles between measurements, so it has no `sleep()` or `wake()`.
- Do not go back to `breakout_icp10125`. It drops `P_LMSB` from the pressure, reads the calibration words as unsigned, and ignores bus errors. "ICP-10125" in README.md has the measurements.

`miasma.sensors.bme690`, through the firmware's `breakout_bme69x`:

- Constants: `SENSOR_NAME`, `BME690_ADDRESS`, `BME690_ALTERNATE_ADDRESS`, `OVERSAMPLING_1X` to `OVERSAMPLING_16X` with `OVERSAMPLING_SETTINGS`, `FILTER_COEFF_OFF` to `FILTER_COEFF_127` with `FILTER_COEFFICIENTS`, `STANDBY_TIME_OFF`, `STATUS_GAS_VALID`, `STATUS_HEATER_STABLE`, and the heater defaults and limits.
- `Bme690Reading` with `temperature_celsius`, `pressure_pa`, `relative_humidity_percent`, `gas_resistance_ohms`, `gas_valid`, and `heater_stable`.
- `Bme690(route, address=BME690_ADDRESS)`, with `configure(temperature_oversampling=OVERSAMPLING_2X, pressure_oversampling=OVERSAMPLING_1X, humidity_oversampling=OVERSAMPLING_16X, filter_coefficient=FILTER_COEFF_OFF)`, `set_heater(temperature_celsius, duration_ms)`, `read_duration_ms()`, and `read()`.
- `read()` blocks for one forced-mode cycle, about 143 ms with the defaults, and the sensor then sleeps by itself. `gas_resistance_ohms` holds a value only when the gas measurement was valid and the heater stable, and is None otherwise. The resistance falls with reducing gases, such as the alcohol vapour of syn's test on 2026-12-15, and rises with oxidising gases, such as ozone and NOx. A detector should look for excursions from a baseline in both directions, and treat rises with care, because airflow and a new sensor's settling drift also raise the reading.
- Pass every argument to the binding's `configure()`, whose defaults differ from the driver's start-up configuration.

`miasma.sensors.as7343`, through the chip's registers, without the firmware's `breakout_as7343`:

- Constants: `SENSOR_NAME`, `AS7343_ADDRESS`, `AS7343_PART_ID`, `GAINS`, `CHANNEL_COUNTS`, the `DEFAULT_` settings, `MAX_ATIME`, `MAX_ASTEP`, `MAX_COUNT`, `READ_TIMEOUT_MARGIN_MS`, `CHANNEL_PEAK_WAVELENGTHS_NM`, `CHANNELS_BY_WAVELENGTH`, `TYPICAL_RESPONSIVITY_COUNTS`, and the `RESPONSIVITY_` test conditions.
- Functions: `integration_time_ms(atime, astep)`, `full_scale_count(atime, astep)`, `basic_counts(raw_count, gain, integration_time)`, and `irradiance_mw_per_m2(channel_name, basic_count)`.
- `As7343Reading` with `raw_counts`, `basic_counts`, and `irradiance_mw_per_m2`, each a dictionary keyed by channel name, plus `saturated`, `gain`, and `integration_time_ms`. The two normalised dictionaries are None when the reading is saturated.
- `As7343(route)`, with `configure(gain=DEFAULT_GAIN, atime=DEFAULT_ATIME, astep=DEFAULT_ASTEP, channel_count=DEFAULT_CHANNEL_COUNT)` and `read()`. `configure()` only stores the settings, and every `read()` writes them to the chip. Each call replaces all four settings, so pass every one you want to keep.
- `read()` blocks for one integration time, plus a few milliseconds, per six channels, and powers the chip off afterwards. When the chip's data-valid flag, AVALID, never rises, `read()` polls until `READ_TIMEOUT_MARGIN_MS` past the expected time, about 1150 ms with the defaults, and then raises `SensorReadError`, so that one failure breaks the rule under "Application" to keep every read under about 250 ms. Never call the firmware driver: its `read()` has no timeout and its `set_integration_time()` swaps the ASTEP bytes.

`miasma.sensors.as3935`, through DFRobot's `DFRobot_AS3935_Lib`:

- Constants: `SENSOR_NAME`, `AS3935_ADDRESS`, `AS3935_ADDRESSES`, the event codes `INTERRUPT_LIGHTNING`, `INTERRUPT_DISTURBER`, and `INTERRUPT_NOISE_TOO_HIGH`, the distance codes `STORM_OVERHEAD_CODE`, `OUT_OF_RANGE_CODE`, and `NO_ESTIMATE_CODE`, `POLL_INTERVAL_MS`, the tuning, threshold, and strike-count limits, and the calibration timings.
- Functions: `distance_km(distance_code)`, `strike_energy(low, middle, high)`, and `tuning_capacitance_code(capacitance_pf)`.
- `As3935Event` with `kind`, `lightning`, `distance_code`, `distance_km`, `storm_overhead`, and `energy`.
- `As3935(route, address=AS3935_ADDRESS, indoor=True, tuning_capacitance_pf=DEFAULT_TUNING_CAPACITANCE_PF)`, with `poll()`, `storm_distance_km()`, `sleep()`, `wake()`, `set_indoor(indoor)`, `set_noise_floor(level)`, `set_watchdog_threshold(threshold)`, `set_spike_rejection(rejection)`, `set_minimum_strikes(strikes)`, `set_disturber_detection(enabled)`, `set_tuning_capacitance(capacitance_pf)`, and `clear_statistics()`.
- The chip's interrupt pin (IRQ) is not wired, so call `poll()` every `POLL_INTERVAL_MS` or sooner. SparkFun's library gives the host about 1 s to read a lightning event and 1.5 s for a disturber. A read clears a disturber event, which the development Presto confirmed on 2026-12-15. Whether a read clears a lightning event still needs a strike to test, and how long an unread event stays is untested. `poll()` and `storm_distance_km()` raise `SensorReadError` while the chip sleeps.
- The driver discards write errors. Call only its `singRegRead`, `singRegWrite`, and `writeByte`, check every write, and never call its `powerUp()`, its `getStrikeEnergyRaw()`, or its setters, which never check a write, and four of which print.

`miasma.sensors.ds3231`, through Peter Hinch's `ds3231_gen`:

- Constants: `SENSOR_NAME`, `DS3231_ADDRESS`, `MIN_YEAR`, `MAX_YEAR`, `TEMPERATURE_RESOLUTION_CELSIUS`, `TEMPERATURE_ACCURACY_CELSIUS`, and `TEMPERATURE_CONVERSION_INTERVAL_S`.
- Functions: `to_bcd(value)`, `is_leap_year(year)`, `days_in_month(year, month)`, `day_of_year(year, month, day)`, and `day_of_week(year, month, day)`.
- `Ds3231(route)`, with `read_time()`, `set_time(datetime_tuple)`, `temperature_celsius()`, `restore_system_clock()`, `save_system_clock()`, and `set_32khz_output(enabled)`.
- `read_time()` returns a `time.localtime()` tuple, or None while the oscillator stop flag, which the chip sets whenever its oscillator stops, is set. `set_time()` writes all seven time registers in one transfer and clears the flag. Never call the driver's `set_time()`, which writes them one at a time.
- Call `save_system_clock()` only after `ntptime` or another source has set the Presto's clock. Until then it holds 2021-01-01 from power-up or a hard reset, and saving that overwrites a good time. Keep the DS3231 on UTC.
- TODO: Wi-Fi and network time. Nothing in Miasma connects to Wi-Fi, calls `ntptime.settime()`, or calls `restore_system_clock()` at start-up yet. Build it from the firmware's `ezwifi`, with the credentials in `secrets.py`, and `ntptime`, in the order that the DS3231 example in README.md shows. Until then, the DS3231's time comes from `just set-clock`.
- A write that lands on one of the chip's own ticks leaves that tick in place, so the clock ends up a second ahead. The datasheet leaves this out, and the real chip did it on 2026-12-14. `host/set_clock.py` writes twice to avoid it.

`miasma.sensors.lsm6dsox`, through micropython-lib's `lsm6dsox`:

- Constants: `SENSOR_NAME`, `LSM6DSOX_ADDRESS`, `LSM6DSOX_ADDRESSES`, `ACCELERATION_RANGES_G`, `ROTATION_RANGES_DPS`, `DATA_RATES_HZ`, the `DEFAULT_` settings, `ACCELERATION_SENSITIVITY_MG`, `ROTATION_SENSITIVITY_MDPS`, `STANDARD_GRAVITY_M_PER_S2`, the `TEMPERATURE_` constants, `GYROSCOPE_TURN_ON_MS`, and `SETTLING_SAMPLES`.
- Functions: `acceleration_m_per_s2(counts, range_g)`, `rotation_dps(counts, range_dps)`, `temperature_celsius(counts)`, and `settling_time_ms(data_rate_hz)`.
- `Lsm6dsoxReading` with `acceleration_m_per_s2`, `rotation_dps`, and `temperature_celsius`.
- `Lsm6dsox(route, address=LSM6DSOX_ADDRESS, acceleration_range_g=DEFAULT_ACCELERATION_RANGE_G, rotation_range_dps=DEFAULT_ROTATION_RANGE_DPS, data_rate_hz=DEFAULT_DATA_RATE_HZ)`, with the attributes `address`, `acceleration_range_g`, `rotation_range_dps`, and `data_rate_hz`, and the methods `read()`, `sleep()`, and `wake()`.
- Construction and `wake()` block for `settling_time_ms()`, 99 ms at 104 Hz. `read()` raises `SensorReadError` while the chip sleeps, and once the chip has lost its settings, until `wake()` writes them again.
- Call only the driver's constructor. Its `gyro()` reads 12.8% low, its rate keys 1.6, 3.33, and 6.66 select kHz rates, and it leaves block data update off.

`miasma.sensors.lis3mdl`, through jposada202020's `micropython_lis3mdl`:

- Constants: `SENSOR_NAME`, `LIS3MDL_ADDRESS`, `LIS3MDL_ADDRESSES`, `FIELD_RANGES_GAUSS`, `DEFAULT_FIELD_RANGE_GAUSS`, `COUNTS_PER_GAUSS`, `MICROTESLA_PER_GAUSS`, `DATA_RATE_HZ`, `SAMPLE_PERIOD_MS`, `TURN_ON_MS`, `CONVERSION_MS`, and `SAMPLE_TIMEOUT_MS`.
- `field_microtesla(counts, range_gauss)`, and `Lis3mdlReading` with `field_microtesla`, an `(x, y, z)` tuple.
- `Lis3mdl(route, address=LIS3MDL_ADDRESS, range_gauss=DEFAULT_FIELD_RANGE_GAUSS)`, with the attributes `address` and `range_gauss`, and the methods `read()`, `sleep()`, and `wake()`.
- Construction and `wake()` wait about 14 ms for a conversion and the first sample, and their transfers add about 10 ms at 50 kHz. `read()` returns at once when a sample has arrived since the last read. Otherwise, it blocks for the next one, which a converting chip delivers within `SAMPLE_PERIOD_MS`, and gives up after `SAMPLE_TIMEOUT_MS`. It raises `SensorReadError` while the chip sleeps, when no sample arrives within `SAMPLE_TIMEOUT_MS`, and once the chip has lost its settings, until `wake()` writes them again.
- Call only the driver's constructor, which also starts the chip converting. Its `magnetic` reads from `0x28` without the auto-increment bit that the datasheet asks for, which the real chip tolerates, its rate names above 80 Hz are mirrored, and its `data_rate` and `operation_mode` getters raise `IndexError` on settings the chip uses. Set bit 7 of the register address for every multibyte transfer.

`miasma.sensors.pmsa003i`, ported from Adafruit's CircuitPython `adafruit_pm25`, with no driver on the device:

- Constants: `SENSOR_NAME`, `PMSA003I_ADDRESS`, `FRAME_LENGTH`, the frame layout from `START_CHARACTERS` to `CHECK_CODE_OFFSET`, `WARM_UP_MS`, `ATTEMPTS`, `ATTEMPT_GAP_MS`, `READING_ACTION`, and the two failures that a retry can cure, `TORN_FRAME` and `NO_ANSWER`.
- Functions: `frame_check_code(frame)`, `frame_is_whole(frame)`, and `decode_frame(frame)`, which raises ValueError for a frame that is not whole.
- `Pmsa003iReading` with `pm1_0_ug_per_m3`, `pm2_5_ug_per_m3`, and `pm10_ug_per_m3`, the same three with `_cf1_` before the unit, `particles_over_0_3um_per_100ml` to `particles_over_10um_per_100ml`, `version`, and `error_code`. The fields without `cf1` are the ones for room air.
- `Pmsa003iDiagnostics(report=log)`, with `torn_frames`, `no_answers`, `recovered_reads`, `latest`, and `take_summary()`, and the hooks that `Pmsa003i` calls: `note_transfer()`, `note_failed_attempt()`, and `note_good_frame()`.
- `Pmsa003i(route, diagnostics=None)`, with `read()`, which returns a `Pmsa003iReading` in 6.3 ms at 50 kHz. Construction reads one good frame, with the same attempts as `read()`. Without `diagnostics`, each wrapper keeps its own, which logs to the serial console.
- The sensor measures all the time, and every plain read starts at the frame's first byte, so never write to it. Read exactly `FRAME_LENGTH` bytes.
- At 100 kHz the real sensor tore about 1 read in 40 to 1 in 90, and NACKed some reads, leaving SDA held. A read therefore makes up to `ATTEMPTS` attempts, `ATTEMPT_GAP_MS` apart, each on its own `run_on_route()` so that the guard clears a held wire between them. It retries only a torn frame or `EIO`, never a timeout, a stuck bus, or a failed multiplexer. Keep it that way. Three failed attempts take about 80 ms at 50 kHz, and a timeout, or a bus clear that waits for a held SCL, adds up to 50 ms each, so a read can take about 180 ms. Keep that under the readout's 250 ms.
- Every failed attempt goes to `report`, unless it repeats the last failure logged with no good frame between them. So do a good frame on a second or third attempt, and every change of version or error code. Keep frame bytes and counts out of the messages of the errors that the wrapper raises, because a row announces a failure again whenever its message changes.
- After it wakes, the sensor needs `WARM_UP_MS` before its readings are stable, because its fan must spin up. It wakes only at power-up, since nothing drives its SET pin.

## Application

"The application" in README.md documents every name below in full. Change both files together when a signature changes.

- `src/main.py` calls `miasma.restarts.count_boot()` before `miasma.app.run()`. It adds one to `/RESTARTS.txt` on the flash at every boot from flash, so syn can compare the count across a soak test and spot brownouts. It writes the new count to `/RESTARTS.txt.new` and renames that over the old file, which littlefs does in one step. It counts only when the working directory is the flash root, `/`, so `just run`, which runs from `/remote`, never writes to flash. It reports a failure on the serial console instead of raising, so the count can never stop Miasma from starting. `count_restart(path)` and `read_restart_count(path)` raise ValueError for a file that holds anything but a whole number of 0 or more, and leave that file alone. A scratch script that calls `miasma.app.run()` counts nothing either, because it runs from `/remote` too.
- `just zero-restarts` runs `miasma.restarts.request_count_reset()` on the Presto through mpremote, which puts `RESET_REQUEST`, the word `reset`, in `/RESTARTS.txt`. The next boot from flash then writes 0, reports it, and does not count itself. Keep the word's writer in `miasma.restarts`, and never copy the word into the `justfile`, so a Presto running older code fails to import the function and keeps its count. Every write to the file goes through `replace_file_text()`.
- `miasma.console`: `log(message, write=print)`, `stamp(message)`, `running_ms()`, `drain()`, and `CONSOLE_DRAIN_MS`. Every console line starts with `Miasma [seconds.milliseconds]`, counted from the first import of the module, and the count never wraps. `drain()` must wait in `time.sleep_ms()`, which runs the scheduler and so the USB stack. A `time.sleep_us()` of 1 ms or less only busy-waits, and sends nothing.
- `miasma.app.run()` logs the version and `machine.reset_cause()`, then shows the splash screen, then the sensor check screen, then the live readout, which runs until the power goes off. It opens the bus with `open_guarded_qwst_bus()` and passes the guard to the `Multiplexer` and to `LiveReadout`. The sensor check screen holds for 10 seconds after its last check, or until a touch. The sensor check and the live readout share one `Multiplexer`, and each builds its own sensor wrappers.
- `miasma.screen` holds what every screen shares: `draw_centred_png()`, `wait_for_timeout_or_touch()`, `wait_for_touch_release()`, `ReleaseTracker`, `TOUCH_POLL_INTERVAL_MS`, `RELEASE_SETTLE_MS`, `WALLPAPER_IMAGE_PATH`, `FONT`, `FONT_HEIGHT`, `BACKGROUND_RGB`, `TEXT_RGB`, and the status colours `PASSED_RGB`, `FAILED_RGB`, and `PENDING_RGB`. It must not import `presto` or `pngdec`, so that the logic tests can run the waits against a fake Presto.
- `wait_for_timeout_or_touch()` ends only on a new press, so the touch that ended one screen cannot end the next. A press counts only after the panel has read untouched for `RELEASE_SETTLE_MS`, and either touch slot, `state` or `state2`, counts as a finger. When the panel fails to answer, the firmware's FT6236 driver reports no touch and skips 20 polls, a gap of about 420 ms, so keep `RELEASE_SETTLE_MS` longer than that. After a screen that a touch ended, call `wait_for_touch_release()` before the next screen handles input.
- While a board holds the bus, every check reports `NOT_FOUND` with the wire's name in its message, and the `MultiplexerCheck`'s message ends with `multiplexer.probe_error`.
- `miasma.sensor_check`: `sensor_checks(i2c, multiplexer, report=log)`, `ModuleCheck`, `MultiplexerCheck`, `SensorCheck`, `CheckResult`, `outcome_for_error(error)`, the outcomes `PASSED`, `NOT_FOUND`, `DRIVER_MISSING`, and `NOT_RESPONDING`, `OUTCOMES`, and `MULTIPLEXER_NAME`. The outcomes double as the badge labels and as the labels of the live readout's red rows.
- A check's `run()` never raises `SensorError`. A sensor passes when its wrapper is built and one short operation succeeds, and that operation must change nothing the sensor measures next. Never use one that measures for seconds, draws a burst of current, or consumes an event, which rules out the SCD-41's measurements and the AS3935's `poll()`.
- When you add a sensor wrapper, add its `SensorCheck` to `sensor_checks()` and its row to `live_readout_rows()`, both in channel order. Give the row a read interval that the driver and the datasheet justify, and add it to the tables in README.md.
- `miasma.sensor_check_screen`: `show_sensor_check(presto, png, checks)` and `HOLD_DURATION_MS`. As UI code it has no tests, so check its layout on the device, as the last point describes.
- `miasma.live_readout`: the row states `STARTING`, `WAITING`, `LIVE`, and `FAILED`, with `STATUSES`, `STARTING_TEXT`, `WAITING_TEXT`, `RETRY_INTERVAL_MS`, `LONGEST_IDLE_MS`, `HEARTBEAT_INTERVAL_MS`, `Probe`, `ReadoutRow`, `SensorRow`, `LiveReadout(rows, guard=None)`, and `run_live_readout(readout, after_run, duration_ms=None, heartbeat=None)`.
- A row keeps `success_count` and `failure_count`, and `summary()` returns its part of the heartbeat. A row announces a failure once for as long as its outcome and its message stay the same, so keep changing values, such as a counter, out of error messages. `LiveReadout.take_heartbeat()` returns one line with every row's summary, then a part for each row whose `take_heartbeat_detail()` returns one, as the PMSA003I's does, the guard's `status_text()`, the slowest run since the last heartbeat, and the free memory. `run_live_readout` passes it to `heartbeat` every `HEARTBEAT_INTERVAL_MS`, and the screen logs it. "Live readout" in README.md shows a line from the Presto. It must not import `presto` or `pngdec`, so that the logic tests can run it on the fake clock.
- `miasma.readout_probes`: the read intervals (`ICP10125_INTERVAL_MS` and the rest), `SCD41_NOT_READY_RETRY_MS`, `SCD41_STALE_AFTER_MS`, `DS3231_TEMPERATURE_INTERVAL_MS`, `AS3935_DISTANCE_INTERVAL_MS`, a `<sensor>_lines(reading)` formatter for each sensor, `As3935Tally`, `ReadingProbe`, `Scd41Probe`, `Pmsa003iProbe`, `Ds3231Probe`, `As3935Probe`, and `live_readout_rows(i2c, multiplexer, report=log)`. Keep the formatters free of bus access, so the tests can call them with readings built by hand. `pmsa003i_lines(reading, settling_seconds_left)` also takes the seconds left until the readings settle, and `Pmsa003iProbe` keeps one `Pmsa003iDiagnostics` across every build, so its heartbeat counts run from start-up.
- The PMSA003I's row reads a frame every 10 s, the rate of the one-byte check that ran in the overnight soak test of 2026-12-15. Each read risks an `EIO` that leaves SDA held, so measure how often that happens in a soak test before you shorten the interval.
- A row's run does one blocking operation at most. The AS3935's probe is urgent, and `LiveReadout` runs it before any other due row, so its poll waits behind one other operation at most. Keep every read under about 250 ms, or the AS3935 can miss an event. Building a wrapper can take longer, as the SCD-41's 560 ms does, and that happens only at start-up and after a failure.
- A failed `SensorRow` drops its sensor and builds it again `RETRY_INTERVAL_MS` later, which also restores a chip that lost its settings. A missing driver is never retried. The SCD-41's row also fails after `SCD41_STALE_AFTER_MS` without a measurement, because an SCD-41 that lost power answers but stays idle.
- The live readout keeps the SCD-41 in `start_periodic()`, a measurement every 5 s at up to 175 mA, beside the PMSA003I, which never stops. That load is on the 3.3 V rail budget under "Hardware". The development Presto ran it for 25 s without a reset, which proves nothing about the margin, so `start_low_power_periodic()` is the fallback.
- Readout text is ASCII, with `C` for degrees Celsius and `uT` for microtesla. bitmap6 draws every letter as a capital, and nobody has checked which characters outside ASCII it draws.
- `miasma.live_readout_screen`: `show_live_readout(presto, png, readout, wait_for_release, duration_ms=None)`. Each row sits on an opaque panel, and a changed row is redrawn alone and sent with `presto.partial_update()`. Like the sensor check screen, it has no tests. Pass `duration_ms` to run it for a while under `just run`, then take a screenshot.
- To see a screen without looking at the Presto, print `memoryview(presto.display)` over serial in base64 under `just run`, and decode it on the computer as 480×480 pixels of big-endian RGB565. Each pixel takes 16 bits, 5 for red, 6 for green, and 5 for blue. A screenshot shows the draw buffer, not the panel, so only syn can confirm that an update reached the glass. syn confirmed `partial_update()` on 2026-12-15.

## Over-the-air updates

"Over-the-air updates" in README.md holds the design for updating a Presto that nobody can reach, and the reasons for each part. None of it is built, and syn has not approved it. Write no update code, boot stage, release recipe, or server until syn asks for it in the current conversation. Change both files together when the design changes.

When syn asks for it, these rules hold.

- Build in the order under "Before the Presto leaves" in README.md: Wi-Fi and network time, then the boot stage, then the updater, then the fire drills that it lists.
- Never change a file in the release that is running. Build each new release in a `.partial` directory, check the SHA-256 of every file after reading it back from flash, and then rename the directory once.
- No update ever replaces the boot stage, the device's `/main.py`. Keep it small, keep its interface to a release as small as it can be, and test every path through it, because nobody can fix a fault in it from a distance.
- The boot stage resets the Presto on any exception from a release except `KeyboardInterrupt`. mpremote stops a program with Ctrl-C, so a boot stage that catches it locks every recipe out.
- Only the boot stage reads or writes its state file. It writes a new file and renames it over the old one, as `count_boot()` does.
- The manifest, the signed list that the Presto downloads, names every file of a release with its SHA-256, never the changes from another release. Its sequence only goes up, and a rejected sequence never runs again.
- Check the manifest's HMAC-SHA256 before you use any field of it. The firmware's frozen `requests` sets `tls.CERT_NONE`, so HTTPS does not show who published a file. `mip` downloads through `requests`, so the same holds for `mip`.
- The update key lives in the device's `secrets.py` and in syn's key store. The repository is public, so never put the key or `secrets.py` in the repository, a manifest, a blob, a log, or a test.
- The boot stage confirms a release on trial only after the release has fetched a manifest and checked its signature with its own code. Roll back a release that cannot reach the update server, because no later update can fix it.
- The RP2350's watchdog, a timer that resets the chip unless code feeds it, times out after 16,777 ms at most, and nothing can stop it. Feed it inside every wait that can last longer, and give every socket a shorter timeout.
- `machine.reset_cause()` cannot tell a hang from a crash or from a deliberate reset. `machine.reset()` reboots through the watchdog, and the rp2 port reports only power-on and watchdog. Nobody has checked what a power cut reads as on the Presto.
- Under `just run`, the update check must not run and the watchdog must not start. On a Presto that the boot stage started, the watchdog may cut mpremote off after 16.7 seconds, which is untested, so the design has a service setting that leaves it off.
- Keep downloads out of the main loop. Nobody has timed a fetch, and a download is unlikely to fit in the 250 ms between AS3935 polls, so the install runs at boot, before the sensors start. The only network call in the main loop is the manifest fetch, every few hours.
- Never use `mip`, Senko, ugit, or any other library that overwrites files in place as the updater. "What MicroPython already has" in README.md lists what each one lacks.
- The RP2350's own A/B partitions need a custom MicroPython build. Do not start one.
- Test the logic on the Unix port. That covers the manifest checks, the HMAC against the test vectors in RFC 4231, every choice the boot stage makes, and an install interrupted at each step.
- "Untested" in README.md lists what nobody has tried on the Presto. Test an item there before you write code that relies on it.
- "Open decisions" in README.md lists what syn has yet to choose, such as the hosting. Ask syn, and do not choose for them.

## Host scripts

- `host/` holds Python that runs on the computer, under the CPython in `.venv`, never on the Presto. `just typecheck` checks it against CPython through `host/pyrightconfig.json`, and `just test-host` runs its `unittest` tests. The root configuration in `pyproject.toml` ignores `host/`, so editors show no type errors there.
- `host/presto_port.py` holds `AUTO_PORT`, `BAUD_RATE`, `PortNotFoundError`, `choose_port(requested, ports)`, and `list_ports()`, which find the Presto's port as `mpremote connect auto` does. Every host script that opens the port uses them.
- `host/serial_logger.py` behind `just logger` never writes to the port, so Miasma keeps running. It logs `PORT LOST` and `PORT OPEN` around a reboot and reopens the port by itself. After a read that brings no bytes, it writes any text still waiting for its line ending, marked `[line unfinished: ...]`, so a Presto that hangs in the middle of a line still gets that line into the log. While it runs, mpremote cannot use the port, and a second program on the port can take output away from it, so ask syn to stop it before any recipe that talks to the Presto. syn runs it outside Claude Code.
- Keep host code out of `src/`, `tools/`, and `tests/`, which the gate type-checks and compiles as MicroPython, and keep device code out of `host/`. ruff lets `host/` import `typing` at module level.

## Type stubs

basedpyright reads `[tool.pyright]` in `pyproject.toml` and resolves imports in this order:

1. `typings/` holds the PyPI MicroPython stubs (gitignored; `just stubs` rebuilds them). They are both `stubPath` and `typeshedPath`.
2. `stubs/frozen/` holds the real source of ten of the firmware's frozen modules, the ones that the PyPI stubs lack, vendored by `just vendor-frozen` from pinned refs in the `justfile`. The PyPI stubs in `typings/` cover others, such as `aioble`, `requests`, and `ntptime`.
3. `stubs/pimoroni/` holds 2024 Pimoroni stubs, vendored by `just vendor-pimoroni-stubs`, for 23 modules that passed a name-by-name audit against the firmware.
4. `stubs/device/` holds names-only stubs that `tools/describe_modules.py` generates on the device through `just stubs-device`.
5. `stubs/drivers/` holds the real source of the third-party sensor drivers that `just mip` installs, vendored by `just vendor-drivers` from pinned refs in the `justfile`. `tests/run_tests.py` puts it on the Unix port's path, so the logic tests run the real drivers.

`extraPaths` starts with `src`, so the tests in `tests/` resolve `miasma`.

`stubs/no-host-packages/` is an empty environment. The `venvPath` and `venv` settings point basedpyright at it so the host's CPython stdlib and `.venv` packages never resolve. Do not remove it.

`tests/typecheck_environment.py` is a self-test for this setup. Lines marked `# pyright: ignore[...]` must fail, and `reportUnnecessaryTypeIgnoreComment` is an error, so a resolution leak fails `just typecheck`. When you add a module to the firmware stubs, add an import of it there.

Do not edit files under `stubs/` by hand. Regenerate them with the recipes. To give a Pimoroni C module real signatures, write a hand-maintained stub from the pimoroni-pico C++ bindings at tag `v1.29.0`, the source this firmware built, and document where it lives. Do not use the firmware's `version.PIMORONI_PICO_SHA` for this, because it holds the Presto repository's commit.

## Environment notes

- syn's global `uv` config sets `exclude-newer = "7 days"`, so packages published in the past week do not resolve. Respect that cooldown and do not override it.
- The host Python is 3.15 (`.python-version`). It runs the tooling and the scripts in `host/`, never device code.
- `.micropico` activates the MicroPico extension in Visual Studio Code, and `.vscode/settings.json` points MicroPico's uploads at `src/`. Keep both. Never run or suggest MicroPico's **Initialize MicroPico Project** command, which replaces the commented `.vscode` JSON files with defaults that switch the editor to Pylance.
- Firmware details: Presto firmware v2.0.0, MicroPython 1.29.0, pimoroni/micropython branch `feature/presto-wireless-august-2026`, micropython-lib `ee4bb8ff`, pimoroni-pico `v1.29.0`. The device's `version.PIMORONI_PICO_SHA` (`b96a8cbe`) is the Presto repository's v2.0.0 commit, so ignore it. "Update the firmware" in README.md lists every pin to change when the firmware changes.

## Conventions

- UK English in prose, comments, and identifiers where natural. `.slopcop.toml` turns off two slop-cop rules that enforce US conventions. `us-english-spelling` flags correct UK spellings such as "licence", and `quote-period-placement` wants every full stop inside the quotation marks. Follow British style instead, with the full stop inside when it ends a quoted sentence and outside after a quoted word or fragment.
- Descriptive names everywhere, including loop variables.
- Commits use Conventional Commits with a GitMoji, for example `✨ feat(sensors): read the SCD-41`, with a detailed multi-line body. Commit after each feature or fix.
