# ATLAS — Miasma

Last updated: 2027-01-01

## Where to Look

| I want to...                                           | Open                              | Why                                                                                                                                                                                                     |
| ------------------------------------------------------ | --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Follow start-up from power-on to the first page        | `src/miasma/app.py`               | `run()` builds everything in order: console sinks, card, display, bus, sensors, screens, network, loop                                                                                                  |
| Change which release starts, or what a crash does      | `boot/boot_stage/start.py`        | One start of the Presto; `state.py` beside it holds the rules for trials and rejections. No update can replace either                                                                                   |
| Change how an update is noticed or installed           | `src/miasma/updater.py`           | Installs before the display starts; `update_check.py` notices from the loop, `manifest.py` checks and `installer.py` unpacks                                                                            |
| Change how a release is built, signed or published     | `host/release.py`                 | `just deploy`, `just release` and `just promote`                                                                                                                                                        |
| Understand the main loop and its time budget           | `src/miasma/live_readout.py`      | `run_live_readout()` steps one sensor row, then the screen (`idle`), then the network (`background`)                                                                                                    |
| Add a sensor                                           | `src/miasma/sensors/`             | One wrapper per chip; the channel, start-up check, readout row, best source and fake board live in `multiplexer.py`, `sensor_check.py`, `readout_probes.py`, `conditions.py` and `tests/fake_boards.py` |
| Change how often a sensor is read, or its line of text | `src/miasma/readout_probes.py`    | Every row's interval, formatter and probe, in channel order                                                                                                                                             |
| Change which sensor supplies a quantity                | `src/miasma/conditions.py`        | `SOURCES` ranks the sensors; `STALE_AFTER_MS` retires old values                                                                                                                                        |
| Find out why the I2C bus stuck or a read was refused   | `src/miasma/bus.py`               | `BusGuard` checks both wires before each access and pulses SCL to free them                                                                                                                             |
| See which board is on which mux channel                | `src/miasma/multiplexer.py`       | The only copy of the channel map                                                                                                                                                                        |
| Change a verdict's level, wording or advice            | `src/miasma/verdicts.py`          | Limits, bands, settling and cat moods; sources are on the wiki's Verdicts page                                                                                                                          |
| Change what a page shows                               | `src/miasma/views.py`             | Turns conditions into the plain values that each page draws                                                                                                                                             |
| Change where something is drawn                        | `src/miasma/layout.py`            | Every rectangle on the pages                                                                                                                                                                            |
| Change how a component looks                           | `src/miasma/components.py`        | Hand-written drawing of tiles, cards, charts and the cat                                                                                                                                                |
| Change a colour, spacing or icon                       | `frontend/tools/build_tokens.py`  | Generates `theme.py`; `build_icons.py` beside it generates `draw.py`                                                                                                                                    |
| Change swipes, taps or page order                      | `src/miasma/navigation.py`        | `Navigator` holds the pages and timings; `touch_gestures.py` turns contacts into gestures                                                                                                               |
| Change the hidden engineering screen                   | `src/miasma/engineering_views.py` | The text of each tab; `engineering_screen.py` draws it                                                                                                                                                  |
| Change what is saved to the card                       | `src/miasma/history.py`           | 24-hour history; `card_log.py` writes the console log; both go through `storage.py`; `card_keeper.py` mounts a card again                                                                               |
| Add a key to the remote config file                    | `src/miasma/remote_config.py`     | `parse_config()` checks every field; `network_service.py` and `app.py` apply them                                                                                                                       |
| Add an MQTT command                                    | `src/miasma/commands.py`          | `CommandHandler` dispatches; `run()` in `app.py` supplies the actions                                                                                                                                   |
| Change the telemetry document                          | `src/miasma/telemetry.py`         | Builds the JSON published to MQTT; `device` and `id` in it come from `device_identity.py`                                                                                                               |
| Change how two Prestos are told apart                  | `src/miasma/device_identity.py`   | The identifier, and the name from the config file's `devices`, for messages and commands; `host/presto_port.py` picks the one on USB                                                                    |
| Debug Wi-Fi, NTP, HTTPS or MQTT                        | `src/miasma/network_service.py`   | Schedules every network operation and records its failures                                                                                                                                              |
| Find out why the Presto will not join Wi-Fi            | `src/miasma/wifi_test.py`         | The engineering screen's Wi-Fi test; `wifi_events.py` words the radio's reasons and `wifi_scan.py` listens for the network                                                                              |
| Replace or add a root certificate                      | `src/miasma/trust.py`             | Built-in anchors and their fingerprints; `trust_bundle.py` fetches the larger bundle                                                                                                                    |
| Find a `just` recipe or a pinned firmware commit       | `justfile`                        | Every task, plus the refs for the firmware, stubs and third-party drivers                                                                                                                               |
| Write a test for a stuck, missing or lying board       | `tests/fake_boards.py`            | Builds the whole bus as wired from the `fake_*.py` chips                                                                                                                                                |
| Look up measurements, history or a design reason       | `docs/Home.md`                    | Index of the wiki, a git submodule                                                                                                                                                                      |
| See what is undecided or untested                      | `docs/Deferred-work.md`           | Open decisions, untested items and tech debt, each with a status                                                                                                                                        |
| Understand over-the-air updates                        | `OTA.md`                          | The short version, with the reasons; `docs/Over-the-air-updates.md` has the detail                                                                                                                      |
| Read the co-processor design                           | `COPRO.md`                        | Findings for a bus-resetting sensor co-processor; nothing is built                                                                                                                                      |

