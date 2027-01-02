# Deferred work

All of Miasma's open work in one place: what was put off, what is undecided, what nobody has tested, and what somebody noticed in passing. syn asked for it on 2027-01-01. It took over the list on the wiki's old Deferred work page that day, and the items about the code were checked against it again.

**To add an item**, put it in the section that fits, with enough detail for somebody else to start on it. Say what it waits for, and where it came from. **When an item is done**, delete it in the commit that finishes it, and let the commit say how it went.

The heading above an item says how it stands. Nobody starts an item that waits for syn until syn says so. The links lead to the pages that hold the detail, so follow them before you act. R1, R2 and so on are syn's private notes in Basic Memory, which [Research notes](#research-notes) lists by title.

- [Before Mog's Presto leaves](#before-mogs-presto-leaves)
- [Decisions that wait on syn](#decisions-that-wait-on-syn)
- [Measurements and tests not yet done](#measurements-and-tests-not-yet-done)
- [Designed or planned, not built](#designed-or-planned-not-built)
- [Tech debt in the code and tools](#tech-debt-in-the-code-and-tools)
- [Documentation that has fallen behind](#documentation-that-has-fallen-behind)
- [Accepted limitations](#accepted-limitations)
- [Dates to remember](#dates-to-remember)

syn's own roadmap is [`humans/TODO.md`](humans/TODO.md), which only syn writes. Read it beside this list, because some of its plans touch the same parts. It is not an instruction to an agent.

## Before Mog's Presto leaves

### Try two Prestos side by side

**Waits for:** both Prestos on one computer.

One Presto at a time works. On 2027-01-01 syn ran `just cycle` on each, and each came up with its own secrets file, took its name from the live file and wrote it in its log. Still to try:

- the name in the MQTT messages, which nobody has looked at on the broker
- the hostname that the router shows for each one
- `just cycle mog`, `just logger bench` and `just screenshot bench` with both plugged in: each must keep to the Presto that it names, through the resets too. Only the lookup itself has run with both there, on 2027-01-01, and it opens no port
- `just cycle` with a Presto's line taken out of `devices`, which must stop before the backup
- `just run` after a cycle, which must join Wi-Fi with the `/secrets.py` on the Presto
- `just release bench`, then `just release mog`, which must wait until `bench` reports the release as confirmed
- how long `miasma.strict_json.parse_json()` takes on the live config file, which had 1,463 bytes on 2027-01-01. It walks the text byte by byte in the loop's background hook, so it must fit `RUN_BUDGET_MS`. Time it with `time.ticks_us()` under `just run`.

Record the results on the wiki, under [Which Presto is which](https://github.com/synmux/miasma/wiki/Network#which-presto-is-which) and [Two Prestos on one computer](https://github.com/synmux/miasma/wiki/Development#two-prestos-on-one-computer).

### Cut the power during a real install

**Waits for:** somebody at the plug, or a smart plug that a script can switch.

Every power cut so far was on a computer, on the simulated flash of `tests/power_cut_flash.py` or in the fire drills of `host/test_fire_drills.py`. On the second Presto:

1. Publish a small change with `just release bench`, which needs syn's approval, and send `check_update`.
2. Keep `just logger` running. Once the restart shows the installer at work, cut the power.
3. Do that once in the download, once while the files are written, and once in the first start on trial.
4. Each time, the Presto must end on a good release with nobody touching it, and `/releases` must hold no directory ending in `.partial` after the next install.

The same runs answer two more questions: whether the note in `machine.mem_backup()` is gone after a power cut, and what the reset button does to it. `boot_stage/note.py` reads it, and the start's first log lines say which reason it found.

### Soak the release that will ship

**Waits for:** the last change to `boot/`, and syn, who starts soaks.

No update can replace the boot stage or the factory release, so they get a soak of their own, in the build that leaves. Run `just soak` with that Presto's secrets file, for a night at least. It passes when the boot count stays at 0, the log has no traceback and no restart, and the heartbeat's longest time between watchdog feeds stays well below 16 s.

The second Presto's soak needs to be longer than any so far. A release published at its start then also covers the monitor's second update check, six hours after the first.

The trial's limits are first guesses: three crashes, ten starts, ten minutes, 24 hours and three tries. They live in the boot stage, so this is also the last chance to change them. [Trial boots and rollback](https://github.com/synmux/miasma/wiki/Over-the-air-updates#trial-boots-and-rollback) explains each one.

### Put the boot stage that saves the log on Mog's Presto

**Waits for:** syn, who runs the deploys, with Mog's Presto on USB.

Since 2027-01-01 the boot stage gives a release whose trial has run out up to 16 s to save its log, where it used to reset the Presto at once. Only `just cycle` or `just deploy` replaces a boot stage, so run one on Mog's Presto before the soak above. The fix to the log after a crash is in the release itself, and the same deploy brings it. The second Presto got both on 2027-01-01, and [passed the test](https://github.com/synmux/miasma/wiki/Over-the-air-updates#a-trial-that-runs-out-on-a-presto) that evening.

### Crash a release under the boot stage

**Waits for:** nothing but a free bench Presto with a microSD card in it, and syn's approval for the release.

The crash on purpose of 2027-01-01 ran under `just run`, so nobody has seen the boot stage write `/sd/crash.txt` beside the log that Miasma saves first. Commit an exception in `Ui.idle()`, 90 s after its first call, on a branch that nobody merges, and only when `boot_link.current()` is not None, or `tests/test_ui.py`, which idles for two minutes, stops the release. Publish that with `just release bench`, and reset the Presto, which then finds the release at the check that its monitor makes after every start. It must crash three times, be rejected, and give way to the release from before. Then `/sd/crash.txt` must name the release and the exception, `/sd/logs/` must hold three `crashed:` lines with what led up to each, and the next start must log `release: the last crash on the card:`. Record it on the wiki, under [Tested](https://github.com/synmux/miasma/wiki/Over-the-air-updates#tested).

### Restart the access point under it

**Waits for:** syn, or anybody who can restart the access point.

`WifiLink` has tests for a lost link, and it rejoined by itself on 2027-01-01 while syn reconfigured the access point. Nobody has looked at a clean restart: switch it off for five minutes, then on, and read how long the Presto takes to rejoin, and whether MQTT, NTP and the config check follow.

### Look at the update's screens on the glass

**Waits for:** syn in the room. A screenshot shows the pixels, and only syn can judge the glass.

Two screens have been drawn on a Presto that nobody was watching: the notice before a restart for an update, and the Release section of the engineering screen's system tab.

### Move to a firmware that can write to flash while the display runs

**Waits for:** a Pimoroni release that contains [pimoroni/presto PR 122](https://github.com/pimoroni/presto/pull/122).

Firmware v2.0.0 hangs on any flash write once `presto.Presto()` exists, and an update cannot replace the firmware, so Mog's Presto keeps whatever it leaves with.

- [Update the firmware](https://github.com/synmux/miasma/wiki/The-Presto#update-the-firmware) lists every pin to change. `FIRMWARE` in `host/release.py` is one of them, because a Presto refuses a release for other firmware.
- MicroPython 1.30's `mpremote` no longer soft-resets the device before a command. The recipes rely on that reset to stop the display, so check every one of them before the pin moves from 1.29.
- Show that the fix works before anything depends on it: write to the flash after `Presto()` under `machine.WDT(timeout=8000)`. Until that passes, the rule in AGENTS.md stays, and so does `host/test_flash_writes.py`.

### Settle the last decisions about updates

**Waits for:** syn, and Mog for the first one.

- What Mog can do on site. Pulling the plug is enough for the design as it stands, but new firmware needs somebody to copy a `.uf2` file from a computer.
- How the Presto learns new Wi-Fi details. Giving a new router the old name and password needs no code. A second network, read from a file on the microSD card, could come later. It would need a reader that runs before the updater joins Wi-Fi, and a rule for which network to try first.
- Which firmware the Presto leaves with. The advice is the newest that Pimoroni has released by then, after a soak.

[Open decisions](https://github.com/synmux/miasma/wiki/Over-the-air-updates#open-decisions) has the reasons, and [What an update cannot fix](https://github.com/synmux/miasma/wiki/Over-the-air-updates#what-an-update-cannot-fix) says why they matter. Sources: that page, R14.

## Decisions that wait on syn

These are choices that nobody may make for syn.

### Hardware

- **Where a new board goes.** All eight PCA9548 channels are taken, and no Qw/ST connector is free. A GPIO expander or a sound board therefore needs a shared channel, the PCA9548's breadboard pins, or the passive hub back ahead of the multiplexer. If the hub returns, `Route.__str__`, its test and the routes that `sensor_checks()` and `live_readout_rows()` build all need changes, and the old docs come back by hand, not by a revert. Sources: [I2C addresses](https://github.com/synmux/miasma/wiki/Hardware#i2c-addresses), R3, R4.
- **Sleep for the PMSA003I.** An I2C GPIO expander on the SET pin can put the sensor to sleep between readings. The page recommends the PCF8574 and waits for the power measurement below. Two details are unchecked: whether the SET diode's drop turns off the charge pump that makes the sensor's 5 V, and how the seesaw board's pins start. The SCD-41's single shot, which `Scd41.start_single_shot()` already sends, could keep the two sensors' current peaks apart. Sources: [PMSA003I sleep mode](https://github.com/synmux/miasma/wiki/Hardware#pmsa003i-sleep-mode), R25.
- **Sound and the speaker.** Three routes reach a sound level over I2C: an analogue meter through an ADC, a self-contained I2C decibel meter, or a co-processor that reads the SPH0645LM4H. The speaker needs more hardware too. The microSD pins can carry I2S only at the cost of the card, and the source suggests that GPIO 32 and above need a firmware change, which nobody has tested. Miasma has no I2S code. Sources: [Microphone and speaker](https://github.com/synmux/miasma/wiki/Hardware#microphone-and-speaker), R25.
- **A hardware cure for a stuck bus.** A pulse on the PCA9548's RESET, from a wire on GPIO 0's test pad or from a co-processor that watches the wires, ends a hold that the clock pulses cannot free. The co-processor is designed and unbuilt, and its decision matrix rests on weights that the author chose. The next stuck bus decides it, by showing which wire is held. Sources: [A stuck bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-stuck-bus), [A co-processor that resets the bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-co-processor-that-resets-the-bus), R1, R2.
- **A cure for the PMSA003I's torn frames.** Stronger pull-ups on channel 4 might shorten a slow rising edge, and a resistor and capacitor filter on SCL might make it worse. Retries cover the failures today: all 72 of the soak test of 2026-12-19 recovered. Sources: [PMSA003I](https://github.com/synmux/miasma/wiki/PMSA003I), R7, R9.
- **The bus speed.** syn chose 50 kHz on 2026-12-15. The soak test of 2026-12-16 showed no gain over 100 kHz, and the data manual turned out to allow 100 kHz, so that note asked syn to confirm 50 kHz. No later note or commit records an answer, while AGENTS.md treats 50 kHz as chosen. Whether this is still open is unclear. Sources: [Bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#bus), R6, R7.
- **The PMSA003I's read interval.** It stays at 10 s unless a soak test says otherwise. One idea is an interval such as 10,250 ms, in a soak test of its own, to see whether the failures follow the SCD-41's measurements. Sources: [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout), R7.
- **The sensor co-processor.** A second board could take the sensors off the Presto's 3.3 V supply, as a possible future answer to the power problem. It waits for the measurement of the 3.3 V rail, [below](#measurements-and-tests-not-yet-done), and then for syn to decide whether it is needed, because a smaller change may be enough. [Sensor co-processor](https://github.com/synmux/miasma/wiki/Sensor-co-processor) is the design, for boards that syn ordered on 2026-12-21. Nothing is built. If it goes ahead, its "First bench steps" come first, and each stops for syn's review. Before any code, syn decides where the second board's code lives, and which rules in AGENTS.md change, which the page lists. Its "Open questions" are all unanswered. Sources: that page, [Power](https://github.com/synmux/miasma/wiki/Hardware#power).

### The lightning sensor

- **False strikes.** The AS3935 has counted strikes with no storm: 7 on 2026-12-16, 15 in the soak test of 2026-12-17, and 6 in the soak test of 2026-12-19. Since syn moved the board on 2026-12-31 it has counted 2 in 25 hours, both at 20:11 that evening, which is too few hours to show a change. The settings for minimum strikes, spike rejection, and the watchdog threshold trade sensitivity for fewer false strikes, and syn has chosen none. The plan of 2026-12-16 was to read a night of raw events first, and those logs now exist. Sources: [Strikes with no storm](https://github.com/synmux/miasma/wiki/AS3935#strikes-with-no-storm), R8, R9, R10.
- **Options for a noisy room.** A factory-tuned board, a differential I2C link, an outdoor weather-station sensor, a check against Xweather and the rest are researched, and none is chosen for good. syn has tried the differential link on the development Presto since 2026-12-31, and [disturbers fell by about 97%](https://github.com/synmux/miasma/wiki/AS3935#the-move-of-2026-12-31). The board moved further away in the same change, so a run with only one of the two is the way to tell them apart. Each has unchecked details: the factory-tuned board's addresses, the differential buffer's low level against the PCA9548 and the bus guard, and Xweather's limits and fetch time. Powering the AS3935 down by humidity and pressure is a further idea. Sources: [Options for a noisy room](https://github.com/synmux/miasma/wiki/AS3935#options-for-a-noisy-room), R11.

### Verdicts, light and the screens

- **Humidity and pressure boundaries.** Both have had a verdict since 2026-12-31, when the config file gives `verdicts.humidity_percent` or `verdicts.pressure_hpa`. syn turned the pressure round the same day, so that high is bad, and the config file's `higher_is_better` can turn any reading but the humidity. The example's pressure boundaries are for sea level, and syn's must allow for the height that Miasma stands at. Nobody has seen the page of six tiles on the glass, or timed how long the Presto takes to draw it. Both keys have been in the live file since 2027-01-01, with the example's pressure boundaries, so the Presto draws that page now: time a full draw of it, because it must fit `RUN_BUDGET_MS`. In eight quiet minutes of the main Presto's log that day no draw was the slowest run of its minute, so none took longer than about 200 ms, but the log doesn't say which page was open. Sources: [Humidity](https://github.com/synmux/miasma/wiki/Verdicts#humidity), [Pressure](https://github.com/synmux/miasma/wiki/Verdicts#pressure), [The config file](https://github.com/synmux/miasma/wiki/Network#the-config-file).
- **The Light page's dark limit.** It sits at 35 mW/m², about 5 lux, and Home's verdict uses 70 mW/m², about 10 lux. In ordinary room light the AS7343 saw about 1 lux at its default gain, so the app may need a higher gain or a longer integration time in dim light. Sources: R19, R20.
- **The Latte theme.** `miasma.theme` defines Latte, but nothing selects it: Auto means Mocha until syn picks the light levels where Auto switches. A Latte splash needs a wordmark source because only the PNG exists. Sources: [Screens and navigation](https://github.com/synmux/miasma/wiki/Screens-and-navigation).
- **The touch target.** `touch-min` is 48 px, and 64 px is kinder to a finger at a cost in space. Sources: `touch-min` in [`frontend/design-system/README.md`](frontend/design-system/README.md).
- **The ambient LEDs.** `Presto(ambient_light=True)` turns them on, and nothing decides what they show. The proposal is the verdict colour, dim and steady. Nobody has measured what they add to the AS7343's readings, either. Sources: [Power](https://github.com/synmux/miasma/wiki/Hardware#power).
- **PM1 and PM10 on the particles tile.** The tile shows PM2.5 only, although the PMSA003I measures all three. The request is still logged as open. Sources: R20.
- **Config keys and commands held back.** The retrospective check of 2026-12-18 left five ideas for syn. Three are keys: a theme, the ambient LEDs, and the AS7343's gain and integration time. The other two, a `sync_time` command and a key for the NTP servers, end in a DS3231 write. Sources: R15, R16.
- **A steadier colour temperature.** The number on the Light page is rounded, and light that sits on a rounding boundary can make it flicker between two values. A hold of 75 K, which only moves the shown number once the light has moved that far, was offered on 2026-12-31 and has no answer. Sources: [pull request 8](https://github.com/synmux/miasma/pull/8).

### Judge each Presto by its own numbers

Both Prestos read one set of `verdicts`. The pressure's boundaries depend on the height that a Presto stands at, and gas resistance differs from sensor to sensor, so numbers that suit one can be wrong for the other. Each Presto knows its name from `devices`, so an entry there could carry `verdicts` of its own that replace the shared ones reading by reading. `parse_config()` would check both. The limits reach the monitor through the `on_config` that `run()` in `src/miasma/app.py` gives to `NetworkService`, which calls `Monitor.apply_verdict_limits()`, so the merge belongs there, once the service's `_apply_config()` has given the Presto its name. The file is public, and syn said on 2027-01-01 that the height may be too.

### Clean-ups that need syn's approval

- **Stale files on the development Presto.** mpremote never deletes, so `images/bg.png` and `miasma/live_readout_screen.py` are still on the flash. Once that Presto has the boot stage, all of `/miasma`, `/images` and `/lib` are left over too, and nothing reads them. Sources: [Device workflow](https://github.com/synmux/miasma/wiki/Development#device-workflow).
- **Upstream bug reports.** Nobody has reported the defects in Pimoroni's `breakout_icp10125` and `breakout_as7343` to pimoroni-pico, according to a search on 2026-12-14. Sources: [ICP-10125](https://github.com/synmux/miasma/wiki/ICP10125), [AS7343](https://github.com/synmux/miasma/wiki/AS7343), R5.

## Measurements and tests not yet done

- **The 3.3 V rail.** The PMSA003I and the SCD-41 can together pass the NCP115's 300 mA rating, and nobody has measured the assembled build. A USB-C meter gives the total, and a meter on its amp range in the Qw/ST cable's 3.3 V wire gives the boards' share. An oscilloscope at the PMSA003I's connector, triggered while the SCD-41 measures with Wi-Fi on, shows any dip. The PMSA003I's sleep mode, the co-processor, and the differential link for good all wait on it: one of the link's buffers can take up to 91 mA. Sources: [Power](https://github.com/synmux/miasma/wiki/Hardware#power), [Where it stands](README.md#where-it-stands), [Untested](https://github.com/synmux/miasma/wiki/Over-the-air-updates#untested), R1, R12, R13.
- **Soak tests without an oscilloscope.** Two comparisons could point at the rail: the PMSA003I board on a 3.3 V supply of its own, and the SCD-41 in low-power periodic mode, which measures every 30 s. `SCD41_STALE_AFTER_MS` in `src/miasma/readout_probes.py` is 15 s, so raise it for that test, or the row fails between measurements. Nobody has run either, nor tried a second supply on the Presto's battery connector. Sources: [Power](https://github.com/synmux/miasma/wiki/Hardware#power), R1.
- **The cause of the stuck bus of 2026-12-15.** The log cannot show which wire was held or which board held it. Nobody has checked whether the RP2350's I2C controller refuses to start a transfer while SDA is low, and the guard has freed every hold so far, 32 of them by 2026-12-16, but never met one that lasts. The next stuck bus can show which wire is held. Sources: [A stuck bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-stuck-bus), R1, R7.
- **Why the PMSA003I tears frames.** The torn bytes fit an extra clock edge, which an oscilloscope on SCL at the sensor's connector could confirm. Nobody has checked whether the data manual's 2.7 V is an input threshold, which pull-ups channel 4 has, or whether the other boards filter 50 ns spikes. Nobody has measured how long the sensor takes to boot or found why it takes SDA during the PCA9548's read-back. Sources: [PMSA003I](https://github.com/synmux/miasma/wiki/PMSA003I), [Multiplexer](https://github.com/synmux/miasma/wiki/The-I2C-bus#multiplexer), R7.
- **The AS3935's antenna tuning.** The wrapper uses 96 pF from DFRobot's examples, and nobody has measured this board. It needs an oscilloscope on the IRQ pin. Sources: [AS3935](https://github.com/synmux/miasma/wiki/AS3935), R10, R11.
- **The AS3935's register.** Three things are still unknown: whether a read clears a lightning event, as it does a disturber; how long an unread event stays; and whether a disturber replaces an unread strike. No real strike has reached Miasma. A lightning tester might settle the first, but nobody has checked that it works with the SEN0290. A `TODO` in `miasma/sensors/as3935.py` marks the first. Sources: [AS3935](https://github.com/synmux/miasma/wiki/AS3935), [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout), R5, R12.
- **The AS7343's undocumented behaviour.** The datasheet does not say whether turning SP_EN off and on restarts at the first cycle of SMUX, the chip's sensor multiplexer, how sticky AVALID is, or what the registers keep. Sources: R5.
- **The DS3231's drift.** Its drift over weeks is unmeasured, and it was 2 s slow both times that network time checked it on 2026-12-17. Network time now corrects it every day. Sources: [DS3231](https://github.com/synmux/miasma/wiki/DS3231), R5, R13.
- **The `ticks_ms()` wrap.** The tick counter wraps after about 12.4 days, and no soak test has run that long. Sources: [Serial console](https://github.com/synmux/miasma/wiki/The-application#serial-console), R12.
- **A real hang and `drain()`.** The 5 ms wait gets lines out before a C driver blocks, but the bus has not stuck since that wait went in. Sources: [Serial console](https://github.com/synmux/miasma/wiki/The-application#serial-console).
- **Characters outside ASCII.** `°` draws in bitmap6 at scale 2, `µ` draws blank, and nobody has checked the rest. Sources: [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout).
- **A flipped `verdict` on a Presto.** Only the tests have switched a reading in or out of the overall verdict, the switch that the config file has had since 2027-01-02. It needs a Presto that runs a build with it, and syn's word, because the file goes to both. Set CO2's `verdict` to `false` in `config/config.json`, run `just logger`, then `just config`. The log should say `config: CO2 no longer counts towards the overall verdict`, and the CO2 tile should keep its level. Set it back afterwards. Sources: [Which readings count](https://github.com/synmux/miasma/wiki/Verdicts#which-readings-count).
- **Telemetry timings.** Nobody has timed a telemetry build on the Presto. Sources: [The config file](https://github.com/synmux/miasma/wiki/Network#the-config-file), R8.
- **A real card that stays busy.** Only the simulated card has stayed busy for longer than `WAIT_LIMIT_MS`, 600 ms. Two real cards came back every time, but neither went that far. No test can make one do it, so look for `microSD card lost: the microSD card was still busy` in the logs. Nobody has tried a card that isn't FAT32 in a real Presto, either: Miasma should say so in the log and run without it. Sources: [A card that fails](https://github.com/synmux/miasma/wiki/Storage#a-card-that-fails).
- **More than two access points in a scan.** The Wi-Fi test's scan buffer holds about two access points of one name, and nobody has seen what the radio returns when more are in range. Sources: [Scanning without a wait](https://github.com/synmux/miasma/wiki/Network#scanning-without-a-wait).
- **MicroPico's upload against the flash.** That it would hang a Presto whose display runs comes from reading its source. Nobody has tried it, and a try belongs on the second Presto, under a watchdog. Sources: [Storage and the flash](https://github.com/synmux/miasma/wiki/Storage#storage-and-the-flash).
- **The bus-reset co-processor's unknowns.** Nobody has checked how a QT Py RP2040 takes 3.3 V with its USB port plugged in. Nobody has checked the pull-up on the PCA9548 board's RST or the level at the PMSA003I's reset input, through its diode, either. Nobody knows either whether freeing the bus lets a hung C driver finish, or whether the bus pull-ups feed boards whose power is cut. They matter only if the co-processor is built. Sources: [A co-processor that resets the bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-co-processor-that-resets-the-bus), R2.
- **Alerts and footnotes in the wiki.** Nobody has tried them there. Sources: [Formatting](https://github.com/synmux/miasma/wiki/Editing-the-wiki#formatting).

## Designed or planned, not built

### Split the history's write to the card

**Waits for:** a sign that it matters, such as a screen that visibly stalls.

A healthy card sometimes pauses for about 0.1 s while it tidies up. On 2027-01-01 a new card did so three times in one write of 12 blocks, and that step took 469 ms, over the 350 ms of `RUN_BUDGET_MS`. Nothing was lost: the screen and the AS3935's poll came a little late.

`replace_file_text_steps()` in `src/miasma/storage.py` writes the whole text in one step. It could write 2 KB at a time and yield between the pieces, which leaves room for about one pause in each. The file then stays open across calls, so close it in a `finally`, and check what happens when the card goes, or the generator is dropped, between two pieces. The fake card in `tests/fake_sd_card.py` pauses with `write_busy_ms` and `stay_busy()`. `HistoryStore.save_steps()` and the three steps that AGENTS.md mentions change with it.

### Compile the releases to `.mpy`

**Waits for:** syn, who chose `.py` files for now.

Importing the application takes about 10 s of the 36 s to the first reading, and most of that is compiling source on the Presto. `host/release.py` could run the pinned `mpy-cross -march=armv7emsp`, as `just compile` does, and pack the results. Check that a traceback still names files and lines, that the boot stage and `APPLICATION_PARTS` in `miasma.start` find the modules, and that `FIRMWARE` keeps a release away from a firmware with another `.mpy` version.

### Judge gas by a baseline that keeps learning

**Waits for:** syn, to say when to build it, and for a check that the sensor is sound.

syn took gas out of the verdicts on 2027-01-01, because its reading wanders too much for fixed numbers, and chose a learned baseline that keeps learning as the way back in. Until then, gas has a level only when the config file gives `verdicts.gas_kohm`, so leaving that key out keeps it out of every verdict. A running Presto keeps the old levels until it has loaded the new file, and then logs `config: gas limits removed`. The Verdicts tile then shows the resistance alone, once the sensor has settled. Since 2027-01-02 a file can also keep the boundaries and set `"verdict": false` beside them, which shows the level on the tile and keeps it out of the overall verdict. `config/config.example.json` does that with its example numbers, and a release from before that day ignores the key and counts the gas, so leave the whole reading out of the live file while a Presto runs one.

What the dev Presto's card logs from 2026-12-17 to 2027-01-01 showed, over 14.2 days of judged minutes:

- A day's median rose from about 51 to 114 kohm, and nobody knows why. The sensor does react: a known use of isopropyl alcohol took the five-minute mean 53% below a learned baseline. The example numbers would have called that `fresh` throughout.
- A baseline learned in the first hour and then left alone goes stale. After a week's run, the reading stood 59% above it. So the baseline has to go on learning, and to last across restarts, or a Presto that restarts in bad air learns that air as ordinary.
- It should judge falls only, and log rises without judging them. Judging rises would flag ordinary air: the reading was more than 25% above a first-hour baseline for 26% of the time.
- A line 15% below a baseline that went on learning gave 32 alarms, and one 25% below gave 15. Only one of the 15 has a known cause. Both lines were chosen after seeing these logs.

**First, check the sensor.** Run a second BME690 beside it in the same air for some days: if only one of them drifts, suspect that sensor, and if both do, a baseline has to follow the drift.

**Then repeat the replay on new logs.** It judged the mean of the last five one-minute means, as `_gas_verdict()` in `src/miasma/verdicts.py` does, from 30 minutes after each start. The first baseline was the median of minutes 30 to 60. Its logarithm then moved towards the reading's with a time constant of 12 hours, and stopped while the reading was below the line, for 180 minutes at most. Sensirion's Gas Index Algorithm uses the same two times.

**Then build it.** Keep the baseline on the microSD card, never the flash, and through `HistoryStore` in `src/miasma/history.py` if it joins the saved history. Start silently, logging the level that it would give. Before it decides a verdict, four weeks of logs have to show that it catches real events and stays quiet through showers and cooking. syn then chooses the line, the level that a fall gives, and whether a rise ever counts. Sources: [Gas](https://github.com/synmux/miasma/wiki/Verdicts#gas), [The config file](https://github.com/synmux/miasma/wiki/Network#the-config-file), R12, R17, R18, R30.

### Smaller plans

- **Updates for the sensor co-processor.** Nobody has designed a way to update the co-processor's own files. If it is built and goes to Mog, it needs a boot stage and releases of its own, with the Presto passing its pack over the UART. Sources: [Updating it](https://github.com/synmux/miasma/wiki/Sensor-co-processor#updating-it).
- **The colour temperature on real light.** Since 2026-12-31 the Light page and Home's light tile show a colour temperature, and `verdicts.light_kelvin` judges by it when the config file gives boundaries. Nobody has checked the number against a lamp of known temperature. syn's tunable lamp favours ESPHome's matrix, which Miasma prefers, over Miasma's own, and daylight sits close to where it should with it, but nobody recorded that lamp's range, and both matrices probably read it too high. A halogen bulb at its rated voltage is the easiest, near 2700 K to 3000 K. Sources: [The colour matrix](https://github.com/synmux/miasma/wiki/AS7343#the-colour-matrix), [Light](https://github.com/synmux/miasma/wiki/Verdicts#light), R20.
- **The bands' relative scale.** `PEAK_RESPONSIVITY_COUNTS` puts every band on one scale. Read together, the datasheet's Figures 8 and 11 suggest that it overstates the light at 405 nm and 425 nm by three or four times, and the near infrared by about six, and understates 745 nm by about four. That would skew the Light page's chart and, slightly, the blue share. It does not touch the colour temperature. Changing it means recalibrating `BLUE_SHARE_LIMITS`, and nobody has seen the skew on real light. Sources: `frontend/tools/light_model.py`.
- **Light calibration on the device.** syn plans a calibration from the engineering screen, with the curves stored on the microSD card. `miasma.light_matrix` looks for a calibrated matrix first, but only on the flash, which nothing may write while the display runs, so the calibration needs a path on the card. Sources: [Light](https://github.com/synmux/miasma/wiki/Verdicts#light), [The colour matrix](https://github.com/synmux/miasma/wiki/AS7343#the-colour-matrix), R19.
- **The live page's own verdict.** syn's private page of live readings, which is not in this repository, works out its headline in a `worst()` of its own. That has a fixed list of readings, every one but the pressure, and ignores the config file's `verdict` switches, so its headline differs from the Presto's once one is flipped. The page already holds the file's `verdicts`, so `worst()` can read each `verdict`, with the pressure off and the others on where the file has none. Each new version asks syn for full access to the Mac again, so it waits for the page's next change. Sources: [Which readings count](https://github.com/synmux/miasma/wiki/Verdicts#which-readings-count).
- **A readout that stops reopening a sticky channel.** After a PCA9548 reset, a board that keeps holding its wire sticks the bus again at its row's next retry. Nobody has written a readout that stops reopening such a channel. Sources: [A co-processor that resets the bus](https://github.com/synmux/miasma/wiki/The-I2C-bus#a-co-processor-that-resets-the-bus).
- **A touch interrupt.** A tap or swipe that falls wholly inside a blocking sensor read is lost, about 6% of short taps by estimate. The FT6236's INT pin, GPIO 32, and the driver's interrupt mode could catch them, and nobody has tried it. Sources: [Navigation](https://github.com/synmux/miasma/wiki/Screens-and-navigation#navigation), R19.
- **A compass heading.** The LIS3MDL reports the field with the board's offsets in it, 65.3 µT against about 49 µT expected on 2026-12-14. A heading needs offset calibration and tilt correction from the LSM6DSOX, and the wrapper leaves both to an application that does not exist yet. Sources: [LIS3MDL](https://github.com/synmux/miasma/wiki/LIS3MDL), R5.
- **A flash that refuses writes.** `host/test_flash_writes.py` finds writes to the flash in Miasma's own code, and in the drivers and frozen modules whose source it can read. It can't see one behind `getattr()` or `exec()`, or one inside the firmware's C code. A block device in front of the flash that refuses writes and erases could. Mounting it read-only isn't enough, because making a folder and overwriting a file still erase. syn chose the test without the block device on 2027-01-01. Sources: [pull request 15](https://github.com/synmux/miasma/pull/15).

## Tech debt in the code and tools

- **History lost on a planned restart.** The `restart` command, and a restart for an update, flush the log and the card log, then reset without saving the history, so up to 15 minutes of minute means go. A save goes to the card, which is safe while the display runs. Sources: `finish_before_restart()` in [`src/miasma/app.py`](src/miasma/app.py), R15.
- **The card log's flush grows with its file.** Each flush opens the day's file again, and the file system walks its clusters to the end. Opening a 9.7 MB day file took 44 ms on 2026-12-20, and a 19.5 MB one 66 ms. An append of 2.6 KB took 44 ms to a new file and about 72 ms to one of 8 MB, about 3 ms more for each MB. A flush has an idle call to itself, but a busy day's file reached 19.5 MB on 2026-12-17. Hourly files, or a file kept open between flushes, would hold the cost flat. Sources: [How a page is drawn](https://github.com/synmux/miasma/wiki/Screens-and-navigation#how-a-page-is-drawn).
- **An uncaught touch error.** After 10 failed reads the FT6236 driver raises `OSError` from `touch_poll()`, `update()` and `partial_update()`, and nothing in Miasma catches it, so Miasma crashes. The boot stage restarts it, and a panel that never answers then crashes every release in turn, as [Trial boots and rollback](https://github.com/synmux/miasma/wiki/Over-the-air-updates#trial-boots-and-rollback) says. Sources: [The application](https://github.com/synmux/miasma/wiki/The-application).
- **A timed call announced as untimed.** In `Scd41.wake()`, the wake-up command goes through `machine.I2C`, which has a timeout, but `_run()` defaults to `untimed=True`. So the console logs a no-timeout call that is not one, and the guard waits 5 ms more. The fix is to pass `untimed=False` for that one call. Sources: `Scd41.wake()` and `_run()` in [`src/miasma/sensors/scd41.py`](src/miasma/sensors/scd41.py), [SCD-41](https://github.com/synmux/miasma/wiki/SCD41), R21.
- **The AS3935's settings are never rechecked.** A chip that resets on its own loses its tuning and calibration, and `poll()` never reads its settings back. Sources: [`src/miasma/sensors/as3935.py`](src/miasma/sensors/as3935.py), R10.
- **Home's interference notice ignores noise.** The notice counts disturbers only, so a run of "noise too high" events leaves Home silent. Sources: `home_notice()` in [`src/miasma/views.py`](src/miasma/views.py), R8.
- **The DS3231's 32 kHz output.** The output is on from power-up, and the Presto does not use it. Nothing calls `set_32khz_output(False)`, which saves a little current. Sources: [DS3231](https://github.com/synmux/miasma/wiki/DS3231).
- **"wrong password" in the log.** `FAILURE_REASONS` in `src/miasma/wifi.py` words the radio's status -3 as "wrong password", but the radio gives that status for any authentication that fails. Four logs of the second Presto, from the night of 2026-12-31 and the day after, show a first join that failed with it and a next one that worked with the same password. A new wording would mislead less, such as "the password was refused, or a message was lost". `tests/test_wifi.py` looks for the two words. Sources: [The Wi-Fi test](https://github.com/synmux/miasma/wiki/Network#the-wi-fi-test).
- **A slow run of the screen has no name.** The heartbeat says only `slowest run 703 ms by screen`, which can be a page drawn in full, a write to the card or a refresh. The first card's three slow calls on 2027-01-01, and some of up to 484 ms the night before, stay unexplained for that reason. `Ui.idle()` knows which job it did and could return its name, for `note_activity()` in `src/miasma/live_readout.py` to log, such as `screen (card)`. Sources: [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout), [A card that fails](https://github.com/synmux/miasma/wiki/Storage#a-card-that-fails).
- **Repeated failure announcements.** A row whose build succeeds and whose read then fails the same way announces the failure at every retry, as [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout) records. The audit of 2026-12-15 left that to syn, and no answer is on record. Sources: R21.
- **The allocation rate.** By the soak test of 2026-12-19 Miasma allocated about 2.5 MB a minute. `CollectionSchedule` keeps the collections out of the rows' way, but nothing has reduced the allocation. On 2026-12-20 the screen's refresh worked out Home's regions again every second, in about 55 ms, whether anything had changed, which makes it one place to look. Sources: [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout), R9.
- **`just commit` and `just push` after `just up`.** `just up` puts `docs/` at the newest wiki commit on GitHub, whichever one the code records. When that moves it, `docs/` sits on no branch and its local `master` is behind, so `just commit` refuses a change to the wiki, and `just push` a pointer to one of those commits, until somebody runs `git -C docs switch master` and `git -C docs merge --ff-only origin/master`. `switch_wiki_to_master()` in `host/commit_and_push.py` could do that itself when `master` is an ancestor of the commit that `docs/` is on, because moving it forward then loses nothing. `git -C docs switch -C master` at that commit keeps the uncommitted changes. `push_all()` needs the same step before it looks for the recorded commit on `master`. In `host/test_commit_and_push.py`, `test_refuses_a_wiki_that_sits_on_another_commit` puts the wiki one commit ahead of `master`, which would then work, so give its `master` a commit of its own, and add a case for each recipe that moves `master` forward. Then take the two commands out of [Update a checkout](https://github.com/synmux/miasma/wiki/Development#update-a-checkout).
- **`just release` and `just config` know two Prestos.** Every USB recipe takes any name under `devices` in `config/config.json`, but `BENCH` and `MOG` in `host/release.py` are fixed, as the two jobs differ: `bench` gets a new release, and `mog` the one that `bench` has confirmed. It matters only once there is a third Presto. Then let `release` and `config` take any name from `parse_names()` in `scripts/presto_names.py`, treat every one but `bench` as `mog` is treated now, in `main()`, `promote()` and `_read_config()`, and have `just config` without a name go through them all, `bench` first. The cases in `host/test_release.py` then need a third name.
- **Releases called `-dirty` because of a backup or the config file.** `build_release()` in `host/release.py` adds `-dirty` to the commit for any uncommitted file outside `docs/`. A new archive in `backups/` counts, so the second `just cycle` in a row marks a clean build as dirty. An uncommitted edit to `config/config.json` counts too, since git has tracked it from 2027-01-01, and no release holds it. Leave both out there, as `_without_wiki()` does for the wiki, and add a case for each to `host/test_release.py`. `publish()` must go on refusing an uncommitted config file, because it uploads it.
- **A trailing comma stops `just config`.** Miasma's JSON parser takes a trailing comma in `config/config.json`, and Python's doesn't. So `read_config_file()` in `host/config_file.py` passes the file to Miasma's parser, which accepts it, and then fails in `json.loads()` with a traceback where `just config` and `just release` should print `error: ...`. Nothing goes out. Catch `ValueError` there and raise `ConfigFileError`, with a case in `host/test_config_file.py`.
- **Update messages that say the wrong thing.** In `src/miasma/update_check.py`, `installs that failed so far: N` prints `update_tries`, which counts every restart for an update that brought no release, a rehearsal or an old request included. `nothing newer than release N` also names a release that this Presto rejected, although that one is newer than the release that runs. Only the wording is wrong.
- **The trust bundle's failure message.** `_bundle_failed()` in `src/miasma/network_service.py` always ends with `with the built-in roots meanwhile`. Once a bundle has loaded, a failed check leaves that bundle in use, so the words are wrong from then on.
- **Ages that go wrong after 6.2 days.** `MqttLink.status_text()` and `WifiLink.up_for_ms()` take the age of a connection with `time.ticks_diff()`, which turns negative past half the counter's range. A link that stays up that long shows a negative age in the heartbeat, and 0 on the engineering screen. Nothing acts on the number. `running_ms()`, which never wraps, fixes it.
- **The system tab's widest label.** `WIDEST_LABEL` in `src/miasma/engineering_screen.py` is `telemetry`, and sets where the values start. The system tab's `card fault` is longer, 108 px to 96 px by the font's widths, so it should touch its value. Nobody has seen it on the glass, because it needs a card that failed.
- **A strike's distance reaches the telemetry late.** The AS3935's probe takes a strike's distance for its own row at once, but publishes the storm distance only at its next 10 s reading, so a telemetry document in between holds the old `storm_distance_km`. Sources: `As3935Probe` in `src/miasma/readout_probes.py`.
- **Rectangles outside `miasma.layout`.** AGENTS.md wants every rectangle there, but `src/miasma/pages.py` holds five: the header, History's value and its chart's two, and Light's well. Move them.
- **Code that nothing uses.** These are `light_level()` in `src/miasma/light.py`, which only its tests call, `share_text` on the Light page's view, which nothing sets although `pages.py` would draw it, the `title` of `HistoryView`, which nothing reads, and the gas entry of `TREND_DEAD_BANDS` in `src/miasma/views.py`, because Home has no gas tile.
- **`just fix` formats syn's notes.** Its `prettier --write .` covers `humans/`, which only syn writes. The notes match prettier's style today, so it changes nothing. A `.prettierignore` that names `humans/` would make sure, if syn wants that.
- **Comments that have fallen behind the code.** Only text changes, so `just check` is enough. The ones in `src/miasma/` are:
  - `connection.py` says that the network runs in the idle hook. It runs in the background hook.
  - `bus.py` says that a stuck C driver stops Miasma for good. The watchdog resets the Presto within 16 s, except under `just run`.
  - `card_log.py` has a flush that falls due with a save wait for the next tick. It waits until the save's three steps are done.
  - `console.py` says that `just logger` collects lines for up to a second, which it stopped doing on 2027-01-01, and that `src/main.py` imports it first, which is true of `just run` alone.
  - `conditions.py` gives a source three or four of its read intervals before its reading is stale. They are four or five, and ten for the ICP-10125.
  - `readout_probes.py` says that every probe publishes its readings. The LSM6DSOX's, the LIS3MDL's and the DS3231's don't.
  - `verdicts.py` has PM2.5 wait for an hour of history before `poor`. `PARTICLES_CONFIRM_MIN_MINUTES`, 45, is enough.
  - `navigation.py` has the panel read untouched for half a second between taps. `CONTACT_SETTLE_MS` is 160 ms.
  - `live_readout.py` shows a heartbeat without the time between watchdog feeds.
  - `device_identity.py` says that the Prestos share the config file. Each has its own copy of it.
  - `sensors/as7343.py` has the irradiance scaled by the typical responsivity. It divides by `PEAK_RESPONSIVITY_COUNTS`.
  - `engineering_screen.py` names only the network tab as one that shows the network's name, and so does `host/screenshot.py`. The Wi-Fi test tab does too.
  - `data/esphome/README.md` says that the folder stays on a Presto until somebody deletes it. That is true of `/factory` alone.
  - Outside `src/`, `tests/fake_secrets.py` says that the real file is in `src/`. It is in `secrets/`.
- **The LIS3MDL driver is archived.** jposada202020 has archived the repository and marked the driver deprecated, so it gets no fixes. If it disappears, its files move into `src/micropython_lis3mdl/`, and ruff's complaints about them need fixing or excluding. Sources: [Drivers for the bill of materials](https://github.com/synmux/miasma/wiki/The-Presto#drivers-for-the-bill-of-materials).
- **The LSM6DSOX driver has no pin of its own.** It follows `micropython_lib_ref`, so it moves only with the firmware's micropython-lib unless it gets its own ref. Sources: [Drivers for the bill of materials](https://github.com/synmux/miasma/wiki/The-Presto#drivers-for-the-bill-of-materials).
- **Names-only stubs.** The 43 generated stubs in `stubs/device/` carry a `TODO` to replace their placeholder signatures, and real signatures come only from hand-written stubs. `tools/describe_modules.py` also has a `TODO` for unit tests of its rendering functions. Sources: [`tools/describe_modules.py`](tools/describe_modules.py), [How imports resolve](https://github.com/synmux/miasma/wiki/Development#how-imports-resolve).
- **The sensor check screen has no test.** Its layout is checked only on the Presto. Sources: [Screenshots and tests](https://github.com/synmux/miasma/wiki/Screens-and-navigation#screenshots-and-tests).
- **Unused WebSocket ports.** `config/config.example.json` still lists the `ws` ports, which the TCP-only MQTT client never uses. Sources: [The config file](https://github.com/synmux/miasma/wiki/Network#the-config-file), R13.
- **The mpstubs project manager.** The MicroPython project manager was set aside on 2026-12-10 because it fell inside the 7-day cooldown. It has cleared the cooldown since, and nobody has looked again. Sources: [Package managers](https://github.com/synmux/miasma/wiki/Development#package-managers).
- **Trunk in `just lint` and `just fix`.** syn added Trunk to both recipes on 2027-01-01 (commit 87ec801) and took it out again the same day, to deal with later. It waits for syn. The repository has no `.trunk/` folder, so every `trunk` command stopped with "Please run 'trunk init'", and with it `just check` and `just release bench`. Bringing it back takes:
  - `trunk init` at the root, and a commit of the `.trunk/` folder that it makes. Look through the linters that it turns on first: ruff, prettier and DevSkim already run here with settings of their own, and the generated files and vendored drivers must stay out of its reach, since `trunk fmt -a` rewrites what it is allowed to touch.
  - The recipes in the [`justfile`](justfile): `trunk check -a` at the start of `lint`. In `fix`, `trunk check -a --fix` before ruff's fixes, then `trunk fmt -a` and prettier, with `ruff format` last.
  - A stand-in for `trunk` in [`host/test_justfile.py`](host/test_justfile.py), whose folder has no `.trunk/`, so that `test_a_release_for_the_bench_is_checked_first` can run `check`.
  - Trunk on every computer that runs `just check`, and a line about it in AGENTS.md and on the wiki's [Development](https://github.com/synmux/miasma/wiki/Development) page.
  - The setup script of the cloud environment, which ends in `trunk install`. Without the folder that fails in the same way, so until then the line does nothing useful.
- **DevSkim's matches on older lines.** About 60 lines from before the scanner was added match its rules, and it reports them whenever a pull request touches their files. Run it over `main` once, fix what is real, and give the rest an inline `DevSkim: ignore` comment with the rule's number, which is what syn chose for the lines found on 2027-01-01. `host/release.py` has examples.
- **The DevSkim action's pin.** The workflow pins the action by commit, but the note of 2026-12-17 found that its Dockerfile uses floating tags, so the pin does not fix what runs. Nobody has checked the version in use now. Sources: R24.

## Documentation that has fallen behind

- **The design system's READMEs.** `frontend/README.md` and `frontend/design-system/README.md` say that the next tap leaves the engineering screen, and the second says that a swipe does too. Since 2026-12-18 only a tap in its middle third does, and swipes turn its tabs. The second README and `components/Notice/preview.html` also quote an older interference notice: Home's tile now says `Interference` and `Move the sensors away`. `components/LightScreen/README.md` looks for "Verdicts" in the repository's README, and it is a page of the wiki now. Sources: [Navigation](https://github.com/synmux/miasma/wiki/Screens-and-navigation#navigation).
- **Old hardware in the research notes.** Several research notes describe wiring and power that have gone: the passive hub, the Qw/ST Pad, the battery, the OLED, and a BME280. Only R4 warns that older notes describe the earlier wiring. Sources: R4, R5, R25, R26, R27.
- **Comments that still credit `just mip` with the drivers.** Each release has carried the third-party drivers since the boot stage arrived on 2027-01-01, so nobody has to install them with `just mip <package>`, which still installs whatever package it is given. Five places say otherwise: the comment on `extraPaths` in `pyproject.toml`, the docstring of `DriverMissingError` in `src/miasma/sensors/common.py`, the comment above `DEVICE_CODE_DIRECTORIES` in `host/test_flash_writes.py`, the docstring of `tests/run_tests.py`, and the comment above the driver imports in `tests/typecheck_environment.py`. Each should say that a release carries them in its `lib/`. Only text changes, so `just check` is enough. Sources: [Releases and the boot stage](https://github.com/synmux/miasma/wiki/Over-the-air-updates#releases-and-the-boot-stage), `host/release.py`.

## Accepted limitations

The design accepts these as they stand. They are here so that nobody reports them as new.

- **TLS handshakes block.** mbedtls does each step of a handshake in one call, which takes up to about 0.9 s, past `RUN_BUDGET_MS`, and the longest network tick seen was 1.3 s, during a CA fetch or a handshake. syn accepted a stall of about 2 s every 10 minutes on 2026-12-17, and an AS3935 poll can wait behind it. Sources: [How it shares the loop](https://github.com/synmux/miasma/wiki/Network#how-it-shares-the-loop), R13.
- **Long runs that delay the AS3935.** An AS7343 read that never gets a result holds the loop for about 1150 ms. After a failure, a rebuild can push an AS3935 poll to about 830 ms after the last one. Sources: [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout).
- **Lost commands.** Commands travel at QoS 0, so one sent while the Presto has no MQTT session is lost. A Presto with no config file loaded takes no command at all, `check_config` included, until a routine check loads the file. Sources: [Commands](https://github.com/synmux/miasma/wiki/Network#commands), R16.
- **History in RAM.** While no microSD card works, the history lives in RAM and a restart loses it. Sources: [Storage](https://github.com/synmux/miasma/wiki/Storage).
- **A history saved ahead of the clock is replaced.** When the clock is behind the time of the saved history, Miasma refuses the file and replaces it at the next save, so a day of charts goes. That needs a DS3231 that is wrong by more than the time since the save, because the save got its time from the same clock. Keeping the file until the clock catches up would need a rule for a date far in the future, which would otherwise stop every save. Sources: [History](https://github.com/synmux/miasma/wiki/Conditions-and-history#history), a review of [pull request 18](https://github.com/synmux/miasma/pull/18).
- **The card log starts late.** Lines wait in RAM until the clock is set, so a boot that hangs or crashes during the splash screen or the sensor check leaves nothing in the card log, and nor does a trial that runs out of time then. Sources: [The card log](https://github.com/synmux/miasma/wiki/Storage#the-card-log), R8.
- **Sensor caveats.** The SCD-41's self-calibration assumes a weekly airing. The PMSA003I reads high outdoors, and Miasma applies no correction. The AS7343's irradiance is rough. Sources: [Caveats](https://github.com/synmux/miasma/wiki/Verdicts#caveats), [AS7343](https://github.com/synmux/miasma/wiki/AS7343).
- **Fixed ambient temperature for the BME690's heater.** The binding fixes it at 20 °C, so the plate's real temperature drifts as the room warms or cools. Sources: [BME690](https://github.com/synmux/miasma/wiki/BME690).
- **Small timing slips.** About 1 in 50 LIS3MDL reads mixes axes from two samples, `save_system_clock()` can leave the DS3231 up to a second behind, and the PMSA003I's settling countdown runs again after a reset of the Presto alone. Sources: [LIS3MDL](https://github.com/synmux/miasma/wiki/LIS3MDL), [DS3231](https://github.com/synmux/miasma/wiki/DS3231), [Live readout](https://github.com/synmux/miasma/wiki/The-application#live-readout).

## Dates to remember

- **WE6 expires on 2029-10-24.** `miasma.trust` trusts WE6, the intermediate that issues the bucket's certificate, to speed up the handshake. Replace it when the bucket's certificate comes from another issuer, and by 2029-10-24 at the latest. Sources: [HTTPS](https://github.com/synmux/miasma/wiki/Network#https), R13.

## Research notes

syn's private notes in Basic Memory, by title, with the date each was last updated:

- R1: Miasma stuck I2C bus in the overnight soak test and the bus guard (2026-12-16)
- R2: Miasma co-processor that resets a stuck I2C bus (2026-12-15)
- R3: Miasma passive I2C hub, and how to bring it back for a GPIO expander (2026-12-15)
- R4: Miasma wiring without the Qw-ST Pad and passive hub (2026-12-15)
- R5: Miasma sensor driver audit and datasheet facts for MicroPython wrappers (2026-12-14)
- R6: Miasma PMSA003I driver port and frame measurements (2026-12-16)
- R7: Miasma overnight soak test of 2026-12-16 and PMSA003I torn frames (2026-12-16)
- R8: Miasma overnight soak test of 2026-12-17 from the card log (2026-12-19)
- R9: Miasma overnight soak test of 2026-12-19 and the slow history load (2026-12-19)
- R10: Miasma AS3935 false lightning strikes (2026-12-16)
- R11: Lightning detection options resilient to electrical noise (2026-12-16)
- R12: Miasma live readout design and Presto timing measurements (2026-12-15)
- R13: Miasma Wi-Fi, HTTPS config and MQTT groundwork (2026-12-18)
- R14: Miasma over-the-air update design and MicroPython OTA research (2026-12-15)
- R15: Miasma retrospective config keys and MQTT commands check (2026-12-18)
- R16: Miasma AGENTS rule for config keys and MQTT commands (2026-12-19)
- R17: Miasma configurable verdict thresholds design (2026-12-18)
- R18: Miasma verdict thresholds and their sources (2026-12-17)
- R19: Miasma four-page UX and engineering screen (2026-12-19)
- R20: Miasma design system with Catppuccin Latte, Mocha and lime (2026-12-16)
- R21: Miasma README and AGENTS claim audit against the code (2026-12-15)
- R22: Miasma AGENTS and README split into docs (2026-12-19)
- R23: GitHub wiki format and Miasma's docs move into the wiki (2026-12-19)
- R24: Dependabot for uv projects needs the uv ecosystem only (2026-12-17)
- R25: Pimoroni Presto spare pins, LiPo Amigo Pro charge current, and I2C sound options (2026-12-14)
- R26: Presto BME280 reads -40.0C behind PCA9548 mux - address collision at 0x76 (2026-12-10)
- R27: MicroPython drivers for SSD1306 OLED, LSM6DSOX and LIS3MDL IMU, and MAX17048 on the Presto (2026-12-14)
- R28: Miasma sensor check screen and Presto MicroPython findings (2026-12-14)
- R29: Miasma AGENTS prompt audit against Claude Opus 5.5 (2026-12-19)
- R30: Miasma known air events for the gas baseline (2027-01-01)
