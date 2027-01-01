"""Tests for boot_stage.start: one start of the Presto after another, with releases that crash, hang and prove
themselves.

The flash is a scratch folder, the chip is the fake in tests/fakes/machine.py, and a release is a function that gets
the link. `Presto.start()` runs the real boot stage from cold or after a reset, as the chip would. One test lets the
boot stage import a release's own files, as it does on the Presto.
"""

import json
import os
import sys

import fake_clock
import vfs
from boot_stage import start as boot_start
from boot_stage.note import read_note, write_note
from boot_stage.start import CRASH_PAUSE_MS, INTERFACE, RESTART_PAUSE_MS, WATCHDOG_TIMEOUT_MS, boot
from boot_stage.state import (
    ALL_PROOFS,
    CONFIRMED,
    FACTORY,
    PLAIN,
    PROOF_CHECKS,
    PROOF_INSTALLS,
    PROOF_RAN,
    TRIAL,
    TRIAL_LIMIT_S,
    TRY_RELEASE,
    UPDATE,
)
from fake_chip import outcome, press_reset_button, reset_by_watchdog, switch_on, watchdog_runs
from scratch_files import empty_scratch_folder, read_text, write_text

FACTORY_SEQUENCE = 1_000
FIRST = 2_000
SECOND = 3_000


class Presto:
    """A flash, a card and a chip, which start again and again."""

    def __init__(self, *releases: int, card: bool = True):
        folder = empty_scratch_folder("miasma-boot-stage-test")
        self.root = folder + "/"
        self.card_folder = empty_scratch_folder("miasma-boot-stage-card") if card else None
        os.mkdir(self.root + "factory")
        write_text(self.root + "factory/release.json", json.dumps({"sequence": FACTORY_SEQUENCE}))
        os.mkdir(self.root + "releases")
        for sequence in releases:
            self.install(sequence)
        self.links = []
        switch_on()

    def install(self, sequence: int):
        os.mkdir(f"{self.root}releases/{sequence}")

    def start(self, release) -> str:
        """Start the chip's program once, with `release` as whichever release it chooses, and return how it ended."""

        def launch(link):
            self.links.append(link)
            release(link)

        if self.card_folder:
            vfs.mount(vfs.VfsPosix(self.card_folder), "/sd")  # pyright: ignore[reportAttributeAccessIssue] - Unix port only
        try:
            ended = outcome(lambda: boot(self.root, launch))
        finally:
            # The other tests run in the same MicroPython, and some want no card.
            if self.card_folder:
                vfs.umount("/sd")
        if ended in ("reset", "watchdog"):
            reset_by_watchdog()
        return ended

    def standing(self, release=None) -> "tuple[int, str]":
        """Start once more with a release that `release`, or Ctrl-C, ends, and return what started."""
        self.start(release or interrupted)
        return self.links[-1].sequence, self.links[-1].standing


def interrupted(link):
    raise KeyboardInterrupt


def crashes(link):
    raise ValueError("no such cat")


def hangs(link):
    fake_clock.advance(WATCHDOG_TIMEOUT_MS + 1)
    link.feed()


