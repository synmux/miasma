"""Tests for miasma.monitor: the time base for the history, reloading it when the clock is set, and saving it as each
quarter hour closes."""

import os

import fake_clock
import scratch_files

from miasma.history import QUARTER_S, History, HistoryStore
from miasma.local_time import epoch_from_civil
from miasma.monitor import Monitor
from miasma.remote_config import VerdictLimits
from miasma.sensors import scd41
from miasma.storage import TEMPORARY_SUFFIX
from miasma.verdicts import CO2_LIMITS_PPM, DEFAULT_BANDS, PARTICLES_LIMITS_UG_PER_M3

CLOCK_EPOCH_S = epoch_from_civil(2026, 12, 16, 14, 0, 5)
HUMIDITY_PERCENT = ((40, 60), (30, 65), (25, 75), (20, 85.5))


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
    # Working out the text, writing it and renaming the file each get a tick, because all three take 400 ms.
    assert [monitor.tick() for _ in range(5)] == [True, True, True, False, False]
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


class FlushingCardLog:
    """A card log whose flush is due at every tick, and writes."""

    def __init__(self):
        self.clock_set = False
        self.flushes = 0

    def flush_if_due(self) -> bool:
        self.flushes += 1
        return True


def test_tick_says_when_the_card_log_flush_wrote():
    card_log = FlushingCardLog()
    monitor = Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
        report=Messages(),
        card_log=card_log,  # pyright: ignore[reportArgumentType] - a stand-in with the same two members
    )
    assert monitor.tick() is True
    assert card_log.flushes == 1


def test_a_due_card_log_flush_waits_for_the_tick_after_a_quarter_hours_save():
    # On the Presto on 2026-12-20 a save took 202 ms to 214 ms and a flush 68 ms to 126 ms, and a save took up to 406 ms
    # on another Presto on 2027-01-01. One idle call of the screen has room for one job with the card within
    # RUN_BUDGET_MS.
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    wall_clock = FakeWallClock(CLOCK_EPOCH_S)
    card_log = FlushingCardLog()
    monitor = Monitor(
        store_in(folder),
        wall_clock=wall_clock,
        report=Messages(),
        card_log=card_log,  # pyright: ignore[reportArgumentType] - a stand-in with the same two members
    )
    monitor.clock_restored()
    monitor.tick()
    flushes_before = card_log.flushes
    wall_clock.epoch_s += QUARTER_S
    for _ in range(3):
        assert monitor.tick() is True
        assert card_log.flushes == flushes_before
    assert store_in(folder).load(History(), wall_clock.epoch_s)
    assert monitor.tick() is True
    assert card_log.flushes == flushes_before + 1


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


class FakeCard:
    """Stands in for the CardKeeper: the test says whether a card is there, and when its tick went to the slot."""

    def __init__(self, mounted: bool):
        self.mounted = mounted
        self.went_to_slot = False
        self.ticks = 0

    def tick(self) -> bool:
        self.ticks += 1
        return self.went_to_slot


class SwitchableCardLog(RecordingCardLog):
    def __init__(self):
        super().__init__()
        self.enabled = True


def monitor_with_card(
    folder: str, mounted: bool, card_log: "SwitchableCardLog | None" = None
) -> "tuple[Monitor, FakeCard, FakeWallClock, Messages]":
    card = FakeCard(mounted)
    wall_clock = FakeWallClock(CLOCK_EPOCH_S)
    messages = Messages()
    monitor = Monitor(
        store_in(folder, enabled=mounted),
        wall_clock=wall_clock,
        report=messages,
        card_log=card_log or SwitchableCardLog(),  # pyright: ignore[reportArgumentType] - a stand-in with the same members
        card=card,  # pyright: ignore[reportArgumentType] - a stand-in with the same members
    )
    return monitor, card, wall_clock, messages


def save_old_history(folder: str, co2_ppm: int, epoch_s: int):
    saved = History()
    saved.add("co2", co2_ppm, epoch_s)
    store_in(folder).save(saved)


