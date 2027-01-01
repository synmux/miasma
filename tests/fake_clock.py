"""Move the fake clock that tests/fakes/time.py puts in place of MicroPython's `time` module."""

import time

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, TypeVar

    Result = TypeVar("Result")


def advance(duration_ms: int):
    """Let `duration_ms` pass on the clock that the wrappers and fake chips read."""
    time.advance(duration_ms)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real time module


def with_sleep_ms_returning_early(action: "Callable[[], Result]") -> "Result":
    """Run `action` while `sleep_ms()` returns as early as it can on the Presto, and return what `action` returns.

    The clock starts 1 µs before a millisecond tick, so the first `sleep_ms(n)` takes n − 1 ms and 1 µs. Set up
    anything that depends on the time, such as a busy chip, inside `action`. tests/fakes/time.py explains why
    `sleep_ms()` returns early.
    """
    time.sleep_us(999 - time.ticks_diff(time.ticks_us(), 0) % 1000)
    time.return_early_from_sleep_ms(True)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real time module
    try:
        return action()
    finally:
        time.return_early_from_sleep_ms(False)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real time module


def elapsed_us_with_sleep_ms_returning_early(action: "Callable[[], object]") -> int:
    """Run `action` as `with_sleep_ms_returning_early()` does, and return how many µs it took on the fake clock."""

    def timed_action() -> int:
        started_us = time.ticks_diff(time.ticks_us(), 0)
        action()
        return time.ticks_diff(time.ticks_us(), 0) - started_us

    return with_sleep_ms_returning_early(timed_action)


def now_ms() -> int:
    """The fake clock's time in milliseconds, as a plain number that a test can subtract from another."""
    return time.ticks_diff(time.ticks_ms(), 0)