def runs_for(link, seconds: int):
    for _ in range(seconds // 10):
        fake_clock.advance(10_000)
        link.feed()


def asks_to_try(sequence: int):
    return lambda link: link.restart(TRY_RELEASE, sequence)


def presto_on_trial(**options) -> Presto:
    presto = Presto(FIRST, **options)
    assert presto.start(asks_to_try(FIRST)) == "reset"
    return presto


def proves_itself(link):
    link.prove(PROOF_INSTALLS)
    link.prove(PROOF_CHECKS)
    link.monitor_started()
    runs_for(link, 600)
    link.restart()


def presto_with_confirmed_release() -> Presto:
    presto = presto_on_trial()
    assert presto.start(proves_itself) == "reset"
    return presto


def test_a_fresh_presto_starts_its_factory_release_with_the_watchdog_running():
    presto = Presto()
    seen = []
    presto.start(lambda link: seen.append(watchdog_runs()))
    link = presto.links[0]
    assert seen == [True]
    assert (link.sequence, link.standing) == (FACTORY_SEQUENCE, FACTORY)
    assert link.directory == presto.root + "factory"
    assert link.boot_count == 1
    assert link.interface == INTERFACE


def test_the_watchdog_timeout_is_one_that_the_chip_takes():
    assert WATCHDOG_TIMEOUT_MS <= 16_777


def test_an_installed_release_goes_on_trial_from_its_own_directory():
    presto = presto_on_trial()
    assert presto.standing() == (FIRST, TRIAL)
    assert presto.links[-1].directory == f"{presto.root}releases/{FIRST}"
    assert presto.links[-1].proofs == 0


def test_a_release_that_proves_itself_is_confirmed_at_the_next_start():
    presto = presto_with_confirmed_release()
    assert presto.standing() == (FIRST, CONFIRMED)


def test_ten_minutes_of_the_monitor_is_a_proof_by_itself():
    presto = presto_on_trial()

    def runs(link):
        link.monitor_started()
        runs_for(link, 590)
        assert not link.proofs & PROOF_RAN
        runs_for(link, 10)
        assert link.proofs & PROOF_RAN
        link.restart()

    assert presto.start(runs) == "reset"
    presto.standing()
    assert presto.links[-1].proofs == PROOF_RAN


def test_a_proof_between_two_looks_at_the_clock_delays_neither():
    """`feed()` looks once a minute. A proof writes a note of its own, which must not put the next look off."""
    presto = presto_on_trial()
    proofs = []

    def runs(link):
        link.monitor_started()
        runs_for(link, 590)
        link.prove(PROOF_CHECKS)
        runs_for(link, 10)
        proofs.append(link.proofs)

    presto.start(runs)
    assert proofs == [PROOF_CHECKS | PROOF_RAN], proofs


def test_the_updaters_time_is_no_part_of_those_ten_minutes():
    """It may wait 90 s for Wi-Fi and 5 minutes for a slow download, and feeds the watchdog all the while."""
    presto = presto_on_trial()
    proofs = []

    def runs(link):
        runs_for(link, 1_250)
        proofs.append(link.proofs)
        link.monitor_started()
        runs_for(link, 300)
        # A second call changes nothing.
        link.monitor_started()
        runs_for(link, 290)
        proofs.append(link.proofs)
        runs_for(link, 70)
        proofs.append(link.proofs)

    presto.start(runs)
    assert proofs == [0, 0, PROOF_RAN], proofs


def test_proofs_survive_a_hang():
    presto = presto_on_trial()

    def hangs_after_proof(link):
        link.prove(PROOF_INSTALLS)
        hangs(link)

    assert presto.start(hangs_after_proof) == "watchdog"
    assert presto.standing() == (FIRST, TRIAL)
    assert presto.links[-1].proofs == PROOF_INSTALLS


def test_a_release_that_raises_restarts_the_presto_instead_of_freezing_it():
    presto = Presto()
    assert presto.start(crashes) == "reset"
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].last_end == "crashed"


def test_a_release_that_returns_or_exits_counts_as_crashed():
    for release in (lambda link: None, lambda link: sys.exit()):
        presto = Presto()
        assert presto.start(release) == "reset"
        presto.standing()
        assert presto.links[-1].last_end == "crashed"


def test_a_crash_leaves_its_last_line_on_the_card_for_the_next_run_to_report():
    presto = presto_on_trial()
    presto.start(crashes)
    assert read_text(f"{presto.card_folder}/crash.txt") == f"{FIRST} ValueError: no such cat\n"


def test_a_crash_without_a_card_still_restarts_the_presto():
    presto = Presto(card=False)
    assert presto.start(crashes) == "reset"
    presto.standing()
    assert presto.links[-1].last_end == "crashed"


