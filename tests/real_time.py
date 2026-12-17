"""Waits that let real time pass, for the tests that use real sockets on 127.0.0.1.

tests/fakes/time.py replaces `time`, so `time.sleep_ms()` moves only the fake clock. The kernel still needs real time
to finish a connection or deliver a datagram, and a loop that only steps can run out before it does. An empty
`select.poll()` really waits for its timeout on the Unix port.
"""

import select

from miasma.connection import NetworkError

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator


def wait_real_ms(duration_ms: int):
    """Let `duration_ms` of real time pass, leaving the fake clock where it is."""
    select.poll().poll(duration_ms)


def run_real_steps(steps: "Generator[None, None, object]", limit_ms: int = 5_000):
    """Run a stepped operation to its end, waiting a millisecond of real time between steps, for up to `limit_ms`."""
    for _ in range(limit_ms):
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value
        wait_real_ms(1)
    steps.close()
    raise NetworkError(f"still waiting after {limit_ms} ms of real time")


def until_real(condition, limit_ms: int = 5_000) -> bool:
    """Wait up to `limit_ms` of real time, a millisecond at a time, for `condition()` to return True."""
    for _ in range(limit_ms):
        if condition():
            return True
        wait_real_ms(1)
    return condition()
