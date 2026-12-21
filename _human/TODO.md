# TODO

> [!CAUTION]
> These are _not_ instructions to a live Claude (or other AI model) session. It is for humans only. Ignore this file.

Note: this file is maintained by **humans only**. AI models should never write to it. They are welcome to read it, if they want an idea of what's coming next.

## Agents rule

We should have a rule in the AGENTS file which encourages the AI model to consider the following for any changes which have just been built:

- whether any new keys should go in the configuration file
- whether any new commands should be made available to be invoked over MQTT by an administrator

The implementing model should ask Fable and/or the reasoning tools to come up with an answer to those two points, and implement whatever is decided.

## VOC data

The VOC data should affect the verdict if it strays out of the baseline, up or down. By baseline, I mean that we should have a calibration routine which runs for the first hour or so after boot (allowing for possible spikes in the meantime which should be ignored). This may already have been built.

## Things to watch

So the purpose of this unit is to remind Mog when things stray outside healthy ranges, because they dissociate and don't realise. Talking to them I have two more which we should consider for verdicts -

- Whether it's too dark (or too light). Thresholds for this will have to be manually configured.
- Whether it's too hot or too cold. Again, thresholds will have to be manually configured to taste.

I'd like a piezo alert when things stray below 'fair' too. A few very short frequency upsweeps is a good alert sound. We shouldn't repeat more ofthen than once per 10m and we should have some way of saying "I know it sucks, snooze for [period of time]."

It might be worth saving the rationale for the entire project into README, AGENTS, and Basic Memory for future agents as it might affect the decisions they make and more information is better than less.

## OTA

We have MQTT comms, which is great, and HTTP fetches for the config. This sets us up for OTA. Let's have OTA. Plan out how it should work before you start building; you should already be in plan mode. I may want to back and forth parts of the plan.

## Watchdog

Maybe a watchdog with a 24h period. Rebooting every 24h might clear up issues, and if we use the watchdog, no code errors can get in the way. Actually, perhaps two watchdogs (can we set two watchdogs?). One refreshed by the code with a 10m period or similar to detect hangs, and one with a 24h period (can we set watchdogs that long?) which the code doesn't refresh so that a reboot happens every 24h regardless.

## ESP32-P4 sensor acquisition over the Presto Qw/ST port

This content was written by Perplexity Computer using GPT-6.3 Astra during a research operation. It should be treated as potentially containing mistakes; I trust Claude Opus and stronger far more than I do any GPT model. If you spot things which don't fit, fix them instead of obeying.

**It should be treated as an idea, not a recipe; to tell you about the idea, not tell you how to implement it. Even though it tries to.**

### Coding-agent handoff

Build an opt-in prototype that turns the Presto’s existing four-pin Qw/ST socket into a 3.3 V hardware UART. Connect it to an ESP32-P4 that owns the PCA9548 and sensor bus. Keep the Presto responsible for presentation, history and networking. The purpose is to keep acquisition running while the Presto is busy, not to accelerate the UI.

**First deliverable:** a tested host simulation and a reversible two-board UART demonstration using synthetic data. Keep direct I²C as the default. Stop before moving the real sensor harness until the pinout, power budget and driver plan have been checked with the owner. Do not flash hardware, change wiring, push commits or publish the wiki without approval.

### Repository and scope

