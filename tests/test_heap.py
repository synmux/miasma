"""Tests for miasma.heap: the garbage collections that the live readout runs when no row needs the loop.

Each collector here takes a known stretch of fake time and counts its calls, so the tests check when the schedule asks
for a collection, and what it reports, without touching the real heap. One test runs the real `gc.collect()`.
"""

import time

from fake_clock import advance

from miasma.heap import COLLECTION_GRACE_MS, COLLECTION_INTERVAL_MS, COLLECTION_WINDOW_MS, CollectionSchedule
from miasma.readout_probes import AS3935_INTERVAL_MS


class TimedMeasurer:
    """A stand-in for `gc.mem_free()` that takes `duration_ms` of fake time, counts its calls, and returns `free_bytes`."""

    def __init__(self, duration_ms: int = 140, free_bytes: int = 4_500_000):
        self.duration_ms = duration_ms
        self.free_bytes = free_bytes
        self.calls = 0

    def __call__(self) -> int:
        self.calls += 1
        time.sleep_ms(self.duration_ms)
        return self.free_bytes


class TimedCollector:
    """A stand-in for `gc.collect()` that takes `duration_ms` of fake time and counts its calls."""

    def __init__(self, duration_ms: int = 150):
        self.duration_ms = duration_ms
        self.calls = 0

    def __call__(self):
        self.calls += 1
        time.sleep_ms(self.duration_ms)


def test_no_collection_is_asked_for_before_the_interval_has_passed():
    schedule = CollectionSchedule(collect=TimedCollector())
    advance(COLLECTION_INTERVAL_MS - 1)
    assert not schedule.should_collect(COLLECTION_WINDOW_MS * 10)
    advance(1)
    assert schedule.should_collect(COLLECTION_WINDOW_MS * 10)


def test_a_due_collection_waits_for_a_quiet_stretch_as_long_as_its_window():
    schedule = CollectionSchedule(collect=TimedCollector())
    advance(COLLECTION_INTERVAL_MS)
    assert not schedule.should_collect(COLLECTION_WINDOW_MS - 1)
    assert schedule.should_collect(COLLECTION_WINDOW_MS)


def test_a_collection_that_finds_no_quiet_stretch_goes_ahead_once_its_grace_is_over():
    schedule = CollectionSchedule(collect=TimedCollector())
    advance(COLLECTION_INTERVAL_MS + COLLECTION_GRACE_MS - 1)
    assert not schedule.should_collect(0)
    advance(1)
    assert schedule.should_collect(0)


def test_collecting_calls_the_collector_once_returns_its_time_and_starts_the_interval_from_its_end():
    collector = TimedCollector(duration_ms=170)
    schedule = CollectionSchedule(collect=collector)
    advance(COLLECTION_INTERVAL_MS)
    assert schedule.collect() == 170
    assert collector.calls == 1
    assert schedule.collections == 1
    advance(COLLECTION_INTERVAL_MS - 1)
    assert not schedule.should_collect(COLLECTION_WINDOW_MS)
    advance(1)
    assert schedule.should_collect(COLLECTION_WINDOW_MS)


def test_the_heartbeat_detail_counts_the_collections_the_longest_and_the_longest_wait_since_the_last_one():
    collector = TimedCollector()
    schedule = CollectionSchedule(collect=collector)
    assert schedule.take_heartbeat_detail() == "no scheduled collection since the last heartbeat"
    advance(COLLECTION_INTERVAL_MS + 40)
    collector.duration_ms = 150
    schedule.collect()
    advance(COLLECTION_INTERVAL_MS + 900)
    collector.duration_ms = 170
    schedule.collect()
    assert schedule.take_heartbeat_detail() == (
        "2 scheduled collections since the last heartbeat, longest 170 ms, waited up to 900 ms for a quiet stretch"
    )
    collector.duration_ms = 120
    schedule.collect()
    assert schedule.take_heartbeat_detail() == (
        "1 scheduled collection since the last heartbeat, longest 120 ms, waited up to 0 ms for a quiet stretch"
    )
    assert schedule.take_heartbeat_detail() == "no scheduled collection since the last heartbeat"
    assert schedule.collections == 3