def test_a_crash_never_writes_to_a_plain_folder_in_the_cards_place():
    """Such a folder is on the flash, where a write would hang the Presto, because the display still runs."""
    presto = Presto(card=False)
    crash_path = boot_start.CRASH_PATH
    boot_start.CRASH_PATH = presto.root + "sd/crash.txt"
    os.mkdir(presto.root + "sd")
    try:
        assert presto.start(crashes) == "reset"
    finally:
        boot_start.CRASH_PATH = crash_path
    assert os.listdir(presto.root + "sd") == []


def test_three_crashes_on_trial_send_the_presto_back_to_the_factory_release():
    presto = presto_on_trial()
    for _ in range(3):
        assert presto.standing(crashes) == (FIRST, TRIAL)
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].rejected == {"sequence": FIRST, "reason": "crashed"}


def test_three_hangs_on_trial_send_the_presto_back_to_the_confirmed_release():
    presto = presto_with_confirmed_release()
    presto.install(SECOND)
    presto.start(asks_to_try(SECOND))
    for _ in range(3):
        assert presto.standing(hangs) == (SECOND, TRIAL)
    assert presto.standing() == (FIRST, CONFIRMED)
    assert presto.links[-1].last_end == "hung"


def test_a_reset_while_the_state_is_saved_never_counts_one_crash_twice():
    """A crash counted twice could reject a good release for ever. One that goes missing only costs it time."""
    presto = presto_on_trial()
    presto.start(crashes)
    real_replace = boot_start.replace_file_text

    def saved_just_before_a_reset(path: str, text: str):
        real_replace(path, text)
        boot_start.machine.reset()

    boot_start.replace_file_text = saved_just_before_a_reset
    try:
        assert presto.start(crashes) == "reset"
    finally:
        boot_start.replace_file_text = real_replace
    press_reset_button()
    presto.standing()
    trial = json.loads(read_text(presto.root + "state.json"))["trial"]
    assert trial["crashes"] == 1, trial


def test_ctrl_c_before_the_release_starts_leaves_the_last_runs_end_to_be_counted():
    """After a hang, the note of the run that hung is still there until the next release has one."""
    presto = presto_on_trial()
    presto.start(hangs)
    real_choose = boot_start._choose

    def interrupted_choice(root, last_end):
        raise KeyboardInterrupt

    boot_start._choose = interrupted_choice
    try:
        assert presto.start(crashes) == "interrupted"
    finally:
        boot_start._choose = real_choose
    reset_by_watchdog()
    presto.standing()
    assert presto.links[-1].last_end == "hung"
    assert json.loads(read_text(presto.root + "state.json"))["trial"]["crashes"] == 1


def test_a_press_of_the_reset_button_is_no_hang():
    presto = presto_on_trial()
    for _ in range(5):
        outcome(lambda: boot(presto.root, lambda link: link.feed() or hangs(link)))
        press_reset_button()
    assert presto.standing() == (FIRST, TRIAL)
    assert presto.links[-1].last_end == "power lost"


def test_ctrl_c_stops_the_watchdog_and_reaches_the_repl():
    presto = Presto()
    assert presto.start(interrupted) == "interrupted"
    assert not watchdog_runs()
    reset_by_watchdog()
    presto.standing()
    assert presto.links[-1].last_end == "interrupted"


class PressesCtrlC:
    """`boot_stage.start`'s `micropython` and its `write_note()`, for a Ctrl-C that comes just before the first note."""

    def __init__(self):
        self.heard = True
        self.pressed = False

    def kbd_intr(self, character: int):
        self.heard = character == 3

    def write_note(self, *note):
        if not self.pressed:
            self.pressed = True
            if self.heard:
                raise KeyboardInterrupt
        write_note(*note)


