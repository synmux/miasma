"""One start of the Presto: choose a release, start it with the watchdog running, and recover when it ends.

A release never ends on purpose. So an exception, a return and an exit all count as a crash: the boot stage notes it,
puts the exception's last line on the microSD card, waits CRASH_PAUSE_MS and resets the chip. A hang ends with the
watchdog's reset, which leaves the RUNNING note in place for the next start to find. Either way the next start counts
it, and `boot_stage.state` decides which release comes next.

Ctrl-C is the exception. It means that a computer wants the Presto, so the boot stage stops the watchdog and lets the
KeyboardInterrupt through to the REPL, where mpremote waits for it. The pause after a crash is there for that as well:
without it, a release that crashes at once would reset the chip before a computer could get a word in.

A release gets a `BootLink`, and talks to the boot stage through nothing else. No update can change this side of it, so
change neither its names nor their meaning once a Presto has left. New names may be added, and INTERFACE then goes up.
"""

import gc
import json
import os
import sys
import time

import machine
import micropython
import vfs
from micropython import const

from boot_stage.boot_count import count_boot
from boot_stage.files import read_saved_text, replace_file_text
from boot_stage.note import RUNNING, last_run_end, read_note, write_note
from boot_stage.state import (
    ALL_PROOFS,
    CRASHED,
    FACTORY,
    INTERRUPTED,
    PLAIN,
    PROOF_RAN,
    RESTARTED,
    STEADY_RUN_S,
    TRIAL,
    TRIAL_LIMIT_S,
    BootState,
    RunEnd,
)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

INTERFACE = const(2)

# The RP2350 takes 16,777 ms at most.
WATCHDOG_TIMEOUT_MS = const(16_000)
# Shorter than the watchdog's timeout, which still runs then.
CRASH_PAUSE_MS = const(5_000)
# The USB port goes with the chip, and with it every line that the computer has not read yet.
RESTART_PAUSE_MS = const(200)
# How often `feed()` looks at how the run is going, and brings the note's seconds up to date.
NOTE_INTERVAL_MS = const(60_000)
# A release that crashes leaves its display running, and then only the microSD card may be written to. The release mounts
# it.
CRASH_PATH = "/sd/crash.txt"

# The watchdog's control register, through the alias that clears the bits written to it, and its enable bit. That
# write is pico-sdk's `watchdog_disable()`, which MicroPython has no name for.
_WATCHDOG_CTRL_CLEAR = const(0x400D_B000)
_WATCHDOG_ENABLE = const(0x4000_0000)


