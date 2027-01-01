# Deferred work

Work that somebody put off or noticed in passing, with enough detail to start on it. An agent that defers something, or finds future work, adds it here. An item leaves when it is done: delete it, and let the commit say how it went.

The wiki's [Deferred work](https://github.com/synmux/miasma/wiki/Deferred-work) page is the wider list, with decisions, hardware and measurements that go back to before this file. [`humans/TODO.md`](humans/TODO.md) is syn's own roadmap, and nothing here repeats it.

Everything below was written on 2027-01-01. "Waits for" says what has to happen first. Nobody starts an item that waits for syn until syn says so.

## Before Mog's Presto leaves

### Put `devices` in the live config file

**Waits for:** syn, who edits that file.

The live file has no `devices` yet, so no Presto has a name, and `just promote` refuses to run. The names must be `bench` and `mog`, because `host/release.py` looks for exactly those. `remote/config.example.json` shows the shape, and [Which Presto is which](https://github.com/synmux/miasma/wiki/Network#which-presto-is-which) says how to find a Presto's identifier. Releases from before 2027-01-01 ignore the key, so adding it early does no harm.

### Try two Prestos side by side

**Waits for:** both Prestos on one computer, and `devices` in the live file.

Telling two Prestos apart has only run in tests. Still to try:

- the hostname that the router shows for each one
- `just cycle`, `just logger` and `just screenshot` with both plugged in: each must stop and list the two until `PRESTO_PORT` names one
- `just deploy` with the other Presto's secrets file, which must stop before it writes anything
- `just release`, then `just promote`, which must wait until `bench` reports the release as confirmed
- how long `miasma.strict_json.parse_json()` takes on a config file of about 900 bytes. It walks the text byte by byte in the loop's background hook, so it must fit `RUN_BUDGET_MS`. Time it with `time.ticks_us()` under `just run`.

Record the results on the wiki, and close "Two Prestos that tell themselves apart" on its Deferred work page.

### Cut the power during a real install

**Waits for:** somebody at the plug, or a smart plug or USB hub that a script can switch.

Every power cut so far was on the simulated flash of `tests/power_cut_flash.py`. On the second Presto:

1. Publish a small change with `just release`, which needs syn's approval, and send `check_update`.
2. Keep `just logger` running. Once the restart shows the installer at work, cut the power.
3. Do that once in the download, once while the files are written, and once in the first start on trial.
4. Each time, the Presto must end on a good release with nobody touching it, and `/releases` must hold no directory ending in `.partial` after the next install.

The same runs answer two more questions: whether the note in `machine.mem_backup()` is gone after a power cut, and what the reset button does to it. `boot_stage/note.py` reads it, and the start's first log lines say which reason it found.

### Soak the release that will ship

**Waits for:** the last change to `boot/`, and syn, who starts soaks.

No update can replace the boot stage or the factory release, so they get a soak of their own, in the build that leaves. Run `just soak` with that Presto's secrets file, for a night at least. It passes when the boot count stays at 0, the log has no traceback and no restart, and the heartbeat's longest time between watchdog feeds stays well below 16 s.

Two things need longer runs than any so far, and the second Presto can do both. A release published at the start of a soak also covers the monitor's second update check, six hours after the first. A trial that reaches its 24 hours needs a day on which the release can join Wi-Fi but not reach the bucket, for instance with the hostname blocked in the router: it must be set aside, and go on trial again later.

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

## Hosting

### Move the config file to the bucket

**Waits for:** syn, who agreed to the move and will say when.

The config file is a static file on syn.horse. The releases already live in the R2 bucket, and [Hosting](https://github.com/synmux/miasma/wiki/Over-the-air-updates#hosting) describes the plan.

1. Check that the bucket's `ETag` is the same for a GET and for the HEAD after it, because `get_if_changed()` compares the two.
2. Upload the file with `put()` from `host/bucket.py`, as `application/json`, and with the cache setting that the manifests have. Read it with `miasma.remote_config.parse_config()` first, so that a broken file never goes up. A recipe for this would keep syn out of Cloudflare's dashboard. It needs the same `.env` and 1Password approval as `just release`.
3. Change `CONFIG_URL` in `src/miasma/remote_config.py` and in `host/release.py`, and the tests and wiki pages that name the address.
4. Look at the handshake. The bucket's certificate comes from WE6, and syn.horse's from WE1, which `miasma.trust` holds to cut the longest step from 1460 ms to 628 ms. Once nothing fetches from syn.horse, put WE6 in WE1's place, taken from Google Trust Services and with its SHA-256 in `TRUST_ANCHOR_FINGERPRINTS`.
5. Keep the copy on syn.horse, and edit both, until every Presto runs the new address.

### Judge each Presto by its own numbers

**Waits for:** a decision by syn.

Both Prestos read one set of `verdicts`. The pressure's boundaries depend on the height that a Presto stands at, and gas resistance differs from sensor to sensor, so numbers that suit one can be wrong for the other. Each Presto knows its name from `devices`, so an entry there could carry `verdicts` of its own that replace the shared ones reading by reading. `parse_config()` would check both. The limits reach the monitor through the `on_config` that `run()` in `src/miasma/app.py` gives to `NetworkService`, which calls `Monitor.apply_verdict_limits()`, so the merge belongs there, once the service's `_apply_config()` has given the Presto its name. The height gives a hint of the location, and the file is public, so syn has to be happy with that first.

## Smaller things

### Split the history's write to the card

**Waits for:** a sign that it matters, such as a screen that visibly stalls.

A healthy card sometimes pauses for about 0.1 s while it tidies up. On 2027-01-01 a new card did so three times in one write of 12 blocks, and that step took 469 ms, over the 350 ms of `RUN_BUDGET_MS`. Nothing was lost: the screen and the AS3935's poll came a little late.

`replace_file_text_steps()` in `src/miasma/storage.py` writes the whole text in one step. It could write 2 KB at a time and yield between the pieces, which leaves room for about one pause in each. The file then stays open across calls, so close it in a `finally`, and check what happens when the card goes, or the generator is dropped, between two pieces. The fake card in `tests/fake_sd_card.py` pauses with `write_busy_ms` and `stay_busy()`. `HistoryStore.save_steps()` and the three steps that AGENTS.md mentions change with it.

### Compile the releases to `.mpy`

**Waits for:** syn, who chose `.py` files for now.

Importing the application takes about 10 s of the 36 s to the first reading, and most of that is compiling source on the Presto. `host/release.py` could run the pinned `mpy-cross -march=armv7emsp`, as `just compile` does, and pack the results. Check that a traceback still names files and lines, that the boot stage and `APPLICATION_PARTS` in `miasma.start` find the modules, and that `FIRMWARE` keeps a release away from a firmware with another `.mpy` version.

### Keep `-dirty` for changes that are in the release

`build_release()` in `host/release.py` adds `-dirty` to the commit for any uncommitted file outside `docs/`. A new archive in `backups/` counts, so the second `just cycle` in a row marks a clean build as dirty. Leave `backups/` out, as `_without_wiki()` does for the wiki, and add a case to `host/test_release.py`.

### Answer DevSkim on the older lines

About 60 lines from before the scanner was added match its rules, and it reports them whenever a pull request touches their files. Run it over `main` once, fix what is real, and give the rest an inline `DevSkim: ignore` comment with the rule's number, which is what syn chose for the lines found on 2027-01-01. `host/release.py` has examples.