def test_ctrl_c_just_before_the_new_note_loses_no_hang():
    """The note is the last run's until this run's replaces it, and Ctrl-C must not be able to mix the two up."""
    presto = presto_on_trial()
    presto.start(hangs)
    keyboard = PressesCtrlC()
    real_micropython = boot_start.micropython
    boot_start.micropython, boot_start.write_note = keyboard, keyboard.write_note
    try:
        assert presto.start(interrupted) == "interrupted"
    finally:
        boot_start.micropython, boot_start.write_note = real_micropython, write_note
    assert keyboard.pressed and keyboard.heard
    reset_by_watchdog()
    presto.standing()
    assert json.loads(read_text(presto.root + "state.json"))["trial"]["crashes"] == 1


def test_ctrl_c_during_the_pause_after_a_crash_reaches_the_repl_too():
    """A release that crashes at once leaves that pause as the only time for a computer to get in."""
    presto = Presto()
    sleep_ms = boot_start.time.sleep_ms

    def interrupted_sleep(duration_ms: int):
        assert duration_ms <= CRASH_PAUSE_MS
        raise KeyboardInterrupt

    boot_start.time.sleep_ms = interrupted_sleep
    try:
        assert presto.start(crashes) == "interrupted"
    finally:
        boot_start.time.sleep_ms = sleep_ms
    assert not watchdog_runs()
    note = read_note()
    assert note is not None and note[0] == "crashed"


def test_the_pause_after_a_crash_ends_before_the_watchdog_does():
    assert CRASH_PAUSE_MS < WATCHDOG_TIMEOUT_MS


def test_a_restart_says_why_to_the_next_run():
    for reason in (PLAIN, UPDATE):
        presto = Presto()
        presto.start(lambda link, reason=reason: link.restart(reason))
        presto.standing()
        assert (presto.links[-1].last_end, presto.links[-1].last_reason) == ("restarted", reason)


def test_a_restart_first_lets_the_console_reach_the_computer():
    """The USB port goes with the reset, and takes what the computer has not read yet. The note is safe before the wait."""
    presto = Presto()
    waits = []
    sleep_ms = boot_start.time.sleep_ms

    def recording_sleep(duration_ms: int):
        note = read_note()
        assert note is not None
        waits.append((duration_ms, note[0]))
        sleep_ms(duration_ms)

    boot_start.time.sleep_ms = recording_sleep
    try:
        assert presto.start(lambda link: link.restart(UPDATE)) == "reset"
    finally:
        boot_start.time.sleep_ms = sleep_ms
    assert waits == [(RESTART_PAUSE_MS, "restarted")], waits


def test_a_restart_for_an_update_hands_its_argument_to_the_next_run():
    """The monitor sends the time, which the chip's own clock loses in the reset."""
    presto = Presto()
    presto.start(lambda link: link.restart(UPDATE, 1_798_761_600))
    presto.standing()
    assert presto.links[-1].last_argument == 1_798_761_600


def test_restarts_for_an_update_that_bring_nothing_are_counted():
    presto = Presto()
    for expected_tries in range(3):
        presto.start(lambda link: link.restart(UPDATE))
        assert presto.links[-1].update_tries == expected_tries


def test_a_trial_that_has_run_for_a_day_unproven_restarts_by_itself_and_is_set_aside():
    presto = presto_on_trial()
    assert presto.start(lambda link: runs_for(link, TRIAL_LIMIT_S * 2)) == "reset"
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].waiting == FIRST
    assert presto.links[-1].rejected is None


