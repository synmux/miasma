"""Tests for miasma.card_keeper: taking a failed microSD card off, and trying it again from the loop."""

import fake_clock
from fake_flash import call_on_presto_file_systems, formatted_card
from fake_sd_card import FakeSdCard

from miasma import sd_card
from miasma.card_keeper import FIRST_PAUSE_MS, LONGEST_PAUSE_MS, STEADY_MS, CardKeeper
from miasma.storage import append_file_text, mount_sd_card, sd_card_mounted

IDLE_MS = 20


def ignore_report(message: str):
    """Take a report that a test does not check."""


class Loop:
    """Calls the keeper's `tick()` as the live readout's loop does, every 20 ms."""

    def __init__(self, keeper: CardKeeper):
        self.keeper = keeper
        self.slow_ticks = 0
        self.longest_tick_ms = 0

    def run(self, duration_ms: int, until=None) -> "int | None":
        """Tick for `duration_ms`, or until `until()` says so, and then return how long that took."""
        began_ms = fake_clock.now_ms()
        while fake_clock.now_ms() - began_ms < duration_ms:
            if until is not None and until():
                return fake_clock.now_ms() - began_ms
            tick_began_ms = fake_clock.now_ms()
            if self.keeper.tick():
                self.slow_ticks += 1
            self.longest_tick_ms = max(self.longest_tick_ms, fake_clock.now_ms() - tick_began_ms)
            fake_clock.advance(IDLE_MS)
        return None


def with_card(card: "FakeSdCard | None", operation) -> list:
    """Start as the application does, with `card` in the slot, and return the keeper's reports. `operation` gets the
    keeper and its loop."""
    reports = []

    def run(flash):
        keeper = CardKeeper(mount_sd_card(ignore_report), report=reports.append)
        operation(keeper, Loop(keeper))

    call_on_presto_file_systems(run, card)
    return reports


def break_card(card: FakeSdCard):
    """Take the card out, and have Miasma find out with a write."""
    card.pull_out()
    try:
        append_file_text("/sd/log.txt", "lost\n")
    except OSError:
        return
    raise AssertionError("expected the write to fail")


def test_a_working_card_is_left_alone():
    card = FakeSdCard(formatted_card())

    def operation(keeper, loop):
        commands = len(card.commands)
        loop.run(60_000)
        assert keeper.mounted
        assert loop.slow_ticks == 0
        assert len(card.commands) == commands

    assert with_card(card, operation) == []


def test_a_card_that_comes_back_is_mounted_again():
    card = FakeSdCard(formatted_card())

    def operation(keeper, loop):
        append_file_text("/sd/log.txt", "before\n")
        break_card(card)
        loop.run(IDLE_MS)
        assert not keeper.mounted
        assert not sd_card_mounted()
        card.put_back()
        assert loop.run(2 * FIRST_PAUSE_MS, until=lambda: keeper.mounted) is not None
        assert sd_card_mounted()
        append_file_text("/sd/log.txt", "after\n")
        with open("/sd/log.txt") as log_file:
            assert log_file.read() == "before\nafter\n"
        assert keeper.losses == 1

    reports = with_card(card, operation)
    assert len(reports) == 2, reports
    assert reports[0].startswith("storage: microSD card lost: "), reports[0]
    assert reports[0].endswith("; trying again in 5 s"), reports[0]
    assert reports[1] == "storage: microSD card mounted at /sd, at try 1", reports[1]


def test_a_card_that_was_missing_at_the_start_is_mounted_when_it_turns_up():
    card = FakeSdCard(formatted_card())
    card.pull_out()

    def operation(keeper, loop):
        assert not keeper.mounted
        loop.run(3 * FIRST_PAUSE_MS + 1_000)
        card.put_back()
        assert loop.run(4 * FIRST_PAUSE_MS + 1_000, until=lambda: keeper.mounted) is not None
        assert keeper.losses == 0

    assert with_card(card, operation) == ["storage: microSD card mounted at /sd, at try 3"]


