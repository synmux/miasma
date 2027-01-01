"""Tests for boot_stage.note: the note that a run leaves in the RP2350's scratch registers for the next start."""

from boot_stage.note import RUNNING, last_run_end, note_registers, read_note, write_note
from boot_stage.state import CRASHED, HUNG, INTERRUPTED, POWER_LOST, RESTARTED, TRY_RELEASE
from fake_chip import press_reset_button, reset_by_watchdog, switch_on

SEQUENCE = 1_798_761_600
NEXT_SEQUENCE = 4_294_967_295


def test_a_cold_chip_holds_no_note_which_means_that_the_power_went():
    switch_on()
    assert read_note() is None
    assert last_run_end().kind == POWER_LOST


def test_a_note_comes_back_whole_after_a_reset():
    switch_on()
    write_note(RESTARTED, SEQUENCE, seconds=86_400, proofs=5, reason=TRY_RELEASE, argument=NEXT_SEQUENCE)
    reset_by_watchdog()
    end = last_run_end()
    assert (end.kind, end.sequence, end.seconds) == (RESTARTED, SEQUENCE, 86_400)
    assert (end.proofs, end.reason, end.argument) == (5, TRY_RELEASE, NEXT_SEQUENCE)


def test_every_kind_of_end_that_a_note_can_tell_comes_back():
    for kind in (CRASHED, RESTARTED, INTERRUPTED):
        switch_on()
        write_note(kind, SEQUENCE)
        reset_by_watchdog()
        assert last_run_end().kind == kind


def test_a_run_still_marked_as_running_hung_if_the_watchdog_reset_the_chip():
    switch_on()
    write_note(RUNNING, SEQUENCE, seconds=120, proofs=1)
    reset_by_watchdog()
    end = last_run_end()
    assert (end.kind, end.sequence, end.seconds, end.proofs) == (HUNG, SEQUENCE, 120, 1)


def test_a_run_still_marked_as_running_lost_its_power_if_the_reset_button_was_pressed():
    switch_on()
    write_note(RUNNING, SEQUENCE, seconds=120, proofs=1)
    press_reset_button()
    end = last_run_end()
    assert (end.kind, end.sequence, end.seconds, end.proofs) == (POWER_LOST, SEQUENCE, 120, 1)


def test_a_note_with_any_word_changed_counts_as_none():
    for index in range(6):
        switch_on()
        write_note(CRASHED, SEQUENCE, seconds=7)
        registers = note_registers()
        registers[index] ^= 1
        assert read_note() is None, index


def test_scratch_registers_full_of_noise_count_as_no_note():
    switch_on()
    registers = note_registers()
    for index in range(len(registers)):
        registers[index] = 0xFFFF_FFFF
    assert read_note() is None
