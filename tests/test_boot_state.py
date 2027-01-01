"""Tests for boot_stage.state: which release starts, and what each end of a run does to that choice.

Each test lives through a few boots with `lives()`: a release starts, its run ends in some way, and the next boot takes
that in and chooses again. The state goes through its JSON text between boots, as it does on the Presto.
"""

from assertions import expect_error
from boot_stage.state import (
    ALL_PROOFS,
    CONFIRMED,
    CRASHED,
    FACTORY,
    HUNG,
    INTERRUPTED,
    POWER_LOST,
    PROOF_CHECKS,
    PROOF_INSTALLS,
    PROOF_RAN,
    RESTARTED,
    TRIAL,
    TRY_RELEASE,
    UPDATE,
    BootState,
    RunEnd,
)

FACTORY_SEQUENCE = 1_000
FIRST = 2_000
SECOND = 3_000
HOUR_S = 3_600


class Flash:
    """The releases on the flash, and the state file's text."""

    def __init__(self, *sequences: int):
        self.releases = set(sequences)
        self.text = None
        self.messages = []

    def boot(self, end: RunEnd) -> "tuple[int, str]":
        """One start: load the state, take in how the last run ended, choose a release, and save the state."""
        state = BootState.load(self.text, FACTORY_SEQUENCE, self.messages.append)
        state.take_in(end, self.releases.__contains__)
        chosen = state.choose(self.releases.__contains__)
        self.text = state.to_text()
        return chosen

    def state(self) -> BootState:
        return BootState.load(self.text, FACTORY_SEQUENCE, self.messages.append)


def end(kind: str, sequence: int = 0, seconds: int = 60, proofs: int = 0, reason: int = 0, argument: int = 0) -> RunEnd:
    return RunEnd(kind, sequence, seconds=seconds, proofs=proofs, reason=reason, argument=argument)


POWER_UP = end(POWER_LOST)


def asked_to_try(sequence: int, by: int = 0) -> RunEnd:
    """The end of a run whose updater installed `sequence`."""
    return end(RESTARTED, by, reason=TRY_RELEASE, argument=sequence)


def flash_with_confirmed_first() -> Flash:
    flash = Flash(FIRST)
    flash.boot(POWER_UP)
    flash.boot(asked_to_try(FIRST))
    assert flash.boot(end(RESTARTED, FIRST, proofs=ALL_PROOFS)) == (FIRST, CONFIRMED)
    return flash


def test_a_presto_with_no_state_file_starts_the_factory_release():
    assert Flash().boot(POWER_UP) == (0, FACTORY)


def test_an_installed_release_starts_on_trial_and_stays_there_until_it_has_proved_itself():
    flash = Flash(FIRST)
    flash.boot(POWER_UP)
    assert flash.boot(asked_to_try(FIRST)) == (FIRST, TRIAL)
    assert flash.boot(end(RESTARTED, FIRST, proofs=PROOF_RAN)) == (FIRST, TRIAL)


def test_a_trial_release_is_confirmed_once_its_runs_have_brought_all_three_proofs():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    assert flash.boot(end(RESTARTED, FIRST, proofs=PROOF_INSTALLS)) == (FIRST, TRIAL)
    assert flash.boot(end(RESTARTED, FIRST, proofs=PROOF_RAN)) == (FIRST, TRIAL)
    assert flash.boot(end(RESTARTED, FIRST, proofs=PROOF_CHECKS)) == (FIRST, CONFIRMED)
    assert flash.boot(POWER_UP) == (FIRST, CONFIRMED)


def test_proofs_from_a_run_that_then_crashed_still_count():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    assert flash.boot(end(CRASHED, FIRST, seconds=900, proofs=ALL_PROOFS)) == (FIRST, CONFIRMED)


def test_the_third_crash_or_hang_on_trial_rejects_the_release():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    assert flash.boot(end(CRASHED, FIRST)) == (FIRST, TRIAL)
    assert flash.boot(end(HUNG, FIRST)) == (FIRST, TRIAL)
    assert flash.boot(end(HUNG, FIRST)) == (0, FACTORY)
    assert flash.state().rejected == {"sequence": FIRST, "reason": "hung"}


def test_a_long_run_does_not_forgive_a_trial_release_its_crashes():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    for _ in range(2):
        assert flash.boot(end(CRASHED, FIRST, seconds=HOUR_S, proofs=PROOF_RAN)) == (FIRST, TRIAL)
    assert flash.boot(end(CRASHED, FIRST, seconds=HOUR_S, proofs=PROOF_RAN)) == (0, FACTORY)


