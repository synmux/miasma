# Presto firmware stubs

Type information for the parts of the Presto firmware that the PyPI MicroPython stubs in `../typings` do not cover, and for the third-party drivers that every release of Miasma carries. basedpyright searches these folders in the order of `extraPaths` in `pyproject.toml`, and the first match wins. The type checker reports nothing inside them.

Never edit these files by hand. The `justfile` recipes below regenerate each folder from pinned sources.

## Contents

| Folder                              | Recipe                       | Source                                                                                                                                                                                                                                                                                                                                               | Licence                                                                        |
| ----------------------------------- | ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `frozen/` (Pimoroni modules)        | `just vendor-frozen`         | [pimoroni/presto](https://github.com/pimoroni/presto) `v2.0.0`, `modules/py_frozen/`                                                                                                                                                                                                                                                                 | MIT                                                                            |
| `frozen/` (micropython-lib modules) | `just vendor-frozen`         | [micropython/micropython-lib](https://github.com/micropython/micropython-lib) at `ee4bb8ff`, the submodule commit of MicroPython 1.29.0                                                                                                                                                                                                              | MIT, the repository default; none of the four modules declares another licence |
| `pimoroni/`                         | `just vendor-pimoroni-stubs` | [pimoroni/pimoroni-pico-stubs](https://github.com/pimoroni/pimoroni-pico-stubs) at `924b6ede`                                                                                                                                                                                                                                                        | MIT, as its `pyproject.toml` declares                                          |
| `drivers/`                          | `just vendor-drivers`        | DFRobot's [DFRobot_AS3935](https://github.com/DFRobot/DFRobot_AS3935) at `1d974051`, Peter Hinch's [micropython-samples](https://github.com/peterhinch/micropython-samples) at `6c4b362c`, jposada202020's [MicroPython_LIS3MDL](https://github.com/jposada202020/MicroPython_LIS3MDL) at `c4fdb898`, and micropython-lib's `lsm6dsox` at `ee4bb8ff` | MIT, each with its licence file                                                |
| `device/`                           | `just stubs-device`          | Generated on the connected Presto by `../tools/describe_modules.py`                                                                                                                                                                                                                                                                                  | This project's own                                                             |
| `no-host-packages/`                 | none                         | An empty Python environment, explained in the last section                                                                                                                                                                                                                                                                                           |                                                                                |

`frozen/` holds the real Python source of the ten frozen firmware modules that the PyPI stubs lack, namely `ezwifi`, `lsm6ds3`, `presto`, `psram`, `qwstpad`, `touch`, `umqtt.simple`, `urllib.urequest`, `sdcard`, and `datetime`. The firmware's `boot.py` is left out, because importing it reconfigures the C++ allocator.

`drivers/` holds `DFRobot_AS3935_Lib.py`, `ds3231_gen.py`, `lsm6dsox.py`, and the `micropython_lis3mdl` package. `host/release.py` puts them and their licences in the `lib/` of every release, so this code runs on the Presto. It also runs on a computer, because `../tests/run_tests.py` puts the folder on the Unix port's path, so the logic tests exercise these drivers against the fake bus. Its `LICENSE.*` files are the four upstream licence texts.

`frozen/` also holds `LICENSE.pimoroni-presto` and `LICENSE.micropython-lib`, the upstream licence texts that the MIT terms require every copy to carry. `just vendor-frozen` fetches them with the modules. pimoroni-pico-stubs has no licence file, only the MIT declaration in its `pyproject.toml`, so `pimoroni/` has no licence text to carry.

## The 2024 Pimoroni stub audit

Pimoroni last published `pimoroni-pico-stubs` in March 2024, for MicroPython 1.21 on the RP2040. For each Pimoroni C module, the audit compared the names in that stub with the names the Presto firmware exposes, at module level and on each class, as `stubs/device` records them. Only exact matches went into `pimoroni/`. Those 23 modules are listed in `pimoroni_stub_modules` in the `justfile`.

These modules differ from the firmware, so they use the generated names-only stubs instead.

| Module                               | Difference                                                                                                                  |
| ------------------------------------ | --------------------------------------------------------------------------------------------------------------------------- |
| `breakout_scd41`                     | The firmware replaced the module-level functions with the `BreakoutSCD41` class.                                            |
| `picographics`                       | The 2024 stub lacks `DISPLAY_PRESTO`, `DISPLAY_PRESTO_FULL_RES`, `get_buffer_size`, and four `PicoGraphics` methods.        |
| `picovector`                         | The API changed. `Transform`, alignment constants, and many methods are new, and `Rectangle` and `RegularPolygon` are gone. |
| `pimoroni_i2c`                       | `PimoroniI2C` has gained the full `machine.I2C` method set.                                                                 |
| `breakout_bh1745`, `breakout_bme280` | The constants lost their chip-name prefix.                                                                                  |
| `breakout_ioexpander`                | `get_mode` is gone.                                                                                                         |
| `breakout_paa5100`                   | The class gained 13 methods and constants.                                                                                  |
| `plasma`                             | `APA102` and `WS2812` gained `is_busy` and `set_blocking`.                                                                  |
| `pngdec`                             | `PNG_PEN` is new.                                                                                                           |

`_presto`, `breakout_as7343`, `breakout_bme69x`, `ulab`, and `version` have no 2024 stub at all.

A name match is the strongest check available without the C++ source, and it cannot prove that the signatures still match. [Update the firmware](https://github.com/synmux/miasma/wiki/The-Presto#update-the-firmware), on the wiki, explains how to repeat the audit.

## `no-host-packages/`

`pyproject.toml` sets `venvPath = "stubs"` and `venv = "no-host-packages"`. basedpyright then searches this empty `lib/site-packages` for installed packages and never asks the host's Python interpreter for its search paths. Without it, CPython's standard library and the tooling in `.venv` resolve as if they existed on the Presto. `../tests/typecheck_environment.py` fails if that leak returns.