Start with [synmux/miasma](https://github.com/synmux/miasma), inspected at [29f6c0c](https://github.com/synmux/miasma/tree/29f6c0c06fbe568cd5ae57c90b076206e1e6f20d). Read the current [AGENTS.md](https://github.com/synmux/miasma/blob/main/AGENTS.md), initialise the docs submodule if needed and check for changes since this snapshot. Follow current repository rules, including device safety, public documentation, tests and the configuration/command review.

This is **not** the passive bus-reset coprocessor in [The I2C bus](https://github.com/synmux/miasma/wiki/The-I2C-bus). That idea observes the existing bus without becoming its controller. This proposal physically moves the entire sensor bus to a different processor, which becomes its **only** controller. Do not combine the designs, add reset circuitry or reinterpret the existing rule without agreement.

#### Why split the work?

- The [AS3935 probe](https://github.com/synmux/miasma/blob/main/src/miasma/readout_probes.py) is scheduled every 250 ms. The [scheduler](https://github.com/synmux/miasma/blob/main/src/miasma/live_readout.py) prioritises it, but cannot pre-empt a call already in progress.
- The [network service](https://github.com/synmux/miasma/blob/main/src/miasma/network_service.py) documents individual TLS steps of up to 650 ms. This creates a potential delay, not proof of missed strikes. Measure actual acquisition gaps before and after the split.
- A separate processor can keep sampling during a Presto reconnect, redraw or restart. Conversely, a sensor fault need not stop the UI. The link cannot make a blocked Presto display an event immediately; it can preserve the event until the Presto catches up.

### Hardware architecture

```text
Pimoroni Presto / RP2350                 Waveshare ESP32-P4
┌──────────────────────────┐             ┌─────────────────────────┐
│ UI, touch, history, SD   │             │ Acquisition scheduler   │
│ Wi-Fi, NTP, HTTPS, MQTT  │             │ Event queue, bus guard  │
│                          │             │                         │
│ GP40 / UART1 TX  ────────┼────────────►│ RX on free P4 UART      │
│ GP41 / UART1 RX  ◄───────┼─────────────┤ TX on same P4 UART      │
│ GND              ────────┼─────────────┤ GND                     │
│ Qw/ST 3V3: disconnected  │             │ I²C controller, 50 kHz  │
└──────────────────────────┘             └────────────┬────────────┘
                                                      │ SDA + SCL
                                             PCA9548 at 0x70
                                                      │
                                            Existing sensor boards
```

This reuses the **connector and conductors**, not the I²C protocol. No UART-to-I²C bridge, software UART or PIO is needed. Never drive UART onto a bus with the multiplexer, a passive splitter or any other I²C accessory still attached. Do not dynamically alternate protocols on a live harness.

#### Parts and pin assignment

- Candidate: [Waveshare ESP32-P4 Wi-Fi 6 Dev Board with pre-soldered headers](https://thepihut.com/products/esp32-p4-wi-fi-6-dev-board?variant=56571778236801), plus two [JST-SH four-pin to female jumper leads](https://thepihut.com/products/stemma-qt-qwiic-jst-sh-4-pin-cable-with-premium-female-sockets-150mm-long?variant=42200689082563). One lead is for UART; the other connects the P4 to the mux. Label the UART lead at both ends.
- [Miasma bus definitions](https://github.com/synmux/miasma/blob/main/src/miasma/bus.py) identify GP40/41. [RP2350 datasheet, Table 4](https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf) assigns UART1 TX/RX to those pins. [Pimoroni’s touch driver](https://github.com/pimoroni/presto/blob/main/modules/py_frozen/touch.py) uses I²C1 on GP30/31. Leave it alone.
- Check the actual PCB revision against [Waveshare’s board documentation and schematic](https://docs.waveshare.com/ESP32-P4-WIFI6). Select and document a free P4 UART, two suitable GPIOs for RX/TX and another pair for I²C. Avoid boot straps, console, flash, PSRAM, USB and companion-radio connections. The labelled C6 UART pads are not the intended P4 interface. Do not invent GPIO numbers from another board.
- Record the exact chip revision, installed flash, firmware builds and pin map. [Generic P4 MicroPython](https://micropython.org/download/ESP32_GENERIC_P4/) distinguishes pre-revision-3 silicon and newer X parts and requires at least 16 MiB flash. PSRAM is not flash. Leave the P4 radio unused.

| Presto connector signal  | Typical lead colour | P4 connection                            |
| ------------------------ | ------------------- | ---------------------------------------- |
| SDA / GP40, now UART1 TX | Blue                | RX                                       |
| SCL / GP41, now UART1 RX | Yellow              | TX                                       |
| GND                      | Black               | Common ground                            |
| 3V3                      | Red                 | Disconnect and insulate on the UART lead |

Check continuity and pin labels, not just insulation colours. Use 3.3 V logic only, not RS-232 or 5 V TTL. Power down before rewiring. Start with each board powered by its own USB supply and a common signal ground. Never tie the two regulated outputs together. Avoid driving an unpowered peer through a signal pin; verify power sequencing or provide isolation before independent power-cycle tests.

**Sensor power is a separate decision.** The downstream boards need a verified supply, common ground and appropriate I²C pull-ups. The [project hardware notes](https://github.com/synmux/miasma/wiki/Hardware) and [hardware rules](https://github.com/synmux/miasma/blob/main/AGENTS.md#hardware) flag overlapping PMSA003I and SCD-41 demand. Check regulator headroom, wiring losses, pull-up voltage and minimum rail voltage during coincident peaks. Do not assume a P4 header can power the chain. Do not power the same chain from two sources.

### Firmware boundaries

| Responsibility          | Presto                                                         | ESP32-P4                                                        |
| ----------------------- | -------------------------------------------------------------- | --------------------------------------------------------------- |
| Sensor access           | Consume validated readings, status and ages                    | Sole owner of mux, probes, scheduling, retries and bus recovery |
| Display and interaction | Existing screens, touch, verdicts, charts and engineering view | No UI                                                           |
| Time                    | System UTC, NTP, history time base                             | DS3231 access and monotonic sample timing                       |
| Networking              | Existing Wi-Fi, HTTPS, MQTT and command policies               | No network dependency                                           |
| Persistence             | Existing microSD history and logging                           | Bounded RAM queues initially; no continuous flash log           |
| Failure reporting       | Distinguish stale link from failed sensors                     | Report per-sensor faults, recovery and queue loss               |

#### Presto integration

1. In [app.py](https://github.com/synmux/miasma/blob/main/src/miasma/app.py), select a local or remote acquisition backend **before** calling `open_guarded_qwst_bus()`. Use an explicit local build/startup choice, not an MQTT command or auto-detection. In remote mode skip local bus setup, mux creation, recovery pulses, sensor checks and probes that touch GP40/41. Audit boot scripts, diagnostics and host helpers such as `just set-clock` too.
2. Preserve the existing sensor-check experience. In remote mode show link startup, then the P4’s per-sensor status, with a finite timeout. A missing peer must not hold the splash screen indefinitely. Never silently fall back to I²C with the UART lead attached.
3. Feed the existing [conditions](https://github.com/synmux/miasma/blob/main/src/miasma/conditions.py), [monitor](https://github.com/synmux/miasma/blob/main/src/miasma/monitor.py), engineering, history and telemetry paths through an adapter. Preserve units, sensor identities, validity and timestamps. Do not turn an old value into a new observation on each redraw. Keep normal UI and telemetry schemas stable.
4. Drain a bounded number of bytes or frames on each loop pass, including when local sensor rows are absent. Recheck how [run_live_readout](https://github.com/synmux/miasma/blob/main/src/miasma/live_readout.py) handles zero rows, idle work and the network hook. Keep parsing out of interrupt handlers. Avoid blocking reads, unconditional flushes and unbounded queues.
5. Preserve [the flash-write guard](https://github.com/synmux/miasma/blob/main/src/miasma/storage.py). No onboard flash writes once the Presto display is running. Keep USB REPL and recovery access available.

#### P4 integration

- Start with MicroPython for driver reuse. Audit all imports on the actual image, including deferred imports. [BME690](https://github.com/synmux/miasma/blob/main/src/miasma/sensors/bme690.py) and [SCD-41](https://github.com/synmux/miasma/blob/main/src/miasma/sensors/scd41.py) call Pimoroni firmware modules. Do not assume these exist on ESP32. Produce a compatibility matrix: unchanged, adapter needed, replacement driver needed, or blocked. Test replacements against known readings and preserve calibration and units.
- Retain [multiplexer.py](https://github.com/synmux/miasma/blob/main/src/miasma/multiplexer.py) as the single channel map. Do not copy a guessed channel order. Keep the 50 kHz bus, sensor intervals and guard semantics. Port pin-specific recovery carefully. Never deliberately wedge the physical bus or over-poll the PMSA003I. Use test doubles for fault injection.
- Run acquisition independently of whether the Presto is connected. Maintain a latest-value cache plus a bounded queue for discrete events. Never wait for a serial acknowledgement inside a sensor read. Keep the AS3935 polling policy initially; a physical IRQ wire is a separate future change requiring agreement.
- Keep NTP independent of the DS3231. For the full migration, send valid RTC time to the Presto at startup and route trusted clock saves back to the P4. Preserve UTC, the existing seven-register write and the rule that a pending save beats a restore. Define the wire epoch explicitly, account for the MicroPython ports’ epoch differences and reject stale restores after NTP. Do not replay old time-setting requests after a reboot.

### UART bring-up

Start at **115200 baud, 8N1, no flow control**. Try 460800 only after the baseline passes. Verify the installed Presto firmware accepts the pins and buffer parameters; upstream [RP2 UART implementation](https://github.com/micropython/micropython/blob/master/ports/rp2/machine_uart.c) is supporting evidence, not a test of this firmware.

```python
## Isolated Presto bench test only. Unplug the sensor harness first.
from machine import Pin, UART

link = UART(
    1,
    baudrate=115200,
    tx=Pin(40),
    rx=Pin(41),
    bits=8,
    parity=None,
    stop=1,
    rxbuf=8192,
    txbuf=2048,
    timeout=0,
    timeout_char=0,
)
link.write(b"MIASMA-PING\n")
```

Use a P4 echo responder before implementing the framed protocol. Confirm both directions, including partial writes and reads, while touch, screen updates and USB logging are active. Keep diagnostics off the data UART. A local GP40-to-GP41 loopback with no other device connected is an optional first check.

**Do not size buffers from baud rate alone.** At 115200 8N1, a continuously busy link carries 11,520 bytes/s; 8 KiB lasts about 0.71 s. At 460800 it lasts about 0.18 s. Neither guarantees survival of a two-second pause. Limit normal output to roughly 1 KiB/s initially, budget bursts separately and measure actual backlog. Coalesce routine updates, keep event IDs for replay and count drops. Higher baud reduces transmission time, not the need for buffering.

### Proposed wire contract v1

This is a starting design, not an existing Miasma protocol. Share one codec and test vectors between the host and both boards. Prove the simplest end-to-end path before adding commands.

- **Framing:** COBS-encode each binary frame and append one zero byte. Put a CRC-16/CCITT-FALSE over header and payload before encoding, polynomial `0x1021`, initial `0xFFFF`, no reflection, final XOR zero. Test vector `123456789` gives `0x29B1`. CRC detects accidental corruption, not malicious input.
- **Decoded layout:** little-endian `version:u8 | type:u8 | sender_boot_id:u32 | sequence:u32 | uptime_ms:u32 | payload_length:u16 | payload | crc:u16`. Maximum payload 512 bytes, decoded maximum 530 bytes. Bound the encoded accumulator at 540 bytes; on overflow discard through the next delimiter. Check lengths, version, type, CRC and payload schema before mutating state.
- **Payloads:** start with compact UTF-8 JSON objects inside the binary envelope for inspectability. Use stable short field names with documented units and ranges, no NaN or infinity. Send one sensor record at a time if a complete snapshot will not fit. Use a batch ID and explicit end marker if a coherent multi-frame snapshot is required.
- **Identity and timing:** generate a fresh boot ID at startup without writing flash. Sequence numbers are per sender and wrap modulo 2³². Use wrap-safe monotonic time, accounting for native tick wrap before converting to the wire counter. Do not subtract one MCU’s raw clock from the other’s. Include sample age at send time; add local elapsed time after receipt. After a long stall request a fresh snapshot rather than treating buffered values as newly sampled.

| Type                    | Direction   | Minimum semantics                                                         |
| ----------------------- | ----------- | ------------------------------------------------------------------------- |
| `0x01 HELLO`            | Both        | Firmware, supported protocol versions, capabilities and boot identity     |
| `0x02 HEARTBEAT`        | P4 → Presto | Once per second; health, queue depth, overflow count and maximum poll gap |
| `0x03 SAMPLE`           | P4 → Presto | Sensor ID, sample ID, age, validity and values with agreed units          |
| `0x04 EVENT`            | P4 → Presto | Stable event ID, occurrence time and event details; preserve ID on replay |
| `0x05 STATUS`           | P4 → Presto | Per-sensor state, failure or recovery; mux and bus health                 |
| `0x10 SNAPSHOT_REQUEST` | Presto → P4 | Request cached state, not new physical measurements                       |
| `0x11 EVENT_ACK`        | Presto → P4 | Acknowledge one event by P4 boot ID and event ID after acceptance         |

On a new peer boot ID, clear stale sequence expectations, renegotiate and request current state. After three missed one-second heartbeats mark the link stale, retain last-known values with age and keep the UI responsive. Recover without a manual reboot. Expire individual sensor values according to their own cadence even when heartbeats continue.

Use a bounded event queue, initially 32 entries. Retry unacknowledged events at a limited rate, deduplicate by boot ID and event ID, and expose overflow. A RAM queue cannot guarantee delivery across a P4 reset or exactly-once presentation across Presto reboots. Report discontinuities honestly. Defer RTC writes to a separately specified, acknowledged operation; no arbitrary register access, code execution, network command forwarding or remote firmware updates.

### Implementation sequence and acceptance gates

1. **Baseline and host tests.** Record current behaviour and available timing measurements. Add a fake serial stream and synthetic peer. Test fragmented and concatenated frames, embedded zeroes, bad CRC, oversized input, unsupported versions, unknown types, sequence wrap, duplicate events, queue overflow, disconnects and independent restarts. Every malformed stream must resynchronise without unbounded allocation.
2. **Reversible UART demonstration.** With owner-approved hardware access and the mux disconnected from the Presto, prove bidirectional echo, then synthetic samples, an event and heartbeats. Demonstrate that normal touch, USB REPL, Wi-Fi and SD operation still work. Simulate a two-second receiver pause. Verify event replay, fresh-state recovery and memory bounds. **Stop here for review before moving sensors.**
3. **Sensor migration after approval.** Establish power margins and verify P4 pins. Test a single compatible sensor first, then the original mux harness. Compare readings, intervals, fault handling, clock restore/save and startup checks against the direct backend. Keep IRQ rewiring and radio migration out of scope.
4. **Integrated soak.** Run at least 30 minutes covering multiple configuration checks, reconnects, page changes and history writes. Measure actual AS3935 poll gaps on the P4, not UART arrival intervals. Report median, p99, maximum and count above 250 ms, plus dropped frames, retransmissions, stale transitions, peak queue depth and free heap. Compare with the local baseline. Investigate any correlation between Presto stalls and P4 acquisition gaps.
5. **Regression and handoff.** Run `just check` and the repository’s required behaviour-change review. Keep host tests independent of hardware. Update the relevant wiki pages and README under repository rules. Report exact firmware and board revisions, verified wiring, test results, driver gaps and untested assumptions. Do not present simulations as hardware results.

#### Rollback

Power down both boards. Disconnect the UART harness before restoring the original Presto-to-PCA9548 cable and power arrangement. Select the direct backend before booting with the sensors connected. Confirm the original sensor check, touch, history, network and clock behaviour. No automatic protocol probing, no shared live bus and no requirement for a working P4 to return to the original configuration.

### Or maybe we go nuts

Maybe we go even further; do the wifi comms, MQTT, HTTP, etc on yet another coprocessor. Though I'm not sure how much sense that makes. We'd need to connect it to the P4 via UART or SPI or something and have another wire protocol for networking data between the P4 and the C5, then we can fold the networking functionality into the Presto/P4 wire protocol.

```mermaid
flowchart TB
    P4["ESP32-P4"]
    I2C["Sensor bus"]
    C5["ESP32-C5"]
    Presto["Presto"]
    AP["WiFi AP"]
    HTTPS["Config file storage"]
    MQTT["MQTT broker"]

    Presto -- UART --- P4
    P4 -- I2C --- I2C
    P4 -- UART? SPI? --- C5
    C5 -- WiFi --- AP
    AP -- HTTPS --- HTTPS
    AP -- MQTT --- MQTT
```

## Light curves

The light curves are provisional. Allow us to recalibrate by storing the curves on the SD card, then having a button in the engineering screen to calibrate the lamps, asking for warmest then coolest, and writing new curves. We can leave our curves for now intact as defaults, and we'll prefer SD stored curves if they exist. The calibration routing should stretch the saved curve out a little bit so that the provided warmest and coolest don't actually sit at the hard ends, but do still represent 'fresh' and 'foul' respectively. The calibration routine should warn the user to train when there is no sunlight. We should then start to see values in the LIGHT section of the home screen.

A plan for a Claude Code session. It turns the AS7343's bands into CIE XYZ, so Miasma can show a colour temperature, and leaves room to check the result against real light later.

Written on 2026-12-16 by a claude.ai session that built the design system's light components. Everything it describes was true at commit `3e09ce9`. Check again before you rely on any of it. Revised the same evening: ESPHome's file now goes in a folder of its own under `src/`, with its own `LICENSE` (see "Decisions already made").

### The goal in one paragraph

`frontend/device/miasma_light.py` already turns a chromaticity into a colour temperature and Duv, and draws the light's colour. It is missing the step before that: a matrix from the sensor's bands to CIE XYZ. This plan adds two matrices and a loader. One matrix is Miasma's own, fitted to the datasheet's bands and licensed MIT like everything else. The other is ESPHome's table, converted to a JSON file in a folder of its own that stays under its original GPLv3 licence. The loader prefers ESPHome's file when it is present and falls back to Miasma's own when it is not. A third, calibrated matrix can take precedence over both later, once someone measures real lamps with a reference instrument. syn has none yet.

### Decisions already made

syn made these decisions in the claude.ai conversation. Don't reopen them without asking.

- **Precedence:** a calibrated matrix first (future work), then ESPHome's matrix, then Miasma's fitted matrix. The first file that is present and valid wins.
- **Licensing:** Miasma stays MIT. ESPHome's table lives in one JSON file, in a folder under GPL-3.0-only, which the MIT code reads at runtime as data. Nothing outside that folder becomes GPL.
  - The reasoning is the GPL's "aggregate" idea. The FSF FAQ treats separate works shipped side by side as an aggregate. In a past opinion on OpenOffice, it treated GPL dictionaries loaded by a non-GPL program as separate works.
  - Two conditions keep that true. The file must stay data: never a `.py` module, never compiled into code. And Miasma must work without it: the fitted matrix is the MIT fallback.
  - This is the claude.ai session's reading of the licences, not legal advice.
- **Layout:** the data lives under `src/miasma/data/`, which `src/` places at `/miasma/data/` on the Presto.
  - `src/miasma/data/esphome/` is ESPHome's folder and the only GPL-3.0-only place in the repository. It holds `as7343_xyz_esphome.json`, its `.license` file, a `LICENSE` with the GPL's plain text, and a `README.md`.
  - Miasma's own matrices, `as7343_xyz_fitted.json` and later `as7343_xyz_calibrated.json`, sit in the parent folder, `src/miasma/data/`, under the root MIT licence. Never put an MIT file inside `esphome/`, because that folder's `LICENSE` covers everything in it.
  - syn chose a folder with its own `LICENSE` so that GitHub reports MIT alone while anyone browsing can see the folder is different. GitHub detects licences with licensee, which reads only licence files at the root, the root `LICENSES/` folder and, by default, the root `README.md`'s "Licence" section. A `LICENSE` in a subfolder doesn't change its answer. The claude.ai session tested this with licensee 10.1.0 on a copy of the repository.
- **Deploying:** `src/` is the Presto's filesystem root, and `just deploy` copies every entry in it with `mpremote fs cp -r`, files of any type included, as it already does for `src/images/`. The folder and its `LICENSE` reach the device with no change to the `justfile`, so the licence travels with the data. mpremote never deletes files on the device, though: a folder removed from `src/` stays on the flash, and the loader keeps using it, until someone removes it by hand with syn's approval.
- **No GPL text in MIT files.** ESPHome's numbers appear only in the GPL JSON. Tests, docs and tools must not copy them, not even as test vectors. Read them from the JSON instead.

### Ground rules

- Read `AGENTS.md` first and follow it. In particular:
  - Never print, commit or quote `secrets.py`.
  - Never decrypt the backups.
  - Don't run `just deploy`, `just mip`, `just set-clock`, `just zero-restarts` or `just soak` without syn's explicit approval.
  - Never write the Presto's flash.
  - `TODO.md` is for humans only.
- **Scope:** write only under `frontend/`, as the design system did. syn has widened it in two places:
  - new files under `src/miasma/data/`: the matrices and ESPHome's folder. Change nothing else in `src/`.
  - the licence notes and the "Project layout" tree in the root `AGENTS.md` and `README.md` (see WP5).
- **Commits:** Conventional Commits with a GitMoji and a detailed body, one per work package. Don't add a `Co-Authored-By` line. Run `just check` before every commit, as AGENTS.md requires. It does not reach `frontend/`, so run the frontend checks too (see "Checks").
- **Language:** UK English in prose and identifiers. Descriptive names, never single letters, even in loops.
- **Dependencies:** numpy and colour-science are in the `dev` dependency group, locked in `uv.lock`, so run the host tools inside the project's environment with `uv run --frozen python frontend/tools/<tool>.py`. scipy is not a dependency. colour-science works without it, but warns at import that its SciPy and Matplotlib features are unavailable; the plan needs neither. Ask syn before adding any other dependency. If a hard-coded `uv run --with` command ever lists other packages, add `--with numpy --with colour-science` to it too, as syn asked.

### Where things stand

#### The design system's light code

- `frontend/device/miasma_light.py`, hand-written, MicroPython-compatible:
  - `BANDS`: name, typical peak and typical FWHM in nm, from the datasheet, in wavelength order.
  - `BLUE_CHANNELS`, `VISIBLE_CHANNELS`, `BLUE_SHARE_LIMITS` and `DARK_LIMIT_MW_PER_M2`.
  - `planckian_xy()`: Kim et al.'s cubic fit, valid from 1667 K to 25000 K.
  - `xy_to_rgb()`, `cct_colour()`, `describe_cct()` and `format_cct()`.
  - `cct_and_duv(x, y)`: a search over Kim's locus in mired. It returns `None` for the temperature when the nearest point is an end of the fit.
  - `chromaticity(irradiance, matrix)`: `matrix` maps `"X"`, `"Y"` and `"Z"` to a weight per band name. It returns `None` when X + Y + Z is not above 0.
  - `visible_irradiance()`, `is_dark()`, `blue_share()`, `spectral_density()` and `light_level()`.
- `frontend/tests/test_light.py` has 20 tests. They run under CPython from the repository root (`python3 frontend/tests/test_light.py`) and are written for the MicroPython Unix port too. One test imports `miasma.sensors.as7343` to check that `BANDS` matches the wrapper, and skips when that import fails.
- `frontend/tools/build_bundle.py` copies `miasma_light`'s constants into the previews' `bundle.js`. Rerun it if you change a constant that it copies.
- The LightTile and LightScreen READMEs, the brand book's "Light" section and `frontend/README.md` all say the matrix is still open. Update them in work package 5.

#### What the AS7343 wrapper gives you (`src/miasma/sensors/as7343.py`, read-only for this work)

- `As7343Reading` has `raw_counts`, `basic_counts` and `irradiance_mw_per_m2`, each a dict keyed by band name, plus `saturated`, `gain` and `integration_time_ms`.
  - A saturated reading has `basic_counts` and `irradiance_mw_per_m2` set to `None`.
  - With fewer than 18 channels configured (6 or 12), some bands are missing from the dicts.
- **Basic counts** are `raw / (gain × integration_time_ms)`. This is the same definition ESPHome uses before its corrections.
- **Irradiance estimates** are `basic_counts × 155 / reference_basic_counts[band]`. The reference comes from the datasheet's typical responsivity at 1024× gain and 27.8 ms, measured with LEDs at 155 mW/m². The constants are `TYPICAL_RESPONSIVITY_COUNTS`, `RESPONSIVITY_GAIN`, `RESPONSIVITY_INTEGRATION_TIME_MS` and `RESPONSIVITY_IRRADIANCE_MW_PER_M2`.
- **Defaults:** gain 256×, ATIME 29, ASTEP 599, which gives (29 + 1) × (599 + 1) × 2.78 µs = 50.04 ms. Gains run 0.5×, 1×, 2× … 2048×, in the order of `GAINS`.
- The wrapper reads no Clear or flicker channel into its dicts. The twelve bands are `F1 F2 FZ F3 F4 F5 FY FXL F6 F7 F8 NIR`.

#### What ESPHome does with its table

Pin: `esphome/esphome` at commit `3d30395ffb46de5a2ce165acc3b7b11f419698e0` (2026-12-16), component `esphome/components/as734x/`. Clone it sparsely, outside this repository:

```fish
git clone --filter=blob:none --sparse https://github.com/esphome/esphome ~/src/github.com/esphome/esphome
cd ~/src/github.com/esphome/esphome
git sparse-checkout set esphome/components/as734x
git checkout 3d30395ffb46de5a2ce165acc3b7b11f419698e0
```

- **Licence:** ESPHome's C and C++ files (`.c .cpp .h .hpp .tcc .ino`) are GPLv3, and its Python and everything else is MIT. The XYZ table is in `as734x.cpp`, so it is GPLv3. The per-band "golden device" correction is in `__init__.py`, so it is MIT. The root `LICENSE` says "GPLv3" without "or later", so treat it as `GPL-3.0-only`.
- **The table:** `AS7343_TRISTIMULUS[]` in `as734x.cpp` has one `{x, y, z}` row per band. Each row carries the band's name as a trailing `// F1`-style comment.
- **Watch the row order.** ESPHome's order is `F1 F2 FZ F3 F4 FY F5 FXL F6 F7 F8 NIR Clear`: FY (555 nm) comes before F5 (550 nm), the opposite of Miasma's order. Map rows by the comment's name, never by position.
- **What it multiplies:** `XYZ = Σ table[band] × basic_count[band]`, in `AS734XComponent` near the `tri_x += …` lines. ESPHome first applies these corrections to each basic count:
  - It subtracts `dark_current[band]`, which is 0 unless configured, and clamps at 0.
  - It multiplies by `AS7343_GAIN_CORRECTION[gain][band]`. That is a 13 × 13 table in `as734x.cpp`, rows in gain order from 0.5× to 2048×, columns in ESPHome's band order including Clear.
  - It multiplies by `channel_correction[band]`, which defaults to `DEFAULT_CHANNEL_CORRECTION_43` in `__init__.py`, in the order of `BANDS_43`. That order matches the C++ table's.
  - It multiplies by `glass_attenuation_factor`. That is the same for every band, so it cancels in a chromaticity.
- **How to spot a bad conversion:** the FZ row dominates Z, the FY row dominates Y, and the FXL row dominates X. The F5, NIR and Clear rows are all zeros. If that isn't what you see, you have the order wrong. These are checks to make by eye, not numbers to copy into MIT files.

### Background you need

- **A chromaticity doesn't depend on scale.** Multiplying every band by the same factor changes nothing in (x, y). Gain, integration time and glass attenuation all cancel. A per-band factor doesn't cancel: that covers ESPHome's per-band gain and channel corrections, and the wrapper's per-band responsivity.
- **The method:** ams OSRAM's application note AN001052, "Spectral Sensor Calibration Methods", section 2.5, fits a matrix K from sensor responses S (bands × samples) to targets T (XYZ × samples) by least squares: K = T·Sᵀ·(S·Sᵀ)⁻¹. Add ridge regularisation, K = T·Sᵀ·(S·Sᵀ + λI)⁻¹, so that noise in near-collinear bands is not amplified.
- **Two inputs:** ESPHome's table works on basic counts with its corrections. A matrix fitted through a model of the wrapper's irradiance estimates works on those estimates. The file format records which one a matrix expects. This is the gap a conversion bug is most likely to fall through.

### Work packages

Do them in order. Each ends in a commit.

#### WP1: the matrix file format and the loader (MIT)

**Files:** `frontend/device/miasma_light.py`, `frontend/tests/test_light.py`, and new fixtures in `frontend/tests/fixtures/`.

**The format, schema 1.** One JSON object per file. The fields:

- `schema`: the number 1.
- `name`: `fitted`, `esphome` or `calibrated`.
- `description`: one sentence.
- `licence`: an SPDX identifier, `MIT` or `GPL-3.0-only`.
- `basis`: `basic_counts` or `irradiance_mw_per_m2`. It names the reading field that the weights apply to.
- `tristimulus`: an object with `X`, `Y` and `Z`, each mapping band names to weights. A band that is left out weighs 0.
- `channel_correction` (optional): band name → multiplier, applied before the weights.
- `gain_correction` (optional): a gain written as text, as `"256"` or `"0.5"`, → band name → multiplier, applied before the weights.
- `dark_current` (optional): band name → basic counts to subtract, clamped at 0. ESPHome's default is 0, so leave it out unless calibration measures it.
- `provenance`: an object.
  - Required: `source`, `made_by` (the tool and its commit) and `made_on` (an ISO date).
  - For a file derived from another work: `upstream_url`, `upstream_commit`, `upstream_files` and `modification`. The `modification` field is the GPLv3 notice, saying the file was converted and when.

A matrix of Miasma's own looks like this (the numbers are placeholders):

```json
{
  "schema": 1,
  "name": "fitted",
  "description": "CIE 1931 XYZ from the AS7343 wrapper's irradiance estimates, fitted to Gaussian bands from the datasheet.",
  "licence": "MIT",
  "basis": "irradiance_mw_per_m2",
  "tristimulus": {
    "X": {
      "F1": 0.0,
      "F2": 0.0,
      "FZ": 0.0,
      "F3": 0.0,
      "F4": 0.0,
      "F5": 0.0,
      "FY": 0.0,
      "FXL": 0.0,
      "F6": 0.0,
      "F7": 0.0,
      "F8": 0.0
    },
    "Y": { "F1": 0.0 },
    "Z": { "F1": 0.0 }
  },
  "provenance": {
    "source": "frontend/tools/fit_xyz_matrix.py",
    "made_by": "fit_xyz_matrix.py at <commit>",
    "made_on": "2026-12-17",
    "training_set": "Planckian 1700-10000 K, CIE D series 4000-25000 K, CIE A, D, FL, HP and LED illuminants",
    "ridge_lambda": 0.0
  }
}
```

**The functions to add to `miasma_light.py`.** Keep it MicroPython-compatible:

- Ruff bans module-level imports of `__future__`, `abc`, `enum`, `types`, `typing` and `typing_extensions`.
- `json` and `os` are fine.
- There is no `pathlib` or `tempfile` on the Presto.

1. `MATRIX_FILES = ("as7343_xyz_calibrated.json", "esphome/as7343_xyz_esphome.json", "as7343_xyz_fitted.json")`, in precedence order, relative to the data directory. MicroPython has no `os.path`, so join paths with `/` yourself.
2. `load_matrix(path)` reads and validates one file and returns the dict. It raises `ValueError`, naming the file and the field, for any of these:
   - a wrong schema
   - an unknown basis
   - an unknown band name (check against `BANDS`)
   - a weight that is not a number
   - a missing `X`, `Y` or `Z`
   - a missing `provenance`

   Let an `OSError` from `open()` propagate.

3. `choose_matrix(directory)` returns `(matrix, problems)`. It tries each name in `MATRIX_FILES` in order:
   - It skips a file that does not exist; that is not a problem.
   - A file that exists but fails `load_matrix()` goes into `problems` as `(file name, reason)`, and the search moves on.
   - It returns the first valid matrix, or `(None, problems)`.

   Fail loudly: the app should log every problem. A malformed GPL file must never silently turn into the fallback without a log line.

4. `tristimulus_from_reading(reading, matrix)` returns `(X, Y, Z)` or `None`. It reads the dict that `basis` names from the reading, and returns `None` if that dict is `None` (saturated) or lacks a band the matrix weighs. For each band it subtracts the dark current, clamps at 0, then multiplies by `gain_correction[str(gain)]` and `channel_correction`, and finally by the weight. If the matrix has a gain correction table without the reading's gain, return `None`; the caller logs it. Write the gain key exactly as the JSON does: `"0.5"` for 0.5, `"256"` for 256.
5. `chromaticity_from_reading(reading, matrix)` returns `(x, y)` or `None`, built on the function above. Keep `chromaticity(irradiance, matrix)` working for the plain case, or route it through the same code.
6. Load files once, at start-up, never per reading. Take the data directory as an argument, so the tests can pass their fixtures.
   - On the Presto the directory is `/miasma/data`. Under `just run`, which mounts `src/` at `/remote`, it is `/remote/miasma/data`.
   - Both are `miasma/data` relative to the current directory at start-up, and both can be worked out from the module's `__file__`. Confirm which one works on the device before the app relies on it.
   - The loader never lists the folder; it opens the three names above. macOS leaves `.DS_Store` files in folders, and `just deploy` copies those too.

**Tests.** Use small fixture files in `frontend/tests/fixtures/`, not temporary directories, because the MicroPython Unix port has no `tempfile`. Use made-up weights, never ESPHome's. Lay each fixture set out like the real data directory, with the ESPHome-shaped file in an `esphome/` subfolder, as in `frontend/tests/fixtures/matrices/all/esphome/as7343_xyz_esphome.json`. The fixtures are MIT, the ESPHome-shaped ones included, because their numbers are made up. Say so in a one-line `README.md` in `frontend/tests/fixtures/matrices/`, so nobody takes them for ESPHome's data. The tests:

- `load_matrix()` accepts a valid file and rejects each malformed case with `ValueError`.
- Precedence: with the calibrated, ESPHome-shaped and fitted fixtures all present, `choose_matrix()` picks calibrated. Without calibrated, it picks the ESPHome-shaped one. With only fitted, it picks fitted. With none, it returns `(None, [])`.
- A malformed preferred file lands in `problems`, and the next file is chosen.
- The basis picks the right reading field. Use a fake reading object whose `basic_counts` and `irradiance_mw_per_m2` disagree on purpose.
- Gain correction and channel correction change (x, y) the way a hand calculation says.
- Scaling every band by the same factor leaves (x, y) unchanged, to within 1e-9.
- A saturated reading, a missing band and an absent gain each return `None`.

**Done when:** the new tests pass under CPython, `mpy-cross` compiles `miasma_light.py`, and ruff check and format pass.

**Commit:** `✨ feat(frontend): load AS7343 XYZ matrices from JSON with a fallback order`.

#### WP2: convert ESPHome's table (the tool is MIT, its output is GPL-3.0-only)

**Files:**

- `frontend/tools/convert_esphome_xyz.py`, MIT like every other tool
- `src/miasma/data/esphome/as7343_xyz_esphome.json`
- `src/miasma/data/esphome/as7343_xyz_esphome.json.license`
- `src/miasma/data/esphome/LICENSE`
- `src/miasma/data/esphome/README.md`

Everything in `src/miasma/data/esphome/` is GPL-3.0-only, the README included. Nothing else goes in that folder.

**The tool** takes the path of an ESPHome checkout and the commit it expects, and stops if `git rev-parse HEAD` in that checkout disagrees. It holds no ESPHome numbers itself. It:

1. Parses `AS7343_TRISTIMULUS[]` from `as734x.cpp`, row by row, taking each band's name from its trailing comment. It fails if it finds anything other than the 13 expected names.
2. Parses `AS7343_GAIN_CORRECTION[]`: 13 gain rows from 0.5× to 2048×, each 13 columns in ESPHome's band order. Two rows are split over two source lines, so parse numbers, not lines, and check the count is 169.
3. Parses `DEFAULT_CHANNEL_CORRECTION_43` and `BANDS_43` from `__init__.py`, and pairs them by position. Both are in ESPHome's band order.
4. Drops Clear, which Miasma doesn't read, and writes weights only for bands whose row is not all zeros.
5. Writes schema 1 with `basis: "basic_counts"`, `licence: "GPL-3.0-only"`, and all three correction tables. `dark_current` stays out.
   - `provenance.modification` reads: "Converted from C++ to JSON by frontend/tools/convert_esphome_xyz.py on `<date>`; values unchanged."
   - `upstream_url` is `https://github.com/esphome/esphome`, with the commit and the two files.
6. Writes JSON with sorted keys and a trailing newline, so a re-run makes no diff.

**The licence files:**

- `as7343_xyz_esphome.json.license`, as the REUSE convention has it for files that can't hold comments:

  ```text
  SPDX-FileCopyrightText: 2019 ESPHome
  SPDX-License-Identifier: GPL-3.0-only
  ```

  Copy the copyright line exactly as ESPHome's `LICENSE` has it, at the commit you used. The `.license` file is what machine-readable scanners such as REUSE and ScanCode look for. The folder's `LICENSE` is what people and GitHub see.

- `LICENSE`: the GPL verbatim, from `https://www.gnu.org/licenses/gpl-3.0.txt`. Use the plain text, unedited: the file has no extension, and licensee matches the plain text exactly (100%), where a Markdown-formatted copy scored 99.6% in the claude.ai session's test. Don't add a header saying what the licence covers; the README does that.
- `src/miasma/data/esphome/README.md` covers:
  - that everything in the folder is GPL-3.0-only, copyright ESPHome, and that the MIT licence at the repository root does not cover it;
  - where it came from: the upstream URL, commit and files, and the tool that converted it;
  - that Miasma reads it at run time as data and never imports it;
  - the precedence order, with the MIT files in the parent folder;
  - that deleting this folder gives an all-MIT Miasma, which then uses the fitted matrix. On a Presto that already has the folder, it must also come off the flash, because `just deploy` never deletes; that needs syn's approval;
  - how to regenerate the file.

**Tests.** Neither copies any ESPHome number:

- When the pinned checkout is present, set by the `ESPHOME_CHECKOUT` environment variable, run the converter into a scratch path and compare it byte for byte with the committed file. Skip without it.
- Always run a structural check:
  - the committed file passes `load_matrix()`;
  - its band names are a subset of `BANDS`;
  - its `.license` file exists and contains `GPL-3.0-only`;
  - the folder's `LICENSE` exists and its first line is `GNU GENERAL PUBLIC LICENSE`, after stripping whitespace;
  - the folder holds nothing but the four files above, ignoring dotfiles such as the `.DS_Store` that macOS leaves.

**Done when:**

- the file round-trips from the pinned checkout;
- the dominance check in "What ESPHome does with its table" holds;
- the illuminant A chromaticity, pushed through ESPHome's matrix via the model in WP4, lands near 2850 K. That check belongs to WP4; note the result here if you run it early.

**Commit:** `✨ feat(frontend): add ESPHome's AS7343 XYZ table as GPL-3.0-only data`.

#### WP3: fit Miasma's own matrix (MIT)

**Files:** `frontend/tools/fit_xyz_matrix.py`, `src/miasma/data/as7343_xyz_fitted.json` (MIT, beside the `esphome/` folder, never inside it) and `frontend/tools/generated/xyz-fit-report.md`.

**Run it with:** `uv run --frozen python frontend/tools/fit_xyz_matrix.py`.

**The sensor model, version 1.** Each band is a Gaussian, using the peak and FWHM from `miasma_light.BANDS`, normalised to 1 at its peak. The wrapper's estimate for a light E(λ) is modelled as ∫E(λ)·G(λ)dλ. That matches its definition up to a per-band constant: the datasheet measured responsivity with LEDs near each peak, not exactly at it. Fit in the `irradiance_mw_per_m2` basis, because that is what this model approximates.

Real band curves are asymmetric and have side lobes, so this model is the weakest part of the plan. Write that in the report. Version 2, digitised curves, is under "Later".

**Bands to use.** F1 to F8, eleven bands. Leave out NIR: it carries no XYZ, and it lets the fit chase infrared. Report one experiment with NIR included, for interest.

**The training set,** from colour-science:

- Planckian radiators from 1700 K to 10000 K, every 100 K.
- The CIE daylight series from 4000 K to 25000 K, every 500 K.
- CIE illuminants A, D50, D55, D65 and D75, FL1 to FL12, FL3.1 to FL3.15, HP1 to HP5, LED-B1 to LED-B5, LED-BH1, LED-RGB1, LED-V1 and LED-V2.
- Normalise each spectrum to Y = 1, so bright and dim lights weigh the same.

Optionally, add seeded random mixtures of two sources, such as daylight with an LED, to cover mixed lighting in a room.

**The targets:** CIE 1931 2° XYZ, from the same colour-science observer.

**The solver:**

1. Ridge least squares, with λ chosen by leave-one-family-out cross-validation over a log grid from 1e-8 to 1e-1. The families are Planckian, daylight, FL, FL3, HP, LED and mixtures.
2. Optionally, refine by minimising Δu'v' directly, starting from the linear solution. scipy is not a dependency, so write a few iterations of Gauss–Newton with a numerical Jacobian in numpy, or ask syn whether scipy may join the `dev` group. Keep the refinement only if cross-validation improves.
3. Fix the random seed, so a re-run writes the same file.

**Metrics** for every sample:

- Δu'v' (CIE 1976).
- ΔCCT in kelvin and ΔDuv, using colour-science's `uv_to_CCT_Ohno2013` as the truth, and also through `miasma_light.cct_and_duv()`. The second confirms the device path agrees.

**Robustness.** A Monte Carlo of per-band gain errors: each band multiplied by a factor drawn from a normal distribution with σ = 5%, 10% and 20%, 2000 draws, seeded. Report the median and 95th percentile of ΔCCT and Δu'v' for warm white (2700 K), neutral (4000 K) and daylight (6500 K) lights.

The datasheet's responsivity varies between parts, so this tells syn how much a per-device calibration would buy, before anyone spends money on one.

**The report** (`xyz-fit-report.md`) gives:

- the model and its weakness;
- the λ chosen and the cross-validation curve as a table;
- the per-family error tables;
- the Monte Carlo table;
- the NIR experiment;
- a short paragraph on what the numbers can and can't say.

**Targets inside the model.** These are optimistic, because the model scores itself:

- Planckian 2200 K to 6500 K: |ΔCCT| ≤ 50 K and |ΔDuv| ≤ 0.002 for every sample.
- CIE FL and LED sources: median Δu'v' ≤ 0.003 and maximum ≤ 0.010.
- Report HP lamps (sodium and mercury), but don't hold the fit to them.

If the Gaussian model can't reach these, report what it does reach and why. Don't tune without end.

**Commit:** `✨ feat(frontend): fit an MIT XYZ matrix for the AS7343 from datasheet bands`.

#### WP4: compare the two matrices on synthetic light

**Files:** `frontend/tools/compare_xyz_matrices.py`, or a section of the fit tool, and its section in `xyz-fit-report.md`.

To push the model's light through ESPHome's matrix, convert the model's irradiance estimates to basic counts, then apply ESPHome's corrections:

- `basic = irradiance × reference_basic / 155`, where `reference_basic = TYPICAL_RESPONSIVITY_COUNTS[band] / (1024 × 27.8)`.
- Import those constants from `src/miasma/sensors/as7343.py` with a stand-in `micropython` module, as `frontend/tests/device_path.py` does. Don't copy them.
- Then apply ESPHome's gain correction at 256× and its channel correction, as `tristimulus_from_reading()` would for a reading at the default gain.

Compare against the truth for these lights:

- Planckian 2000, 2700, 3000, 4000, 5000 and 6500 K;
- CIE A, D65, FL2 and FL11;
- LED-B1 to LED-B5;
- the three preview samples in `frontend/tools/bundle/miasma.js` (`warmLed`, `coolLed`, `bulb`).

**Read this before trusting the result.** The comparison is biased in the fitted matrix's favour: it was trained on the same Gaussian model it is tested with. ESPHome's table was made for the real band curves, so a gap here mostly measures how unrealistic the Gaussian model is.

Use the comparison as a sanity check, not a ranking. Both matrices should put a warm lamp warm, daylight cool, and every white light near Duv 0. A matrix that puts illuminant A at 6000 K has a basis, order or sign bug. The ranking needs real light (WP6), and syn has already chosen ESPHome's file as the default when it is present.

**Done when:**

- the report has the comparison table and this caveat in words;
- both matrices pass the sanity check: every listed white light within ±500 K of the truth and |Duv| < 0.01;
- any failure has been traced to a bug or to the model.

**Commit:** `✅ test(frontend): compare the fitted and ESPHome XYZ matrices on CIE light`.

#### WP5: documentation and the design system

- **`miasma_light.py`'s docstring:** replace "Miasma has not chosen one" with the precedence and the licence note.
- **`frontend/README.md`:**
  - add the two tools to the layout table, and say where the matrices live (`src/miasma/data/`);
  - add the licence exception for `src/miasma/data/esphome/`;
  - move the matrix out of "Open decisions" and add the WP6 questions;
  - add the new checks to the list.
- **The brand book's "Light" section** (`frontend/design-system/README.md`): say which matrices exist and that a calibrated one can override them.
- **`LightTile/README.md` and `LightScreen/README.md`:** update their status lines.
- **The previews:** they show precomputed temperatures, so nothing in `bundle.js` needs to change. Don't change a constant that `build_bundle.py` copies unless you rebuild the bundle.
- **The claude.ai artifact:** it mirrors `frontend/design-system/`, and this session can't update it. Leave syn a note that a claude.ai session needs to sync the changed READMEs.
- **The root licence notes:** `AGENTS.md`, in the two bullets after the rule on third-party drivers, and `README.md`, under "Data under other licences", describe this approach as planned, with "Nothing uses this yet". Once WP2's files are committed, rewrite both to describe what exists: the folder, its `LICENSE` and `README.md`, the `.license` file, and the fitted fallback. syn has approved edits to these notes.
  - Keep other licences out of `README.md`'s "Licence" section above that subheading. licensee reads the section up to the next heading, and an earlier draft that named `GPL-3.0-only` there made it report MIT and GPL-3.0.
  - Add `data/`, `data/esphome/` and their files to the "Project layout" tree in `README.md`, marking `esphome/` as GPL-3.0-only.
- **Suggest, but don't build:** the live readout in `src/` could show which matrix loaded, as in `AS7343 XYZ: esphome (GPL-3.0-only)`, and every problem `choose_matrix()` returned. That changes `src/`, so it is syn's call.

**Commit:** `📝 docs(frontend): document the AS7343 XYZ matrices and their licences`.

#### WP6 (later, needs kit syn doesn't have): validate against real light

The goal: find out how far each matrix is from the truth on syn's own sensor, and fit a calibrated matrix if they disagree with the truth.

**Reference light, from cheapest to best:**

1. **A halogen or incandescent lamp** at its rated voltage. Its spectrum is close to a Planckian radiator at 2700 K to 3000 K, with Duv near 0. It checks Duv and the warm end, though not the exact temperature.
2. **Lamps with published spectra.** Some high-CRI LED makers publish a spectral report for each product. Compute the expected XYZ from the published spectrum.
   - Caveats: units vary, drive current and temperature shift the spectrum, and a lamp needs about 15 minutes to warm up.
3. **A handheld spectrometer** of the lighting-meter kind, borrowed, rented or bought. It reports CCT, Duv, x and y, and ideally the full spectrum. A full spectrum is what makes a calibration fit possible, not just an evaluation.

Daylight through a window is too changeable to serve as a reference. Log it for interest only.

**The capture protocol:**

- Use a dark room, with the sensor and the meter side by side in the same plane, facing the same way, at the same distance from the lamp.
- For each source, take 10 readings at fixed gain, ATIME and ASTEP, record saturation, and raise or lower the gain so that no reading saturates and the weakest band in use counts at least a few hundred.
- Sources:
  - a halogen bulb;
  - LEDs at 2700, 3000, 4000, 5000 and 6500 K;
  - a fluorescent tube or CFL;
  - a monitor showing full-screen white;
  - an RGB lamp set to red, green, blue and magenta, to test the coloured-light rule (|Duv| > 0.05).
- Capture on the Presto with `just run <script>`, which runs code without writing flash, and print one CSV line per reading.
  - That talks to the device, so do it only with syn present and with syn's approval.
  - Mind AGENTS.md's warning about the watchdog under `just run`.
- CSV columns:
  - `timestamp`, `source`, `gain`, `atime`, `astep`, `integration_ms`, `saturated`;
  - the twelve raw counts;
  - `meter_x`, `meter_y`, `meter_cct`, `meter_duv`, `meter_lux`, and `meter_spectrum_file` when there is one.

  Store the captures in `frontend/calibration/<date>/`.

**The analysis:**

1. Evaluate every matrix present on every source: ΔCCT, ΔDuv and Δu'v'.
2. **With 12 or more spectra from a spectrometer,** fit a per-device matrix by WP3's method on measured readings against the meter's XYZ, and write `src/miasma/data/as7343_xyz_calibrated.json`. It is syn's own data, so licence it MIT, and keep it out of `esphome/`. With 25 or more varied sources, fit the full matrix; with fewer, use option 3's approach on top of the best existing matrix.
3. **With only the meter's x and y,** a full 33-weight fit needs 25 or more varied sources. With fewer, fit a 3 × 3 correction applied after the best existing matrix: 9 weights, 8 that matter for a chromaticity. Store it as a fourth field, `post_correction`, which needs schema 2 and a loader change.
4. Re-tune `BLUE_SHARE_LIMITS` and `DARK_LIMIT_MW_PER_M2` against real lamps, which the design system so far worked out only from theory. At the default gain, dim light gives very low counts in the blue bands. Measure where the readings get noisy, and propose automatic gain if they do.

**Proposed targets for real light,** to agree with syn first: |ΔCCT| ≤ 150 K for white light from 2700 K to 6500 K, and |ΔDuv| ≤ 0.005.

### Checks before each commit

```fish
just check
python3 frontend/tests/test_light.py
python3 frontend/tests/test_device_modules.py
uv run --frozen ruff check frontend
uv run --frozen ruff format --check frontend
uv run --frozen mpy-cross -o /tmp/miasma_light.mpy frontend/device/miasma_light.py
licensee detect .
```

Ruff also formats Python inside Markdown, so the READMEs' recipes have to pass too.

`licensee detect .` must report `License: MIT` and nothing else, as GitHub would. Install it with `gem install licensee`; it needs Ruby but not `git`'s C library. Run it after any change to the root `README.md`, the root licence files or `src/miasma/data/`. `licensee detect src/miasma/data/esphome` should report GPL-3.0.

### Things that will bite you

- **ESPHome's FY and F5 rows are swapped** relative to Miasma's order. Map by name.
- **The two matrices expect different inputs.** ESPHome's expects corrected basic counts; the fitted one expects irradiance estimates. A matrix given the wrong field still returns plausible-looking colours.
- **Per-band factors matter and uniform ones don't.** If a correction changes nothing, check whether it was uniform.
- **Readings with 6 or 12 channels lack bands.** Return `None`; don't treat a missing band as 0.
- **Saturated readings carry `None` dicts.**
- **`cct_and_duv()` returns `None` for the temperature** outside 1667 K to 25000 K.
- **The Presto's floats are probably single precision.** Check with `just run` and a one-liner such as `print(1.0 + 2 ** -30 == 1.0)`. CPython tests run in double precision, so keep tolerances honest and avoid subtracting nearly equal numbers.
- **The Presto lacks `typing` and the other banned modules.** Ruff's TID253 rule catches module-level imports of them. Import them inside `if TYPE_CHECKING:` with `TYPE_CHECKING = False` defined first, as the repository does elsewhere.
- **Don't commit ESPHome's source** to this repository, and don't paste its numbers into MIT files.
- **`just compile` and `just test` don't reach `frontend/`.** Run the frontend checks yourself.
- **GitHub can stop saying MIT from one sentence.** licensee reads the root `README.md`'s "Licence" section up to the next heading, and a licence named there counts. Mention other licences only under "Data under other licences". A second licence file at the root, or a root `LICENSES/` folder, does the same damage.
- **An MIT file inside `src/miasma/data/esphome/`** looks GPL to anyone who reads the folder's `LICENSE`. Keep Miasma's matrices and fixtures out of it.
- **`just deploy` copies but never deletes.** A matrix removed or renamed in `src/` stays on the Presto's flash, and the loader still finds it there. Removing it needs `mpremote fs rm` and syn's approval.
- **Paths differ under `just run`.** `src/` is mounted at `/remote`, not `/`. Don't hard-code `/miasma/data`.

### Questions for syn

Answers have been given.

- **Should the live readout show** which matrix loaded and any problems with the others? That is a change to `src/`.
- Answer: yes, but only on the engineering screen.

- **Is the proposed real-light target**, ±150 K and ±0.005 Duv, the right bar?
- Answer: I'm afraid I don't really understand this, you have permission to use your judgment. Ground it in a Web search with Exa or your native tools if that will help - and run it through the reasoning tools to be certain.

Answered on 2026-12-16:

- syn approved the licence notes in `AGENTS.md` and `README.md`, which describe the approach as planned, and moved numpy and colour-science into the `dev` group.
- syn chose a GPL folder of its own under `src/`, with its own `LICENSE`, over REUSE's root `LICENSES/` directory and over a second licence file at the root. Both of those would have made GitHub report more than MIT. Putting it under `src/` lets `just deploy` carry the data and its licence to the Presto unchanged.

### Finally

Count blue only after dusk, by the DS3231's clock. Consensus advice on light and the body clock (Brown et al., PLOS Biology, 2022) wants bright, blue-rich light by day and dim, warm light in the evening. We should only care about blue light in the evening, warnings about excessive blue due to sunlight are erroneous.

### Later

- **Sensor model version 2: digitise the datasheet's spectral responsivity figure.**
  - Render its page with `pdftoppm` at 600 dpi and trace each band's curve by colour, or digitise it by hand.
  - Refit WP3 on the digitised curves and rerun WP4. That makes the comparison with ESPHome fairer, though still not a measurement.
- **Ask ESPHome's authors to release the AS7343 table under MIT.** That would make the GPL file unnecessary. The table's comment says the factors come from the manufacturer's golden-device calibration, so ams OSRAM may also supply a matrix directly.
- **Melanopic measures from the same bands.** CIE S 026's melanopic daylight efficacy ratio, fitted the same way, would put the blue-light verdict on a standard footing.

### References

- AS7343 datasheet, DS001046: band peaks, widths and typical responsivity. A copy: `https://cdn.sparkfun.com/assets/e/f/3/6/c/AS7343_DS001046_6-00.pdf`.
- ams OSRAM application note AN001052, "Spectral Sensor Calibration Methods", section 2.5: the least-squares matrix.
- ESPHome `esphome/components/as734x/`, commit `3d30395ffb46de5a2ce165acc3b7b11f419698e0`: the AS7343 table and its corrections. Licence: C++ GPLv3, Python MIT.
- GNU GPL FAQ, `https://www.gnu.org/licenses/gpl-faq`: aggregates, and when two parts form one program.
- REUSE specification, for `.license` files beside files that can't hold comments.
- licensee 10.1.0, `https://github.com/licensee/licensee`, GitHub's licence detector: which files it reads at the root, its `LICENSES/` support from 9.19.0, and README matching in `lib/licensee/project_files/readme_file.rb`.
- colour-science 0.4.7 (Python, locked in `uv.lock` with numpy 2.5.5): CIE observers, illuminants, Planck's law, and Ohno's 2013 CCT method.
- Kim et al., 2002: the cubic fit to the Planckian locus that `miasma_light.py` uses.
- EN 12464-1: colour appearance groups (warm below 3300 K, cool above 5300 K).
- Brown et al., PLOS Biology 20(3): e3001571, 2022: recommendations for light by day and in the evening.

## Lightning display

We need to change how lightning is displayed.

- Resize the top bar to 75% pinned to the left.
- Put a new card in the remaining 25% with a lightning icon.
- When no strikes are detected, put a cat icon looking bored (the 'asleep' cat is perfect)
- When there is interference, use the 'alert' cat with the word 'interference'
- When there are strikes, switch to the 'fresh' cat with a count of strikes in the last 1h and the estimated distance of the last strike if you can fit it.
- Switch back to the asleep/alert cat after no strikes in 1h
- Lose the bottom warning about interference
- When a strike occurs, flash the back LEDs twice very briefly at full brightness to simulate lightning (returning to the previous state, controlled by `ambient_light=True` afterward), replace the entire screen with a short lightning strike animation for 5s (animation 1s long max, repeating for the 5s the alert lasts) and the 'alert' cat to represent the cat's surprise
- Decided with Claude on 2026-12-17, not built yet:
  - "The top bar" is Home's verdict card. It shrinks to 324 px, 75% of the 432 px content width, pinned left. The lightning card takes the rest: 96 by 90 px at (360, 60), after a 12 px gutter.
  - The narrower verdict card drops its five-step scale, which stays on the Verdicts page's tiles. Its reason line drops "over N min" (for example "CO2 1240 ppm"). The waiting reason becomes "No readings yet". The cat moves to 14 px in, with a 12 px gap, which leaves 229 px for text: enough for "Waiting" (185 px) and the longest advice, "Find and stop the source" (228 px).
  - The lightning card has the lightning icon at the top left and a cat at scale 2 at the top right. Its states are:
    - quiet: the asleep cat and "Quiet";
    - interference: the alert cat and "Inter-" / "ference" on two lines of prose, because "Interference" (116 px) does not fit the card's 76 px;
    - strikes: the fresh cat, "N in 1 h" (counts capped at 99), and the last strike's distance ("12 km", "0 km" overhead, "far" out of range);
    - no AS3935 data: no cat, and "--".
  - It goes back to quiet or interference after an hour with no strikes.
  - Every cat on the card is drawn in `series-lightning` blue, not its verdict colour, so it can't be mistaken for the air verdict. The design system's one-cat-per-screen rule changes to allow this card's cat.
  - The interference notice in the light tile goes. The lightning card shows interference instead.
  - Strike takeover, the safe version:
    - It takes the full screen for 5 s, on `spectrum-well`, so it is never a white screen, even in Latte.
    - It shows the alert cat and a drawn bolt that flashes no more than twice a second, toggling every 250 ms.
    - Only the bolt's square redraws, through `partial_update()`, so the AS3935 keeps its polls.
    - It runs only for strikes the AS3935 places within 20 km or overhead. A strike out of range or with no estimate never triggers it. On 2026-12-16 the sensor logged 7 false strikes near a laptop.
    - A tap ends it early, and the tap does nothing else. It never interrupts the engineering screen.
  - The design system's "nothing blinks" rule gets an exception for the takeover. Update the bundle, the previews and the READMEs to match when this is built.

Let me know if any of this isn't sensible. I want you to push back on bad decisions. Use the reasoning services to validate your own decisions.