def monitors_for(link, seconds: int):
    """Run the monitor for so long, and end it where the watchdog would. `BootLink.feed()` may leave the watchdog alone."""
    link.monitor_started()
    for _ in range(seconds // 10):
        fake_clock.advance(10_000)
        boot_start.machine.check_watchdog()  # pyright: ignore[reportAttributeAccessIssue] - the fake chip's own
        link.feed()


def test_a_monitor_whose_trial_has_run_out_is_told_and_restarts_when_its_log_is_safe():
    """The boot stage cannot know what a release still has to save. A restart from inside `feed()` lost the last lines
    of the log, which are the ones that say why the release never proved itself."""
    presto = presto_on_trial()
    told_after_s = []

    def saves_its_log_first(link):
        started_ms = fake_clock.now_ms()
        link.monitor_started()
        while not link.out_of_time:
            fake_clock.advance(1_000)
            link.feed()
        told_after_s.append((fake_clock.now_ms() - started_ms) // 1000)
        fake_clock.advance(3_000)
        link.restart()

    assert presto.start(saves_its_log_first) == "reset"
    assert TRIAL_LIMIT_S <= told_after_s[0] <= TRIAL_LIMIT_S + 60, told_after_s
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].last_end == "restarted"
    assert presto.links[-1].waiting == FIRST


def test_a_monitor_that_never_notices_the_end_of_its_trial_is_reset_by_the_watchdog():
    """Feeding no longer helps it, so it has 16 s, whatever it does. That is no crash of the release."""
    presto = presto_on_trial()
    started_ms = fake_clock.now_ms()
    assert presto.start(lambda link: monitors_for(link, TRIAL_LIMIT_S * 2)) == "watchdog"
    lasted_ms = fake_clock.now_ms() - started_ms
    assert lasted_ms <= TRIAL_LIMIT_S * 1000 + 60_000 + WATCHDOG_TIMEOUT_MS + 10_000, lasted_ms
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].last_end == "restarted"
    assert presto.links[-1].waiting == FIRST
    assert presto.links[-1].rejected is None


def until_out_of_time(link):
    link.monitor_started()
    while not link.out_of_time:
        fake_clock.advance(10_000)
        link.feed()


def test_nothing_that_a_release_does_after_its_time_brings_it_back():
    """A crash, Ctrl-C, or a restart for some other reason can all come between the end of the trial and the reset."""

    def crashes_then(link):
        until_out_of_time(link)
        crashes(link)

    def is_interrupted_then(link):
        until_out_of_time(link)
        raise KeyboardInterrupt

    def restarts_for_an_update_then(link):
        until_out_of_time(link)
        link.restart(UPDATE)

    def brings_one_proof_then_hangs(link):
        until_out_of_time(link)
        link.prove(PROOF_CHECKS)
        fake_clock.advance(WATCHDOG_TIMEOUT_MS + 1)
        boot_start.machine.check_watchdog()  # pyright: ignore[reportAttributeAccessIssue] - the fake chip's own

    for release, end in (
        (crashes_then, "reset"),
        (is_interrupted_then, "interrupted"),
        (restarts_for_an_update_then, "reset"),
        (brings_one_proof_then_hangs, "watchdog"),
    ):
        presto = presto_on_trial()
        assert presto.start(release) == end
        if end == "interrupted":
            reset_by_watchdog()
        assert presto.standing() == (FACTORY_SEQUENCE, FACTORY), end
        assert presto.links[-1].waiting == FIRST, end


def test_a_crash_after_the_end_of_a_trial_is_no_third_crash():
    """A trial that runs out is set aside and may come back. With two crashes before it, one that came while the release
    saved its log would reject it for good instead."""
    presto = presto_on_trial()
    assert [presto.start(crashes), presto.start(crashes)] == ["reset", "reset"]

    def crashes_when_its_time_is_up(link):
        until_out_of_time(link)
        crashes(link)

    assert presto.start(crashes_when_its_time_is_up) == "reset"
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    assert presto.links[-1].last_end == "restarted"
    assert presto.links[-1].waiting == FIRST
    assert presto.links[-1].rejected is None


def test_the_last_proof_still_counts_between_the_end_of_the_trial_and_the_reset():
    presto = presto_on_trial()

    def proves_itself_late(link):
        link.prove(PROOF_INSTALLS)
        until_out_of_time(link)
        link.prove(PROOF_CHECKS)
        link.restart()

    assert presto.start(proves_itself_late) == "reset"
    assert presto.standing() == (FIRST, CONFIRMED)