## Entry Points

| File                                       | Role                                                     | Starts                                                                             |
| ------------------------------------------ | -------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `boot/main.py`                             | Device boot, as `/main.py`                               | `boot_stage.start.boot()`, which starts a release through `miasma.start.start()`   |
| `src/main.py`                              | `just run`                                               | `miasma.start.start()`, without the boot stage                                     |
| `src/miasma/start.py`                      | A release                                                | The updater, then the application in parts, then `miasma.app.run()`                |
| `src/miasma/app.py`                        | Application                                              | Card, display, sensor check, monitor, UI, network and the main loop                |
| `src/miasma/live_readout.py`               | Main loop                                                | `run_live_readout()`, which calls `Ui.idle` and `NetworkService.tick` between rows |
| `justfile`                                 | Task runner                                              | Every developer command; `just --list` prints them                                 |
| `tests/run_tests.py`                       | Test runner (`just test`)                                | `tests/test_*.py` on the MicroPython Unix port                                     |
| `host/commit_and_push.py`                  | Host CLI (`just commit`, `just push`)                    | Commits and pushes the wiki, then the main repository                              |
| `host/release.py`                          | Host CLI (`just deploy`, `just release`, `just promote`) | Builds, signs and publishes a release                                              |
| `host/presto_port.py`                      | Host CLI (every recipe that calls mpremote)              | Finds the Presto that `PRESTO_PORT` means, then runs mpremote on it                |
| `host/serial_logger.py`                    | Host CLI (`just logger`)                                 | Read-only serial console capture into `logs/`                                      |
| `host/screenshot.py`                       | Host CLI (`just screenshot`)                             | Stops Miasma, reads the framebuffer, writes a PNG                                  |
| `host/set_clock.py`                        | Host CLI (`just set-clock`)                              | Sets the DS3231 from the computer's UTC                                            |
| `tools/describe_modules.py`                | Device script (`just stubs-device`)                      | Describes firmware modules on the Presto, for `stubs/device/`                      |
| `frontend/tools/build_tokens.py`           | Generator                                                | `tokens.json`, `tokens.css`, `contrast.md` and `src/miasma/theme.py`               |
| `frontend/tools/build_icons.py`            | Generator                                                | Icon SVGs, `icons.json` and `src/miasma/draw.py`                                   |
| `frontend/tools/build_fonts.py`            | Generator                                                | The bitmap fonts as TTF, WOFF2 and `bitmap-fonts.json`                             |
| `frontend/tools/build_bundle.py`           | Generator                                                | `frontend/design-system/components/bundle.js`                                      |
| `.github/workflows/claude.yml`             | GitHub Action                                            | Claude, on a mention                                                               |
| `.github/workflows/claude-code-review.yml` | GitHub Action                                            | Claude's pull request review                                                       |
| `.github/workflows/devskim.yml`            | GitHub Action                                            | DevSkim security scan                                                              |

## Module Map

