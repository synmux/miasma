"""Garbage collections at moments that the live readout chooses, so that a collection does not land inside a sensor read.

MicroPython collects when an allocation finds the heap full, so a collection runs inside whatever allocates next: a
sensor read, the screen's work, or a network step. In the soak test of 2026-12-19 Miasma allocated about 2.5 MB a
minute and had about 5.6 MB free after each collection, so the heap filled every 2 to 3 minutes. Each collection added
146 ms to 186 ms to the run it landed in, which took the AS7343's 191 ms read to 339 ms, against RUN_BUDGET_MS of 350.
A collection once a minute has less garbage to sweep: on the Presto the same day each took 105 ms to 119 ms, the
AS7343's run stayed under 201 ms, and the heap never filled.

`CollectionSchedule` asks for a collection every COLLECTION_INTERVAL_MS, well before the heap fills at that rate.
`run_live_readout()` runs it while no row is due, once no row falls due for COLLECTION_WINDOW_MS, so that it delays
nothing. When no such stretch comes within COLLECTION_GRACE_MS, it runs at the next moment that no row is due, and then
holds the loop like any other run, within RUN_BUDGET_MS.

Automatic collection stays on as the safety net. With it off, MicroPython 1.29's `gc_alloc()` in py/gc.c raises
MemoryError when the heap fills instead of collecting, so the schedule only brings collections forward and never
replaces them. It never calls `gc.mem_free()`, which walks the whole heap, about 130 ms on the Presto.
"""

import gc
import time

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# How often to collect: at the soak test's 2.5 MB a minute, under half of the 5.6 MB that a collection leaves free.
COLLECTION_INTERVAL_MS = const(60_000)
# How long no row may fall due before a collection starts: longer than the 105 ms to 119 ms that a scheduled collection
# took on the Presto on 2026-12-19, and 100 ms short of the AS3935's 250 ms between polls, for the poll and the hooks.
COLLECTION_WINDOW_MS = const(150)
# How long a due collection waits for that stretch before it runs at the next moment that no row is due.
COLLECTION_GRACE_MS = const(15_000)
# The name that the heartbeat gives a scheduled collection.
COLLECTION_NAME = "gc"


class CollectionSchedule:
    """When the live readout should run `gc.collect()`, and what the collections it ran took.

    `collect` replaces `gc.collect` in the tests. `collections` counts every collection since start-up.
    """

    def __init__(
        self,
        interval_ms: int = COLLECTION_INTERVAL_MS,
        window_ms: int = COLLECTION_WINDOW_MS,
        grace_ms: int = COLLECTION_GRACE_MS,
        collect: "Callable[[], object] | None" = None,
    ):
        self.interval_ms = interval_ms
        self.window_ms = window_ms
        self.grace_ms = grace_ms
        self._collect = gc.collect if collect is None else collect
        self._last_ms = time.ticks_ms()
        self.collections = 0
        self._collections_since_heartbeat = 0
        self._longest_since_heartbeat_ms = 0
        self._longest_wait_since_heartbeat_ms = 0

    def should_collect(self, quiet_ms: int) -> bool:
        """Whether to collect now, when no row falls due for `quiet_ms`: once the interval has passed, if that is as
        long as the window, or else once the grace has passed too."""
        waited_ms = time.ticks_diff(time.ticks_ms(), self._last_ms)
        if waited_ms < self.interval_ms:
            return False
        return quiet_ms >= self.window_ms or waited_ms >= self.interval_ms + self.grace_ms

    def collect(self) -> int:
        """Collect, start the interval again from the end of the collection, and return how long it took in ms. The
        heartbeat detail also reports how long past the interval it started, waiting for a quiet stretch."""
        started_ms = time.ticks_ms()
        wait_ms = max(0, time.ticks_diff(started_ms, self._last_ms) - self.interval_ms)
        self._collect()
        finished_ms = time.ticks_ms()
        duration_ms = time.ticks_diff(finished_ms, started_ms)
        self._last_ms = finished_ms
        self.collections += 1
        self._collections_since_heartbeat += 1
        self._longest_since_heartbeat_ms = max(self._longest_since_heartbeat_ms, duration_ms)
        self._longest_wait_since_heartbeat_ms = max(self._longest_wait_since_heartbeat_ms, wait_ms)
        return duration_ms

    def take_heartbeat_detail(self) -> str:
        """Return how many collections ran since the last call, the longest, and the longest wait for a quiet stretch,
        then start counting afresh. A wait as long as the grace means that no stretch came."""
        count = self._collections_since_heartbeat
        longest_ms = self._longest_since_heartbeat_ms
        longest_wait_ms = self._longest_wait_since_heartbeat_ms
        self._collections_since_heartbeat = 0
        self._longest_since_heartbeat_ms = 0
        self._longest_wait_since_heartbeat_ms = 0
        if count == 0:
            return "no scheduled collection since the last heartbeat"
        noun = "collection" if count == 1 else "collections"
        return (
            f"{count} scheduled {noun} since the last heartbeat, longest {longest_ms} ms, "
            f"waited up to {longest_wait_ms} ms for a quiet stretch"
        )
