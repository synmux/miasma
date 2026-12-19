"""Garbage collections at moments that the live readout chooses, so that a collection does not land inside a sensor read.

MicroPython collects when an allocation finds the heap full, so a collection runs inside whatever allocates next: a
sensor read, the screen's work, or a network step. In the soak test of 2026-12-19 Miasma allocated about 2.5 MB a
minute and had about 5.6 MB free after each collection, so the heap filled every 2 to 3 minutes. Each collection added
146 ms to 186 ms to the run it landed in, which took the AS7343's 191 ms read to 339 ms, against RUN_BUDGET_MS of 350.
A collection once a minute has less garbage to sweep: on the Presto the same day each took 105 ms to 119 ms, the
AS7343's run stayed under 201 ms, and the heap never filled.

`CollectionSchedule` asks for a collection every COLLECTION_INTERVAL_MS, well before the heap fills at that rate, and
then for one reading of the free memory. `run_live_readout()` runs each step while no row is due, once no row falls due
for COLLECTION_WINDOW_MS, so that it delays nothing. When no such stretch comes within COLLECTION_GRACE_MS, the step
runs at the next moment that no row is due, and then holds the loop like any other run, within RUN_BUDGET_MS.

The reading has a step of its own because `gc.mem_free()` walks the whole heap: the heartbeat that called it took 142 ms
to 146 ms on the Presto on 2026-12-19, outside every run that the heartbeat counts. A collection and a walk together
would not fit between two of the AS3935's polls. The heartbeat and the engineering screen show this reading, the free
memory soon after the last collection, which stays flat unless something keeps memory, so a leak shows as a fall.
The heartbeat says how long after the collection the reading came, because one that waited out its grace counts up
to 15 s of new garbage, about 0.6 MB at the soak test's rate, which would otherwise look like a leak.

Automatic collection stays on as the safety net. With it off, MicroPython 1.29's `gc_alloc()` in py/gc.c raises
MemoryError when the heap fills instead of collecting, so the schedule only brings collections forward and never
replaces them.
"""

import gc
import time

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# How often to collect: at the soak test's 2.5 MB a minute, under half of the 5.6 MB that a collection leaves free.
COLLECTION_INTERVAL_MS = const(60_000)
# How long no row may fall due before a collection or a reading of the free memory starts: longer than the 105 ms to
# 119 ms that a scheduled collection took on the Presto on 2026-12-19, and than the 142 ms to 146 ms of a heartbeat that
# read the free memory, and 100 ms short of the AS3935's 250 ms between polls, for the poll and the hooks.
COLLECTION_WINDOW_MS = const(150)
# How long a due step waits for that stretch before it runs at the next moment that no row is due.
COLLECTION_GRACE_MS = const(15_000)
# The name that the heartbeat gives a scheduled collection, or a reading of the free memory, as the slowest run.
COLLECTION_NAME = "gc"


class CollectionSchedule:
    """When the live readout should run `gc.collect()` and then read the free memory, and what those steps found.

    `collect` and `mem_free` replace `gc.collect` and `gc.mem_free` in the tests. `collections` counts every collection
    since start-up. `free_bytes` holds the free memory read soon after the last collection, or None before the first.
    """

    def __init__(
        self,
        interval_ms: int = COLLECTION_INTERVAL_MS,
        window_ms: int = COLLECTION_WINDOW_MS,
        grace_ms: int = COLLECTION_GRACE_MS,
        collect: "Callable[[], object] | None" = None,
        mem_free: "Callable[[], int] | None" = None,
    ):
        self.interval_ms = interval_ms
        self.window_ms = window_ms
        self.grace_ms = grace_ms
        self._collect = gc.collect if collect is None else collect
        self._mem_free = gc.mem_free if mem_free is None else mem_free
        self._last_ms = time.ticks_ms()
        self._measurement_due = False
        self.collections = 0
        self.free_bytes: "int | None" = None
        # How long after the end of its collection the last reading of the free memory started.
        self._reading_delay_ms = 0
        self._collections_since_heartbeat = 0
        self._longest_since_heartbeat_ms = 0
        self._longest_wait_since_heartbeat_ms = 0

    def _ready(self, quiet_ms: int, due_after_ms: int) -> bool:
        """Whether a step that falls due `due_after_ms` after the last collection should run now, when no row falls due
        for `quiet_ms`: once it is due, if that is as long as the window, or else once the grace has passed too."""
        waited_ms = time.ticks_diff(time.ticks_ms(), self._last_ms)
        if waited_ms < due_after_ms:
            return False
        return quiet_ms >= self.window_ms or waited_ms >= due_after_ms + self.grace_ms

    def should_collect(self, quiet_ms: int) -> bool:
        """Whether to collect now, when no row falls due for `quiet_ms`."""
        return self._ready(quiet_ms, self.interval_ms)

    def should_measure(self, quiet_ms: int) -> bool:
        """Whether to read the free memory now, when no row falls due for `quiet_ms`: only after a collection, and only
        once until the next."""
        return self._measurement_due and self._ready(quiet_ms, 0)

    def collect(self) -> int:
        """Collect, start the interval again from the end of the collection, ask for a reading of the free memory, and
        return how long the collection took in ms. The heartbeat detail also reports how long past the interval it
        started, waiting for a quiet stretch."""
        started_ms = time.ticks_ms()
        wait_ms = max(0, time.ticks_diff(started_ms, self._last_ms) - self.interval_ms)
        self._collect()
        finished_ms = time.ticks_ms()
        duration_ms = time.ticks_diff(finished_ms, started_ms)
        self._last_ms = finished_ms
        self._measurement_due = True
        self.collections += 1
        self._collections_since_heartbeat += 1
        self._longest_since_heartbeat_ms = max(self._longest_since_heartbeat_ms, duration_ms)
        self._longest_wait_since_heartbeat_ms = max(self._longest_wait_since_heartbeat_ms, wait_ms)
        return duration_ms

    def measure(self) -> int:
        """Read the free memory into `free_bytes`, which walks the whole heap, and return how long that took in ms."""
        started_ms = time.ticks_ms()
        self._reading_delay_ms = time.ticks_diff(started_ms, self._last_ms)
        self.free_bytes = self._mem_free()
        self._measurement_due = False
        return time.ticks_diff(time.ticks_ms(), started_ms)

    def run_due_step(self, quiet_ms: int) -> "int | None":
        """Collect, or else read the free memory, if either should run now, when no row falls due for `quiet_ms`, and
        return how long it took in ms. Return None when neither should run."""
        if self.should_collect(quiet_ms):
            return self.collect()
        if self.should_measure(quiet_ms):
            return self.measure()
        return None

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

    def memory_text(self) -> str:
        """Return the heartbeat's part for the free memory soon after the last collection, with how long after it the
        reading came. A reading that waited out its grace came late, with more garbage on the heap, and reads lower."""
        if self.free_bytes is None:
            return "free memory not measured yet"
        return f"{self.free_bytes} bytes free {self._reading_delay_ms} ms after the last collection"