def test_a_save_that_lost_its_card_starts_again_from_the_present_history():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=True)
    monitor.clock_restored()
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    wall_clock.epoch_s += QUARTER_S
    for steps_before_the_loss in (1, 2):
        for _ in range(steps_before_the_loss):
            assert monitor.tick() is True
        card.mounted = False
        assert monitor.tick() is False
        monitor.conditions.note_scd41(scd41.Scd41Reading(800, 21.0, 40.0))
        wall_clock.epoch_s += QUARTER_S
        card.mounted = True
    while monitor.tick():
        pass
    reloaded = History()
    assert store_in(folder).load(reloaded, wall_clock.epoch_s)
    means = [reloaded.quarter_mean("co2", quarters_ago, wall_clock.epoch_s) for quarters_ago in (1, 2, 3)]
    assert means == [800, 800, 650], means
    assert len(messages.lines) == 1 and messages.lines[0].startswith("history: saved "), messages.lines


def test_the_history_and_the_card_log_follow_the_card():
    card_log = SwitchableCardLog()
    monitor, card, _, _ = monitor_with_card(
        scratch_files.empty_scratch_folder("miasma-monitor-tests"), mounted=True, card_log=card_log
    )
    monitor.tick()
    assert monitor.store.enabled and card_log.enabled
    card.mounted = False
    monitor.tick()
    assert not monitor.store.enabled and not card_log.enabled
    card.mounted = True
    monitor.tick()
    assert monitor.store.enabled and card_log.enabled


def test_a_tick_in_which_the_keeper_went_to_the_slot_does_nothing_else():
    card_log = SwitchableCardLog()
    monitor, card, _, _ = monitor_with_card(
        scratch_files.empty_scratch_folder("miasma-monitor-tests"), mounted=False, card_log=card_log
    )
    card.went_to_slot = True
    assert monitor.tick() is True
    assert card_log.flush_checks == 0
    card.went_to_slot = False
    assert monitor.tick() is False
    assert card_log.flush_checks == 1


def test_a_card_that_turns_up_late_brings_the_saved_history_and_then_gets_the_new_one():
    """Saving first would put the last few minutes in place of the last day."""
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    save_old_history(folder, 700, CLOCK_EPOCH_S - 2 * QUARTER_S)
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=False)
    monitor.clock_restored()
    assert messages.lines == []
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    wall_clock.epoch_s += QUARTER_S
    monitor.tick()
    card.mounted = True
    slow_ticks = [monitor.tick() for _ in range(7)]
    # The load, the merge and the three steps of the save each get a tick of their own.
    assert slow_ticks == [True, True, True, True, True, False, False], slow_ticks
    now_s = wall_clock.epoch_s
    assert monitor.history.quarter_mean("co2", 1, now_s) == 650
    assert monitor.history.quarter_mean("co2", 3, now_s) == 700
    reloaded = History()
    assert store_in(folder).load(reloaded, now_s)
    assert reloaded.quarter_mean("co2", 1, now_s) == 650
    assert reloaded.quarter_mean("co2", 3, now_s) == 700
    assert len(messages.lines) == 2, messages.lines
    assert messages.lines[0] == f"history: loaded {monitor.store.path}"
    assert messages.lines[1].startswith("history: saved ")


def test_a_card_that_turns_up_before_the_clock_is_set_waits_for_it():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    save_old_history(folder, 700, CLOCK_EPOCH_S - QUARTER_S)
    monitor, card, _, messages = monitor_with_card(folder, mounted=False)
    monitor.tick()
    card.mounted = True
    assert [monitor.tick() for _ in range(3)] == [False, False, False]
    monitor.clock_restored()
    assert messages.lines == [f"history: loaded {monitor.store.path}"], messages.lines
    assert [monitor.tick() for _ in range(3)] == [False, False, False]
    assert monitor.history.quarter_mean("co2", 1, CLOCK_EPOCH_S) == 700


