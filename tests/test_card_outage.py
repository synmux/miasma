"""Tests for a whole outage of the microSD card: the monitor, the history's store, the card log and the keeper together,
on a flash that counts its writes, and with the firmware's real driver on a card that fails."""

import os

import fake_clock
from fake_flash import blank_card, call_on_presto_file_systems, formatted_card
from fake_sd_card import FakeSdCard

from miasma.card_keeper import CardKeeper
from miasma.card_log import CardLog
from miasma.history import QUARTER_S, History, HistoryStore
from miasma.local_time import epoch_from_civil
from miasma.monitor import Monitor
from miasma.readout_probes import RUN_BUDGET_MS
from miasma.sd_card import WAIT_LIMIT_MS
from miasma.sensors.scd41 import Scd41Reading
from miasma.storage import allow_flash_writes, append_file_text, forbid_flash_writes, mount_sd_card

START_S = epoch_from_civil(2027, 1, 1, 12, 0, 1)
IDLE_MS = 20


class RunningMiasma:
    """What `miasma.app.run()` builds around the card, with a console that reaches the card log, as the real one does."""

    def __init__(self, flash, start_s: int = START_S):
        self.flash = flash
        self.start_s = start_s
        self.console = []
        self.started_ms = fake_clock.now_ms()
        self.card_log = CardLog(wall_clock=self.now_s, report=self.log)
        mounted = mount_sd_card(self.log)
        self.card_log.enabled = mounted
        forbid_flash_writes()
        self.flash_changes = flash.changes
        self.card = CardKeeper(mounted, report=self.log)
        self.monitor = Monitor(
            HistoryStore(enabled=mounted),
            wall_clock=self.now_s,
            report=self.log,
            card_log=self.card_log,
            card=self.card,
        )
        self.longest_tick_ms = 0

    def now_s(self) -> int:
        return self.start_s + (fake_clock.now_ms() - self.started_ms) // 1000

    def log(self, line: str):
        self.console.append(line)
        self.card_log.add(line)

    def run(self, duration_s: int, co2_ppm: int = 600):
        """Run the loop's idle calls for so long, with a reading and a line of the log every minute."""
        end_s = self.now_s() + duration_s
        next_reading_s = self.now_s()
        while self.now_s() < end_s:
            if self.now_s() >= next_reading_s:
                next_reading_s += 60
                self.monitor.conditions.note_scd41(Scd41Reading(co2_ppm, 21.0, 40.0))
                self.log(f"reading at {self.now_s() - self.start_s} s")
            began_ms = fake_clock.now_ms()
            went_to_card = self.monitor.tick()
            self.longest_tick_ms = max(self.longest_tick_ms, fake_clock.now_ms() - began_ms)
            # Steps of a second between ticks that have nothing to do keep the test quick.
            due_ms = self.card.next_try_ms()
            busy = went_to_card or (due_ms is not None and due_ms < 1_000)
            fake_clock.advance(IDLE_MS if busy else 1_000)

    def check_flash(self):
        changes = self.flash.changes - self.flash_changes
        assert changes == 0, f"{changes} changes to the flash"


def log_text() -> str:
    with open("/sd/logs/20270101.txt") as log_file:
        return log_file.read()


def saved_history(now_s: int) -> History:
    history = History()
    assert HistoryStore(enabled=True).load(history, now_s)
    return history


def on_presto(card, operation):
    try:
        call_on_presto_file_systems(operation, card)
    finally:
        allow_flash_writes()


def test_an_outage_loses_no_line_of_the_log_and_no_reading():
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(2 * QUARTER_S)
        card.pull_out()
        miasma.run(2 * QUARTER_S)
        assert not miasma.card.mounted
        card.put_back()
        miasma.run(2 * QUARTER_S)
        assert miasma.card.mounted
        text = log_text()
        for minute in range(90):
            assert text.count(f"reading at {60 * minute} s\n") == 1, minute
        now_s = miasma.now_s()
        saved = saved_history(now_s)
        for quarters_ago in range(1, 7):
            assert saved.quarter_mean("co2", quarters_ago, now_s) == 600, quarters_ago
        assert sum("microSD card lost" in line for line in miasma.console) == 1, miasma.console
        assert sum("could not" in line for line in miasma.console) <= 1, miasma.console
        assert miasma.longest_tick_ms < RUN_BUDGET_MS, miasma.longest_tick_ms
        miasma.check_flash()

    on_presto(card, operation)


def test_a_card_that_sticks_costs_one_wait_and_no_more():
    """The firmware's own driver would wait until the watchdog reset the chip."""
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(120)
        card.write_busy_ms = 3_600_000
        miasma.run(120)
        assert not miasma.card.mounted
        assert WAIT_LIMIT_MS <= miasma.longest_tick_ms < WAIT_LIMIT_MS + 100, miasma.longest_tick_ms
        miasma.check_flash()

    on_presto(card, operation)


