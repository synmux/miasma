# Over-the-air updates for Miasma

How Miasma updates itself over Wi-Fi. It was planned on 2026-12-31 and built on 2027-01-01, after syn approved the plan. This is the short version, with the reasons. The wiki's [Over-the-air updates](https://github.com/synmux/miasma/wiki/Over-the-air-updates) page has the detail, says what has been tested on a Presto and what hasn't, and wins where the two differ.

## The short answer

- **There is no standard way to do this on a Presto.** MicroPython has a proper mechanism on ESP32 and none on the RP2350. So Miasma has a small one of its own, out of parts that it mostly had already.
- **Not Senko.** It overwrites the running files one at a time, can't roll back, and is GPL-3.0, which this repository doesn't allow.
- **How it works:** keep whole releases side by side on the flash. The Presto notices a new one, restarts, installs it before the display starts, and runs it on trial. If the new release crashes, hangs, or can't prove that it could install the next one, the Presto goes back to the old one by itself.
- **HTTPS carries the files. MQTT carries the "check now" and the report back.** If a nudge gets lost, a check every six hours catches up.
- **This updates Miasma, not the firmware.** MicroPython itself still needs a USB cable. The Presto keeps the firmware it leaves with, so it should leave with the newest one there is (see [Firmware](#firmware)).

The rule behind all of it: **a release has to prove that it can be replaced before the Presto trusts it.** A release with an ugly screen can be fixed from a distance. A release that can't update can't.

## Is there a modern, defined way?

These were checked against their current source and documentation on 2026-12-31.

| Option                                                                         | What it is                                                                                                                                                                                                                              | Verdict                                                                                                                                  |
| ------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| [`esp32.Partition`](https://docs.micropython.org/en/latest/library/esp32.html) | MicroPython's real OTA, with two firmware slots and rollback                                                                                                                                                                            | ESP32 only                                                                                                                               |
| RP2350 A/B boot                                                                | The chip's boot ROM can hold two firmware images and go back if the new one doesn't confirm itself in 16.7 s. Raspberry Pi has a [C example](https://github.com/raspberrypi/pico-examples/blob/master/pico_w/wifi/ota_update/README.md) | The right idea, but MicroPython doesn't support it. [Issue 16307](https://github.com/micropython/micropython/issues/16307) is still open |
| [ROMFS](https://docs.micropython.org/en/latest/reference/romfs.html)           | MicroPython's newer read-only app image                                                                                                                                                                                                 | Switched off in Pimoroni's build, and it has one slot, so no rollback                                                                    |
| [`mip`](https://docs.micropython.org/en/latest/reference/packages.html)        | The official package installer                                                                                                                                                                                                          | Overwrites files in place and can't roll back. Good on a desk, wrong for this                                                            |
| [Senko](https://github.com/RangerDigital/senko)                                | A 2021 library that syn suggested                                                                                                                                                                                                       | No, as explained below                                                                                                                   |

Senko isn't really tied to the ESP chips, and would probably run with small changes. The trouble is what it does. It downloads each file into memory as text, so it can't carry the splash PNG. It writes straight over the live copy, and a file that fails to download is skipped without a word. A power cut half-way leaves half of one version and half of another, with nothing to put it right. It also has no signature check. Its one good idea, comparing hashes, is in this design.

The approach below is the usual pattern for updating devices nobody can reach, done at the level of Python files instead of firmware images.

## How an update goes

```mermaid
sequenceDiagram
    participant syn
    participant Host as HTTPS host
    participant Broker as MQTT broker
    participant Presto
    syn->>Host: just release (pack first, manifest last)
    syn->>Broker: check_update
    Broker->>Presto: check_update
    Presto->>Host: Has the manifest changed?
    Host-->>Presto: New signed manifest
    Note over Presto: Signature good and sequence newer:<br/>show a notice, then restart
    Presto->>Host: Fetch the pack, before the display starts
    Host-->>Presto: One file, about 300 KB
    Note over Presto: Check, unpack, read back, rename, restart
    Note over Presto: New release runs on trial
    Presto->>Broker: On trial, then proven
```

### On the flash

```plaintext
/main.py, /boot_stage/      the boot stage: picks a release and starts it
/secrets.py                 Wi-Fi, MQTT, the update address and the update key
/state.json                 which release is confirmed, on trial or rejected
/factory/                   the release that `just deploy` wrote over USB
/releases/1798761600/       a release that arrived over the air
/releases/1798848000.partial/   one that is still being unpacked
```

A release is everything Miasma needs: the `miasma` package, the images, the four third-party drivers, and the licence texts of Miasma and those drivers, because the MIT licence has to travel with every copy. That is about 90 files. The Presto's file system is 14 MB, so it can hold the factory release and several others with room to spare.

Nothing ever changes a finished release. A new one is built under a `.partial` name and gets its real name in one rename at the end, so a power cut leaves either the old state or the new one.

**The boot stage** is a small program that no update can replace. It starts the watchdog, counts the boot, picks a release, and turns a crash into a restart. That last part is worth having even without OTA, because a crash used to freeze the screen until somebody pulled the plug.

### What gets published

There are two files for each release:

- **The pack**: all the files joined end to end and gzipped, which comes to 300 KB. The firmware can already unpack gzip.
- **The manifest**: an 11 KB text file. Its first line is an HMAC-SHA256 signature, and the rest is JSON with the sequence number, version, commit, the firmware it was tested on, and a list of packs. Each pack has its size, its SHA-256, and the size and SHA-256 of every file in it. There is only one pack today, but it is a list from the start, because the format freezes once a Presto leaves and a co-processor would need a pack of its own.

The first design stored every file separately and fetched only those that had changed. One pack is simpler: one request, one TLS handshake, and one hash to check before anything touches the flash. The cost is 300 KB for a one-line fix, which is fine for something this rare.

**The sequence number is the Unix time of the build.** It always goes up, nobody has to keep a counter, and `just deploy` stamps the same number on USB builds. So a Presto that has just been deployed to won't "update" itself back to an older published release. The one danger is a computer with a wrong clock: a release dated 2040 would block every later one. So `just release` and `just deploy` both check the time against a network clock first, and stop if it is wrong or can't be checked. The Presto also refuses any published release dated more than a day ahead. It can't refuse the one that arrives over USB, which is why `just deploy` needs the check too.

### How the Presto finds out

- **MQTT:** a new command, `{"action": "check_update"}`, which works just like `check_config`. It only asks for a check, so somebody who got into the broker could not install anything with it.
- **HTTPS:** the monitor asks whether the manifest has changed every six hours. This is the same kind of request as the config check, which runs 144 times a day already, so four more cost next to nothing.

The Presto ignores retained commands, as it always has. If it is offline when the nudge goes out, the six-hour check finds the release anyway.

The Presto only restarts once it has seen a correctly signed manifest with a newer sequence. It shows a short "updating" page first.

### The install

The install runs after the restart and before the display starts. It has to, because on this firmware a flash write while the display runs hangs the Presto. It also means that no sensor reading is competing for time. The screen stays dark meanwhile.

1. Join Wi-Fi, set the clock, and fetch the manifest. Check its signature, sequence, firmware and paths.
2. Fetch the pack into memory. Miasma already does this with a 189 KB certificate bundle. Check its SHA-256.
3. Unpack it into `.partial`, then read every file back from flash and check its hash.
4. Rename the directory, record it as "on trial", and restart.

If any step fails, the old release starts as normal and the Presto tries again after half an hour, then after longer waits of up to six hours. The log says how long, and `check_update` skips the wait. About 3 in 10 single Wi-Fi joins fail even in syn's own room, so failed attempts are expected and must not count against the release.

An ordinary power-up skips all this, so the screen still comes up quickly after a power cut. A boot that follows a crash or a hang does check first. That way a release that crashes on start-up can still receive its own fix. An updater that hangs is the exception: a marker file makes the next start skip it, so that Miasma still shows its readings.

### The trial

```mermaid
stateDiagram-v2
    [*] --> OnTrial: installed
    OnTrial --> Confirmed: all three proofs
    OnTrial --> Rejected: 3 crashes or hangs, or 10 boots
    OnTrial --> Waiting: 24 hours unproven
    Waiting --> OnTrial: old release can reach the host again, up to 3 tries
    Confirmed --> Previous: a newer release is confirmed
    Confirmed --> Rejected: 3 crashes or hangs in a row, none lasting ten minutes
    Rejected --> [*]: go back to the last good release, then the one before, then factory
```

A new release has to do three things to be confirmed:

1. **Install itself again.** On its first boot, its own updater downloads the pack and unpacks it into a scratch directory, which it then deletes. This is the only real test that it could install the next release. If Wi-Fi is down at that moment, it restarts and tries again every few hours until the 24 hours are up.
2. **Stay up for ten minutes** with the monitor running. The updater's own time doesn't count, because on a bad night it could use up most of them.
3. **Check the manifest from the running monitor**, so that the six-hour check and the MQTT nudge are known to work.

The first design had the second and third. Without the first, a release with a broken installer passes its trial and is then stuck for good.

Once it has all three, the Presto restarts one more time, because only the boot stage can write the confirmation down. The plan had no such restart. A simulated Presto that somebody switched off every night showed why it needs one: it never confirmed a good release, and threw it away after ten nights.

Running out of time isn't the same as failing. If Mog's internet goes down for a day in the middle of a trial, the Presto goes back to the old release, and tries the new one again once the old one can reach the host. After three such tries it gives up on that release.

A rejected release never runs again. To go back to older code, publish it under a new sequence, so no separate "roll back" command is needed. Power cuts count only towards the limit of ten boots, so Mog switching it off and on a few times won't throw away a good release.

One more safety net: if the monitor hasn't managed a single good check in 24 hours, it restarts and checks at boot, at most once a day. That clears a wedged Wi-Fi chip, and it is harmless when Mog's internet is simply down. A 404 also puts that restart off, because a Presto whose first release hasn't been published yet has a network that works.

### How "it worked" gets remembered

The boot stage has to record that a trial passed, but nothing can write to flash while the display runs. MicroPython 1.29 has an answer, [`machine.mem_backup()`](https://docs.micropython.org/en/v1.29.0/library/machine.html). It gives access to a few dozen bytes that survive a restart but not a power cut. The running release leaves its note there ("proven", "restarting to update", "crashed"), and the boot stage reads it at the next start and saves it to flash before the display comes up. If the power goes first, the note is lost, and the release simply proves itself again.

The same bytes tell a planned restart, a crash and a power cut apart, which `machine.reset_cause()` can't do.

### The watchdog and the USB cable

The boot stage starts the RP2350's watchdog, which resets the Presto if Miasma stops feeding it for 16 seconds. That turns a hang into a restart. Every long wait has to feed it, including the 10-second splash and the sensor check. So does loading Miasma itself, which took a real Presto 10.3 seconds in one go and now happens in five parts.

MicroPython can't stop the watchdog, but the chip has an off switch: Raspberry Pi's own SDK clears one bit, and MicroPython can write that bit. So when `mpremote` sends Ctrl-C, the boot stage switches the watchdog off and hands over the REPL. The switch works on syn's second Presto. So there is no setting for the desk that somebody could forget before the Presto leaves.

### Who can publish

An update is code that runs on Mog's home network, so there are two independent locks:

- **Verified HTTPS**, which Miasma already has. It proves that the file came from the right host.
- **The signature**, made with a long random key that exists only in that Presto's `secrets.py`, 1Password and the encrypted backups. It proves that the release came from syn, even if somebody gets into the host.

Each Presto has its own key and its own manifest. The Presto refuses absolute paths, anything with `..` in it, and any module or package called `secrets`, which would hide the Presto's own `secrets.py`.

### Reporting back

The telemetry has the Presto's name, from the config file's `devices`, the running sequence, its state (factory, trial or confirmed), why updates don't come if they don't, and the last rejected release with the reason. The last line of a crash's traceback goes to the microSD card, because the flash is off limits while the display runs. It is reported after the restart, as long as it belongs to the running release or the one rejected last. The engineering screen shows the same. The first design put this in the web server's request log, before MQTT existed. Using MQTT means any plain file host will do.

## What changed from the first design

| First design, 2026-12-15                    | What was built                                        | Why                                            |
| ------------------------------------------- | ----------------------------------------------------- | ---------------------------------------------- |
| Separate files, fetch only the changed ones | One gzipped pack                                      | One request, one check, much less code         |
| A counter for the sequence                  | Unix time of the build                                | Nothing to keep in step, and USB builds fit in |
| Every boot checks for an update             | Only planned restarts, trials and boots after a crash | No dark wait after a power cut                 |
| Trial: ten minutes and one manifest check   | The same, plus a full rehearsal install               | Catches a broken installer                     |
| Recording a passed trial: undecided         | Backup memory, saved at one more restart              | No flash write while the display runs          |
| A setting that keeps the watchdog off       | Ctrl-C switches it off                                | Nothing to forget before the Presto leaves     |
| Reports in the web server's log             | Reports over MQTT                                     | Any static host works                          |

The releases side by side, the boot stage that is never updated, the signed manifest, the single rename and the factory fallback all stay as they were.

## What OTA can't fix

- The boot stage and the factory release. They have to be right when the Presto leaves.
- Wi-Fi details, the update key and the update address, which live in `secrets.py`.
- A damaged file system. If the flash can't be mounted at start-up, Pimoroni's boot code formats it, and everything on it goes. littlefs is built to survive power cuts, so this should be very unlikely.
- A stuck I2C bus, which so far has needed the plug pulled.
- The firmware.

### Firmware

Firmware stays out of OTA altogether. It would need our own MicroPython build with patched flash code, plus a USB visit to repartition the chip, which wipes it. A mistake there means a dead Presto in somebody else's house.

If Mog's Presto ever does need new firmware, the realistic route is Mog, a laptop, a USB-C cable and a `.uf2` file to drag across.

So the firmware it leaves with matters, and there is news on that:

- **The hang on flash writes is a Pimoroni bug, not a law of nature.** It arrived with firmware v2.0.0, which the Presto runs. It is [issue 121](https://github.com/pimoroni/presto/issues/121), and [pull request 122](https://github.com/pimoroni/presto/pull/122) fixes it. It was reported on 30 September, the fix was written the same night, and a user confirmed on 23 October that it works. Nothing has happened on it since, and it isn't merged or released. Updates work with or without it.
- **MicroPython 1.30 came out on 2026-12-31.** It makes TLS handshakes faster and brings many security fixes. Pimoroni hasn't released a Presto build on it yet. When Miasma does move, note that `mpremote` 1.30 no longer soft-resets the board before each command. Miasma's recipes rely on that reset to stop the display before they write to flash, so they will need a small change.

The advice is to take the newest release that Pimoroni has published before the Presto leaves, soak it, and then freeze it. The fix would be good to have, but it isn't worth holding the Presto back for, because Miasma never writes to the flash while the display runs.

### Wi-Fi at Mog's

If Mog changes router, the Presto drops off the network and no update can reach it. The fix that needs no code is to give the new router the old network name and password. A phone hotspot with the same name works for a rescue too.

A second network read from a file on the microSD card would be a good later addition. It can wait until after the first version.

### The co-processor

[COPRO.md](https://github.com/synmux/miasma/blob/main/COPRO.md) moves the sensors to a second board and doesn't say how that board gets updated. If it ships to Mog, it needs its own copy of this scheme, with the Presto fetching its pack and passing it over the serial link. The manifest should therefore hold a _list_ of packs from day one, even though it has one entry for now. Its format can't change once the Presto leaves, because the factory release has to be able to read every future one.

## Infrastructure

Most useful first.

| What                                                                                                    | What it buys                                                                                                                                                                                                                   | State                     |
| ------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------- |
| **A Cloudflare R2 bucket on a hostname that syn owns**, with a token that can write only to that bucket | `just release` can publish without anyone copying files about. The hostname goes in `secrets.py`, so it has to outlast any one host. Staying behind Cloudflare keeps to the certificate authorities that Miasma already trusts | syn made it on 2027-01-01 |
| **One 1Password item per Presto** for its update key                                                    | The key never appears in the repository in the clear                                                                                                                                                                           | syn made both             |
| **A second Presto that stays with syn.** A bare one is enough, because Miasma runs without sensors      | Every release proves itself on the desk before Mog's Presto sees it                                                                                                                                                            | syn has one               |
| **An alert when Mog's Presto goes quiet**, fed from the MQTT broker                                     | syn finds out before Mog does                                                                                                                                                                                                  | Recommended               |
| **A smart plug at Mog's that syn can control**                                                          | Clears a stuck bus from a distance, which no software can do                                                                                                                                                                   | Nice to have              |

The existing MQTT broker is enough for the nudge and the reports. Cloudflare doesn't cache JSON by default, which is right for the manifest and the config file, because a cached copy would hide a new release.

Moving the config file means a new address in the code, so the copy on syn.horse stays until every Presto runs the new one.

A Raspberry Pi on the Presto's USB port would solve everything, firmware included. It is also the box that syn set out to get rid of, so this design leaves it out.

## The workflow

| Recipe                            | Change                                                                                                                                                                                                              |
| --------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `just deploy`, `just cycle`       | Same command. They check the clock, write the boot stage and `/factory/`, and make that release the one that runs. They stop if the secrets file is for the other Presto, or if the config file gives both one name |
| `just run`                        | None. No boot stage, no watchdog and no update checks                                                                                                                                                               |
| `just release`                    | Runs the checks, refuses uncommitted changes, then builds, signs and uploads for the bench Presto                                                                                                                   |
| `just promote`                    | Signs the _same_ pack for Mog's Presto, and refuses unless the bench one itself has reported it as confirmed                                                                                                        |
| `just zero-restarts`, `just soak` | Same commands. The boot stage keeps the boot count now                                                                                                                                                              |
| `just mip`                        | No longer needed to set up a device, because each release carries its drivers                                                                                                                                       |

## What is left

The code is built and passes its tests. A simulated Presto comes through every fire drill below. On 2027-01-01 the second Presto updated itself from the real bucket, with nobody touching it, and came through the drills that a release or a download can cause. The [wiki page](https://github.com/synmux/miasma/wiki/Over-the-air-updates#tested) has the results. What is left before the Presto goes to Mog:

1. **Power cuts during a real install**, which need a hand on the plug. Only the simulated flash has been through them so far.
2. **The config file**, which still has to move to the bucket.
3. **A soak** of the boot stage and the exact factory release that will ship.

### Fire drills

`just test-host` runs each of these on a simulated Presto, and checks that it ends up on a good release with nobody touching it:

- a syntax error, a crash at import, and a crash some time after start-up
- a loop that never feeds the watchdog
- a release that can't join Wi-Fi
- **a release whose installer is broken but whose monitor is fine**
- a bad signature, a bad hash, an older sequence, a sequence far in the future, and a pack that is cut short
- the plug pulled at eight points of an install
- the Wi-Fi switched off for more than a day during a trial, then back on
- a Presto that somebody switches off every night

## Decisions

syn settled these on 2026-12-31 and 2027-01-01:

- **Build it**, and try it on the second Presto.
- **Releases live on Cloudflare R2**, and the config file moves there from syn.horse too. syn made the bucket.
- **The second Presto tests every release first.** It has no sensors to speak of yet, which doesn't matter for testing updates.
- **The update key may sit in the encrypted backups**, although this public repository tracks them.

Still to settle:

1. **What Mog can do on site.** Pulling the plug is enough for everything here. Copying a firmware file from a laptop would be a bonus.
2. **Which firmware the Presto leaves with.** The advice is above, under "Firmware".

The trial limits (three crashes, ten starts, ten minutes, 24 hours, three tries) are still first guesses.
