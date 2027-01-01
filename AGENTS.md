# AGENTS.md

Agent rules for Miasma, terse by design; `CLAUDE.md` symlinks here. §"X" = the wiki page or heading X in `docs/` (map below). Code is the truth for names and signatures; the docs hold measurements, history and every public name. "syn's choice" = never change it or build around it unless syn asks in the current conversation.

## Docs

- `docs/` is the GitHub wiki (`synmux/miasma.wiki`) as a git submodule; a fresh checkout needs `git submodule update --init`. AGENTS.md is not kept in step with README.md or the wiki. Every change to AGENTS.md must also land, as prose for humans, in README.md or the wiki page covering the topic. A change to behaviour or an API updates that page too. This file holds rules and pointers only: no catalogues, measurements or history.
- Wiki commits: `just commit` then `just push` do the steps below, but `just commit` takes every change in both repositories: commit by hand unless all of them belong in the commit. By hand: `git -C docs switch master` first (submodule updates leave it detached), commit in `docs/`, then commit the parent with the new `docs` pointer alongside the AGENTS.md or code change it documents. Pushing either repository needs syn's approval; push the wiki first, or the pointer names a commit nobody can fetch. Never rename or delete the wiki's `master`: GitHub serves a wiki only from `master` and has no setting to change it.
- Wiki format: flat, one `docs/<Title-with-hyphens>.md` per page, first word capitalised; GitHub takes the title from the filename (hyphens become spaces), so pages have no H1. Chip names drop their hyphen (`SCD41.md`, `ICP10125.md`). Filenames never contain `\ / : * ? " < > |`. Pages link with `[text](Page-name#anchor)`; `Home.md`, `_Sidebar.md` and `_Footer.md` use `[[text|Page-name]]` (relative links break on Home). Link main-repository files by full `https://github.com/synmux/miasma/blob/main/<path>` URLs. A new page goes in `_Sidebar.md` and `Home.md`. Run prettier on changed pages.
- GitHub wiki facts (§"Editing the wiki"): public like the repository, so no secrets, location or network name. Only `master` is served. Pages render as GitHub Markdown, Mermaid and math included; MediaWiki extras `---` and `&delta;` work; no transclusion, definition lists, indentation or table of contents; alerts and footnotes are untried. Wiki links put text first, `[[text|Page#anchor]]`, and stay out of table cells (the `|` splits the cell). Images: PNG, JPEG or GIF, as `[[https://github.com/synmux/miasma/blob/main/<path>|alt=text]]`. `_Sidebar.md` and `_Footer.md` render on every page, below GitHub's own Pages list (15 shown). A web edit commits straight to `master`: pull in `docs/` and commit the pointer. History is at `/wiki/<Page>/_history`. Soft limit 5000 files; search engines do not index it.
- README.md is for humans: overview, quick start, code tour, things to remember, plans. Detail goes in the wiki. README.md and other READMEs that GitHub renders link pages as `https://github.com/synmux/miasma/wiki/<Page>`, never `docs/` paths (GitHub cannot open a file in a submodule); code comments cite `docs/<Page>.md`.
- Map. README.md: Background, Quick start, Licence, §"Data under other licences". Wiki: `Hardware.md` (§"Power", §"PMSA003I sleep mode", §"I2C addresses", §"Microphone and speaker"); `The-Presto.md` (§"Drivers for the bill of materials", §"Update the firmware"); `The-I2C-bus.md` (§"Bus", §"A stuck bus", §"A co-processor that resets the bus", §"Multiplexer"); `Sensor-modules.md` (§"Errors") and a page per chip, `AS3935.md` holding §"Strikes with no storm" and §"Options for a noisy room"; `The-application.md` (§"Serial console", §"Sensor check", §"Live readout"); `Screens-and-navigation.md` (§"Navigation", the engineering screen, screenshots); `Conditions-and-history.md`; `Verdicts.md`; `Storage.md` (the flash, the card log, the boot count); `Network.md` (§"The Wi-Fi test", §"The config file", MQTT, §"Commands"); `Over-the-air-updates.md` (§"Before the Presto leaves", §"Untested", §"Decisions"); `Development.md` (§"Device workflow", checks, stubs, editors); `Project-layout.md`; `Troubleshooting.md`; `Editing-the-wiki.md` (wiki syntax and features); `Deferred-work.md` (open decisions, untested items, tech debt, each with source and status).

## Project

- Ambient conditions monitor for Mog on a Pimoroni Presto (RP2350, 480×480 touchscreen as the only input, Wi-Fi, microSD). All of `src/` runs on the device under MicroPython 1.29, never CPython.
- UI: PicoGraphics (`bitmap6`, `bitmap8` for sentences), pngdec for the splash, the design system in `frontend/`. PicoVector unused. No LVGL: ignore old notes that mention it.
- Miasma must run with any or all sensors, and the PCA9548, missing; a missing sensor never crashes it. The dev Presto has every board, so test missing cases with the fakes in `tests/`.
- In Visual Studio Code, MicroPico may hold the port: run, or ask syn for, `MicroPico: Disconnect`.