def test_power_cuts_reject_a_trial_release_only_after_ten_starts():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    for _ in range(9):
        assert flash.boot(POWER_UP) == (FIRST, TRIAL)
    assert flash.boot(POWER_UP) == (0, FACTORY)
    assert flash.state().rejected == {"sequence": FIRST, "reason": "started 10 times without proving itself"}


def test_stopping_a_release_from_the_computer_counts_as_no_crash():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    for _ in range(5):
        assert flash.boot(end(INTERRUPTED, FIRST)) == (FIRST, TRIAL)


def test_a_rejected_release_never_goes_on_trial_again():
    flash = Flash(FIRST)
    flash.boot(asked_to_try(FIRST))
    for _ in range(3):
        flash.boot(end(CRASHED, FIRST))
    assert flash.boot(asked_to_try(FIRST)) == (0, FACTORY)
    assert flash.state().highest == FIRST


def test_a_failed_trial_returns_to_the_confirmed_release():
    flash = flash_with_confirmed_first()
    flash.releases.add(SECOND)
    assert flash.boot(asked_to_try(SECOND, by=FIRST)) == (SECOND, TRIAL)
    flash.boot(end(CRASHED, SECOND))
    flash.boot(end(CRASHED, SECOND))
    assert flash.boot(end(CRASHED, SECOND)) == (FIRST, CONFIRMED)


def test_confirming_a_release_keeps_the_one_before_it_to_fall_back_on():
    flash = flash_with_confirmed_first()
    flash.releases.add(SECOND)
    flash.boot(asked_to_try(SECOND, by=FIRST))
    assert flash.boot(end(RESTARTED, SECOND, proofs=ALL_PROOFS)) == (SECOND, CONFIRMED)
    assert flash.state().previous == FIRST
    flash.boot(end(CRASHED, SECOND))
    flash.boot(end(HUNG, SECOND))
    assert flash.boot(end(CRASHED, SECOND)) == (FIRST, CONFIRMED)
    flash.boot(end(CRASHED, FIRST))
    flash.boot(end(CRASHED, FIRST))
    assert flash.boot(end(CRASHED, FIRST)) == (0, FACTORY)


def test_ten_minutes_up_forgives_a_confirmed_release_its_crashes():
    flash = flash_with_confirmed_first()
    for _ in range(4):
        flash.boot(end(CRASHED, FIRST, seconds=60))
        assert flash.boot(end(CRASHED, FIRST, seconds=600)) == (FIRST, CONFIRMED)


def test_switching_off_and_on_forgives_a_confirmed_release_its_crashes():
    flash = flash_with_confirmed_first()
    flash.boot(end(CRASHED, FIRST))
    flash.boot(end(CRASHED, FIRST))
    flash.boot(POWER_UP)
    flash.boot(end(CRASHED, FIRST))
    assert flash.boot(end(CRASHED, FIRST)) == (FIRST, CONFIRMED)


def test_the_factory_release_is_never_rejected():
    flash = Flash()
    for _ in range(20):
        assert flash.boot(end(CRASHED)) == (0, FACTORY)
    assert flash.state().rejected is None


def test_a_day_without_proof_sets_the_release_aside_and_the_old_one_may_try_it_again():
    flash = flash_with_confirmed_first()
    flash.releases.add(SECOND)
    flash.boot(asked_to_try(SECOND, by=FIRST))
    for _ in range(5):
        assert flash.boot(end(RESTARTED, SECOND, seconds=4 * HOUR_S)) == (SECOND, TRIAL)
    assert flash.boot(end(RESTARTED, SECOND, seconds=4 * HOUR_S)) == (FIRST, CONFIRMED)
    assert flash.state().waiting == {"sequence": SECOND, "tries": 1}
    assert flash.state().rejected is None
    assert flash.boot(asked_to_try(SECOND, by=FIRST)) == (SECOND, TRIAL)