def test_an_empty_slot_is_tried_less_and_less_often_and_without_a_word():
    def operation(keeper, loop):
        tries = []
        for _ in range(12):
            began_ms = fake_clock.now_ms()
            # Each try at an empty slot takes two ticks.
            slow_ticks = loop.slow_ticks + 2
            loop.run(2 * LONGEST_PAUSE_MS, until=lambda slow_ticks=slow_ticks: loop.slow_ticks == slow_ticks)
            tries.append((fake_clock.now_ms() - began_ms) // 1000)
        assert tries[:4] == [5, 10, 20, 40], tries
        assert tries[-1] == LONGEST_PAUSE_MS // 1000, tries
        assert loop.longest_tick_ms < 100, loop.longest_tick_ms

    assert with_card(None, operation) == []


def test_a_card_that_takes_long_to_start_never_holds_up_the_loop():
    card = FakeSdCard(formatted_card())

    def operation(keeper, loop):
        break_card(card)
        card.ready_after_polls = 20
        card.put_back()
        assert loop.run(3 * FIRST_PAUSE_MS, until=lambda: keeper.mounted) is not None
        assert loop.longest_tick_ms < 100, loop.longest_tick_ms

    with_card(card, operation)


def test_a_card_that_keeps_failing_is_tried_less_often_each_time():
    """Or a dying card would fill the log with its comings and goings."""
    card = FakeSdCard(formatted_card())

    def operation(keeper, loop):
        for _ in range(3):
            break_card(card)
            card.put_back()
            loop.run(LONGEST_PAUSE_MS, until=lambda: not keeper.mounted)
            loop.run(LONGEST_PAUSE_MS, until=lambda: keeper.mounted)
        loop.run(STEADY_MS + 1_000)
        break_card(card)
        loop.run(IDLE_MS)
        assert keeper.losses == 4

    reports = with_card(card, operation)
    pauses = [report.split("trying again in ")[1] for report in reports if "lost" in report]
    assert pauses == ["5 s", "10 s", "20 s", "5 s"], reports


def test_the_keeper_says_how_it_stands():
    card = FakeSdCard(formatted_card())

    def operation(keeper, loop):
        assert keeper.next_try_ms() is None
        assert keeper.problem is None
        break_card(card)
        loop.run(IDLE_MS)
        assert 0 < keeper.next_try_ms() <= FIRST_PAUSE_MS
        assert keeper.problem
        loop.run(FIRST_PAUSE_MS + 1_000)
        assert keeper.problem == "OSError: no SD card", keeper.problem
        card.put_back()
        loop.run(3 * FIRST_PAUSE_MS, until=lambda: keeper.mounted)
        assert keeper.problem is None

    with_card(card, operation)


def test_without_the_firmwares_driver_nothing_is_tried():
    real_driver = sd_card.GuardedSDCard
    builds = []

    def missing_driver(spi, cs):
        builds.append(1)
        raise ImportError("no module named 'sdcard'")

    def operation(keeper, loop):
        builds.clear()
        loop.run(4 * FIRST_PAUSE_MS)
        assert len(builds) == 1, builds
        assert keeper.next_try_ms() is None
        assert not keeper.mounted

    sd_card.GuardedSDCard = missing_driver
    try:
        with_card(FakeSdCard(formatted_card()), operation)
    finally:
        sd_card.GuardedSDCard = real_driver


def test_no_error_of_the_cards_reaches_the_loop():
    real_driver = sd_card.GuardedSDCard

    def broken_driver(spi, cs):
        raise MemoryError("no room for the card")

    def operation(keeper, loop):
        sd_card.GuardedSDCard = broken_driver
        break_card(card)
        loop.run(3 * FIRST_PAUSE_MS)
        assert not keeper.mounted
        assert keeper.problem == "MemoryError: no room for the card", keeper.problem
        sd_card.GuardedSDCard = real_driver
        card.put_back()
        assert loop.run(LONGEST_PAUSE_MS, until=lambda: keeper.mounted) is not None

    card = FakeSdCard(formatted_card())
    try:
        with_card(card, operation)
    finally:
        sd_card.GuardedSDCard = real_driver