## Hardware

- Qw/ST → PCA9548 `0x70` → one board per channel: BME690, ICP-10125, AS7343, SCD-41, PMSA003I, DS3231, LSM6DSOX+LIS3MDL, AS3935. No Qw/ST connector is free; where a new board goes is syn's choice. The channel map lives only in `src/miasma/multiplexer.py`. A board ahead of the mux needs no channel.
- Select a board's channel before building its driver and before every access, one channel at a time; a `Route` does both. The mask survives a soft reset, so set it at start-up.
- Stuck bus (§"A stuck bus"): a board holding SDA or SCL low stops the whole bus. The reset button doesn't clear it (PCA9548 RESET unwired); only unplugging did. The PMSA003I can hold SDA after an `EIO`; the guard's pulses free it. Never try to make the bus stick; never read the PMSA003I faster than the readout does. The hardware cures listed there are syn's choice: build none.
- Bus-reset co-processor (§"A co-processor that resets the bus"): an unbuilt idea. If asked, it reads SDA/SCL as inputs only through ~100 kΩ with pull-downs off, is never an I2C controller or target (so no I2C heartbeat), and pulses RST lines through pull-low-only parts that stay off while it boots.
- Bus speed `BUS_FREQUENCY_HZ` (50 kHz) is syn's choice. Change it only as the sole change between two soak tests; re-measure the PMSA003I; update `MEASURED_AT_BUS_FREQUENCY_HZ`, `READ_OVERHEAD_US` and `READ_US_PER_BYTE` in `tests/fake_pmsa003i.py` (`just test` checks the first) and every figure that names the speed.
- Default addresses on the bill of materials are unique: keep them so and update §"I2C addresses". `I2C.scan()` can't see the AS3935 (`0x01`–`0x03`): probe a register.
- Every RP2350 pin but GPIO 0 (a bare pad) is taken: 40/41 Qw/ST, 43 piezo, 34–39 microSD (SPI0). Add hardware over I2C only. Mic and speaker are unconnected: no I2S code (§"Microphone and speaker").
- Keep the AS3935 away from the Presto and other electronics (disturbers, false strikes); don't investigate why. §"Options for a noisy room" are unchosen: build none. A networked option keeps its key in `secrets.py`. The Presto's location never goes in this public repo.
- Power (§"Power"): USB-C only, no battery. Every Qw/ST board shares the NCP115's 300 mA 3.3 V rail with the RP2350, Wi-Fi and microSD. The PMSA003I (~200 mA; starves first below 3.0 V) and SCD-41 (175 mA per measurement) can exceed it together. Measure before adding a board (amp range; scope for dips). `Presto()` always turns Wi-Fi on; `Presto(ambient_light=True)` lights the LEDs. Nothing drives the PMSA003I's SET pin; the expanders in §"PMSA003I sleep mode" are unchosen: no expander code. It needs 30 s after waking.

## Commands

Run everything through `just` (bash recipes, fine from fish); full table in §"Device workflow".

