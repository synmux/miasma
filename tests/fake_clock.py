"""Move the fake clock that tests/fakes/time.py puts in place of MicroPython's `time` module."""

import time


def advance(duration_ms: int):
    """Let `duration_ms` pass on the clock that the wrappers and fake chips read."""
    time.advance(duration_ms)  # pyright: ignore[reportAttributeAccessIssue] - the checker sees the real time module