| Directory                                     | One-line purpose                                             | Key files                                                                                                                                                                                                                                                                                              |
| --------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `./`                                          | Tool configuration, licence and the root documents           | `justfile`, `pyproject.toml`, `uv.lock`, `mise.toml`, `.python-version`, `.slopcop.toml`, `.micropico`, `.env.example`, `.gitignore`, `.gitmodules`, `LICENSE`, `README.md`, `AGENTS.md`, `COPRO.md`                                                                                                   |
| `boot/`                                       | The boot stage, which no update replaces                     | `main.py`, `boot_stage/start.py`, `boot_stage/state.py`, `boot_stage/note.py`, `boot_stage/boot_count.py`                                                                                                                                                                                              |
| `src/`                                        | The application, and what stays out of a release             | `main.py` (for `just run` alone), `secrets.example.py` (the template); a release takes the rest                                                                                                                                                                                                        |
| `src/images/`                                 | Splash image                                                 | `splash.png`                                                                                                                                                                                                                                                                                           |
| `src/miasma/` (application)                   | Start-up, main loop and readout rows                         | `start.py`, `app.py`, `live_readout.py`, `readout_probes.py`, `sensor_check.py`, `heap.py`                                                                                                                                                                                                             |
| `src/miasma/` (bus)                           | Guarded I2C bus and the PCA9548 mux                          | `bus.py`, `multiplexer.py`                                                                                                                                                                                                                                                                             |
| `src/miasma/sensors/`                         | One wrapper per chip and the shared errors                   | `common.py`, `as3935.py`, `as7343.py`, `bme690.py`, `ds3231.py`, `icp10125.py`, `lis3mdl.py`, `lsm6dsox.py`, `pmsa003i.py`, `scd41.py`                                                                                                                                                                 |
| `src/miasma/` (conditions)                    | Best values, history, verdicts and light arithmetic          | `conditions.py`, `history.py`, `monitor.py`, `verdicts.py`, `light.py`, `light_matrix.py`, `data/`, `local_time.py`, `twilight.py`                                                                                                                                                                     |
| `src/miasma/` (screen)                        | Pages, touch, drawing and screenshots                        | `ui.py`, `navigation.py`, `touch_gestures.py`, `pages.py`, `views.py`, `layout.py`, `components.py`, `theme.py`, `draw.py`, `screen.py`, `sensor_check_screen.py`, `engineering_views.py`, `engineering_screen.py`, `screenshot.py`                                                                    |
| `src/miasma/` (storage and console)           | microSD card, flash guard and log sinks                      | `storage.py`, `sd_card.py`, `native_checksum.py`, `card_keeper.py`, `console.py`, `card_log.py`, `log_tail.py`, `log_relay.py`                                                                                                                                                                         |
| `src/miasma/` (updates)                       | Noticing, checking and installing a release                  | `boot_link.py`, `update_check.py`, `updater.py`, `manifest.py`, `installer.py`, `release_report.py`, `update_page.py`                                                                                                                                                                                  |
| `src/miasma/` (network)                       | Wi-Fi, DNS, NTP, HTTPS, config, MQTT, telemetry and commands | `network_service.py`, `wifi.py`, `wifi_test.py`, `wifi_events.py`, `wifi_scan.py`, `dns.py`, `connection.py`, `network_time.py`, `http_client.py`, `trust.py`, `trust_bundle.py`, `remote_config.py`, `mqtt.py`, `mqtt_link.py`, `telemetry.py`, `commands.py`, `device_identity.py`, `credentials.py` |
| `tests/`                                      | Logic tests, chip models and test helpers                    | `run_tests.py`, `fake_boards.py`, `fake_i2c.py`, `fake_bus_lines.py`, `fake_canvas.py`, `fake_wlan.py`, `sample_config.py`, `typecheck_environment.py`                                                                                                                                                 |
| `tests/fakes/`                                | Stand-ins for firmware modules, first on the tests' path     | `time.py`, `machine.py`, `breakout_bme69x.py`, `breakout_scd41.py`, `c_binding.py`, `sdcard.py`                                                                                                                                                                                                        |
| `host/`                                       | CPython scripts for the computer, with their own tests       | `release.py`, `bucket.py`, `network_clock.py`, `presto_reports.py`, `test_fire_drills.py`, `commit_and_push.py`, `presto_port.py`, `serial_logger.py`, `screenshot.py`, `set_clock.py`, `pyrightconfig.json`                                                                                           |
| `tools/`                                      | Scripts that run on the Presto for development               | `describe_modules.py`                                                                                                                                                                                                                                                                                  |
| `frontend/design-system/`                     | Design system: tokens, fonts, icons and HTML components      | `README.md`, `tokens.json`, `tokens.css`, `contrast.md`, `components/`                                                                                                                                                                                                                                 |
| `frontend/tools/`                             | Generators for the design system and two device modules      | `build_tokens.py`, `build_icons.py`, `build_fonts.py`, `build_bundle.py`, `icon_bitmaps.py`, `bundle/miasma.js`                                                                                                                                                                                        |
| `stubs/frozen/`                               | Source of the modules frozen into the firmware               | `presto.py`, `ezwifi.py`, `touch.py`                                                                                                                                                                                                                                                                   |
| `stubs/pimoroni/`                             | Audited stubs for Pimoroni's C modules                       | `breakout_icp10125/`, `pimoroni_bus/`                                                                                                                                                                                                                                                                  |
| `stubs/device/`                               | Stubs generated from the running Presto                      | `picographics.pyi`, `breakout_bme69x.pyi`, `breakout_scd41.pyi`                                                                                                                                                                                                                                        |
| `stubs/drivers/`                              | Third-party drivers, which every release carries             | `DFRobot_AS3935_Lib.py`, `ds3231_gen.py`, `lsm6dsox.py`, `micropython_lis3mdl/`                                                                                                                                                                                                                        |
| `stubs/no-host-packages/`                     | Empty library that hides host packages from the type checker | `lib/`                                                                                                                                                                                                                                                                                                 |
| `docs/`                                       | The GitHub wiki, as a submodule                              | `Home.md`, `Project-layout.md`, `The-application.md`, `Network.md`, `Verdicts.md`, `Troubleshooting.md`                                                                                                                                                                                                |
| `remote/`                                     | Sample of the remote config file                             | `config.example.json`                                                                                                                                                                                                                                                                                  |
| `backups/`                                    | age-encrypted copies of the Presto's files                   | `*.tar.zst.age`                                                                                                                                                                                                                                                                                        |
| `_human/`                                     | syn's own notes                                              | `README.md`                                                                                                                                                                                                                                                                                            |
| `.github/`                                    | Workflows, Dependabot and code owners                        | `workflows/`, `dependabot.yml`, `CODEOWNERS`                                                                                                                                                                                                                                                           |
| `.vscode/`, `.zed/`                           | Editor settings                                              | `.vscode/settings.json`, `.zed/settings.json`                                                                                                                                                                                                                                                          |
| `typings/`, `logs/`, `screenshots/`, `.venv/` | Local output, ignored by git                                 | made by `just setup`, `just logger` and `just screenshot`                                                                                                                                                                                                                                              |