def test_a_card_that_comes_back_gets_the_history_and_is_not_read_again():
    """What is in RAM is newer than anything on the card, which may even be another one."""
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=True)
    monitor.clock_restored()
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    card.mounted = False
    monitor.tick()
    wall_clock.epoch_s += QUARTER_S
    assert monitor.tick() is False
    save_old_history(folder, 999, CLOCK_EPOCH_S - QUARTER_S)
    card.mounted = True
    assert [monitor.tick() for _ in range(5)] == [True, True, True, False, False]
    reloaded = History()
    assert store_in(folder).load(reloaded, wall_clock.epoch_s)
    assert reloaded.quarter_mean("co2", 1, wall_clock.epoch_s) == 650
    assert reloaded.quarter_mean("co2", 2, wall_clock.epoch_s) is None
    assert len(messages.lines) == 1 and messages.lines[0].startswith("history: saved "), messages.lines


def test_a_damaged_history_on_a_late_card_is_reported_and_replaced():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=False)
    scratch_files.write_text(monitor.store.path, "not json")
    monitor.clock_restored()
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    card.mounted = True
    assert [monitor.tick() for _ in range(5)] == [True, True, True, True, False]
    assert "could not load" in messages.lines[0], messages.lines
    assert monitor.history.quarter_mean("co2", 0, wall_clock.epoch_s) == 650
    assert store_in(folder).load(History(), wall_clock.epoch_s)


class FailingStore(HistoryStore):
    """A store whose card fails at the next load."""

    fails = True

    def load(self, history: History, now_s: int) -> bool:
        if self.fails and self.enabled:
            raise OSError("the microSD card has failed")
        return super().load(history, now_s)


def test_a_history_that_a_working_card_cannot_give_is_tried_once_and_holds_nothing_up():
    """A damaged file system can refuse one file while the card itself works, so the card never comes off."""
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    for mounted_at_first in (True, False):
        card_log = SwitchableCardLog()
        monitor, card, _, messages = monitor_with_card(folder, mounted=mounted_at_first, card_log=card_log)
        monitor.store = FailingStore(monitor.store.path, enabled=mounted_at_first)
        monitor.clock_restored()
        card.mounted = True
        for _ in range(7):
            monitor.tick()
        assert len([line for line in messages.lines if "could not load" in line]) == 1, messages.lines
        assert card_log.flush_checks >= 2, card_log.flush_checks


def test_a_history_that_was_replaced_is_not_read_back_when_the_card_returns():
    """It would be this run's own, and the readings of the open quarter would count twice."""
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=True)
    store = monitor.store = FailingStore(monitor.store.path, enabled=True)
    monitor.clock_restored()
    store.fails = False
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    wall_clock.epoch_s += QUARTER_S
    while monitor.tick():
        pass
    assert any("history: saved" in line for line in messages.lines), messages.lines
    card.mounted = False
    monitor.tick()
    card.mounted = True
    while monitor.tick():
        pass
    assert not [line for line in messages.lines if "history: loaded" in line], messages.lines


def test_a_save_cut_short_in_its_rename_is_not_read_back_when_the_card_returns():
    """The rename deletes the old file first, and the temporary file that stays holds this run's own readings."""
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    monitor, card, wall_clock, messages = monitor_with_card(folder, mounted=True)
    store = monitor.store = FailingStore(monitor.store.path, enabled=True)
    monitor.clock_restored()
    store.fails = False
    monitor.conditions.note_scd41(scd41.Scd41Reading(650, 21.0, 40.0))
    wall_clock.epoch_s += QUARTER_S
    monitor.tick()
    monitor.tick()
    assert os.listdir(folder) == [store.path.rsplit("/", 1)[1] + TEMPORARY_SUFFIX], os.listdir(folder)
    card.mounted = False
    monitor.tick()
    card.mounted = True
    while monitor.tick():
        pass
    assert not [line for line in messages.lines if "history: loaded" in line], messages.lines


def test_a_card_that_fails_during_the_load_is_read_when_it_comes_back():
    folder = scratch_files.empty_scratch_folder("miasma-monitor-tests")
    save_old_history(folder, 700, CLOCK_EPOCH_S - QUARTER_S)
    for mounted_at_start in (True, False):
        monitor, card, wall_clock, messages = monitor_with_card(folder, mounted_at_start)
        monitor.store = FailingStore(monitor.store.path, enabled=mounted_at_start)
        monitor.clock_restored()
        card.mounted = True
        monitor.tick()
        assert "could not load" in messages.lines[0], messages.lines
        card.mounted = False
        monitor.tick()
        monitor.store.fails = False
        card.mounted = True
        for _ in range(4):
            monitor.tick()
        assert monitor.history.quarter_mean("co2", 1, wall_clock.epoch_s) == 700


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