def test_the_third_day_without_proof_rejects_the_release():
    flash = flash_with_confirmed_first()
    flash.releases.add(SECOND)
    for _ in range(3):
        assert flash.boot(asked_to_try(SECOND, by=FIRST)) == (SECOND, TRIAL)
        assert flash.boot(end(RESTARTED, SECOND, seconds=24 * HOUR_S)) == (FIRST, CONFIRMED)
    assert flash.state().waiting is None
    assert flash.state().rejected == {"sequence": SECOND, "reason": "unproven after 3 tries of a day each"}
    assert flash.boot(asked_to_try(SECOND, by=FIRST)) == (FIRST, CONFIRMED)


def test_a_newer_release_replaces_one_still_on_trial():
    flash = flash_with_confirmed_first()
    flash.releases.update((SECOND, SECOND + 1))
    flash.boot(asked_to_try(SECOND, by=FIRST))
    flash.boot(end(CRASHED, SECOND))
    assert flash.boot(asked_to_try(SECOND + 1, by=SECOND)) == (SECOND + 1, TRIAL)
    assert flash.boot(end(CRASHED, SECOND + 1)) == (SECOND + 1, TRIAL)
    assert flash.boot(end(CRASHED, SECOND + 1)) == (SECOND + 1, TRIAL)
    assert flash.boot(end(CRASHED, SECOND + 1)) == (FIRST, CONFIRMED)


def test_a_release_no_newer_than_the_factory_one_never_goes_on_trial():
    flash = Flash(FACTORY_SEQUENCE - 1, FACTORY_SEQUENCE)
    assert flash.boot(asked_to_try(FACTORY_SEQUENCE)) == (0, FACTORY)
    assert flash.boot(asked_to_try(FACTORY_SEQUENCE - 1)) == (0, FACTORY)


def test_a_release_that_is_not_on_the_flash_never_goes_on_trial_and_may_be_installed_again():
    flash = Flash()
    assert flash.boot(asked_to_try(FIRST)) == (0, FACTORY)
    flash.releases.add(FIRST)
    assert flash.boot(asked_to_try(FIRST)) == (FIRST, TRIAL)


def test_a_release_that_has_vanished_from_the_flash_gives_way_to_the_next():
    flash = flash_with_confirmed_first()
    flash.releases.add(SECOND)
    flash.boot(asked_to_try(SECOND, by=FIRST))
    flash.releases.remove(SECOND)
    assert flash.boot(POWER_UP) == (FIRST, CONFIRMED)
    flash.releases.remove(FIRST)
    assert flash.boot(POWER_UP) == (0, FACTORY)


def test_restarts_for_an_update_are_counted_until_one_brings_a_release_to_try():
    flash = Flash(FIRST)
    flash.boot(end(RESTARTED, reason=UPDATE))
    flash.boot(end(RESTARTED, reason=UPDATE))
    assert flash.state().update_tries == 2
    flash.boot(asked_to_try(FIRST))
    assert flash.state().update_tries == 0


def test_switching_off_and_on_starts_the_count_of_update_restarts_again():
    flash = Flash()
    flash.boot(end(RESTARTED, reason=UPDATE))
    flash.boot(POWER_UP)
    assert flash.state().update_tries == 0


def test_a_state_file_that_makes_no_sense_starts_the_factory_release_and_is_replaced():
    good_text = flash_with_confirmed_first().text or ""
    for bad_text in (
        "",
        "{",
        "[]",
        '{"format":1}',
        '{"format":2}',
        good_text.replace(f'"confirmed":{FIRST}', '"confirmed":"2000"'),
        good_text.replace(f'"confirmed":{FIRST}', '"confirmed":-1'),
        good_text.replace('"trial":null', '"trial":{"sequence":3000}'),
        good_text.replace('"crashes":0', '"crashes":true'),
    ):
        flash = Flash(FIRST)
        flash.text = bad_text
        assert flash.boot(POWER_UP) == (0, FACTORY), bad_text
        assert len(flash.messages) == 1, flash.messages
        assert flash.boot(POWER_UP) == (0, FACTORY)
        assert len(flash.messages) == 1, flash.messages


def test_a_new_factory_release_starts_afresh():
    """`just deploy` writes only the factory release, so the boot stage has to notice that it changed."""
    flash = flash_with_confirmed_first()
    state = BootState.load(flash.text, FIRST + 1, flash.messages.append)
    assert state.choose(flash.releases.__contains__) == (0, FACTORY)
    assert state.highest == FIRST + 1
    assert len(flash.messages) == 1, flash.messages


def test_a_run_end_of_an_unknown_kind_is_refused():
    expect_error(ValueError, lambda: RunEnd("banana", 0))