def test_the_free_memory_is_unknown_and_unasked_for_until_the_first_collection():
    measurer = TimedMeasurer()
    schedule = CollectionSchedule(collect=TimedCollector(), mem_free=measurer)
    assert schedule.free_bytes is None
    advance(COLLECTION_INTERVAL_MS - 1)
    assert not schedule.should_measure(COLLECTION_WINDOW_MS * 10)
    assert measurer.calls == 0


def test_a_collection_leaves_the_free_memory_to_measure_in_the_next_quiet_stretch():
    measurer = TimedMeasurer(duration_ms=143, free_bytes=4_503_456)
    schedule = CollectionSchedule(collect=TimedCollector(), mem_free=measurer)
    advance(COLLECTION_INTERVAL_MS)
    schedule.collect()
    assert not schedule.should_measure(COLLECTION_WINDOW_MS - 1)
    assert schedule.should_measure(COLLECTION_WINDOW_MS)
    assert schedule.measure() == 143
    assert schedule.free_bytes == 4_503_456
    assert measurer.calls == 1
    assert not schedule.should_measure(COLLECTION_WINDOW_MS * 10)


def test_the_memory_text_says_how_long_after_the_collection_the_reading_came():
    schedule = CollectionSchedule(collect=TimedCollector(), mem_free=TimedMeasurer(free_bytes=4_503_456))
    assert schedule.memory_text() == "free memory not measured yet"
    advance(COLLECTION_INTERVAL_MS)
    schedule.collect()
    advance(120)
    schedule.measure()
    assert schedule.memory_text() == "4503456 bytes free 120 ms after the last collection"
    # A reading that waited out its grace came late, with that much more garbage on the heap, and says so.
    advance(COLLECTION_INTERVAL_MS)
    schedule.collect()
    advance(COLLECTION_GRACE_MS)
    schedule.measure()
    assert schedule.memory_text() == f"4503456 bytes free {COLLECTION_GRACE_MS} ms after the last collection"


def test_a_measurement_that_finds_no_quiet_stretch_goes_ahead_once_its_grace_is_over():
    schedule = CollectionSchedule(collect=TimedCollector(), mem_free=TimedMeasurer())
    advance(COLLECTION_INTERVAL_MS)
    schedule.collect()
    advance(COLLECTION_GRACE_MS - 1)
    assert not schedule.should_measure(0)
    advance(1)
    assert schedule.should_measure(0)


def test_each_step_collects_when_due_then_measures_then_waits_for_the_next_interval():
    collector = TimedCollector(duration_ms=110)
    measurer = TimedMeasurer(duration_ms=140)
    schedule = CollectionSchedule(collect=collector, mem_free=measurer)
    assert schedule.run_due_step(COLLECTION_WINDOW_MS) is None
    advance(COLLECTION_INTERVAL_MS)
    assert schedule.run_due_step(COLLECTION_WINDOW_MS - 1) is None
    assert schedule.run_due_step(COLLECTION_WINDOW_MS) == 110
    assert (collector.calls, measurer.calls) == (1, 0)
    assert schedule.run_due_step(COLLECTION_WINDOW_MS) == 140
    assert (collector.calls, measurer.calls) == (1, 1)
    assert schedule.run_due_step(COLLECTION_WINDOW_MS) is None


def test_by_default_the_schedule_runs_the_real_collector_and_reads_the_real_free_memory():
    schedule = CollectionSchedule()
    garbage = [bytearray(64) for _ in range(100)]
    del garbage
    assert schedule.collect() >= 0
    assert schedule.collections == 1
    assert schedule.measure() >= 0
    free_bytes = schedule.free_bytes
    assert free_bytes is not None and free_bytes > 0


def test_the_window_fits_a_collection_between_two_as3935_polls_and_the_grace_is_far_shorter_than_the_interval():
    # On the Presto on 2026-12-19 a scheduled collection took 105 ms to 119 ms, and a heartbeat that called
    # gc.mem_free() 142 ms to 146 ms. The AS3935 is polled every 250 ms, so a quiet stretch as long as the window opens
    # between most pairs of polls and leaves room for the poll itself.
    assert 146 < COLLECTION_WINDOW_MS <= AS3935_INTERVAL_MS - 100
    assert COLLECTION_GRACE_MS * 4 <= COLLECTION_INTERVAL_MS