def verdict_monitor(messages: Messages) -> Monitor:
    return Monitor(
        store_in(scratch_files.empty_scratch_folder("miasma-monitor-tests"), enabled=False),
        wall_clock=FakeWallClock(CLOCK_EPOCH_S),
        report=messages,
    )


def test_the_verdicts_start_on_the_default_bands():
    assert verdict_monitor(Messages()).bands == DEFAULT_BANDS


def test_limits_that_change_nothing_change_and_say_nothing():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits())
    monitor.apply_verdict_limits(None)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(800, 1000, 1500, 2000)))
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == []


def test_new_co2_limits_apply_at_once_and_say_so():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    assert monitor.bands.co2 == (("fresh", 700), ("fair", 900), ("stale", 1200), ("poor", 1800))
    assert monitor.bands.particles == PARTICLES_LIMITS_UG_PER_M3
    assert messages.lines == ["config: CO2 limits 700, 900, 1200, 1800 ppm, as the config file asks"]
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    assert len(messages.lines) == 1, "the same limits again say nothing"


def test_new_particle_limits_apply_at_once_and_say_so():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(pm2_5_ug_per_m3=(10, 20, 40, 60.5)))
    assert monitor.bands.particles == (("fresh", 10), ("fair", 20), ("stale", 40), ("poor", 60.5))
    assert monitor.bands.co2 == CO2_LIMITS_PPM
    assert messages.lines == ["config: PM2.5 limits 10, 20, 40, 60.5 ug/m3, as the config file asks"]


def test_limits_that_go_from_the_file_return_the_defaults_and_say_so():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800), pm2_5_ug_per_m3=(10, 20, 40, 60)))
    messages.lines.clear()
    monitor.apply_verdict_limits(VerdictLimits(pm2_5_ug_per_m3=(10, 20, 40, 60)))
    assert monitor.bands.co2 == CO2_LIMITS_PPM
    assert messages.lines == ["config: CO2 limits back to the default, 800, 1000, 1500, 2000 ppm"]
    messages.lines.clear()
    monitor.apply_verdict_limits(None)
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == ["config: PM2.5 limits back to the default, 15, 49, 73, 100 ug/m3"]


def test_limits_equal_to_the_defaults_in_the_file_count_as_going_back_to_them():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    messages.lines.clear()
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(800, 1000, 1500, 2000)))
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == ["config: CO2 limits back to the default, 800, 1000, 1500, 2000 ppm"]


def test_new_light_limits_apply_at_once_and_say_so_in_kelvin():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))
    assert monitor.bands.light_kelvin == (("fresh", 2700), ("fair", 3500), ("stale", 4500), ("poor", 5500))
    assert monitor.bands.co2 == CO2_LIMITS_PPM and monitor.bands.particles == PARTICLES_LIMITS_UG_PER_M3
    assert messages.lines == ["config: light limits 2700, 3500, 4500, 5500 K, as the config file asks"]
    monitor.apply_verdict_limits(VerdictLimits())
    assert monitor.bands.light_kelvin is None
    assert messages.lines[-1] == "config: light limits removed; the blue share judges the light again"
    assert len(messages.lines) == 2


def test_changed_limits_make_their_reading_improve_at_once_and_leave_the_others_alone():
    monitor = verdict_monitor(Messages())
    memory = monitor.verdict_memory
    # Held at stale, because 990 ppm is not yet 50 inside the 1000 ppm limit of fair.
    memory.settle("co2", "stale", 1100, CO2_LIMITS_PPM, lambda upper: 50)
    memory.settle("particles", "stale", 60, PARTICLES_LIMITS_UG_PER_M3, lambda upper: upper * 0.1)
    assert memory.settle("co2", "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "stale"
    assert memory.settle("particles", "fair", 48, PARTICLES_LIMITS_UG_PER_M3, lambda upper: upper * 0.1) == "stale"
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    assert memory.settle("co2", "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "fair"
    assert memory.settle("particles", "fair", 48, PARTICLES_LIMITS_UG_PER_M3, lambda upper: upper * 0.1) == "stale"
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800), pm2_5_ug_per_m3=(10, 20, 40, 60)))
    assert memory.settle("particles", "fair", 48, PARTICLES_LIMITS_UG_PER_M3, lambda upper: upper * 0.1) == "fair"


