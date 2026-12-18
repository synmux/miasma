"""Screenshots of the running display, for `just screenshot`.

`miasma.app.run()` passes its `Presto` to `remember()` as soon as it builds it. `just screenshot` stops Miasma with
Ctrl-C from mpremote's raw REPL, without the soft reset that mpremote usually sends, because a soft reset clears the
heap and `sys.modules` and so frees the display. MicroPython keeps this module in `sys.modules` after Miasma stops, so
the screenshot script imports it and calls `write_screenshot()`, which prints the draw buffer in base64.
`host/screenshot.py` turns that into a PNG, and the recipe then resets the Presto so Miasma runs again.

The draw buffer holds what Miasma last drew, which is what the panel shows once the matching `update()` or
`partial_update()` has run. A screenshot taken while a page was half drawn shows the half.

The firmware's `deflate` module only decompresses, so the frame goes raw: 480 × 480 pixels of big-endian RGB565, which
is 460,800 bytes, or about 614 KB of base64.

`write_screenshot()` writes to `sys.stdout` itself, never through `miasma.console.log()`. Its lines are data for the
script, which a stamp would break, and the log's sinks would copy the whole frame into the MQTT log relay and the
engineering screen's log tab.

Call `write_screenshot()` only from the raw REPL after Miasma has stopped, never from the loop or from an MQTT
command. It prints 614 KB in one call, which would stall the loop far past `RUN_BUDGET_MS`.
"""

import binascii
import sys

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

HEADER = "miasma-screenshot"
END_MARKER = "miasma-screenshot-end"
PIXEL_FORMAT = "rgb565-be"
BYTES_PER_PIXEL = const(2)
# Raw bytes on each line: 3072 bytes make 4096 base64 characters, with no padding until the last line.
CHUNK_BYTES = const(3072)

_presto = None


class ScreenshotError(Exception):
    """There is no display to capture, or its buffer does not match its size."""


def remember(presto: object):
    """Keep `presto` where `write_screenshot()` can find it after Miasma stops."""
    # The module is the one place that outlives run() after Ctrl-C.
    global _presto
    _presto = presto


def remembered() -> object:
    """The `Presto` that `remember()` kept, or None."""
    return _presto


def write_frame(frame: "memoryview | bytes | bytearray", width: int, height: int, write: "Callable[[str], object]"):
    """Write `frame`, `width` × `height` pixels of RGB565, as a header line, base64 lines, and an end line.

    The header names the format and the byte count, so the script can check that it received the whole frame. Raises
    ScreenshotError when the frame's length does not match its size.
    """
    expected_bytes = width * height * BYTES_PER_PIXEL
    if len(frame) != expected_bytes:
        raise ScreenshotError(
            f"the draw buffer holds {len(frame)} bytes, not the {expected_bytes} of {width} x {height} in RGB565"
        )
    write(f"{HEADER} {width} {height} {PIXEL_FORMAT} {expected_bytes}\n")
    view = memoryview(frame)
    for start in range(0, expected_bytes, CHUNK_BYTES):
        # bytes() copies 3 KB at a time, which the stubs' signature for b2a_base64() needs.
        write(binascii.b2a_base64(bytes(view[start : start + CHUNK_BYTES])).decode())
    write(f"{END_MARKER}\n")


def write_screenshot(write: "Callable[[str], object] | None" = None):
    """Write the remembered display's draw buffer, as `write_frame()` does, to `write` or to `sys.stdout`.

    Raises ScreenshotError when Miasma has not built its display since the last reset.
    """
    presto = _presto
    if presto is None:
        raise ScreenshotError("Miasma has not built its display since the last reset, so there is nothing to capture")
    output = write if write is not None else sys.stdout.write
    write_frame(memoryview(presto.display), presto.width, presto.height, output)  # pyright: ignore[reportAttributeAccessIssue] - a Presto