class BootLink:
    """What a release knows of the boot stage, and may ask of it.

    - `sequence` is the release's own, and `standing` is "factory", "trial" or "confirmed".
    - `directory` holds the release, and `releases_directory` the installed ones.
    - `boot_count` counts the starts since the count was last set to 0, or is None when the count failed.
    - `last_end` says how the last run ended, as one of `boot_stage.state.RUN_ENDS`, and `last_reason` why it asked for
      a restart, if it did, with the `last_argument` that it gave.
    - `proofs` are the proofs that the release has brought so far, as bits.
    - `out_of_time` says that the release's time on trial is over, and that it did not prove itself. It is there since
      INTERFACE 2. From then on `feed()` does nothing, so the release has until the watchdog strikes to save what it
      wants to keep and to call `restart()`.
    - `update_tries` counts the restarts for an update that have brought no release.
    - `keep` names the installed releases that the boot stage may still start, `waiting` the one set aside or 0, and
      `rejected` the last one rejected, as {"sequence", "reason"}, or None.
    """

    def __init__(
        self,
        root: str,
        state: BootState,
        chosen: "tuple[int, str]",
        last_end: RunEnd,
        boot_count: "int | None",
        watchdog: machine.WDT,
    ):
        self.interface = INTERFACE
        # The boot stage knows the factory release as 0, and a release knows itself by its stamp.
        self._chosen, self.standing = chosen
        self.sequence = self._chosen or state.factory
        self.releases_directory = root + "releases"
        self.directory = f"{self.releases_directory}/{self._chosen}" if self._chosen else root + "factory"
        self.boot_count = boot_count
        self.last_end = last_end.kind
        self.last_reason = last_end.reason
        self.last_argument = last_end.argument
        self.update_tries = state.update_tries
        self.waiting = 0 if state.waiting is None else state.waiting["sequence"]
        self.rejected = state.rejected
        trial = state.trial
        self.proofs = 0 if trial is None else trial["proofs"]
        self.out_of_time = False
        on_trial = 0 if trial is None else trial["sequence"]
        self.keep = tuple(each for each in (state.confirmed, state.previous, self.waiting, on_trial) if each)
        self._accepts = state.accepts
        self._seconds_left = TRIAL_LIMIT_S - trial["seconds"] if trial is not None else 0
        self._seconds = 0
        self._milliseconds = 0
        # Since `feed()` last looked at how the run was going.
        self._unchecked_ms = 0
        # How long the run had lasted when its monitor started, or None before that.
        self._monitor_from_ms: "int | None" = None
        self._watchdog = watchdog
        self._fed_at_ms = time.ticks_ms()

    def accepts(self, sequence: int) -> bool:
        """Whether the boot stage would put the release `sequence` on trial: one above every release tried so far, or
        the one set aside."""
        return self._accepts(sequence)

    def feed(self) -> None:
        """Restart the watchdog's count. Call it at least every few seconds, from the code that proves the release
        alive. It also times the run, brings PROOF_RAN once the monitor has run for STEADY_RUN_S, and ends a trial that
        has lasted TRIAL_LIMIT_S without proving itself, as `_end_trial()` says."""
        if self.out_of_time:
            return
        self._watchdog.feed()
        now_ms = time.ticks_ms()
        elapsed_ms = time.ticks_diff(now_ms, self._fed_at_ms)
        self._milliseconds += elapsed_ms
        self._unchecked_ms += elapsed_ms
        self._fed_at_ms = now_ms
        if self._unchecked_ms < NOTE_INTERVAL_MS:
            return
        self._unchecked_ms = 0
        run_ms = self._run_ms()
        if self._monitor_from_ms is not None and run_ms - self._monitor_from_ms >= STEADY_RUN_S * 1000:
            self.proofs |= PROOF_RAN
        proven = self.proofs & ALL_PROOFS == ALL_PROOFS
        if self.standing == TRIAL and run_ms >= self._seconds_left * 1000 and not proven:
            self._end_trial()
            return
        self.note(RUNNING)

    def _end_trial(self) -> None:
        """End a trial that has run out of time. The monitor may have lines of its log left to save, and only it knows
        how, and when the card is free for them. So it is told through `out_of_time`, and the watchdog, which nothing
        feeds any more, sees to the restart if it takes no notice. The note is written first, so the trial is over
        whatever happens now.

        Before the monitor starts there is no log to save, and the updater may be writing to the flash, where the
        watchdog should not strike. The restart comes at once then."""
        print(f"boot: release {self.sequence} has not proved itself within its time on trial")
        if self._monitor_from_ms is None:
            self.restart()
        self.note(RESTARTED)
        self.out_of_time = True

    def monitor_started(self) -> None:
        """Count the time that brings PROOF_RAN from here. Call it when the release starts the work that it is for, after
        its updater and its start-up, which can feed the watchdog for minutes. Only the first call counts."""
        self.feed()
        if self._monitor_from_ms is None:
            self._monitor_from_ms = self._run_ms()

    def _run_ms(self) -> int:
        """How long the run had lasted at the last feed."""
        return self._seconds * 1000 + self._milliseconds

    def prove(self, proof: int) -> None:
        """Note that this run has brought `proof`, PROOF_INSTALLS or PROOF_CHECKS. `feed()` sees to PROOF_RAN. The boot
        stage reads the note at the next start, whatever ends this run but a power cut."""
        if self.proofs & proof != proof:
            self.proofs |= proof
            self.note(RESTARTED if self.out_of_time else RUNNING)

    def restart(self, reason: int = PLAIN, argument: int = 0) -> None:
        """Reset the chip, and tell the next start why: PLAIN, UPDATE, or TRY_RELEASE with the sequence to try as
        `argument`. The next run gets any other argument, a whole number of 32 bits, as `last_argument`. Never
        returns."""
        self.note(RESTARTED, reason, argument)
        # Only this kind of wait lets MicroPython send the console over USB.
        time.sleep_ms(RESTART_PAUSE_MS)
        machine.reset()

    def note(self, kind: str, reason: int = PLAIN, argument: int = 0) -> None:
        """Write the note that the next start reads, with the whole seconds that the run has lasted. For the boot
        stage's own use."""
        self._seconds += self._milliseconds // 1000
        self._milliseconds %= 1000
        write_note(kind, self._chosen, self._seconds, self.proofs, reason, argument)


def _factory_sequence(root: str) -> int:
    """Return the sequence that `just deploy` stamped on the factory release, or 0 if its stamp is no use. Any other
    release is then newer."""
    try:
        sequence = json.loads(read_saved_text(root + "factory/release.json") or "")["sequence"]
        if type(sequence) is int and sequence > 0:
            return sequence
        raise ValueError(f"sequence is {sequence!r}")
    except (KeyError, OSError, TypeError, ValueError) as error:
        print(f"boot: the factory release has no stamp: {type(error).__name__}: {error}")
        return 0


def _save(path: str, text: str) -> None:
    """Save the state. A flash that takes no writes must not stop the release, and nor may anything else."""
    try:
        replace_file_text(path, text)
    except Exception as error:  # noqa: BLE001 - see the docstring
        print(f"boot: could not save {path}: {type(error).__name__}: {error}")


