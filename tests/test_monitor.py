"""Tests for miasma.monitor: the time base for the history, reloading it when the clock is set, and saving it as each
quarter hour closes."""

import fake_clock
import scratch_files

from miasma.history import QUARTER_S, History, HistoryStore
from miasma.local_time import epoch_from_civil
from miasma.monitor import Monitor
from miasma.sensors import scd41

CLOCK_EPOCH_S = epoch_from_civil(2026, 12, 16, 14, 0, 5)


class FakeWallClock:
    """Stands in for `time.time()`: UTC seconds that the test sets, moving with the fake clock."""

    def __init__(self, epoch_s: int):
        self.epoch_s = epoch_s

    def __call__(self) -> int:
        return self.epoch_s


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)


def store_in(folder: str, enabled: bool = True) -> HistoryStore:
    return HistoryStore(folder + "/history.json", enabled=enabled)


def test_before_the_clock_is_set_the_history_runs_on_seconds_since_start():
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
    )
    first_s = monitor.now_s()
    fake_clock.advance(61_000)
    assert monitor.now_s() == first_s + 61
    assert not monitor.clock_set


def test_readings_reach_the_history_on_the_current_time_base():
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
    )
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    assert monitor.history.minute_mean("co2", 0, monitor.now_s()) == 650


def test_setting_the_clock_switches_to_utc_and_starts_the_history_afresh():
    messages = Messages()
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
        report=messages,
    )
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    monitor.clock_restored()
    assert monitor.clock_set
    assert monitor.now_s() == CLOCK_EPOCH_S
    assert monitor.history.minute_mean("co2", 0, CLOCK_EPOCH_S) is None


def test_setting_the_clock_loads_the_saved_history():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    saved = History()
    saved.add("co2", 700, CLOCK_EPOCH_S - 600)
    store_in(folder).save(saved)
    messages = Messages()
    monitor = Monitor(store_in(folder), wall_clock=FakeWallClock(CLOCK_EPOCH_S), report=messages)
    monitor.clock_restored()
    assert monitor.history.minute_mean("co2", 10, CLOCK_EPOCH_S) == 700
    assert any("loaded" in line for line in messages.lines)


def test_a_damaged_history_file_is_reported_and_the_history_starts_empty():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    with open(folder + "/history.json", "w") as history_file:
        history_file.write("{not json")
    messages = Messages()
    monitor = Monitor(store_in(folder), wall_clock=FakeWallClock(CLOCK_EPOCH_S), report=messages)
    monitor.clock_restored()
    assert any("could not load" in line for line in messages.lines)
    assert monitor.history.minute_mean("co2", 0, CLOCK_EPOCH_S) is None


def test_the_history_is_saved_once_as_each_quarter_hour_closes():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    wall_clock = FakeWallClock(CLOCK_EPOCH_S)
    monitor = Monitor(store_in(folder), wall_clock=wall_clock, report=Messages())
    monitor.clock_restored()
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    assert monitor.tick() is False
    wall_clock.epoch_s += QUARTER_S
    assert monitor.tick() is True
    assert monitor.tick() is False
    reloaded = History()
    assert store_in(folder).load(reloaded, wall_clock.epoch_s)
    assert reloaded.quarter_mean("co2", 1, wall_clock.epoch_s) == 650


def test_without_the_clock_nothing_is_saved():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor = Monitor(store_in(folder), wall_clock=FakeWallClock(CLOCK_EPOCH_S), report=Messages())
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    fake_clock.advance(QUARTER_S * 1000)
    assert monitor.tick() is False
    assert not store_in(folder).load(History(), CLOCK_EPOCH_S)


class RecordingCardLog:
    def __init__(self):
        self.clock_set = False
        self.flush_checks = 0

    def flush_if_due(self) -> bool:
        self.flush_checks += 1
        return False


def test_the_card_log_learns_the_clock_and_flushes_on_each_tick():
    card_log = RecordingCardLog()
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
        report=Messages(),
        card_log=card_log,  # pyright: ignore[reportArgumentType] - a stand-in with the same two members
    )
    monitor.tick()
    assert card_log.flush_checks == 1
    assert not card_log.clock_set
    monitor.clock_restored()
    assert card_log.clock_set


def test_network_time_stepping_the_clock_back_or_far_forward_leaves_the_history_working():
    # Network time sets the clock under a running history: a few seconds back when the RP2350 ran fast, or hours
    # forward when the DS3231 held a valid but wrong time.
    wall_clock = FakeWallClock(CLOCK_EPOCH_S)
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False), wall_clock=wall_clock
    )
    monitor.clock_restored()
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    wall_clock.epoch_s -= 3
    monitor.tick()
    monitor.conditions.note_scd41(scd41.Scd41Reading(700, 21.0, 40.0))
    assert monitor.history.minute_mean("co2", 0, monitor.now_s()) is not None
    wall_clock.epoch_s += 6 * 3_600
    monitor.tick()
    monitor.conditions.note_scd41(scd41.Scd41Reading(800, 21.0, 40.0))
    assert monitor.history.minute_mean("co2", 0, monitor.now_s()) == 800