def test_a_trial_that_runs_out_before_the_monitor_starts_restarts_at_once():
    """The updater may be writing to the flash then, and the watchdog would strike in the middle of that. No log waits
    for the card yet."""
    presto = presto_on_trial()

    def uses_up_all_but_a_minute(link):
        runs_for(link, TRIAL_LIMIT_S - 60)
        link.restart()

    assert presto.start(uses_up_all_but_a_minute) == "reset"
    started_ms = fake_clock.now_ms()
    told = []

    def updates_for_ever(link):
        runs_for(link, 600)
        told.append(link.out_of_time)

    assert presto.start(updates_for_ever) == "reset"
    assert told == []
    assert fake_clock.now_ms() - started_ms <= 60_000 + RESTART_PAUSE_MS
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)


def test_only_a_release_on_trial_and_unproven_ever_runs_out_of_time():
    def monitors_for_two_days(link):
        monitors_for(link, TRIAL_LIMIT_S * 2)
        assert not link.out_of_time
        raise KeyboardInterrupt

    def proves_everything_then_monitors(link):
        link.prove(PROOF_INSTALLS)
        link.prove(PROOF_CHECKS)
        monitors_for_two_days(link)

    assert Presto().start(monitors_for_two_days) == "interrupted"
    assert presto_with_confirmed_release().start(monitors_for_two_days) == "interrupted"
    assert presto_on_trial().start(proves_everything_then_monitors) == "interrupted"


def test_a_runs_last_minute_counts_too():
    """The note goes out once a minute while the run lasts, and the last one brings the rest."""
    presto = presto_on_trial()

    def crashes_late(link):
        runs_for(link, 110)
        raise ValueError("no such cat")

    def restarts_late(link):
        runs_for(link, 110)
        link.restart()

    presto.start(crashes_late)
    presto.start(restarts_late)
    presto.standing()
    assert json.loads(read_text(presto.root + "state.json"))["trial"]["seconds"] == 220


def test_the_day_on_trial_adds_up_over_several_runs():
    presto = presto_on_trial()

    def runs_ten_hours(link):
        runs_for(link, 36_000)
        link.restart()

    assert presto.start(runs_ten_hours) == "reset"
    assert presto.start(runs_ten_hours) == "reset"
    started = fake_clock.now_ms()
    assert presto.start(lambda link: runs_for(link, TRIAL_LIMIT_S)) == "reset"
    assert 14_300_000 <= fake_clock.now_ms() - started <= 14_500_000


def test_a_trial_that_has_proved_everything_runs_on_past_the_day():
    presto = presto_on_trial()

    def proves_and_runs_on(link):
        link.prove(PROOF_INSTALLS)
        link.prove(PROOF_CHECKS)
        link.monitor_started()
        runs_for(link, TRIAL_LIMIT_S + 3_600)
        assert link.proofs == ALL_PROOFS
        link.restart()

    assert presto.start(proves_and_runs_on) == "reset"
    assert presto.standing() == (FIRST, CONFIRMED)


def test_a_proof_that_this_boot_stage_does_not_know_stands_in_nobodys_way():
    """A later release may bring more proofs than these, and the boot stage that left with the Presto never changes."""
    presto = presto_on_trial()

    def proves_more(link):
        link.prove(8)
        proves_itself(link)

    assert presto.start(proves_more) == "reset"
    assert presto.standing() == (FIRST, CONFIRMED)


def test_a_factory_release_or_a_confirmed_one_runs_for_as_long_as_it_likes():
    def runs_two_days(link):
        runs_for(link, TRIAL_LIMIT_S * 2)
        raise KeyboardInterrupt

    for presto in (Presto(), presto_with_confirmed_release()):
        assert presto.start(runs_two_days) == "interrupted"