## Key Symbols

(30 most-referenced; heuristic, not AST-exhaustive.)

| Symbol                  | File:line-range                         | Kind     |
| ----------------------- | --------------------------------------- | -------- |
| `run`                   | `src/miasma/app.py:133-287`             | function |
| `run_live_readout`      | `src/miasma/live_readout.py:382-468`    | function |
| `Probe`                 | `src/miasma/live_readout.py:92-135`     | class    |
| `live_readout_rows`     | `src/miasma/readout_probes.py:490-565`  | function |
| `RUN_BUDGET_MS`         | `src/miasma/readout_probes.py:80`       | const    |
| `sensor_checks`         | `src/miasma/sensor_check.py:145-171`    | function |
| `BusGuard`              | `src/miasma/bus.py:135-324`             | class    |
| `open_guarded_qwst_bus` | `src/miasma/bus.py:98-108`              | function |
| `Multiplexer`           | `src/miasma/multiplexer.py:51-158`      | class    |
| `Route`                 | `src/miasma/multiplexer.py:161-207`     | class    |
| `SensorError`           | `src/miasma/sensors/common.py:31-32`    | class    |
| `open_on_route`         | `src/miasma/sensors/common.py:47-70`    | function |
| `run_on_route`          | `src/miasma/sensors/common.py:73-90`    | function |
| `Conditions`            | `src/miasma/conditions.py:88-289`       | class    |
| `SOURCES`               | `src/miasma/conditions.py:49-56`        | const    |
| `History`               | `src/miasma/history.py:212-483`         | class    |
| `Monitor`               | `src/miasma/monitor.py:68-278`          | class    |
| `reading_verdicts`      | `src/miasma/verdicts.py:622-642`        | function |
| `Ui`                    | `src/miasma/ui.py:55-227`               | class    |
| `Navigator`             | `src/miasma/navigation.py:125-259`      | class    |
| `page_regions`          | `src/miasma/pages.py:150-218`           | function |
| `Pens`                  | `src/miasma/theme.py:184-249`           | class    |
| `log`                   | `src/miasma/console.py:63-69`           | function |
| `replace_file_text`     | `src/miasma/storage.py:178-189`         | function |
| `NetworkService`        | `src/miasma/network_service.py:128-575` | class    |
| `open_connection`       | `src/miasma/connection.py:136-182`      | function |
| `parse_config`          | `src/miasma/remote_config.py:246-319`   | function |
| `MqttSession`           | `src/miasma/mqtt.py:225-437`            | class    |
| `tls_context`           | `src/miasma/trust.py:361-368`           | function |
| `CommandHandler`        | `src/miasma/commands.py:79-126`         | class    |