def test_changed_light_limits_make_the_light_improve_at_once_and_leave_the_others_alone():
    monitor = verdict_monitor(Messages())
    memory = monitor.verdict_memory
    for key in ("co2", "particles", "gas", "light", "light page"):
        memory.settle(key, "stale", 1100, CO2_LIMITS_PPM, lambda upper: 50)
    monitor.apply_verdict_limits(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))
    for key in ("co2", "particles", "gas"):
        assert memory.settle(key, "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "stale", key
    for key in ("light", "light page"):
        assert memory.settle(key, "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "fair", key


def test_new_gas_limits_apply_at_once_and_say_so_in_kohm():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 7.5)))
    assert monitor.bands.gas_kohm == (("fresh", 50), ("fair", 30), ("stale", 15), ("poor", 7.5))
    assert monitor.bands.co2 == CO2_LIMITS_PPM and monitor.bands.particles == PARTICLES_LIMITS_UG_PER_M3
    assert messages.lines == ["config: gas limits 50, 30, 15, 7.5 kohm, as the config file asks"]
    monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 7.5)))
    assert len(messages.lines) == 1, "the same limits again say nothing"
    monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 8)))
    assert messages.lines[-1] == "config: gas limits 50, 30, 15, 8 kohm, as the config file asks"


def test_gas_limits_that_go_from_the_file_leave_the_gas_without_a_level_and_say_so():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 8)))
    messages.lines.clear()
    monitor.apply_verdict_limits(VerdictLimits())
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == ["config: gas limits removed; gas has no level again"]
    monitor.apply_verdict_limits(None)
    assert len(messages.lines) == 1


def test_changed_gas_limits_make_the_gas_improve_at_once_and_leave_the_others_alone():
    monitor = verdict_monitor(Messages())
    memory = monitor.verdict_memory
    negated = (("fresh", -50), ("fair", -30), ("stale", -15), ("poor", -8))
    memory.settle("gas", "stale", -20, negated, lambda boundary: 3)
    memory.settle("co2", "stale", 1100, CO2_LIMITS_PPM, lambda upper: 50)
    assert memory.settle("gas", "fair", -29, negated, lambda boundary: 3) == "stale", "held by the margin"
    monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 8)))
    assert memory.settle("gas", "fair", -29, negated, lambda boundary: 3) == "fair"
    assert memory.settle("co2", "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "stale", "CO2 keeps its level"


def test_new_humidity_limits_apply_at_once_and_say_so_as_ranges():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(humidity_percent=HUMIDITY_PERCENT))
    assert monitor.bands.humidity_percent == (
        ("fresh", (40, 60)),
        ("fair", (30, 65)),
        ("stale", (25, 75)),
        ("poor", (20, 85.5)),
    )
    assert messages.lines == ["config: humidity limits 40-60, 30-65, 25-75, 20-85.5 %RH, as the config file asks"]
    monitor.apply_verdict_limits(VerdictLimits(humidity_percent=HUMIDITY_PERCENT))
    assert len(messages.lines) == 1, "the same limits again say nothing"
    monitor.apply_verdict_limits(VerdictLimits())
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines[-1] == "config: humidity limits removed; humidity has no level again"


def test_new_pressure_limits_apply_at_once_and_say_so_in_hpa():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(pressure_hpa=(1000, 1010, 1020, 1030)))
    assert monitor.bands.pressure_hpa == (("fresh", 1000), ("fair", 1010), ("stale", 1020), ("poor", 1030))
    monitor.apply_verdict_limits(None)
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == [
        "config: pressure limits 1000, 1010, 1020, 1030 hPa, as the config file asks",
        "config: pressure limits removed; pressure has no level again",
    ]


