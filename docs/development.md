# Development

How to work on Miasma: the two package managers, the recipes that reach the Presto, the quality checks, and the editor setup.

## Package managers

The project has two Python environments, so it uses two package managers. Host tooling and the scripts in `host/` run on your computer under CPython, and `uv` manages them. `pyproject.toml` declares the tools and `uv.lock` pins them. Device libraries run on the Presto under MicroPython, and MicroPython's own installer, `mip`, puts them on the device with `just mip <package>`.

Two MicroPython-specific project managers exist, and neither beats `uv` here. [micropy-cli](https://github.com/BradenM/micropy-cli) has had no release since August 2023. [mpstubs](https://micropython-stubs.readthedocs.io/en/main/12_mpstubs.html), from the maintainer of the MicroPython stubs, first reached PyPI in December 2026. On 2026-12-10, when this section was written, that fell inside the 7-day `exclude-newer` cooldown in the global `uv` config, so `uvx mpstubs` refused to resolve it. The Pyright configuration in `pyproject.toml` follows the mpstubs template, so the project loses nothing.

| Tool                                                                                             | Version | Purpose                                                                                        |
| ------------------------------------------------------------------------------------------------ | ------- | ---------------------------------------------------------------------------------------------- |
| [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html)                       | 1.29    | Opens the Presto's interactive prompt (the REPL), copies files, mounts folders, and runs `mip` |
| [mpy-cross](https://pypi.org/project/mpy-cross/)                                                 | 1.29    | Compiles sources with MicroPython's own compiler, to catch syntax it rejects                   |
| [basedpyright](https://docs.basedpyright.com/)                                                   | 1.40    | Type checker and language server                                                               |
| [ruff](https://docs.astral.sh/ruff/)                                                             | 0.17    | Linter and formatter                                                                           |
| [colour-science](https://www.colour-science.org/)                                                | 0.4     | CIE observers, illuminants and colour temperature for the light tools in `frontend/tools/`     |
| [numpy](https://numpy.org/)                                                                      | 2.5     | Arrays and least squares for the same light tools                                              |
| [micropython-rp2-rpi_pico2_w-stubs](https://pypi.org/project/micropython-rp2-rpi_pico2_w-stubs/) | 1.29    | Type stubs for MicroPython 1.29 on an RP2350 with a CYW43 radio                                |

`mpremote` and `mpy-cross` stay on the firmware's minor version, MicroPython 1.29. The Pico 2 W board stubs are the closest published match for the Presto, which uses the same RP2350 microcontroller and the same CYW43 wireless chip. colour-science and numpy serve only the host tools that fit and check the AS7343's colour matrices; nothing on the Presto uses them.

`[tool.uv]` in `pyproject.toml` sets `exclude-newer = "7 days"`, as syn's global `uv` config does, so a package published in the past week does not resolve. Do not override that cooldown. Setting it in the project as well carries the window to Dependabot's `uv`, which never sees syn's global config, so its updates resolve inside the same window. syn's global config also exempts `basic-memory` from the cooldown, and `uv lock` writes that exemption into `uv.lock` as an `[options.exclude-newer-package]` table. Dependabot runs `uv` without the exemption, so each Dependabot pull request drops the table, and syn's next `uv lock` adds it back. The `--frozen` recipes in the `justfile` ignore the difference.

`.github/dependabot.yml` updates the GitHub Actions and the `uv` packages, each after a 7-day cooldown. It has no `pip` entry, because the `pip` updater edits `pyproject.toml` and leaves `uv.lock` stale.

## Device workflow

| Recipe                     | Effect                                                                                                     | Writes to flash? |
| -------------------------- | ---------------------------------------------------------------------------------------------------------- | ---------------- |
| `just devices`             | Lists the serial ports mpremote can see                                                                    | no               |
| `just repl`                | Opens a REPL; leave it with Ctrl-] or Ctrl-x                                                               | no               |
| `just ls [path]`           | Shows the device file system as a tree                                                                     | no               |
| `just run [script]`        | Mounts `src/` at `/remote` and runs `src/main.py`, or another script                                       | no               |
| `just set-clock`           | Sets the DS3231 to this computer's clock, in UTC, checks it, then resets the device                        | no               |
| `just screenshot [output]` | Saves a PNG of the display in `screenshots/`, then resets the device, which counts one more boot           | no               |
| `just backup`              | Copies the whole device file system, then compresses it with zstd and encrypts it with age into `backups/` | no               |
| `just deploy`              | Copies `src/` to the device root, then resets the device, without asking first                             | **yes**          |
| `just cycle`               | Runs `just backup`, then `just deploy`                                                                     | **yes**          |
| `just reset`               | Hard-resets the device, which runs `boot.py` then `main.py`                                                | no               |
| `just restarts`            | Prints the boot count in `/RESTARTS.txt`, then resets the device, which counts one more boot               | no               |
| `just zero-restarts`       | Sets the boot count in `/RESTARTS.txt` to 0, then resets the device, which leaves the count at 0           | **yes**          |
| `just soak`                | Backs up, deploys, clears the boot count, then logs a soak test until Ctrl-C                               | **yes**          |
| `just logger [--hours N]`  | Copies the serial console, with timestamps, to `logs/<start time>.log` until Ctrl-C or for N hours         | no               |
| `just mip <package>`       | Installs a micropython-lib or GitHub package into `/lib`                                                   | **yes**          |

The last column shows what the recipe itself writes. Every reset also boots `main.py` from flash, which writes the new boot count to `/RESTARTS.txt`. While Miasma runs, it writes the history to the microSD card every 15 minutes, and nothing to the flash, as [Storage and the flash](storage.md#storage-and-the-flash) describes. Under `just run` the boot count is not written either.

Every recipe that runs code on the Presto stops Miasma first. `just deploy`, `just cycle`, `just set-clock`, `just screenshot`, `just restarts`, and `just zero-restarts` reset the Presto at the end, so Miasma starts again. After `just ls`, `just backup`, `just run`, `just mip`, or `just stubs-device`, run `just reset`, or Miasma stays stopped.

`just run` is the normal edit-and-test loop. The Presto reads files from your computer over USB, so it always runs the code in your editor, and the flash never wears.

`just set-clock` sets the DS3231 by hand, from this computer's clock, so check that the computer's clock is right first. It writes UTC to within about 10 ms, then watches the chip tick for four seconds and fails if the clock ended up more than 100 ms out. It writes the clock chip, not the flash, and resets the Presto at the end, even after a failure, so that the application runs again. `host/set_clock.py` explains how it times the write.

`just screenshot` saves a PNG of what the Presto's display shows in `screenshots/`, named for the UTC time, such as `screenshots/20261218T110509Z.png`, or at the path that `just screenshot <path>` gives. It enters mpremote's raw REPL without the soft reset that mpremote usually sends, so it stops Miasma and keeps its heap. `miasma.screenshot` still holds the display, so the recipe prints its draw buffer over serial in base64 and turns it into a PNG on this computer. It then resets the Presto, even after a failure, so Miasma runs again, and that reset counts one more boot in `/RESTARTS.txt`, so take no screenshot during a soak test. It captures the code on the flash, so a Presto that runs a deploy without `miasma.screenshot` fails with `ImportError`. A screenshot of the engineering screen's network tab shows the network's name, so `.gitignore` keeps `screenshots/` out of the repository.

`host/screenshot.py` holds `capture(transport)`, `parse_dump(output)`, `rgb565_to_rgb888(pixels)`, `encode_png(width, height, rgb)`, `default_output_path(now)`, and its own `ScreenshotError`. `capture()` must call `enter_raw_repl(soft_reset=False)`, because a soft reset frees the display, and `CaptureTest` in `host/test_screenshot.py` checks that. The script writes the PNG with the standard library, so it needs no new package.

`just logger` copies the Presto's serial console to `logs/<start time>.log`, such as `logs/20261215T002921.log`, and puts the date and time, to the millisecond, at the start of each line. It shows each line in the terminal too. It runs until Ctrl-C, or for a set time with `just logger --hours 10`. It reads the port and never sends a byte, so Miasma keeps running. `.gitignore` keeps `logs/` out of the repository.

Use it to watch a soak test, a long unattended run that looks for crashes and resets. A crash does not reboot the Presto. Miasma prints a traceback and stops, so the screen freezes, and only the console shows why. The boot stage in [Over-the-air updates](ota.md#over-the-air-updates) turns a crash into a reboot, once it is built.

`just soak` prepares that test in one command. It runs `just backup`, `just deploy`, and `just zero-restarts` in that order, then starts `just logger`. The backup runs before either flash write, the deploy leaves the current `src/` running from flash, and the boot-count reset makes the first unattended run start at 0. The logger then runs until Ctrl-C. Because the recipe deploys code and erases the previous boot-count evidence, run it only when ready to start a fresh soak test.

A reboot, such as one after a brownout, a dip in the supply voltage, makes the Presto's USB port disappear for a moment. The log shows `PORT LOST`, then `PORT OPEN` when the port returns, then the new boot's count and its sensor check. Miasma's own stamp starts again from zero there, as [Serial console](application.md#serial-console) describes. On 2026-12-15 a reset during a trial run showed that sequence, with `PORT OPEN` about a second after `PORT LOST`. The logger tries the port once a second, so the gap is never much shorter than that. If the port is missing when the logger starts, it writes one `WAITING for the Presto` line and tries again every second. If another program holds the port when the logger tries it, it writes one `PORT HELD by another program` line instead, after `PORT LOST` too. The logger tries only once a second, so a recipe that takes the port while the Presto reboots and lets it go before the next try, as `just reset` can, leaves no line. The log has gaps while this computer sleeps, and the boot count in `/RESTARTS.txt` still counts any reboot during them.

A Presto that hangs can stop in the middle of a line, because MicroPython sends a line's text and its ending separately. When the Presto then sends nothing for a second, the logger writes the text it holds as a line that ends with `[line unfinished: the Presto then sent nothing for a second]`.

The logger locks the port, as mpremote does, so while the logger runs, every recipe that talks to the Presto fails to connect instead of stopping Miasma. Stop the logger before any such recipe. The lock is advisory, so a program that opens the port without one, such as `screen`, still gets in. It lasts only while the port is open, so a recipe started while the Presto reboots can still connect. Before the logger took the lock, a reset through mpremote got through during the trial above, and the REPL's reply to it never reached the log.

`open_presto_port()` in `host/serial_logger.py` takes the lock, and `PortLockTest` in `host/test_serial_logger.py` checks it against mpremote's own transport on a pseudo-terminal. syn runs the logger outside Claude Code.

`just deploy` makes the Presto run Miasma at boot. It replaces the device's `main.py`. The development Presto already boots Miasma from an earlier deploy, so a deploy there updates it. **Run `just backup` first.** mpremote compares SHA-256 hashes and skips unchanged files, so a repeat deploy writes only what changed. Deploy copies `src/secrets.py` when it exists and never copies the template. mpremote never deletes, so a file that leaves `src/` stays on the Presto, unused. The development Presto still holds `images/bg.png` and `miasma/live_readout_screen.py`, which the pages replaced.

`just cycle` runs that backup before the deploy. Use it for the normal deploy workflow so the backup cannot be forgotten.

`just backup` encrypts each archive to the single age recipient that the `justfile` names, so an archive holds no plaintext secrets, including `secrets.py`, and the repository tracks it. Only the holder of the matching age identity can decrypt it. A `just backup` that fails can leave `backups/miasma-<time>/`, a `.tar`, or a `.tar.zst` behind, unencrypted and with `secrets.py` inside. `.gitignore` ignores everything in `backups/` except `.tar.zst.age` files, so `git add` leaves them out, but they stay on disk in plain text, so delete them.

mpremote picks the first USB serial device that it can open. To choose another, set `PRESTO_PORT`, for example `PRESTO_PORT=/dev/cu.usbmodem211201 just repl`.

mpremote opens the serial port exclusively, as `just logger` and the MicroPico extension in Visual Studio Code do. All three take the same advisory `flock()` lock, which MicroPico 4.6.2's serial library takes by default. Only one of them can talk to the Presto at a time, so stop the logger and disconnect MicroPico before you run a recipe. With `PRESTO_PORT` unset, mpremote skips a port that another program holds and takes the next USB serial device. With only the Presto connected, it reports `no device found`. With a second device connected, a recipe reaches that device instead.

### Secrets

Miasma reads `WIFI_SSID` and `WIFI_PASSWORD` from a `secrets` module, as the firmware's `ezwifi` module does, and joins that network, as [Network](network.md#network) describes. It reads `MQTT_USERNAME` and `MQTT_PASSWORD` from the same module, for a broker whose config file sets `mqtt.auth.enabled`. Copy `src/secrets.example.py` to `src/secrets.py` and fill it in. Git ignores the copy. `just run` serves it to the Presto from your disk, and `just deploy` copies it to flash.

The design in [Over-the-air updates](ota.md#over-the-air-updates) adds the update address and the update key to this file. No release contains the file, so no update can change it.

## Quality checks

`just check` runs every check, and it must pass before each commit. `just fix` applies ruff's autofixes and formatting.

| Recipe           | What it checks                                                                                                                                                                                          |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just lint`      | `ruff check` and `ruff format --check`. ruff also bans module-level imports of `typing`, `abc`, `enum`, `types`, `typing_extensions`, and `__future__`, which the stubs include and the firmware lacks. |
| `just typecheck` | basedpyright, against the MicroPython and Presto stubs, then `host/` against CPython                                                                                                                    |
| `just compile`   | Every device-side file compiles with `mpy-cross` 1.29, the compiler the firmware uses                                                                                                                   |
| `just test`      | The logic tests in `tests/test_*.py` pass on the MicroPython 1.29 Unix port                                                                                                                             |
| `just test-host` | The tests for `host/` pass under the CPython in `.venv`                                                                                                                                                 |

`just compile` exists because Pyright parses the code as Python 3.9. Syntax that Python 3.9 allows and MicroPython lacks passes the type check and fails the compile. Positional-only parameters, as in `def split(first, /, second)`, are one example.

Device code imports names that only annotations use inside `if TYPE_CHECKING:`, with `TYPE_CHECKING = False` defined first, because the firmware has no `typing` module. Quote every annotation that names such an import, as in `value: "Optional[int]"`. ruff's TC004 rule follows CPython, which evaluates annotations, and rejects the unquoted form. Quote unions such as `"int | None"` too, because basedpyright checks the code as Python 3.9. Use `micropython.const()` for integer constants. MicroPython has no `contextlib`, so write `try`/`except`/`pass` where CPython code uses `contextlib.suppress`.

ruff treats `const` and `micropython` as builtins, along with `ptr`, `ptr8`, `ptr16`, `ptr32`, and `uint`, the types of MicroPython's Viper code emitter, which compiles a decorated function to native machine code.

The logic tests run on the MicroPython 1.29 Unix port, the Presto's interpreter built for the host. `tests/run_tests.py` puts four folders on `sys.path`, in this order: `tests/fakes`, where stand-ins shadow firmware modules such as `machine`, then `src`, then `stubs/drivers`, so the tests run the real third-party drivers, and then `tests`.

`tests/fake_i2c.py` models the bus, the PCA9548, and each board at register level, so every wrapper runs against the bus it expects. `tests/fakes/time.py` replaces `time` with a clock that moves only when code sleeps or a test calls `fake_clock.advance()`, so a 5 s measurement takes no time. It counts microseconds, and `fake_clock.with_sleep_ms_returning_early()` runs a test while `sleep_ms()` returns as early as it can on the Presto. `tests/missing_module.py` hides a driver module or package, to test `DriverMissingError`. While it runs, MicroPython imports only built-in modules and ignores even those already in `sys.modules`, so build only the sensor whose driver it hides.

Network code runs on the Unix port against `tests/fake_wlan.py`, `tests/fake_http_server.py` and `tests/fake_connection.py`, whose `FakeConnection` enforces the rule that a TLS write that would block must offer the same bytes again when it is built with `tls=True`. Build one that way for anything that writes over TLS from a buffer that changes. `tests/test_connection.py` also uses real sockets on 127.0.0.1, which `tests/real_time.py` steps by waiting real time between steps, because the fake clock does not let the kernel finish a connection or deliver a datagram, and a test that only steps fails now and then. The Unix port has the Presto's Mbed TLS 3.6.6, so a certificate bundle that loads there loads on the device.

A test proves the logic and the driver calls, not the hardware. Hardware tests need the device, through `just run`.

Before a commit that changes what Miasma does through `src/`, the change gets one more check. It asks whether any part of the change belongs under a new key in the config file, and whether an administrator needs a new MQTT command to run any part of it. The answer, usually "neither", goes in the commit body with its reasons. A key or command that the check adds gets a commit of its own, so that it reverts alone. Neither may become a way around a decision that is syn's, such as the AS3935's settings, the bus speed, or the verdict numbers in the code. `AGENTS.md` holds the full procedure that agents follow.

`host/` holds the scripts that run on this computer instead of the Presto. `host/presto_port.py` holds `AUTO_PORT`, `BAUD_RATE`, the `Port` protocol, `PortNotFoundError`, `choose_port(requested, ports)`, and `list_ports()`, which every host script that opens the port uses. They pick the first USB serial device, unless `--port` names one. `mpremote connect auto` tries the ports in the same order, but skips one that another program holds, and these scripts do not: `just set-clock` and `just screenshot` fail on the held port, and `just logger` waits for it. `host/pyrightconfig.json` checks them against the CPython and the packages in `.venv`, and their tests use the standard library's `unittest`, so they need nothing beyond `just setup`. ruff lets them import `typing`, because CPython has it.

## Type checking and editor setup

### How imports resolve

Code in `src/` runs on MicroPython, so the editor must judge it against MicroPython's library, not CPython's. basedpyright resolves imports from five sources, and the first match wins.

1. `typings/` holds the PyPI stubs for MicroPython 1.29 on the RP2350, covering `machine`, `rp2`, `network`, `time`, and the rest of the core. `stubPath` gives these priority over everything. `typeshedPath` swaps CPython's standard library stubs for MicroPython's, so `time.ticks_ms()` resolves and `time.perf_counter()` is an error.
2. `stubs/frozen/` holds the real source of ten of the frozen modules, the ones that the PyPI stubs lack, taken from the exact commits used to build the firmware. Go to definition opens the code the Presto runs. The PyPI stubs in `typings/` cover others, such as `aioble`, `requests`, and `ntptime`.
3. `stubs/pimoroni/` holds 23 modules from Pimoroni's [pimoroni-pico-stubs](https://github.com/pimoroni/pimoroni-pico-stubs), with real signatures.
4. `stubs/device/` holds names-only stubs for every Pimoroni C module, generated from the Presto by `just stubs-device`. They give completion and catch misspelt names, but every signature is `(*args, **kwargs) -> Any`.
5. `stubs/drivers/` holds the real source of the third-party sensor drivers that `just mip` installs, at the commits pinned in the `justfile`. `just vendor-drivers` refreshes it. The logic tests run these drivers against the fake bus.

`extraPaths` also starts with `src`, so the logic tests in `tests/` resolve the `miasma` package the way the Unix port does.

`stubs/no-host-packages/` closes a leak. Without it, the type checker asks the host's Python interpreter for its search paths, and then `import subprocess`, or `import serial` from the dev tools, resolves as if it existed on the Presto. The `venvPath` and `venv` settings point the checker at this empty environment instead.

### The environment self-test

`tests/typecheck_environment.py` imports something from every stub source and must type-check cleanly. It also contains lines that must fail, such as `import subprocess`, each marked with a `# pyright: ignore[...]` comment. `reportUnnecessaryTypeIgnoreComment` is an error, so if a configuration change lets one of those lines pass, `just typecheck` fails. MicroPython never runs this file.

### Editors

basedpyright and ruff read their settings from `pyproject.toml`, so every editor agrees with `just check`. Run `just setup` before you open the project, so that `.venv` and `typings/` exist.

The settings in `pyproject.toml` ignore `host/`, which runs under CPython, so an editor shows no type errors there. `just typecheck` checks it against CPython through `host/pyrightconfig.json`.

#### Visual Studio Code

`.vscode/extensions.json` recommends the basedpyright, Ruff, Python, and MicroPico extensions. The workspace settings switch Pylance off, because Pylance ignores `venvPath` and so resolves CPython-only modules. They also tell basedpyright and Ruff to use the versions in `.venv`.

[MicroPico](https://github.com/paulober/MicroPico) connects to the Presto from the editor, with a REPL terminal, a run button, and file transfer. The committed `.micropico` file activates it, and the workspace settings fit it to this project.

- `micropico.syncFolder` is `src`, so **MicroPico: Upload Project to Board** copies `src/` to the device root, as `just deploy` does. Like deploy, it writes to flash and replaces the device's `main.py`, so run `just backup` first. It skips unchanged files and never deletes files from the device.
- `micropico.pyIgnore` adds `__pycache__` and `secrets.example.py` to MicroPico's defaults, the same entries that `just deploy` skips.
- MicroPico's **Run** command sends only the open file, so its imports resolve against the files already on the device. To test the whole app from `src/`, use `just run`.
- MicroPico connects automatically when it finds the Presto, which has USB ID `2e8a:0005`. To connect only on request, add `"micropico.autoConnect": false` to your user settings.

Never run **MicroPico: Initialize MicroPico Project** in this repository. Its JSON reader rejects the comments in `.vscode/settings.json` and `.vscode/extensions.json`, so the command replaces both files with its own defaults, including `"python.languageServer": "Pylance"`. If that happens, restore them with `git checkout -- .vscode`. MicroPico's own Pico stubs live in your home folder and do not affect this project, because basedpyright reads `pyproject.toml`.

#### Zed

`.zed/settings.json` runs basedpyright and ruff from `.venv`. basedpyright is already Zed's default Python language server.

#### Neovim

nvim-lspconfig's basedpyright configuration runs `basedpyright-langserver` from `PATH`. Start Neovim with `uv run nvim` from the project root, so that `PATH` begins with `.venv/bin` and Neovim runs the pinned copy, and enable the configuration in your Neovim config.

```lua
vim.lsp.enable("basedpyright")
```