def test_a_card_that_is_slow_but_never_stuck_cannot_hold_the_loop_either():
    """After an outage the log catches up with several blocks to a write, and each of them waits."""
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(120)
        card.pull_out()
        miasma.run(600)
        for filler in range(200):
            miasma.log(f"filler {filler} " + "x" * 70)
        card.write_busy_ms = 200
        card.put_back()
        miasma.longest_tick_ms = 0
        miasma.run(3_600)
        assert miasma.longest_tick_ms < WAIT_LIMIT_MS + 100, miasma.longest_tick_ms
        # It is a lost card, so that the pauses between the tries grow.
        assert 1 < miasma.card.losses < 10, miasma.card.losses
        card.write_busy_ms = 0
        miasma.run(1_800)
        text = log_text()
        assert all(text.count(f"filler {filler} x") == 1 for filler in range(200))
        miasma.check_flash()

    on_presto(card, operation)


def test_a_restart_soon_after_an_outage_still_writes_the_whole_backlog():
    """The card works, with waits well within the limit for each write, but not for all of them together."""
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        for filler in range(400):
            miasma.log(f"filler {filler} " + "x" * 70)
        card.write_busy_ms = 30
        miasma.card_log.flush_everything()
        assert miasma.card_log.waiting == 0
        text = log_text()
        assert all(text.count(f"filler {filler} x") == 1 for filler in range(400))

    on_presto(card, operation)


def test_a_restart_gives_up_on_a_card_that_sticks():
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        for filler in range(400):
            miasma.log(f"filler {filler} " + "x" * 70)
        card.write_busy_ms = 3_600_000
        began_ms = fake_clock.now_ms()
        miasma.card_log.flush_everything()
        assert WAIT_LIMIT_MS <= fake_clock.now_ms() - began_ms < WAIT_LIMIT_MS + 100
        assert miasma.card_log.waiting >= 400, miasma.card_log.waiting

    on_presto(card, operation)


def test_the_load_at_the_start_does_not_pay_for_an_earlier_wait():
    """It runs in the DS3231 row's build, and not in an idle call."""
    card = FakeSdCard(formatted_card())

    def first_run(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(QUARTER_S)

    def second_run(flash):
        miasma = RunningMiasma(flash, START_S + QUARTER_S)
        miasma.monitor.tick()
        card.write_busy_ms = 130
        append_file_text("/sd/other.txt", "x")
        card.write_busy_ms = 0
        card.read_delay_ms = 25
        miasma.monitor.clock_restored()
        now_s = miasma.now_s()
        assert miasma.monitor.history.quarter_mean("co2", 1, now_s) == 600, miasma.console

    on_presto(card, first_run)
    on_presto(card, second_run)


def test_a_card_lost_between_two_steps_of_a_save_gets_the_whole_history_later():
    card = FakeSdCard(formatted_card())

    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(QUARTER_S - 60)
        # Tick as the loop does until the save of the quarter that closes has written its temporary file.
        while "miasma-history.json.new" not in os.listdir("/sd"):
            fake_clock.advance(1_000)
            miasma.monitor.tick()
        card.pull_out()
        miasma.run(QUARTER_S)
        assert not miasma.card.mounted
        card.put_back()
        miasma.run(QUARTER_S)
        now_s = miasma.now_s()
        saved = saved_history(now_s)
        assert [saved.quarter_mean("co2", quarters_ago, now_s) for quarters_ago in (2, 3)] == [600, 600]
        assert "miasma-history.json.new" not in os.listdir("/sd")
        miasma.check_flash()

    on_presto(card, operation)


def test_a_card_that_was_missing_at_the_start_gives_back_the_day_before():
    """A reset in the middle of a write leaves some cards dead for longer than the start waits."""
    card = FakeSdCard(formatted_card())

    def first_run(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(2 * QUARTER_S, co2_ppm=500)

    def second_run(flash):
        card.pull_out()
        miasma = RunningMiasma(flash, START_S + 3 * QUARTER_S)
        assert not miasma.card.mounted
        miasma.monitor.clock_restored()
        miasma.run(QUARTER_S, co2_ppm=900)
        card.put_back()
        miasma.run(QUARTER_S, co2_ppm=900)
        now_s = miasma.now_s()
        for history in (miasma.monitor.history, saved_history(now_s)):
            means = [history.quarter_mean("co2", quarters_ago, now_s) for quarters_ago in range(1, 6)]
            assert means == [900, 900, None, 500, 500], means
        lines = [line for line in log_text().split("\n") if "reading at " in line]
        assert len(lines) == 30 + 30, len(lines)
        miasma.check_flash()

    on_presto(card, first_run)
    on_presto(card, second_run)


def test_a_card_that_nobody_formatted_never_stops_miasma():
    def operation(flash):
        miasma = RunningMiasma(flash)
        miasma.monitor.clock_restored()
        miasma.run(QUARTER_S)
        assert not miasma.card.mounted
        assert miasma.card.problem
        assert miasma.longest_tick_ms < RUN_BUDGET_MS, miasma.longest_tick_ms
        miasma.check_flash()

    on_presto(blank_card(), operation)
