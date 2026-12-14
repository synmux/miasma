"""Stand-in for MicroPython's `time` module: a clock that only moves when something sleeps or a test advances it.

It shadows the built-in `time` on the Unix port, so the wrappers' waits cost nothing and the tests can step past a
sensor's measurement time without waiting for it.
"""

_now_ms = 0


def advance(duration_ms: int):
    """Move the clock forward by `duration_ms`. Tests call it to let time pass without sleeping."""
    global _now_ms
    _now_ms += duration_ms


def ticks_ms() -> int:
    return _now_ms


def ticks_add(ticks: int, delta: int) -> int:
    return ticks + delta


def ticks_diff(end: int, start: int) -> int:
    return end - start


def sleep_ms(duration_ms: int):
    advance(duration_ms)


def sleep(duration_seconds: float):
    advance(int(duration_seconds * 1000))