## Integration Points

| System                                             | Config key                                                   | Path                                                                                               |
| -------------------------------------------------- | ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- |
| Qw/ST I2C bus                                      | `QWST_SDA_PIN`, `QWST_SCL_PIN`, `BUS_FREQUENCY_HZ`           | `src/miasma/bus.py`                                                                                |
| PCA9548 mux                                        | `*_CHANNEL`                                                  | `src/miasma/multiplexer.py`                                                                        |
| BME690, SCD-41                                     | firmware modules `breakout_bme69x`, `breakout_scd41`         | `src/miasma/sensors/bme690.py`, `src/miasma/sensors/scd41.py`                                      |
| AS3935, DS3231, LSM6DSOX, LIS3MDL                  | drivers in `stubs/drivers/`, pinned by `*_ref` in `justfile` | `src/miasma/sensors/`, `stubs/drivers/`                                                            |
| ICP-10125, AS7343, PMSA003I                        | none; Miasma's own register code                             | `src/miasma/sensors/icp10125.py`, `src/miasma/sensors/as7343.py`, `src/miasma/sensors/pmsa003i.py` |
| Display and touch                                  | firmware modules `presto`, `pngdec`                          | `src/miasma/app.py`                                                                                |
| microSD card                                       | `SD_*` pins, `SD_MOUNT_POINT`                                | `src/miasma/storage.py`                                                                            |
| History file (card)                                | `HISTORY_PATH`                                               | `src/miasma/history.py`                                                                            |
| Console logs (card)                                | `LOG_DIRECTORY`                                              | `src/miasma/card_log.py`                                                                           |
| Boot count (flash)                                 | `RESTARTS_PATH`                                              | `boot/boot_stage/boot_count.py`                                                                    |
| Releases and boot state (flash)                    | `/factory`, `/releases`, `/state.json`                       | `boot/boot_stage/state.py`, `src/miasma/installer.py`                                              |
| Updates (HTTPS)                                    | `UPDATE_URL`, `UPDATE_KEY` in `src/secrets.py`               | `src/miasma/update_check.py`, `src/miasma/updater.py`                                              |
| R2 bucket for updates                              | `MIASMA_*` in `.env`, from `.env.example`                    | `host/release.py`, `host/bucket.py`                                                                |
| Wi-Fi                                              | `WIFI_SSID`, `WIFI_PASSWORD` in `src/secrets.py`             | `src/miasma/credentials.py`, `src/miasma/wifi.py`                                                  |
| DNS                                                | server from DHCP                                             | `src/miasma/dns.py`                                                                                |
| NTP                                                | `NTP_SERVERS`                                                | `src/miasma/network_time.py`                                                                       |
| Remote config file (HTTPS)                         | `CONFIG_URL`                                                 | `src/miasma/remote_config.py`, sample in `remote/config.example.json`                              |
| Root certificate bundle (HTTPS)                    | `TRUST_BUNDLE_URL`                                           | `src/miasma/trust_bundle.py`, built-in anchors in `src/miasma/trust.py`                            |
| MQTT broker                                        | `mqtt.*` in the config file, else `DEFAULT_MQTT_SETTINGS`    | `src/miasma/mqtt_link.py`, `src/miasma/mqtt.py`                                                    |
| MQTT credentials                                   | `MQTT_USERNAME`, `MQTT_PASSWORD` in `src/secrets.py`         | `src/miasma/credentials.py`                                                                        |
| MQTT out: telemetry and logs                       | `mqtt.topic`                                                 | `src/miasma/telemetry.py`, `src/miasma/log_relay.py`                                               |
| MQTT in: `restart`, `check_config`, `check_update` | `allow_commands`, `devices`                                  | `src/miasma/commands.py`                                                                           |
| USB serial                                         | `PRESTO_PORT`                                                | `justfile`, `host/presto_port.py`                                                                  |
| Encrypted backups                                  | age `recipient` in the `backup` recipe                       | `justfile`                                                                                         |
| GitHub wiki                                        | submodule `docs`                                             | `.gitmodules`                                                                                      |
| GitHub Actions, Dependabot                         | none                                                         | `.github/workflows/`, `.github/dependabot.yml`                                                     |

