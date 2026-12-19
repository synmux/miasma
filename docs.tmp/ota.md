# Over-the-air updates

The finished Presto goes to Mog, half a country away from syn, so a bug fix has to reach it over Wi-Fi. This section is the design for that. Nothing in it is built. Miasma has no update code, no release recipe, and no server, and "Open decisions" lists what syn still has to choose.

In outline, the Presto asks a web server for a signed list of the files in the newest release. It downloads the files it lacks into a new directory, and it never touches the release it is running. A small boot stage, which no update ever replaces, starts the new release on trial and returns to the last good one if the trial fails.

## What MicroPython already has

MicroPython has three mechanisms of its own, and none of them fits.

- The package installer, [`mip`](https://docs.micropython.org/en/latest/reference/packages.html), comes closest. A package index names each file by a shortened SHA-256 hash, and `mip` skips a file whose hash already matches, so it fetches only what changed. Its [source](https://github.com/micropython/micropython-lib/blob/ee4bb8ff139e24c42b739935fbd8ec7c4d061e02/micropython/mip/mip/__init__.py) shows the rest. It writes each file straight over the old one, never checks what it downloaded, and reports a failure as "Package may be partially installed".
- WebREPL copies files to a device over Wi-Fi, so the computer has to open a connection to the Presto. A home router refuses that from outside unless someone forwards a port or sets up a VPN.
- The ESP32 port can replace its own firmware over the air, through [`esp32.Partition`](https://docs.micropython.org/en/latest/library/esp32.html). The rp2 port, which the Presto runs, has nothing like it. The RP2350's boot ROM does have the idea built in. It can hold two firmware partitions, and its "try before you buy" boot reverts unless the new firmware confirms itself within 16.7 seconds, as Raspberry Pi's [update example](https://github.com/raspberrypi/pico-examples/blob/master/pico_w/wifi/ota_update/README.md) shows. MicroPython cannot use it. [Issue 16307](https://github.com/micropython/micropython/issues/16307), which asks for it, was still open on 2026-12-15. A [Raspberry Pi forum thread](https://forums.raspberrypi.com/viewtopic.php?t=387146) got MicroPython to boot from a partition only by patching `rp2_flash.c` and building its own firmware, and Pimoroni's image is not built that way.

Five community libraries update a device's Python files. The table comes from reading each one's source on 2026-12-15.

| Library                                                                        | How it updates                                                                                                                                                 | Why it does not fit                                                      |
| ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------ |
| [Senko](https://github.com/RangerDigital/senko)                                | Fetches each listed file from GitHub, compares SHA-1 hashes, and overwrites the local files that differ                                                        | It replaces the running files one at a time                              |
| [micropython-ota-updater](https://github.com/rdehuyss/micropython-ota-updater) | Reads the newest release tag from GitHub, downloads that tag into `next/`, deletes `main/`, then renames `next/` to `main/`                                    | A power cut between the delete and the rename leaves no application      |
| [ugit](https://github.com/turfptax/ugit)                                       | Compares the hash of every file with a GitHub branch, downloads each changed file to a temporary name and swaps it in, and deletes files that the branch lacks | Each file is safe but the set is not, and every push to the branch ships |
| [micropython_ota](https://github.com/olivergregorius/micropython_ota)          | Reads a version file from a web server, downloads a fixed list of files into `tmp/`, then copies each over the original                                        | It checks no hashes, and a power cut during the copy leaves a mixed set  |
| [kevinmcaleer/ota](https://github.com/kevinmcaleer/ota)                        | Reads a version number from GitHub and replaces one file                                                                                                       | It updates a single file                                                 |

None of the five goes back by itself when new code fails, and none checks who published an update. ugit alone keeps the old files. Its `safe_pull_all()` copies them into one backup file first, which leaves out binary files such as PNGs, and someone has to call `restore()` at the REPL. Two of their ideas are worth keeping. `mip` and ugit both work from a list of hashes and fetch only the files that differ. micropython-ota-updater notices an update while the application runs and installs it at the next boot, before the application starts.

MQTT, which the block diagram plans for reporting, can tell the Presto to check now and can carry its status back, but the files still have to come from a web server. A small computer on the Presto's USB port, running mpremote, can do everything that syn's desk can, a firmware flash included. It also brings back the Linux box and the SD card that [Background](../README.md#background) set out to remove.

## What the design has to survive

Seven facts about this build decide the design.

1. The power can go at any moment, because the build has no battery, as [Power](hardware.md#power) says. An update that replaces the running files one by one leaves a mixed set after a power cut, so the release that is running must never change.
2. A crash freezes Miasma. It prints a traceback and stops, as [Device workflow](development.md#device-workflow) says, and nothing restarts it. An updater inside the application stops with it.
3. The Presto has to get itself out of a bad release without a USB cable, because syn is not on site.
4. The Presto sits behind a home router. It can open connections and cannot receive them, so it has to ask for updates, as syn first proposed.
5. HTTPS proves nothing here. The firmware's frozen `requests` module [turns certificate checking off](https://github.com/micropython/micropython-lib/blob/ee4bb8ff139e24c42b739935fbd8ec7c4d061e02/python-ecosys/requests/requests/__init__.py), and `mip` downloads through it. An update is code that runs on Mog's home network, so the Presto has to check who published it some other way.
6. A network call blocks the main loop. SparkFun's library gives the host only about 1 s to read a lightning event, so the live readout polls the AS3935 every 250 ms. [Network](network.md#network) describes how the config check shares the loop, in steps of up to about 740 ms. A release of about 480 KB is many times the size of the config file, so its download would hold the loop for far longer. Wi-Fi also adds load to the 3.3 V rail, which the TODO in [Power](hardware.md#power) has yet to measure.
7. A write to the flash while the display runs hangs the Presto, as [Storage and the flash](storage.md#storage-and-the-flash) explains. An install writes files, so it must run before `Presto()` starts the display, or after something has stopped it. The updater cannot write to the flash from the monitor's loop.

## Releases and the boot stage

The flash holds whole releases side by side, and a boot stage chooses one.

```plaintext
/main.py                the boot stage, which chooses a release and starts it
/secrets.py             Wi-Fi credentials, the update address, and the update key
/RESTARTS.txt           the boot count
/factory/               the release that `just deploy` wrote over USB
/releases/14/           a release installed over the air
/releases/15.partial/   a release that is still downloading
```

A release holds everything the application needs. That is the `miasma` package, `images/`, and a `lib/` directory with the four third-party drivers. Those drivers come from `stubs/drivers/`, which already holds the commits that the logic tests run, so `just mip` drops out of setting up a device. A release is about 480 KB with the pages, 63 KB of it the splash PNG. The flash had about 14 MB free on 2026-12-15, so several releases fit.

A release directory is complete or it does not count. An install builds the release under a name that ends in `.partial`. It reads every file back and checks its hash, and only then gives the directory its real name, with one rename. The boot stage ignores a `.partial` directory. Nothing ever changes a file inside a finished release.

The boot stage is the device's `/main.py`. No update replaces it, because a bad copy leaves nothing to recover with, so it has to stay small enough to test in full. It does four jobs:

1. It counts the boot. `count_boot()` moves here, because the boot stage is the only code that still runs from `/`.
2. It chooses a release. A release on trial comes first if one is waiting, then the last confirmed release, then the release confirmed before it, then the factory release.
3. It starts the watchdog, a hardware timer that resets the RP2350 unless code keeps restarting its count.
4. It makes the release's directory the working directory, starts the release, and catches any exception that the release raises. It then saves the last line of the traceback and resets the Presto, which turns today's frozen screen into a reboot. `KeyboardInterrupt` is the exception to that. mpremote stops a running program with Ctrl-C, which raises it, so the boot stage lets it through to the REPL. A boot stage that resets on Ctrl-C locks every recipe out.

The boot stage keeps its state in one small file. The file records which release is confirmed, which is on trial, and which sequences the boot stage has rejected. The boot stage replaces that file the way `count_boot()` replaces `/RESTARTS.txt`, by writing a new file and renaming it over the old one. Only the boot stage reads or writes the file. A release asks the boot stage to record a change, so the two share a few function calls and no file format. That interface can never change once a device has left, so keep it as small as it can be.

Today's code depends on the working directory in three ways. `miasma.app` opens `images/splash.png` relative to it, so the boot stage has to change into the release's directory. `ezwifi` imports `secrets`, which stays in `/`. On the Presto, `sys.path` is `['', '.frozen', '/lib']`, and its first entry means the working directory, so the boot stage has to add `/` behind the release. It also has to add the release's own `lib/` ahead of `/lib`, so that a driver left by `just mip` cannot shadow the release's copy.

## The manifest

The server holds one small text file for each device, the manifest, and every file of every release under its SHA-256 hash.

```plaintext
https://updates.example/mog/manifest      the newest release for Mog's Presto
https://updates.example/blobs/<sha256>    one file's contents, named by its hash
```

The manifest's first line is its signature, which "Authenticity" explains, and the rest is JSON:

```json
{
  "sequence": 15,
  "version": "0.2.0",
  "commit": "7ad1652",
  "firmware": "b96a8cbe3ff0b22213141e3d3810e8217a288b89",
  "files": [
    { "path": "miasma/app.py", "size": 1462, "sha256": "…" },
    { "path": "images/splash.png", "size": 63050, "sha256": "…" },
    { "path": "lib/ds3231_gen.py", "size": 4902, "sha256": "…" }
  ]
}
```

| Field               | Meaning                                                                                                                                                                                                                                                                                  |
| ------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sequence`          | A whole number that only goes up. The Presto installs a manifest only when its sequence is higher than any it has run or rejected. To go back to older code, publish it again under a new sequence.                                                                                      |
| `version`, `commit` | `miasma.VERSION` and the git commit that the release was built from, for the report and the screen                                                                                                                                                                                       |
| `firmware`          | The firmware that the release was tested on, as the value of its `version.PIMORONI_PICO_SHA`. [The Presto](firmware.md#the-presto) explains that this constant holds the Presto repository's commit, so it names the firmware release. The Presto refuses a manifest that names another. |
| `files`             | Every file in the release, with its size and its SHA-256 hash                                                                                                                                                                                                                            |

A change in the sequence is the flag that syn first proposed, and the file list does the rest. The list names every file in the release, never the changes since the release before. The Presto compares it with the release it is running, copies the files whose hashes it already holds, and downloads the others. The comparison works from any release to any other, and it carries on from where a power cut stopped it. A list of changes from one version to the next breaks the first time the Presto skips a version.

The Presto refuses an absolute path, a path that contains `..`, and a path that names `secrets.py`.

Publish the blobs first and the manifest last, so that the Presto never reads a manifest whose files are not there yet.

## Authenticity

The manifest's first line is an [HMAC-SHA256](https://www.rfc-editor.org/rfc/rfc2104) of every byte after it, in hexadecimal. The key is a long random string that exists in two places, the device's `secrets.py` and syn's own key store. This repository is public, so the key never goes into it.

The Presto computes the same HMAC and refuses the manifest when the two differ. The manifest carries the hash of every file, so a manifest that passes vouches for all of them. The Presto checks each file's hash twice, as it downloads the file and again when it reads the file back from flash. The rule that the sequence must rise stops anyone from replaying an older signed manifest.

The firmware has what the check needs. `hashlib.sha256` is built in, and HMAC is a dozen lines on top of it, with test vectors in [RFC 4231](https://www.rfc-editor.org/rfc/rfc4231). A public-key signature has no such support, because `cryptolib` offers only AES. syn holds both ends of each device's key, so a shared key protects as much as a signature does.

Signing the content also removes the need to trust the connection. Certificate checking brings two ways to lock the device out for good. MicroPython 1.29.0's [TLS configuration](https://github.com/micropython/micropython/blob/v1.29.0/extmod/mbedtls/mbedtls_config_common.h) checks a certificate's dates against the Presto's clock, which reads 2021-01-01 until the DS3231 or `ntptime` sets it. A certificate authority pinned on the device can also expire or change while the device is out of reach. Whether `tls` can verify a certificate at all on this firmware is untested.

The firmware's own `mip` downloads through the same `requests` module, so it checks no certificate either. `just mip` avoids that, because it runs mpremote's copy of `mip` on this computer instead, so the download never goes through the Presto's `requests`.

## Checks and installs

A release checks for an update in two places.

- At every boot, before the sensors start, it joins Wi-Fi, fetches the manifest, and installs a newer release if there is one. Nothing else runs yet, so the install costs no readings. A release whose monitor crashes still reaches this check on its next boot, where a fix can replace it. If Wi-Fi does not come up within a set time, the monitor starts without the check.
- While the monitor runs, it fetches the manifest every few hours. If the sequence has risen, it resets the Presto, once for that sequence, and the check at boot does the install. The fetch blocks the main loop, and the AS3935 can lose an event in that time, which is why the interval is hours.

The install writes the flash, so it has to run before `miasma.app.run()` builds the `Presto`, or after the display has stopped. The manifest fetch in the monitor's loop writes nothing, so it is safe there. The updater is part of the release, so an update can fix it. The install runs in this order:

1. Fetch the manifest, and check its signature, its sequence, its firmware, and its paths. Check that the flash has room.
2. Create `/releases/<sequence>.partial/`, or carry on with one that a power cut left behind.
3. For each file, keep a copy that is already there with the right hash, or copy it from the running release, or download its blob. Hash the bytes as they arrive, and feed the watchdog between chunks.
4. Read every file back from flash, and check its size and its hash.
5. Rename the directory to `/releases/<sequence>/`.
6. Ask the boot stage to put the release on trial, then reset.

A power cut before the rename leaves a `.partial` directory, and the next boot carries on from it. A cut after the rename leaves a finished release that nothing has chosen, and the next check chooses it without a download. A cut while the boot stage records the trial leaves either the old state file or the new one. The release that was running is intact in every case.

## Trial boots and rollback

A new release has to prove itself before the Presto relies on it.

1. A release that has just been installed starts on trial with three boots. The boot stage uses one up, on flash, before each start.
2. The boot stage confirms a release on trial once two things are true. The release has run for ten minutes. The release has also told the boot stage that it fetched a manifest and checked its signature, with its own code.
3. A confirmed release is the one that boots from then on. The release confirmed before it stays on flash as the fallback.
4. The boot stage rejects a release on trial that uses up its three boots, or that runs for 24 hours without being confirmed. It resets and starts the last confirmed release.
5. The boot stage also rejects a confirmed release that fails to stay up for ten minutes on three boots in a row. It then starts the release confirmed before that one, and after that the factory release.
6. A rejected sequence never runs again. The fix is always a new sequence.
7. The factory release is never rejected, because nothing sits below it.

The manifest fetch in the second rule matters most. A release whose networking is broken can read every sensor and still never receive another update, so no later release can reach it with a fix. The previous release did reach the server, which is how the new one arrived, so going back restores the way in.

The boot stage measures the ten minutes and the 24 hours with a timer of its own, so that a release cannot skip them by mistake. The three boots, the ten minutes, and the 24 hours are first guesses.

These rules can reject a good release. Three power cuts inside ten minutes do it, and so does a day without the internet during a trial. The cost is small. The Presto keeps running the release before, and syn publishes the same files under a new sequence.

After a release is confirmed, the updater deletes every release except the factory release, the confirmed release, and the one confirmed before it.

## The watchdog

A crash raises an exception, which the boot stage catches. A hang raises nothing, so the boot stage also starts the RP2350's watchdog with `machine.WDT`. The release feeds the watchdog, which restarts its count, from its main loop and from every wait before the loop starts. Today the splash screen waits up to 10 s, and the sensor check screen holds for up to 10 s after its checks, so start-up alone outlasts the timeout unless those waits feed it. The watchdog resets the Presto when a release stops feeding it.

The longest timeout on the RP2350 is [16,777 ms](https://github.com/pimoroni/micropython/blob/feature/presto-wireless-august-2026/ports/rp2/machine_wdt.c). No stretch between two feeds may outlast that timeout, so every long wait has to feed the watchdog as it goes. `ezwifi`'s `connect()` can wait 60 seconds ten times over, and a download can outlast the timeout too. The updater therefore feeds the watchdog between its polls of the connection and between chunks, and gives every socket a timeout shorter than the watchdog's.

Nothing can stop the watchdog once it runs. If it keeps counting through mpremote's interrupt and soft reset, which is untested, it cuts off every recipe that talks to a Presto booted this way after 16.7 seconds. Those recipes include `just backup`, `just restarts`, `just deploy`, and `just run`. The boot stage therefore needs a service setting that leaves the watchdog off. The bench Presto keeps the service setting on, so its watchdog stays off, and Mog's Presto leaves with the setting off and its watchdog running. Someone who visits Mog's Presto with a USB cable turns the setting on first, and that one write has to fit inside the 16.7 seconds.

`machine.reset_cause()` cannot tell a hang from a crash. On MicroPython 1.29.0's rp2 port, [`machine.reset()` reboots through the watchdog](https://github.com/micropython/micropython/blob/v1.29.0/ports/rp2/modmachine.c), and the port reports only two causes, power-on and watchdog. A hang, a crash that the boot stage caught, the updater's own reset, and `just reset` therefore all read as a watchdog reset. A power cut is the one case that ought to read differently, and nobody has checked that on the Presto.

## Reporting

syn cannot see the screen or the serial console, so the Presto has to say what it is running. Each request for the manifest carries a report in its query string. The report gives the sequence that is running, and whether that release is the factory release, on trial, or confirmed. It also gives the boot count, and the last rejected sequence with its saved traceback line. Whatever serves the manifest has to keep those requests where syn can read them, which is a requirement on the hosting.

The sensor check screen shows the version and the sequence too, so that Mog can read them out. The MQTT link in the block diagram can carry the same report once it exists.

## What an update cannot fix

- The firmware. [Update the firmware](firmware.md#update-the-firmware) needs the **BOOT** button and a computer on the USB port, so the Presto stays on the firmware it left with until someone visits it.
- The boot stage and the factory release. Nothing sits below them, so nobody can fix a fault in either from a distance.
- `secrets.py`. No release contains it, so no update can change the Wi-Fi name or password. If Mog's network changes, the Presto drops off it, and only a USB cable brings it back. "Open decisions" lists ways round that.
- Hardware and power.

## What changes in the workflow

| Recipe               | Change                                                                                                                                                                                                                                                                                                                                                            |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just deploy`        | Writes the boot stage to `/main.py`, `src/secrets.py` to `/secrets.py`, and the rest of `src/` with the drivers to `/factory/`. It stays a USB job that needs `just backup` first.                                                                                                                                                                                |
| `just run`           | None. It runs `src/main.py` from `/remote` without the boot stage, so it never starts the watchdog. On a Presto that the boot stage started with the service setting off, the watchdog that is already running may still cut it off, as "The watchdog" explains. The update checks are part of the release, so the release has to keep them off under `just run`. |
| `just release`       | New. It runs `just check`, refuses a checkout with uncommitted changes, builds and signs the manifest, uploads the blobs, and uploads the manifest last. Its script lives in `host/`.                                                                                                                                                                             |
| `just zero-restarts` | Has to change. mpremote soft-resets the Presto and runs the recipe's import of `miasma.restarts` from `/`, and no release lives there. The boot stage also takes over the count, and with it the code that reads `RESET_REQUEST`. `just soak` runs this recipe.                                                                                                   |
| `just mip`           | No longer part of setting up a device, because each release carries its drivers                                                                                                                                                                                                                                                                                   |

Publishing a release writes to the flash of a device that nobody can reach, so it needs more care than `just deploy`.

## Before the Presto leaves

Build the design in this order, because each step is useful without the next.

1. Wi-Fi and network time, which [Network](network.md#network) describes. Both are built.
2. The boot stage, the release directories, and the new `just deploy`. This step alone turns a crash into a reboot.
3. The updater, `just release`, and the hosting.
4. Fire drills on the bench. Publish each of these faults on purpose, and check that the Presto ends up on a good release with nobody touching it:
   - a syntax error in `miasma/app.py`
   - an exception at import, and another a minute after the monitor starts
   - a loop that never feeds the watchdog
   - a release that cannot join Wi-Fi
   - a manifest with a wrong signature, and a blob with a wrong hash
   - a download that stops half-way
   - the power pulled at each step of an install
   - `just backup` run against a Presto that the boot stage started, with the watchdog on and with it off
5. A soak test of the boot stage and the factory release, the kind that [Device workflow](development.md#device-workflow) describes, because no update can replace either.

## Open decisions

These decisions are syn's. Each has a recommendation, apart from the three marked undecided.

| Decision                                                     | Recommendation                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| ------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Where the releases live                                      | Any host that serves static files works. Use a hostname on a domain that syn owns, so that the hosting can move without touching the device. Pick a host that keeps a request log, because "Reporting" depends on it.                                                                                                                                                                                                                                                                           |
| Whether a second Presto stays on syn's desk                  | Yes. Give each Presto its own manifest and its own key. Publish every release to the bench Presto first, and to Mog's only after the bench one has confirmed it.                                                                                                                                                                                                                                                                                                                                |
| HTTPS or plain HTTP                                          | HTTPS, now that it is timed. The signature protects the update either way, but the config check already runs over verified HTTPS, in steps of up to about 740 ms, as [Network](network.md#network) describes.                                                                                                                                                                                                                                                                                   |
| A shared key or a public-key signature                       | The shared key, HMAC-SHA256, with one key for each device                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| How often the monitor checks                                 | Every few hours, once the fetch has been timed. The alternative is no check in the main loop and one restart a day, which checks at boot and costs the AS3935 nothing in between.                                                                                                                                                                                                                                                                                                               |
| How the service setting is stored                            | A marker file on flash that one short mpremote command creates or removes. A visit can then switch a deployed Presto over inside the watchdog's 16.7 seconds.                                                                                                                                                                                                                                                                                                                                   |
| Where the boot stage's source lives                          | A new directory beside `src/`, which the gate checks as device code, because `src/` becomes the release. The boot stage calls `miasma.app.run()`, and `src/main.py` stays the thin entry point that `just run` runs.                                                                                                                                                                                                                                                                            |
| What Mog can do on site                                      | Ask Mog. Pulling the plug is enough for everything in this design, and [Update the firmware](firmware.md#update-the-firmware) needs someone to copy a `.uf2` file from a computer.                                                                                                                                                                                                                                                                                                              |
| How the Presto learns new Wi-Fi details                      | Undecided. The candidates are a second network in `secrets.py`, a form on the touchscreen, and a file on a microSD card.                                                                                                                                                                                                                                                                                                                                                                        |
| Whether the update key may sit in the backups                | Undecided. `just backup` copies the whole file system, `secrets.py` included, into an age-encrypted archive that this public repository tracks. Once the key lives in `secrets.py`, every archive carries it, which breaks the rule under "Authenticity" that the key never goes into the repository. The candidates are to accept the encrypted copies, to keep the key in a file of its own that `just backup` leaves out, which the recipe cannot do yet, and to stop tracking the archives. |
| How the boot stage records that a trial release is confirmed | Undecided. The boot stage confirms a release after ten minutes, which writes its state file while the display runs. The rule above forbids that, and nothing in the design covers it yet.                                                                                                                                                                                                                                                                                                       |
| `.py` files or compiled `.mpy` files                         | `.py`, as `just deploy` copies today. A whole release is about 480 KB, so the smaller download buys little.                                                                                                                                                                                                                                                                                                                                                                                     |

## Untested

Nobody has tried any of these on the Presto. Test each one before the code that relies on it.

- Whether the watchdog keeps running through mpremote's interrupt and soft reset.
- Whether `machine.reset_cause()` reads `PWRON_RESET` after a power cut. If it does, the boot stage can leave those boots out of its counts, and three power cuts no longer reject a good release.
- How long a manifest fetch blocks when the server does not answer. [Network](network.md#network) has the figures for HTTPS when it works. The name lookup, the connection, and the handshake each have to finish inside the watchdog's timeout.
- Whether a timer that the boot stage starts keeps firing under a release's main loop.
- Whether littlefs renames a directory in one step, as it does a file.
- Whether `WifiLink` rejoins Wi-Fi after the access point restarts. Its tests cover a lost link, but no access point has restarted under it yet.
- How the 3.3 V rail holds up with Wi-Fi transmitting beside the PMSA003I. That test belongs with the measurement that [Power](hardware.md#power) asks for.