def test_changed_humidity_and_pressure_limits_drop_only_their_own_levels():
    both = ("humidity dry", "humidity damp")
    for limits, dropped in (
        (VerdictLimits(humidity_percent=HUMIDITY_PERCENT), both),
        (VerdictLimits(pressure_hpa=(1000, 1010, 1020, 1030)), ("pressure",)),
    ):
        monitor = verdict_monitor(Messages())
        memory = monitor.verdict_memory
        for key in ("co2", "humidity dry", "humidity damp", "pressure"):
            memory.settle(key, "stale", 1100, CO2_LIMITS_PPM, lambda upper: 50)
        monitor.apply_verdict_limits(limits)
        for key in ("co2", "humidity dry", "humidity damp", "pressure"):
            wanted = "fair" if key in dropped else "stale"
            assert memory.settle(key, "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == wanted, key


def test_every_limit_that_changes_at_once_says_so_in_tile_order():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(
        VerdictLimits(
            co2_ppm=(700, 900, 1200, 1800),
            pm2_5_ug_per_m3=(10, 20, 40, 60),
            gas_kohm=(50, 30, 15, 8),
            light_kelvin=(2700, 3500, 4500, 5500),
            humidity_percent=HUMIDITY_PERCENT,
            pressure_hpa=(1000, 1010, 1020, 1030),
        )
    )
    assert [line.split(" limits")[0] for line in messages.lines] == [
        "config: CO2",
        "config: PM2.5",
        "config: gas",
        "config: light",
        "config: humidity",
        "config: pressure",
    ]


def test_a_reading_that_stops_or_starts_deciding_says_so_and_keeps_its_last_level():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.verdict_memory.settle("co2", "stale", 1100, CO2_LIMITS_PPM, lambda upper: 50)
    monitor.apply_verdict_limits(VerdictLimits(decides={"co2_ppm": False, "pressure_hpa": True}))
    assert monitor.bands.tile_only == ("co2",)
    assert messages.lines == [
        "config: CO2 no longer counts towards the overall verdict",
        "config: Pressure now counts towards the overall verdict",
    ]
    assert monitor.verdict_memory.settle("co2", "fair", 990, CO2_LIMITS_PPM, lambda upper: 50) == "stale"
    messages.lines.clear()
    monitor.apply_verdict_limits(VerdictLimits())
    assert monitor.bands == DEFAULT_BANDS
    assert messages.lines == [
        "config: CO2 now counts towards the overall verdict",
        "config: Pressure no longer counts towards the overall verdict",
    ]


def test_a_verdict_key_that_says_what_the_default_does_changes_and_says_nothing():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(decides={"co2_ppm": True, "gas_kohm": True, "pressure_hpa": False}))
    assert monitor.bands == DEFAULT_BANDS and messages.lines == []


def test_limits_that_cannot_be_applied_are_reported_and_never_raise():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(700, 900, 1200, 1800)))
    before = monitor.bands
    messages.lines.clear()
    not_a_tuple = VerdictLimits(co2_ppm=5)  # pyright: ignore[reportArgumentType] - the point of the test
    not_numbers = VerdictLimits(pm2_5_ug_per_m3=(1, 2, "x", 4))
    for broken in ("not limits", 7, object(), not_a_tuple, not_numbers):
        monitor.apply_verdict_limits(broken)  # pyright: ignore[reportArgumentType] - the point of the test
    assert monitor.bands == before
    assert len(messages.lines) == 5, messages.lines
    for line in messages.lines:
        assert line.startswith("config: could not apply the verdict limits: "), line


def test_a_boundary_too_large_for_a_float_applies_and_says_so():
    messages = Messages()
    monitor = verdict_monitor(messages)
    monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(1, 2, 3, 10**400)))
    assert monitor.bands.co2[-1] == ("poor", 10**400)
    assert len(messages.lines) == 1 and messages.lines[0].startswith("config: CO2 limits 1, 2, 3, 1000")