- `setup`: `.venv` and `typings/`, first in a fresh checkout. `check`: ruff, basedpyright, `mpy-cross`, logic and host tests; must pass before every commit. `fix`: ruff fixes and formatting. `test`: logic tests on the MicroPython 1.29 Unix port. `test-host`: `host/` tests.
- `run [script]`: runs with `src/` mounted at `/remote`; no flash write. `reset`: hard reset, runs `main.py`.
- `set-clock`: DS3231 ← this computer's UTC, checked, then reset; writes the chip, not flash.
- `screenshot [output]`: PNG in `screenshots/`; stops Miasma, then resets (+1 boot).
- `backup`: device files → age-encrypted archive in `backups/`.
- `deploy`: `src/` → flash, replacing `main.py`, then reset; copies `src/secrets.py` if present; never asks. `cycle`: `backup`, then `deploy`.
- `restarts`: print the boot count, then reset (+1 boot). `zero-restarts`: count ← 0 through flash, then reset (that boot doesn't count).
- `soak`: `backup`, `deploy`, `zero-restarts`, then `logger` until Ctrl-C.
- `logger [--hours N]`: serial console → `logs/<start>.log`, timestamped; read-only; locks the port while open.
- `mip <package>`: installs into the device's `/lib` (flash).
- `commit <message> [wiki_message]`: stages every change in `docs/` and the main repository, runs `check` if code changed (fails → nothing committed), commits the wiki on `master`, then the code with the new pointer; refuses `src/secrets.py`, non-`.age` backups, `screenshots/`, `.env` and `.env.*` but `.env.example`. `push`: wiki `master` first, then the current branch, only once the recorded wiki commit is on `master`; needs syn's approval. Both live in `host/commit_and_push.py`.

## Device safety

- Free to run: `just cycle` (it backs up first) and `just screenshot`, except during a soak.
- Needs syn's explicit approval in the current conversation: `just deploy`, `just mip`, `mpremote fs cp` to the device, `mpremote fs rm`, and publishing any release for a Presto to download. The dev Presto holds `secrets.py` and deploy never confirms, so that approval is the only check.
- Only when syn asks in the current conversation: `just set-clock`; `just zero-restarts` (erases brownout evidence; the last device action before a soak); `just soak` (a fresh soak only; once the logger starts, no other device recipe).
- `just backup` before any flash write. Deploy never deletes; never `fs rm` stale files (`images/bg.png`, `miasma/live_readout_screen.py`) unapproved.
- Never print, commit or quote `secrets.py`. Never decrypt a `backups/*.tar.zst.age`. A failed backup can leave plaintext `backups/miasma-<time>/`, `.tar` or `.tar.zst` with secrets: delete them, never force-add. deploy, cycle and soak copy `src/secrets.py` over the device's, so a placeholder there wipes the Presto's Wi-Fi credentials.
- Never import `_boot`, `_boot_fat`, `boot` or `main` on the device (`_boot*` mounts or formats on import).
- After a device session, `just reset`. After any recipe that resets the Presto, wait a few seconds for USB before the next.
- Silent and unreachable even by Ctrl-C or a 1200-baud touch: ask syn to unplug USB-C power, and look for a flash write while the display ran.
- Never commit `screenshots/`: the engineering network and Wi-Fi test tabs show the network name. Screenshot those tabs only from placeholder sources.
- mpremote takes the first free USB serial device and skips held ones; set `PRESTO_PORT` when several are connected. `failed to access`, or `no device found` with the Presto plugged in, means a held port (usually syn's `just logger` or MicroPico), unless a reset just happened. Ask syn to stop the holder; never stop the logger, the editor or their processes yourself.

## Device code

- App code lives in `src/miasma/`; `src/main.py` stays thin. Not `src/lib/` (off `sys.path` under `just run`).
- **Never write to the flash once `presto.Presto()` exists.** Firmware v2.0.0 has a bug (pimoroni/presto issue 121; fix in PR 122, unreleased) that deadlocks such a write until a power cycle. The rule stays until a release has the fix and a test on the Presto shows that it works. Safe: `count_boot()` before `Presto()`, and mpremote's writes (its soft reset stops core 1). Persist at run time only under `/sd`, through `miasma.storage.replace_file_text()` (the card log also uses `append_file_text()`, `make_directory()`). `run()` calls `forbid_flash_writes()` before `Presto()`; never call `allow_flash_writes()` outside tests, never write the flash another way, never add a flash write after `Presto()`. Reproduce such hangs only under `machine.WDT(timeout=8000)`.
- Import only what the firmware has. basedpyright rejects missing stdlib modules; ruff TID253 bans module-level `typing`, `abc`, `enum`, `types`, `typing_extensions` and `__future__`, which the stubs ship and the firmware lacks.
- Type-only imports: `TYPE_CHECKING = False`, import under `if TYPE_CHECKING:`, quote the annotations (`"Optional[int]"`, ruff TC004). Never `from __future__ import annotations`. Quote unions (`"int | None"`; Python 3.9 target; UP037 off).
- No `contextlib`: `try`/`except`/`pass` (SIM105 off). `micropython.const()` for int constants. f-strings work; positional-only `/` doesn't (`just compile` catches it).
- Minimum-duration waits use `time.sleep_us()`: on rp2, `sleep_ms(n)` can return after n−1 ms. Test waits with under 1 ms of slack under `fake_clock.with_sleep_ms_returning_early()`. Poll loops with deadlines may use `sleep_ms()`.
- Open binary files `"rb"`. Never `PNG.open_file()`; decode bytes with `PNG.open_RAM()`, as `draw_centred_png()` does.
- `raise X(...) from None`, with the original error in the message (no chaining on MicroPython).
- Log only through `miasma.console.log()`, never `print()`; take `report=log` where tests read messages. Call `miasma.console.drain()` after `log()` before any call that may never return; `drain()` must sleep with `time.sleep_ms()` to run USB. Only exception: `miasma.screenshot.write_screenshot()` writes to `sys.stdout` after Miasma stops.
- Never call a driver or `route.i2c` on a bus that may be stuck: `breakout_bme69x` and `breakout_scd41` then block forever, beyond Ctrl-C. Every driver call goes inside `open_on_route`/`run_on_route`, whose guard refuses a stuck bus. Pass `untimed=True` for every no-timeout driver call (the guard logs `bus: no-timeout call: ...`, drains and waits 5 ms); never remove that.
- An `OSError` needing errno and a message subclasses `miasma.bus.BusError`. Compare with `errno.ETIMEDOUT` (110 on the Presto, 60 on macOS), never a number.
- Compare `time.ticks_ms()` values with `time.ticks_diff()`, never `<` or `-`. Times since 1970 stay integers (Presto floats have 24 bits).
- Drivers: read §"Drivers for the bill of materials" first. Install third-party ones at the `justfile`'s pinned commit (`github:<path>@<commit>`), MIT-compatible only. No copyleft code ever.
- GPL data only as data in its own folder: ESPHome's AS7343 XYZ table (GPL-3.0-only) is in `src/miasma/data/esphome/`, which holds only its JSON, a REUSE `.license`, the unedited GPL `LICENSE` and a `README.md` saying the root MIT licence doesn't cover it. MIT matrices go in `src/miasma/data/`, never in `esphome/`. Read the JSON at run time; never import, compile or copy its numbers into MIT files, tests or docs, or fit on them; Miasma works without it. Never hand-edit a matrix file: `convert_esphome_xyz.py` and `fit_xyz_matrix.py` in `frontend/tools/` make them. The files' order in `MATRIX_FILES` is syn's choice.
- GitHub must report MIT only: no other licence file at the root or in `LICENSES/`; other licences appear in README.md only under §"Data under other licences". Check with `licensee detect .` (`gem install licensee`).
- Credentials come from `secrets.py` (template `src/secrets.example.py`) through `miasma.credentials`: `WIFI_SSID`, `WIFI_PASSWORD`, `MQTT_USERNAME`, `MQTT_PASSWORD`.

## Tests

- Logic tests are `tests/test_*.py`, run on the MicroPython 1.29 Unix port by `tests/run_tests.py`. Write the test first and watch it fail. Keep logic apart from hardware access.
- Model each chip from its datasheet in `tests/fake_<chip>.py`; fake each firmware driver in `tests/fakes/` from its pimoroni-pico v1.29.0 binding, argument conversions included (`tests/fakes/c_binding.py`). `tests/fake_i2c.py` is the bus and mux at register level; `tests/fake_boards.py` builds everything as wired; `tests/fakes/time.py` moves only on sleeps or `fake_clock.advance()`. `missing_module.call_without_module()` hides a driver by emptying `sys.path`, so build only that driver's sensor inside it.
- Stuck bus: `tests/fake_bus_lines.py` (`BoardStuckSending`, `BoardHoldingData`, `BoardHoldingClock`) with `FakeI2C(lines=...)`. Fake firmware drivers reach boards through `FakeI2C.device_for_firmware_driver()`, which raises `FirmwareDriverHangError` on a stuck bus; give every new fake firmware driver that call. PMSA003I `EIO` with a held wire: `FakePmsa003i(lines=...)` plus `Nack(holder)`. Mux read-back failure: `fake_i2c.CollidingReadBackMultiplexer`.
- Network: `tests/fake_wlan.py` (scripted joins, and scans through `ioctl()` as the radio answers them), `tests/fake_connection.py` (`tls=True` for TLS writes from a changing buffer), `tests/fake_http_server.py`, and real 127.0.0.1 sockets stepped with `tests/real_time.py`. On the Unix port `sendto()` needs a `getaddrinfo()` address, and local datagrams can arrive late. Credential tests use `tests/fake_*secrets.py`, never `src/secrets.py`.
- UI: `tests/test_ui.py` drives `Ui` on `tests/fake_canvas.py`; add a case for each new page, state or gesture. Pixels, the sensor check screen, the engineering screen and `miasma.components` need checking on the Presto: `just screenshot`, or under `just run` print `memoryview(presto.display)` as base64 (480×480 big-endian RGB565, `Presto(full_res=True)`). Only syn can confirm the glass.

## Sensors (§"Sensor modules")

- Bus setup: `i2c, guard = open_guarded_qwst_bus()`, one `Multiplexer(i2c, guard=guard)`, one `Route(i2c, multiplexer, CHANNEL)` per board. The unguarded forms (`open_qwst_bus()`, `Multiplexer(i2c)`, `Route(i2c)`) leave C drivers unprotected: scripts and tests only.
- Wrappers take a `Route` first. Constructors raise `SensorNotFoundError` (or `DriverMissingError`), other methods `SensorReadError`; all are `SensorError`, which the app catches. Import the driver inside the building function. Wrap every driver call and `route.i2c` access in `open_on_route`/`run_on_route`. Use `read_register()`, `write_register()`, `ensure_awake()`, `check_settings()`. Unit conversions are module-level functions. The wrapper enforces the chip's mode rules, raising `SensorReadError` before a forbidden command; test against a fake that accepts every command. Convert arguments for C bindings first (`int()`, `bool()`): a wrong type raises an uncaught TypeError. Bad configuration raises ValueError; bad data from another sensor raises `SensorReadError`.
- `BusGuard.clear()` never makes a START and always calls `reopen_bus()`. Software can't free a held SCL or a never-released SDA. `Multiplexer.select()` must always raise on a timeout, a failure that leaves a wire low, or a stuck bus; treating any of those as a missing mux let a C driver hang. It returns without a channel only when nothing answers (`EIO`, both wires high) or the mask doesn't read back.
- SCD-41: `ready()`/`read()` never wait. Keep `stop_periodic()` and `force_recalibration()` (500 and 400 ms) out of the readout. The constructor reloads saved settings, so resend them after construction and `wake()`.
- ICP-10125 and AS7343: Miasma's own register code. Never the firmware's `breakout_icp10125` (wrong pressure bytes, unsigned calibration, ignores errors) or `breakout_as7343` (no read timeout, swaps ASTEP bytes).
- BME690: pass every argument to the binding's `configure()`, whose defaults differ. Gas resistance falls with reducing gases and rises with oxidising ones; detect excursions both ways and treat rises warily.
- AS7343: every `read()` writes all four settings from `configure()`, so pass all four. Irradiance divides by `PEAK_RESPONSIVITY_COUNTS`, never `TYPICAL_RESPONSIVITY_COUNTS`; changing them means recalibrating `miasma.light.BLUE_SHARE_LIMITS`. A read whose AVALID never rises takes ~1150 ms and breaks `RUN_BUDGET_MS`.
- AS3935: IRQ unwired, so `poll()` at least every `POLL_INTERVAL_MS`. Call only the driver's `singRegRead`, `singRegWrite` and `writeByte`, and check every write; never `powerUp()`, `getStrikeEnergyRaw()` or its setters. Its minimum strikes, spike rejection, watchdog threshold and 96 pF tuning are syn's choice.
- DS3231: never the driver's `set_time()` (one register at a time); ours writes all seven at once. Call `save_system_clock()` only after NTP or another source set the clock. Keep it on UTC. While `ClockSave` holds a request, the row saves instead of restoring, so the DS3231 never overwrites network time. A write on a chip tick leaves the clock 1 s ahead (`host/set_clock.py` writes twice).
- LSM6DSOX and LIS3MDL: call only each driver's constructor (their other methods are wrong). LIS3MDL multibyte transfers set bit 7 of the register address.
- PMSA003I: never write to it; read exactly `FRAME_LENGTH` bytes. Retry, each attempt in its own `run_on_route()`, only a torn frame or `EIO`, never a timeout, stuck bus or mux failure; three attempts must fit `RUN_BUDGET_MS`. Log each failed attempt unless it repeats the last one; keep frame bytes and counts out of raised messages.

## Application (§"The application")

- Boot: `src/main.py` → `count_boot()` → `miasma.app.run(boot_count=...)`. `count_boot()` writes only from `/`, by `/RESTARTS.txt.new` and a rename, and never raises. Keep the reset word's writer in `miasma.restarts` and never copy the word into the `justfile`. An unchanged count doesn't rule out a shallow dip.
- `run()` adds the console sinks before its first line, calls `mount_sd_card()` and `forbid_flash_writes()` before `Presto(full_res=True, ambient_light=True)`, then `miasma.screenshot.remember(presto)` at once; keep that order. Under `just run`, nothing writes to `/remote`.
- Never import `presto` or `pngdec` in `miasma.screen`, `live_readout`, `ui`, `pages`, `views`, `navigation`, `touch_gestures`, `layout`, `verdicts`, `conditions`, `history`, `monitor`, `local_time`, `twilight` or `screenshot`.
- Touch: keep `RELEASE_SETTLE_MS` above the FT6236 driver's ~420 ms back-off. After 10 failed reads the driver raises OSError from `touch_poll()`, `update()` and `partial_update()`, which stops Miasma. After a touch ends a screen, call `wait_for_touch_release()` before other input handling.
- Sensor check: `run()` never raises `SensorError`. Its test operation must be short and change nothing the sensor measures next: no measurement, current burst or consumed event (no SCD-41 measurement, no AS3935 `poll()`).
- A new sensor gets a `SENSOR_NAME`, a check in `sensor_checks()` and a row in `live_readout_rows()` (channel order), with a read interval the driver and datasheet justify, documented in §"Live readout".
- Loop budget: a row's run does one blocking operation at most, and the AS3935 row runs first. Every run and every idle-hook call fits `RUN_BUDGET_MS` (350 ms = AS3935 `POLL_INTERVAL_MS` 600 less its 250 ms interval); only wrapper builds may exceed it. The screen works in `idle()`, the network in `background()`. One `idle()` call does one slow job at most: a full page draw, one card write through `Monitor.tick()` (save before flush), or a refresh; the rest wait for the next call. Measure on the Presto before adding work to a page or tab.
- The light's colour is worked out only in `Conditions.note_as7343()`, once a reading, because the temperature search is slow, from the mean chromaticity of the last `LIGHT_AVERAGE_MS` (30 s, syn's choice); everything else reads `latest_light_colour()`. Nothing in `miasma.light_matrix` that runs on a reading may raise. The matrix's name shows only on the engineering screen (syn's choice).
- Rows announce a failure once while outcome and message stay the same, so keep changing values out of error messages.
- Memory: never `gc.disable()` (a full heap then raises `MemoryError`). Only `CollectionSchedule` calls `gc.mem_free()`/`gc.mem_alloc()` (each walks the heap, ~140 ms); never the heartbeat, `tab_lines()` or other loop code. Measure on the Presto before changing the collection window or interval, and keep the window ≥100 ms short of the AS3935's 250 ms.
- Formatters and the telemetry document never touch the bus. Disturbers appear only as a heartbeat count, never as log lines (syn's choice). The PMSA003I's 10 s interval and the SCD-41's `start_periodic()` stay unless a soak test says otherwise.
- Readout text is ASCII (`C`, `uT`, `ug/m3`); `°` works in bitmap6 at scale 2, `µ` draws blank.
- Pages: a region's `key` changes exactly when its pixels would; tappable regions list `targets`; views compare equal only when they draw the same pixels. Every rectangle lives in `miasma.layout`. No status in Home's header.
- Navigation and its timings are syn's choice (§"Navigation"): don't change them unasked. Keep `panel_read=False` for polls during the FT6236's `_i2c_skip`, and keep `CONTACT_SETTLE_MS` under 400 ms, or rapid taps stop counting. syn has confirmed touch on the glass on the pages and the engineering screen; after a change to the gestures or their timings, only syn can confirm it again.
- Draw only with pens from `Pens(display, theme)`, never RGB literals, except `miasma.light`'s measured colour and `SPLASH_BACKGROUND_RGB`. Never `ink-faint` on `surface-tile`. Solid colours only. Never hand-edit the generated `miasma/theme.py` and `miasma/draw.py`; change `frontend/tools/` and rebuild ("Rebuilding" in `frontend/README.md`). Components decide nothing.
- `miasma.engineering_views` stays free of the display. `tab_lines()` never raises, returns only strings (PicoGraphics raises TypeError otherwise), and never calls `NetworkService.status_text()`. The network name stays on the glass: never log it, nor a whole access point address (its last two bytes at most).
- History: only `HistoryStore` touches `HISTORY_PATH`, on the card, never flash, and only when `run()` enables it. Its load runs inside a row's build, so it must fit `RUN_BUDGET_MS`: build no text for samples that pass their check. Only best-source values enter history, so it never mixes sensors.
- `Monitor.apply_verdict_limits()` never raises: catch `Exception`, keep the old bands, log it. A failed history save is logged and never reaches the loop.
- `miasma.local_time` is pure arithmetic (no `time.gmtime()`). `miasma.twilight` uses a nominal 54 N, 2.5 W: never the real location.
- Console sinks never call `log()`.
- Verdicts (§"Verdicts"): change a verdict number in code only with a source, updating §"Verdicts" in the same commit. That covers every limit, window, margin, floor, cap, advice line and the 20:30/06:00 blue-light window. Never tune a number to make a card look right. The config's `verdicts` boundaries are syn's: never pick one for the live file or as a default. `remote/config.example.json` keeps CO2 and PM2.5 at the code's defaults and holds example numbers for the four readings without any (syn asked for them), each explained in §"Verdicts"; list every reading's levels in the order `fresh`, `fair`, `stale`, `poor`, after its `higher_is_better`. That key sets a reading's direction (humidity has none; `HIGHER_IS_BETTER` holds the defaults; high pressure is bad, syn's choice), and the boundaries must fall when it is true and rise when false, so their order carries it through `VerdictLimits` and `Bands`. `_co2_verdict()` and `_particles_verdict()` each use their limits in three places (`level_for()` twice, `VerdictMemory.settle()`): change all three, always on `_rising()`'s sign and limits. Gas, pressure and humidity round the mean to the tile's decimals, then use `_settled_level()`. A reading turned from its default direction gets no advice. Humidity and pressure each have no level without their own boundaries in the file, and either one's boundaries bring both tiles; pressure's level never decides a card, because only what someone in the room can change may (syn's choice, and the test for any new reading). Pressure boundaries depend on the Presto's height: keep that height out of the repository and the wiki.
- Call `write_screenshot()` only from the raw REPL after Miasma stops. `host/screenshot.py` mirrors its header format: change both together.

## Network (§"Network")

- Never wait for the network in the loop. Operations are generators that yield where they'd wait; `NetworkService.tick()` steps one per tick. From the loop never call `ezwifi.connect()`, `Presto.connect()`, `urllib.urequest`, `requests`, `umqtt.simple`, `ntptime.settime()`, a blocking socket, `socket.getaddrinfo()` on a name (use `miasma.dns`), or `wrap_socket()` with `do_handshake_on_connect=True`. Only TLS handshake steps block (syn accepted ~2 s every 10 minutes). Measure any new kind of step on the Presto first. No `_thread` exists.
- Never call `WLAN.scan()` (it blocks 640 ms to 1.5 s): use `miasma.wifi_scan.NameScan`. `WLAN.ioctl()` hides every error, so check the version in what it returns.
- The radio's trace (`wlan.config(trace=1)`) runs only through `RadioTrace`, only while the Wi-Fi test does. The stream that `os.dupterm()` attaches is console input too and is written from an interrupt: only a `RingIO`, detached on every way out of `run()`. `WifiTest` changes the link's delays only while it runs, never `RETRY_DELAYS_MS`.
- Verify every TLS connection (`web_tls_context()` or `tls_context(pem)`); never `tls.CERT_NONE`. No HTTPS before `clock_ready()`. TLS 1.2 and P-256 only.
- Never pin one root. Never copy certificates from Mozilla's bundle, curl's `cacert.pem` or certifi (MPL): take each from its authority or crt.sh, and add its SHA-256 to `TRUST_ANCHOR_FINGERPRINTS` in the same order. Remove WE1 when syn.horse leaves it, by 2029-02-20. `TrustBundle` fetches curl's bundle at run time (never commit it) and loads it in batches, built-in anchors first.
- MicroPython's `json` accepts `{"a": 1, "b": }`, trailing commas and keys without values, and `true` is an `int`: check every field's presence and type.
- Never log a `secrets.py` value: logs reach a public MQTT broker until the config loads. MQTT credentials go only to a broker whose config sets `mqtt.auth.enabled`, over TLS, never to test.mosquitto.org.
- Nothing in the network may stop the monitor: `tick()` logs any escaping `Exception`, fails the operation and rests; `status_text()` never raises. Never catch `BaseException` (mpremote's Ctrl-C).
- `_apply_config()` never raises (a fault there stops the config ever applying): run each setting through `_without_raising`. `request_config_check()` only sets flags.
- Commands reach `on_message` only from an authenticated broker or with `allow_commands` true (syn's choice); refuse the rest unread. Subscribe on every broker. Never act on a retained command. No other limits or cooldowns unasked.
- lwIP has 8000 bytes for all unacknowledged data, and a full buffer blocks `send()` for up to 10 s. Bound anything that streams, as `MqttSession`'s window does.
- Never use the firmware's `umqtt.simple`. After a TLS write that would block, offer exactly the same bytes until they go. Keep the first reconnect delay above 10 s (a closed socket holds lwIP memory for 10 s). TLS first; plaintext only for a broker that wants no credentials.
- Remote config: keep the GET's ETag, never the HEAD's; no cache-busting query. Don't import `miasma.telemetry` or `miasma.verdicts` into `miasma.remote_config`. Optional keys go on `RemoteConfig`, never `MqttSettings` (a change there ends the session). `RemoteConfig.__eq__` compares every field. Validation rules: §"The config file".
- The default broker (test.mosquitto.org) and NTP independent of the DS3231 are syn's choice.

## Config keys and MQTT commands check

syn asked on 2026-12-18 for this check. Run it on every `src/` change that changes what Miasma does, after `just check` passes and before committing. Docs, tests, `host/`, tooling and behaviour-neutral refactors skip it. Don't weigh the public broker's security: it serves only until the config loads, and commands need an authenticated broker or `allow_commands`.

- Ask whether part of the change belongs under a new config key, and whether an administrator needs a new MQTT command for part of it. "Neither" is a full answer and the usual one; never add either only to show you asked.
- Answer with Fable (a subagent with `model: "fable"`, which any model may call for this) or the reasoning tools (Decision Matrix, Devil's Advocate), or both. Fable's brief must stand alone: the diff, this section, §"The config file" and §"Commands". Without either, answer yourself and say so.
- Put the answer and its reasons in the commit body, "neither" included. Build what was decided as its own commit, tell syn, and don't rerun the check for that build.
- This overrides no other rule. Never route a key or command around syn's choices (AS3935 settings, bus speed, PMSA003I interval, DS3231 time, boot count, command limits, OTA, in-code verdict numbers; only level boundaries are configurable); ask syn instead.
- A key suits a value syn may change on an unreachable Presto, where a wrong value can't hang it or stop the readout. Datasheet values, measurements, timings, budgets and sourced figures never become keys. The file is public: no secrets or location.
- A command suits work an administrator wants done at once on an unreachable Presto.
- New key: optional, with a default that keeps today's behaviour; presence and type checked in `parse_config()`, naming its path; added to `RemoteConfig` and its equality; applied without a restart through `_apply_config()` or `on_config` (or §"The config file" says why not); added to `remote/config.example.json`, §"The config file", `tests/test_remote_config.py` and a new sample in `tests/sample_config.py` (leave `PUBLISHED` and `PUBLISHED_WITH_AUTH` alone). Never publish the live file: tell syn the key and value.
- New command: an action in the `CommandHandler` that `run()` builds, checking every field it reads. It runs in `tick()`: no flash writes, no secrets in logs, within `RUN_BUDGET_MS` unless it resets; waiting work becomes due work. `handle()` doesn't catch, so catch expected failures and log each outcome. Test it in `tests/test_commands.py`; update §"Commands".

## Over-the-air updates (§"Over-the-air updates")

Nothing is built, and building isn't approved. Write no update code, boot stage, release recipe, bucket or server until syn asks in the current conversation. The wiki page is the design; `OTA.md` is its short version, so change both together. §"Decisions" lists what syn has settled (R2 hosting, a second Presto that tests every release first, the key in the encrypted backups) and what is still syn's. When building:

- Follow §"Before the Presto leaves" for the order. Build each release in a `.partial` directory, check every file's SHA-256 after reading it back, then rename once; never touch the running release.
- No update replaces the boot stage (`/main.py`): keep it small, test every path, reset on any release exception except `KeyboardInterrupt`. Only it touches its state file, by write-then-rename, before the display starts.
- One gzip pack per release, carrying Miasma's `LICENSE` and the drivers' `LICENSE.*` files, and one signed manifest per device. The manifest holds a list of packs (one today), each listing every file with its SHA-256; its sequence is the build's Unix time, only rises, and a rejected one never runs. `just release` and `just deploy` both check this computer's clock against a network clock before stamping a sequence. Refuse other firmware, a sequence over a day ahead, and any path that is absolute, contains `..` or names `secrets.py`. Check the HMAC-SHA256 before reading any field. Fetch only through Miasma's verified HTTPS client. The manifest and pack formats freeze once a Presto leaves.
- The update key lives in the device's `secrets.py`, syn's 1Password and the age-encrypted `backups/` (syn's choice), never elsewhere in the repo, a manifest, a log or a test.
- Confirm a trial release only after its own updater reinstalled its own pack, it ran for ten minutes, and its monitor checked a manifest. A release that can't reach the server goes back to the old one.
- Feed the watchdog (≤16,777 ms) through every stretch, start-up included; socket timeouts stay below it. Only the boot stage's Ctrl-C path stops it. No watchdog or update check under `just run`.
- Installs write flash: run them at boot before `Presto()`. A running release never writes flash: it leaves its note in `machine.mem_backup()`, and the boot stage saves it at the next start.
- `check_update` only sets a flag; nothing restarts until a newer manifest passes every check.
- Never use `mip`, Senko (GPL), ugit or any library that replaces running files. No custom MicroPython build for A/B partitions.
- Test on the Unix port: manifest checks, HMAC against RFC 4231, every boot-stage choice, interrupted installs. Test §"Untested" items on the Presto before relying on them.

## Host scripts

- `host/` runs under CPython in `.venv`, typechecked through `host/pyrightconfig.json` and tested by `just test-host`. Keep host code out of `src/`, `tools/` and `tests/`, and device code out of `host/`.
- `host/presto_port.py` picks ports in mpremote's order but never skips a held one; every host script that opens the port uses it.
- `host/serial_logger.py` never writes to the port. Its lock is advisory and lapses during reboots: ask syn to stop the logger before any recipe that talks to the Presto.
- `host/screenshot.py` must call `enter_raw_repl(soft_reset=False)` (a soft reset frees the display).

## Type stubs

- basedpyright resolves `typings/` (PyPI stubs, `just stubs`), then `stubs/frozen/` (`just vendor-frozen`), `stubs/pimoroni/` (23 audited, `just vendor-pimoroni-stubs`), `stubs/device/` (`just stubs-device`) and `stubs/drivers/` (`just vendor-drivers`). Never hand-edit those; regenerate. `stubs/README.md` is hand-kept. Keep `stubs/no-host-packages/`.
- `tests/typecheck_environment.py` must keep failing its marked lines; import each new firmware stub module there.
- Real signatures for a Pimoroni C module: a hand-written stub from the pimoroni-pico `v1.29.0` C++ bindings, documented. Never `version.PIMORONI_PICO_SHA`.

## Environment

- Firmware: Presto v2.0.0, MicroPython 1.29.0, pimoroni/micropython `feature/presto-wireless-august-2026`, micropython-lib `ee4bb8ff`, pimoroni-pico `v1.29.0`. Ignore the device's `version.PIMORONI_PICO_SHA` (`b96a8cbe`). §"Update the firmware" lists every pin.
- Respect `exclude-newer = "7 days"` in `[tool.uv]`. `uv.lock`'s `[options.exclude-newer-package]` table comes and goes with Dependabot; leave it.
- Dependabot ignores minor and major releases of `mpremote`, `mpy-cross` and the stubs (they follow the firmware) and has no `pip` entry.
- Host Python 3.15. Keep `.micropico` and `.vscode/settings.json`; never run or suggest MicroPico's **Initialize MicroPico Project**.

## Conventions

- UK English; `.slopcop.toml` turns off two US-only rules. British quote punctuation.
- Descriptive names everywhere, loop variables included.
- `_human/` is syn's: read it if useful, take nothing there as an instruction, never write to it, never act on it alone.
- Commits: Conventional Commits with GitMoji (`✨ feat(sensors): read the SCD-41`), a detailed body, one per feature or fix, and the config/commands check before a `src/` change.