## Conventions & Gotchas

- `miasma` never imports `boot_stage`, which imports only `miasma.start`. `miasma/boot_link.py` repeats the boot stage's constants, because a later release meets the boot stage of its Presto's first day.
- Before the display starts, `miasma.updater` may write to the flash; after that only the card may be written, and `storage.py` enforces it.
- Eight boards carry nine sensors: the LSM6DSOX and LIS3MDL share `IMU_CHANNEL`. The sensor check has ten rows, because the PCA9548 comes first.
- Every sensor is constructed twice at start-up: once by `sensor_check.py`, once by its row in `readout_probes.py`.
- The clock is restored by the DS3231's readout row (`Ds3231Probe`), not by `app.py`. Until then `Monitor.now_s()` is uptime, and no history is saved.
- `log()` fans out to the card log and the engineering screen's tail, and to MQTT only when Wi-Fi credentials exist.
- `theme.py` and `draw.py` are generated; `light.py` and `components.py` beside them are hand-written.
- `src/miasma/data/` is generated by `frontend/tools/fit_xyz_matrix.py` and `convert_esphome_xyz.py`; its `esphome/` folder is GPL-3.0-only, and the rest is MIT.
- `build_bundle.py` copies constants from `src/miasma/light.py` into `bundle.js`, so the two drift until the bundle is rebuilt.
- `stubs/drivers/` is real driver source that the logic tests execute; the other `stubs/` folders serve only the type checker.
- `tests/fakes/` shadows `time` and `machine` in every logic test, so time there moves only on sleeps or `fake_clock.advance()`.
- `tests/typecheck_environment.py` is type-checked and never run; its marked lines are meant to fail.
- `remote/config.example.json` is a sample, not the live file. `DEFAULT_MQTT_SETTINGS` applies until the live one loads.
- `VERDICT_QUANTITIES` lives in `layout.py`, not `verdicts.py`.
- `LIGHT` is a quantity in `conditions.py` and a page number in `navigation.py`.
- `LABELS` in `verdicts.py` and `views.py` have different keys; `LEVELS` in `verdicts.py` and `components.py` is the same tuple written twice.
- `SCREEN`, `TILE_WIDTH`, `TILE_HEIGHT` and `TOUCH_MIN` exist in both `layout.py` (by hand) and `theme.py` (generated).
- `VERSION` is the app version in `src/miasma/__init__.py`, repeated in `pyproject.toml`; `VERSION` in `network_time.py` is the NTP protocol's.
- `RETRY_DELAYS_MS` is defined separately in `network_time.py`, `remote_config.py`, `trust_bundle.py` and `wifi.py`.
- `NetworkService` holds a `WifiTest`, not the `WifiLink` itself; `EngineeringSources.wifi` is the link.
- `connection.py` imports `dns` inside `shared_addresses()`, because `dns` imports `connection`.
- `trust.py` is mostly PEM text; its functions start near line 360.
- Defined but not used on the device: the `LATTE` theme and `UTC_OFFSET` in `secrets.example.py`.
- `docs/` is empty until `git submodule update --init`, and `.gitmodules` uses an SSH URL.
- `CLAUDE.md` is a symlink to `AGENTS.md`, which holds the rules for agents; this file holds only the map.

<!-- 📌-prefixed lines are manual notes, preserved across atlas updates -->
<!-- atlas-hash:91807c862196 -->
