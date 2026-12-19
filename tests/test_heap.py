"""Tests for miasma.heap: the garbage collections that the live readout runs when no row needs the loop.

Each collector here takes a known stretch of fake time and counts its calls, so the tests check when the schedule asks
for a collection, and what it reports, without touching the real heap. One test runs the real `gc.collect()`.
"""

import time

from fake_clock import advance

from miasma.heap import COLLECTION_GRACE_MS, COLLECTION_INTERVAL_MS, COLLECTION_WINDOW_MS, CollectionSchedule
from miasma.readout_probes import AS3935_INTERVAL_MS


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


def test_by_default_the_schedule_runs_the_real_collector():
    schedule = CollectionSchedule()
    garbage = [bytearray(64) for _ in range(100)]
    del garbage
    assert schedule.collect() >= 0
    assert schedule.collections == 1


def test_the_window_fits_a_collection_between_two_as3935_polls_and_the_grace_is_far_shorter_than_the_interval():
    # A scheduled collection took 105 ms to 119 ms on the Presto on 2026-12-19, and the AS3935 is polled every 250 ms,
    # so a quiet stretch as long as the window opens between most pairs of polls and leaves room for the poll itself.
    assert 119 < COLLECTION_WINDOW_MS <= AS3935_INTERVAL_MS - 100
    assert COLLECTION_GRACE_MS * 4 <= COLLECTION_INTERVAL_MS