def _choose(root: str, last_end: RunEnd) -> "tuple[BootState, tuple[int, str], str | None]":
    """Return the state, brought up to date, the release to start, and the text of the state file to save, or None if
    it has not changed. Any fault here leads to the factory release, because a boot stage that stops leaves nothing to
    recover with. It leaves the file alone then."""
    factory = _factory_sequence(root)

    def installed(sequence: int) -> bool:
        try:
            os.stat(f"{root}releases/{sequence}")
        except OSError:
            return False
        return True

    try:
        saved_text = read_saved_text(root + "state.json")
        state = BootState.load(saved_text, factory, print)
        state.take_in(last_end, installed)
        chosen = state.choose(installed)
        text = state.to_text()
        return state, chosen, None if text == saved_text else text
    except Exception as error:  # noqa: BLE001 - see the docstring
        print("boot: starting the factory release, because choosing one failed:")
        sys.print_exception(error)
        return BootState(factory), (0, FACTORY), None


def _write_crash_file(text: str) -> None:
    """Put `text` in CRASH_PATH, if a card is mounted there. Without one the path names a place on the flash, where a
    write would hang the Presto, and a plain folder in the card's place looks the same to `os.stat()`. So ask the mount
    table."""
    mount_point = CRASH_PATH[: CRASH_PATH.rindex("/")]
    if not any(mounted_at == mount_point for _, mounted_at in vfs.mount()):
        print(f"boot: no crash file, because no card is mounted at {mount_point}")
        return
    with open(CRASH_PATH, "w") as crash_file:
        crash_file.write(text)


def launch(link: BootLink) -> None:
    """Start the release from its own directory. Its `lib/` comes before /lib, so that an old driver there cannot
    shadow the release's, and the flash root comes last, for secrets.py."""
    root = link.releases_directory[: -len("releases")]
    os.chdir(link.directory)
    sys.path[:] = [link.directory, link.directory + "/lib", ".frozen", "/lib", root]
    from miasma.start import start

    start(link)


def _prepare(root: str, watchdog: machine.WDT) -> "tuple[BootLink, str | None]":
    """Return the link of the release to start, and the text of the state file to save, if it has changed."""
    boot_count = count_boot(root + "RESTARTS.txt")
    last_end = last_run_end()
    state, chosen, text_to_save = _choose(root, last_end)
    return BootLink(root, state, chosen, last_end, boot_count, watchdog), text_to_save


def _run(
    root: str,
    link: BootLink,
    text_to_save: "str | None",
    watchdog: machine.WDT,
    launch: "Callable[[BootLink], object]",
) -> None:
    if text_to_save is not None:
        _save(root + "state.json", text_to_save)
    print(f"boot: starting release {link.sequence} ({link.standing}); the last run: {link.last_end}")
    watchdog.feed()
    failure: "BaseException | None" = None
    try:
        launch(link)
    except (Exception, SystemExit) as error:  # noqa: BLE001 - whatever a release raises, the Presto must recover
        failure = error
    watchdog.feed()
    try:
        # The release may have failed for want of memory.
        gc.collect()
        # A trial that has run out of time is over already, and a crash after that is no mark against the release.
        if not link.out_of_time:
            link.note(CRASHED)
        last_line = "the release returned"
        if failure is not None:
            sys.print_exception(failure)
            last_line = f"{type(failure).__name__}: {failure}"
        print(f"boot: release {link.sequence} crashed: {last_line}")
        _write_crash_file(f"{link.sequence} {last_line}\n")
    except Exception as error:  # noqa: BLE001 - the reset matters more than the crash file
        print(f"boot: no crash file: {type(error).__name__}: {error}")
    watchdog.feed()
    time.sleep_ms(CRASH_PAUSE_MS)
    machine.reset()


def boot(root: str = "/", launch: "Callable[[BootLink], object]" = launch) -> None:
    """Start the Presto. boot/main.py calls this, and it never returns. Ctrl-C raises KeyboardInterrupt, with the
    watchdog stopped."""
    link = None
    try:
        watchdog = machine.WDT(timeout=WATCHDOG_TIMEOUT_MS)
        prepared, text_to_save = _prepare(root, watchdog)
        # The note of this run takes the place of the last one's before the state is saved. A reset between the two then
        # loses how the last run ended, which costs a release some time at worst. The other way round it would count one
        # crash twice, and could reject a good release for ever. Ctrl-C does nothing meanwhile, because `link` tells the
        # code below whose note it finds.
        micropython.kbd_intr(-1)
        prepared.note(RUNNING)
        link = prepared
        micropython.kbd_intr(3)
        _run(root, link, text_to_save, watchdog, launch)
    except KeyboardInterrupt:
        # A second Ctrl-C must not end this half-way, with the watchdog still running.
        micropython.kbd_intr(-1)
        machine.mem32[_WATCHDOG_CTRL_CLEAR] = _WATCHDOG_ENABLE
        # Before the release has a note of its own, the note is still the last run's, and the next start needs it as it is.
        note = None if link is None else read_note()
        if note is not None and note[0] == RUNNING:
            write_note(INTERRUPTED, *note[1:])
        micropython.kbd_intr(3)
        raise
