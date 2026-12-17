"""Stand-in for MicroPython's `time` module: a clock that only moves when something sleeps or a test advances it.

It shadows the built-in `time` on the Unix port, so the wrappers' waits cost nothing and the tests can step past a
sensor's measurement time without waiting for it. It counts microseconds, so `ticks_ms()` and `ticks_us()` read the
same clock.

`return_early_from_sleep_ms(True)` makes `sleep_ms()` and `sleep()` return as early as they can on the Presto. The rp2
port's `mp_hal_delay_ms()`, in `ports/rp2/mphalport.c` at MicroPython v1.29.0, counts whole millisecond ticks from the
tick in progress when it was called, and an interrupt can wake it before its deadline. At worst it returns at the n-th
tick after the call, which is just over n − 1 ms when the call comes at the end of a tick. On 2026-12-14 the
development Presto's `sleep_ms(2)` was short in 2 calls of 400, the shortest 1.014 ms. Each call in a loop starts in
the tick where the last one ended, so k calls of `sleep_ms(1)` still span more than k − 1 ms. `sleep_us()` busy-waits
to a deadline that `time_us_64()` sets, so it never returns early, there or here.
"""

_now_us = 0
_sleep_ms_returns_early = False
# Where rp2's clock starts after a reset: 2021-01-01 00:00:00 UTC, in seconds since 1970.
_CLOCK_START_S = 1_609_459_200


def advance(duration_ms: int):
    """Move the clock forward by `duration_ms`. Tests call it to let time pass without sleeping."""
    global _now_us
    _now_us += duration_ms * 1000


def return_early_from_sleep_ms(enabled: bool):
    """Make `sleep_ms(n)` return at the n-th millisecond tick after the call, as early as it can on the Presto, or stop.

    `fake_clock.with_sleep_ms_returning_early()` also starts the clock 1 µs before a tick, the worst place for a call.
    """
    global _sleep_ms_returns_early
    _sleep_ms_returns_early = enabled


def ticks_ms() -> int:
    return _now_us // 1000


def ticks_us() -> int:
    return _now_us


def ticks_add(ticks: int, delta: int) -> int:
    return ticks + delta


def ticks_diff(end: int, start: int) -> int:
    return end - start


def sleep_ms(duration_ms: int):
    global _now_us
    if _sleep_ms_returns_early and duration_ms > 0:
        _now_us = (_now_us // 1000 + duration_ms) * 1000
    else:
        _now_us += duration_ms * 1000


def sleep_us(duration_us: int):
    global _now_us
    _now_us += duration_us


def sleep(duration_seconds: float):
    # MicroPython's time.sleep() calls mp_hal_delay_ms(), as sleep_ms() does.
    sleep_ms(int(duration_seconds * 1000))


def time() -> int:
    """UTC seconds since 1970, as `time.time()` gives them on the Presto: from 2021-01-01, where rp2's clock starts after
    a reset, moving with the fake clock. A test that needs a set clock passes its own wall clock instead."""
    return _CLOCK_START_S + _now_us // 1_000_000