def test_a_release_learns_which_releases_to_keep_and_which_it_may_install():
    presto = presto_with_confirmed_release()
    presto.install(SECOND)
    presto.start(asks_to_try(SECOND))
    presto.standing()
    link = presto.links[-1]
    assert sorted(link.keep) == [FIRST, SECOND]
    assert link.releases_directory == presto.root + "releases"
    assert not link.accepts(FIRST)
    assert not link.accepts(SECOND)
    assert link.accepts(SECOND + 1)


def test_a_release_set_aside_may_be_installed_again():
    presto = presto_on_trial()
    presto.start(lambda link: runs_for(link, TRIAL_LIMIT_S))
    presto.standing()
    assert presto.links[-1].accepts(FIRST)
    assert FIRST in presto.links[-1].keep


def test_the_state_file_is_written_only_when_something_changed():
    presto = Presto()
    presto.standing()
    os.remove(presto.root + "state.json")
    presto.standing()
    presto.standing()
    text = read_text(presto.root + "state.json")
    write_text(presto.root + "state.json", text + " \n")
    presto.standing()
    assert read_text(presto.root + "state.json") == text + " \n"


def test_a_state_file_that_cannot_be_read_starts_the_factory_release():
    presto = presto_with_confirmed_release()
    write_text(presto.root + "state.json", "{")
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)


def test_a_state_that_cannot_be_saved_does_not_stop_the_release():
    presto = Presto()
    os.mkdir(presto.root + "state.json.new")
    assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)


def test_a_factory_release_without_its_stamp_still_starts():
    for stamp in (None, "{", '{"sequence": "1000"}', "[]"):
        presto = Presto()
        os.remove(presto.root + "factory/release.json")
        if stamp is not None:
            write_text(presto.root + "factory/release.json", stamp)
        assert presto.standing() == (0, FACTORY), stamp


def test_a_fault_in_the_choosing_starts_the_factory_release():
    presto = presto_with_confirmed_release()
    choose = boot_start.BootState.choose

    def broken_choose(self, installed):
        raise RuntimeError("a bug")

    boot_start.BootState.choose = broken_choose
    try:
        assert presto.standing() == (FACTORY_SEQUENCE, FACTORY)
    finally:
        boot_start.BootState.choose = choose


def test_the_boot_stage_runs_a_release_from_its_own_files():
    """The one test that launches as the Presto does: the release's `miasma` comes from its directory, its drivers from
    its lib/, and secrets.py from the flash root."""
    presto = presto_on_trial()
    release = f"{presto.root}releases/{FIRST}"
    os.mkdir(release + "/miasma")
    os.mkdir(release + "/lib")
    write_text(release + "/miasma/__init__.py", "")
    write_text(release + "/lib/scratch_driver.py", "NAME = 'from the release'\n")
    write_text(presto.root + "scratch_driver.py", "NAME = 'from the flash root'\n")
    write_text(presto.root + "scratch_secrets.py", "KEY = 'made up'\n")
    write_text(
        release + "/miasma/start.py",
        "import os\nfrom scratch_driver import NAME\nfrom scratch_secrets import KEY\n"
        "def start(link):\n    link.seen = (os.getcwd(), NAME, KEY)\n    raise KeyboardInterrupt\n",
    )
    saved_modules = {name: sys.modules.pop(name) for name in list(sys.modules) if name.split(".")[0] == "miasma"}
    saved_path, saved_directory = list(sys.path), os.getcwd()
    links = []
    original_launch = boot_start.launch

    def launch(link):
        links.append(link)
        original_launch(link)

    try:
        ended = outcome(lambda: boot(presto.root, launch))
    finally:
        os.chdir(saved_directory)
        sys.path[:] = saved_path
        for name in ("miasma", "miasma.start", "scratch_driver", "scratch_secrets"):
            sys.modules.pop(name, None)
        sys.modules.update(saved_modules)
    assert ended == "interrupted"
    assert links[0].seen == (release, "from the release", "made up")
