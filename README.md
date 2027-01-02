# Miasma

Miasma is an ambient conditions monitor for Mog. It runs on a [Pimoroni Presto](https://github.com/pimoroni/presto), and it is written in MicroPython. It also has some features that stay undisclosed at first, to surprise and delight.

## Background

Mog's current barometer is a [Raspberry Pi Zero](https://www.raspberrypi.com/products/raspberry-pi-zero) with a [segment display](https://en.wikipedia.org/wiki/Segment_display) and a pressure sensor, probably a [BMP580](https://cdn-shop.adafruit.com/product-files/6411/BMP580.pdf) or similar, built into a cardboard box.

The Pi stays up all day and writes to its SD card constantly. It has worn out two cards so far, and a broken card takes the whole device down. A full Linux system also gives many more things the chance to go wrong.

The barometer shows too little, too. Its pressure reading is correct but imprecise, and its segment display can show only one number.

## What it does

Miasma reads eight sensor boards and shows the results on the Presto's 480×480 touchscreen. It measures pressure, temperature, humidity, CO2, particulate matter, gas resistance, spectral light, lightning, acceleration, rotation, and the magnetic field, and it keeps the time on a battery-backed clock.

Miasma shows four pages, after a splash screen and a check of every sensor, and a swipe moves between them:

1. Home shows the time, one verdict card for the room, and six tiles of readings.
2. Verdicts judges CO2, PM2.5, gas, and light, each on five levels from `fresh` to `foul`, with advice for the bad ones. Humidity and pressure both join them once the config file gives either one its levels, and the one without levels shows its reading alone. The worst of the levels sets Home's card, except the pressure's, which stays on its own tile.
3. History charts one quantity over the last hour or the last day.
4. Light shows the light's own verdict, its colour temperature, and a chart of the AS7343's 12 bands.

Miasma saves the history and a copy of its log to the microSD card. Over Wi-Fi it sets its clock from a network time server, and every 10 minutes it checks its config file, which sits beside its updates. It publishes telemetry and its log to an MQTT broker, a server that relays messages, and it takes the `restart`, `check_config` and `check_update` commands from that broker.

Three taps on a page's header open the engineering screen, with tabs for the sensors, the network, a Wi-Fi test, MQTT, the system, and the log. The Wi-Fi test joins over and over, and shows the signal and why each join fails.

It keeps running when any sensor is missing, or the I2C multiplexer that connects them all.

## Hardware

The Presto's Qw/ST port connects to a PCA9548 I2C multiplexer, and each sensor board sits on a channel of its own. Every part comes from The Pi Hut.

| Board                            | Measures                                                   |
| -------------------------------- | ---------------------------------------------------------- |
| Pimoroni Presto                  | the RP2350 board, with the touchscreen, Wi-Fi, and microSD |
| Adafruit PCA9548                 | the I2C multiplexer                                        |
| Pimoroni BME690                  | gas, temperature, pressure, and humidity                   |
| Pimoroni ICP-10125               | pressure                                                   |
| Adafruit SCD-41                  | CO2, temperature, and humidity                             |
| Adafruit PMSA003I                | particulate matter                                         |
| Adafruit AS7343                  | spectral light                                             |
| DFRobot Gravity Lightning Sensor | lightning distance and energy (AS3935)                     |
| Adafruit LSM6DSOX + LIS3MDL      | acceleration, rotation, and magnetic field                 |
| Adafruit DS3231                  | the time, on a CR1220 coin cell                            |

The bill of materials also lists an SPH0645LM4H microphone, which is not connected because the Presto has no free pins for it. [Hardware](https://github.com/synmux/miasma/wiki/Hardware) has the full bill of materials, the block diagram, the power budget, and the I2C addresses.

## Quick start

You need [uv](https://docs.astral.sh/uv/), [just](https://just.systems/), the MicroPython 1.29 Unix port for the logic tests (`brew install micropython`), zstd and age for `just backup` (`brew install zstd age`), [prettier](https://prettier.io/) for `just fix`, and a Presto connected over USB-C.

```fish
just setup          # install host tools into .venv, and MicroPython stubs into ./typings
just check          # lint, format check, type check, MicroPython compile check, logic and host tests
just run            # run src/main.py on the Presto without writing to its flash; `just run bench` with two plugged in
```

Run `just` with no arguments to list every recipe. The recipes run under bash, so they behave the same from fish, zsh, or bash.

For Wi-Fi, MQTT and updates, each Presto has a secrets file of its own. Give the Presto a name under `devices` in `config/config.json`, then copy `secrets/secrets.devicename.example.py` to `secrets/secrets.<name>.py`, and fill it in. Git ignores the copy. `just deploy` puts the right file on the Presto that is plugged in, with the sensor drivers, and `just run` uses what the last deploy left there. [Setting up a Presto](https://github.com/synmux/miasma/wiki/Over-the-air-updates#setting-up-a-presto) has the details. With two Prestos plugged in, put the one that you mean after the recipe's name, as in `just run bench`. The names are the ones under `devices`, and a recipe that isn't told stops and lists them. [Two Prestos on one computer](https://github.com/synmux/miasma/wiki/Development#two-prestos-on-one-computer) has the rest.

## Everyday commands

| Recipe                     | What it does                                                                                 | Writes to flash? |
| -------------------------- | -------------------------------------------------------------------------------------------- | ---------------- |
| `just up`                  | Brings your checkout up to date with GitHub, and `docs/` to the newest wiki there            | no               |
| `just check`               | Runs every check. It must pass before each commit.                                           | no               |
| `just run [presto]`        | Runs the code in your editor on the Presto, over USB                                         | no               |
| `just cycle [presto]`      | Backs the Presto up, then deploys the boot stage and `src/` to it, and resets it             | **yes**          |
| `just reset [presto]`      | Resets the Presto, which starts Miasma again                                                 | no               |
| `just logger [presto]`     | Copies the serial console to `logs/`, with timestamps, until Ctrl-C                          | no               |
| `just screenshot [presto]` | Saves a PNG of the display in `screenshots/`, then resets the Presto                         | no               |
| `just soak [presto]`       | Backs up, deploys, clears the boot count, then logs a long unattended soak test              | **yes**          |
| `just release bench`       | Publishes an update and the config file for the bench Presto, which takes them over Wi-Fi    | over the air     |
| `just release mog`         | Offers Mog's Presto the release that the bench one has confirmed, and its config file        | over the air     |
| `just config`              | Gives both Prestos `config/config.json`; `just config bench` or `just config mog` only one   | no               |
| `just commit "<message>"`  | Commits every change in the wiki, then in the code, after `just check` when the code changed | no               |
| `just push`                | Pushes the wiki, then the code                                                               | no               |

`[presto]` is a Presto's name, such as `bench` or `mog`, and you can leave it out when only one is plugged in. A recipe's own argument comes after it, so then write `auto` in its place, as in `just ls auto /sd`. [Development](https://github.com/synmux/miasma/wiki/Development) lists every recipe, and explains the checks and the editor setup.

## How the code fits together

Everything in `boot/` and `src/` runs on the Presto. `boot/` is the boot stage, a small program that no update replaces. It starts a watchdog, counts the boot, and starts one of the releases on the flash. `src/` is what a release holds. `miasma.start` runs the updater first, and then `miasma.app.run()`, which mounts the microSD card, shows the splash screen and the sensor check, and then runs one loop until the power goes off or something restarts the Presto.

That loop is the live readout. It reads each sensor on its own schedule, one short operation at a time. Between reads, the screen handles touches and redraws, and the network takes one small step. Nothing in the loop waits for the network, and nothing writes to the flash.

The `src/miasma/` package falls into seven groups:

- `bus` and `multiplexer` reach each board through a guard that frees a stuck bus, and `sensors/` wraps each chip in a module of its own.
- `live_readout` runs the sensor rows, `readout_probes` says what each row reads and how often, and `heap` schedules garbage collection between reads.
- `conditions` picks which sensor to trust for each quantity, `history` keeps the last hour and day, `monitor` ties them to the clock, and `verdicts` and `twilight` judge the readings.
- `ui`, `navigation`, and `touch_gestures` handle touches, `pages`, `views`, and `layout` decide what each page shows, and `components`, `theme`, and `draw` draw it in the design system from `frontend/`.
- `storage`, `sd_card`, `card_keeper`, `console`, `card_log`, and `log_tail` write files, look after the microSD card, and keep the log.
- `network_service` runs `wifi` (through `wifi_test`), `network_time`, `remote_config`, `update_check`, `trust_bundle`, and `mqtt_link`, each in small steps, and `device_identity` says which Presto the messages come from.
- `update_check` notices a new release, `updater`, `manifest`, and `installer` put it on the flash before the display starts, `boot_link` talks to the boot stage, and `before_restart` saves the log before a restart or after a crash.

Outside `src/`, `tests/` holds the logic tests, which run on the MicroPython Unix port against a fake of every chip. `host/` holds the scripts that run on your computer, `scripts/` looks up the Prestos' names for them, `frontend/` holds the design system, and `stubs/` holds the type information for the Presto's firmware. [Project layout](https://github.com/synmux/miasma/wiki/Project-layout) has the full tree, and [`ATLAS.md`](ATLAS.md) says which file to open for a given task.

## Things to remember

- Nothing can repair the boot stage from a distance. Test a change in `boot/` on the second Presto before it goes near Mog's.
- Never write to the flash while the display runs. The display driver then hangs the Presto. Miasma keeps everything that it writes while it runs on the microSD card for that reason. [Storage](https://github.com/synmux/miasma/wiki/Storage) has the story.
- Deploy with `just cycle`, which backs the Presto up first. A deploy replaces the Presto's `secrets.py` with its file in `secrets/`. It refuses a file with an empty setting, but it can't tell a wrong Wi-Fi password from a right one.
- The reset button does not free a stuck I2C bus. When every sensor row turns red, keep the log, then unplug the Presto's USB-C power and plug it back in. [The I2C bus](https://github.com/synmux/miasma/wiki/The-I2C-bus) explains why.
- Only one program can hold the serial port. Stop `just logger`, or disconnect MicroPico in Visual Studio Code, before you run a recipe.
- Backups are encrypted and committed. A `just backup` that fails can leave an unencrypted copy, with `secrets.py` inside, in `backups/`. Delete it.
- Screenshots stay out of git because the engineering screen's network and Wi-Fi test tabs show the Wi-Fi network's name.
- Two Prestos share the MQTT topics. Every message says which one it is from, in `device`. Put `"device": "bench"` in a command that is for one of them, because a command without it reaches both. [Which Presto is which](https://github.com/synmux/miasma/wiki/Network#which-presto-is-which) explains the names.
- Keep the lightning sensor away from electronics. Next to the Presto or a laptop, the AS3935 reports interference and false strikes.
- Keep the Presto's location out of the repository, which is public.
- Never run MicroPico's **Initialize MicroPico Project** command here. It overwrites the `.vscode` settings. Don't use its **Upload Project to Board** either, because that replaces the boot stage.
- The live config file is `config/config.json`, and Git tracks it. `just release` and `just config` upload it beside one Presto's updates, and Mog's Presto gets only a file that the bench one has had. Anyone can read it there and in this repository, so it holds no secrets, and nothing that says where a Presto is. [The config file](https://github.com/synmux/miasma/wiki/Network#the-config-file) explains every key.
- Every verdict number needs a source. [Verdicts](https://github.com/synmux/miasma/wiki/Verdicts) gives them, and the config file can override only the boundaries between levels, which way a reading goes, and whether it counts towards the overall verdict.

## Where it stands

The sensors, the four pages, the engineering screen, touch on the glass, the history, the card log, Wi-Fi, network time, the config file, and MQTT telemetry, logs, and commands all work on the development Presto.

Over-the-air updates are built, because the finished Presto goes to Mog and a fix has to reach it over Wi-Fi. [Over-the-air updates](https://github.com/synmux/miasma/wiki/Over-the-air-updates) describes them, and lists what has been tested on a Presto and what hasn't. Updates come from Cloudflare R2, and a second Presto tests each one first.

These parts are designed or planned but not built:

- A calibration of the light. The colour temperature works, but nobody has checked it against a lamp of known colour, and the two matrices that Miasma can use disagree by about a fifth. [The colour matrix](https://github.com/synmux/miasma/wiki/AS7343#the-colour-matrix) explains. syn plans a calibration on the Presto, which [`DEFERRED.md`](DEFERRED.md#designed-or-planned-not-built) lists.
- A measurement of the power budget. Two sensors can draw more than the Presto's 3.3 V regulator is rated for. [Power](https://github.com/synmux/miasma/wiki/Hardware#power) says what to measure.
- Options that wait on a choice. The options are a sleep pin for the PMSA003I, a [second board](https://github.com/synmux/miasma/wiki/Sensor-co-processor) that takes the sensors off the Presto's 3.3 V supply, a sound sensor, a co-processor that resets a stuck bus, and ways to quiet the lightning sensor in a noisy room. The hardware and sensor pages describe each one.

[`DEFERRED.md`](DEFERRED.md) gathers all the open work into one list: the decisions that wait on syn, what nobody has tested, the plans, and the tech debt. Each item has enough detail to start on it. Whoever defers something adds it there, and deletes it once it is done. syn's roadmap is [`humans/TODO.md`](humans/TODO.md).

## Documentation

The detail lives in the [wiki](https://github.com/synmux/miasma/wiki), which this repository also holds as the `docs/` submodule. To read it offline, clone with `git clone --recurse-submodules`, or run `git submodule update --init` in a checkout that you already have.

| Page                                                                                   | Covers                                                                             |
| -------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- |
| [Hardware](https://github.com/synmux/miasma/wiki/Hardware)                             | The bill of materials, block diagram, power, I2C addresses, microphone and speaker |
| [The Presto](https://github.com/synmux/miasma/wiki/The-Presto)                         | The firmware, the sensor drivers, and how to update the firmware                   |
| [The I2C bus](https://github.com/synmux/miasma/wiki/The-I2C-bus)                       | The bus, a stuck bus and its guard, and the multiplexer                            |
| [Sensor co-processor](https://github.com/synmux/miasma/wiki/Sensor-co-processor)       | A second board that could take the sensors off the Presto's supply, not built      |
| [Sensor modules](https://github.com/synmux/miasma/wiki/Sensor-modules)                 | The sensor wrappers and their errors, with one page per sensor                     |
| [The application](https://github.com/synmux/miasma/wiki/The-application)               | Start-up, the serial console, the sensor check, and the live readout               |
| [Screens and navigation](https://github.com/synmux/miasma/wiki/Screens-and-navigation) | The four pages, gestures, the engineering screen, and screenshots                  |
| [Conditions and history](https://github.com/synmux/miasma/wiki/Conditions-and-history) | How readings become the values and charts that the pages show                      |
| [Verdicts](https://github.com/synmux/miasma/wiki/Verdicts)                             | The five levels, their limits, and their sources                                   |
| [Storage](https://github.com/synmux/miasma/wiki/Storage)                               | The flash hang, the microSD card, the card log, and the boot count                 |
| [Network](https://github.com/synmux/miasma/wiki/Network)                               | Wi-Fi, network time, HTTPS, the config file, MQTT, telemetry, and commands         |
| [Over-the-air updates](https://github.com/synmux/miasma/wiki/Over-the-air-updates)     | The boot stage, releases, and how to update a Presto that nobody can reach         |
| [Development](https://github.com/synmux/miasma/wiki/Development)                       | Package managers, the device workflow, checks, and editor setup                    |
| [Project layout](https://github.com/synmux/miasma/wiki/Project-layout)                 | Every folder and module in the repository                                          |
| [Troubleshooting](https://github.com/synmux/miasma/wiki/Troubleshooting)               | Symptoms and fixes                                                                 |
| [Editing the wiki](https://github.com/synmux/miasma/wiki/Editing-the-wiki)             | Changing these pages, and what GitHub's wiki supports                              |

[`AGENTS.md`](AGENTS.md) holds the rules for AI coding agents, in a terse form written for them. Each change to it also lands, as prose, here or on the wiki page that covers the topic.

## Licence

The MIT licence in [LICENSE](LICENSE) covers Miasma. The vendored files in `stubs/` keep their upstream licences, which [stubs/README.md](stubs/README.md) lists.

### Data under other licences

Miasma takes no code from GPL projects, because distributing it combined with Miasma would put the whole program under the GPL. It can use their data, kept in a folder that carries its own licence.

ESPHome's table that turns the AS7343's bands into CIE XYZ colour coordinates is in `src/miasma/data/esphome/`, under its original GPL-3.0-only licence. The folder holds the JSON, a REUSE `.license` file beside it, a `LICENSE` with the GPL's text, and a `README.md` that says the root MIT licence does not cover the folder. Every release holds the folder with the rest of `src/`, whether `just deploy` or an update brings it, so the licence travels with the data.

Two rules keep the rest of Miasma under MIT: the file stays data, never imported as code or compiled in, and Miasma works without the folder, falling back to a matrix of its own, under MIT, in `src/miasma/data/`. Its numbers appear in no MIT file, test or page. [The colour matrix](https://github.com/synmux/miasma/wiki/AS7343#the-colour-matrix) says how Miasma chooses between the two.

GitHub must keep reporting MIT alone, so that nobody takes Miasma for GPL or dual-licensed. It detects licences with licensee, which reads the licence files at the repository root, such as `LICENSE`, `COPYING`, and `LICENSE-GPL`, the root `LICENSES/` folder, and, by default, the "Licence" section of this file up to the next heading. So the repository has no other licence file at the root or in `LICENSES/`, and this file mentions other licences only under this subheading. A `LICENSE` in a subfolder does not affect the result. To check, install licensee with `gem install licensee` and run `licensee detect .` at the root. It must report MIT and nothing else.
