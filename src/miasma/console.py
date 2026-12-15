"""The serial console, where every message from Miasma goes.

Each line starts with `Miasma [seconds.milliseconds]`, the time since Miasma started. `just logger` adds the
computer's date and time as each line arrives, but it collects lines for up to a second before it stamps them, so
lines printed 5 ms apart can carry the same time. Only this stamp shows the order of events and the gaps between them.

The stamp counts from the first import of this module, which `src/main.py` reaches before anything else runs. It adds
up the time between one line and the next, so it keeps counting past 12.4 days, where `time.ticks_ms()` wraps, as long
as two lines are never more than 6.2 days apart. The live readout's heartbeat writes one every minute.

A line does not leave the Presto when `log()` returns. MicroPython hands the bytes to its USB stack, and the rp2 port
runs that stack from the scheduler, between bytecodes and inside `time.sleep_ms()`. Code that then blocks without
returning to the scheduler, such as a C driver waiting on a stuck I2C bus, keeps the line in the Presto. `drain()`
waits for it to go.
"""

import time

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# How long `drain()` waits. On the development Presto on 2026-12-15, 2 ms was enough: each of 17 lines printed before
# a long driver call, with a 2 ms wait between, reached the computer within 6 ms. So did each of 26 with 5 ms.
CONSOLE_DRAIN_MS = const(5)

_running_ms = 0
_last_ticks_ms = time.ticks_ms()


def running_ms() -> int:
    """Return how long Miasma has run, in milliseconds."""
    global _running_ms, _last_ticks_ms
    now_ticks_ms = time.ticks_ms()
    _running_ms += time.ticks_diff(now_ticks_ms, _last_ticks_ms)
    _last_ticks_ms = now_ticks_ms
    return _running_ms


def stamp(message: str) -> str:
    """Return `message` behind Miasma's name and the time since Miasma started."""
    now_ms = running_ms()
    return f"Miasma [{now_ms // 1000:7d}.{now_ms % 1000:03d}] {message}"


def log(message: str, write: "Callable[[str], object]" = print):
    """Write `message` to the serial console, stamped. `write` defaults to `print`."""
    write(stamp(message))


def drain():
    """Wait until the USB serial port has sent what `log()` wrote. Call it before code that may never return.

    It must wait in `time.sleep_ms()`, which runs the scheduler and so the USB stack. A `time.sleep_us()` of
    1 ms or less only busy-waits, and sends nothing. Without the wait, a line printed straight before the SCD-41's C
    driver was built reached the computer about 530 ms later, when the driver's constructor returned.
    """
    time.sleep_ms(CONSOLE_DRAIN_MS)
