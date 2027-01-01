"""Save a PNG of what the Presto's display shows. Runs on the computer under CPython, never on the Presto.

Run it with `just screenshot`. It enters mpremote's raw REPL, the prompt that mpremote sends commands through, without
the soft reset that mpremote usually sends first. Entering the raw REPL sends Ctrl-C, which stops Miasma. Skipping the
soft reset keeps the heap, so the `Presto` that `miasma.app.run()` built is still there, and `miasma.screenshot` still
holds it. The script then runs `write_screenshot()` on the Presto, which prints the draw buffer in base64, decodes the
big-endian RGB565 into 8-bit RGB, and writes a PNG with the standard library alone.

It writes nothing to the Presto and does not mount src/, so it captures the code that the Presto runs. That code must
include `miasma.screenshot`, so a Presto that runs an older deploy fails with ImportError. Miasma stays stopped
afterwards, so `just screenshot` resets the Presto, and that reset counts one more boot in `/RESTARTS.txt`.

A screenshot can show the name of the Wi-Fi network, on the engineering screen's network tab, and the repository is
public, so the default folder, `screenshots/`, is in `.gitignore`.
"""

import argparse
import binascii
import os
import struct
import sys
import zlib
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Protocol

from mpremote.transport import TransportError, TransportExecError
from mpremote.transport_serial import SerialTransport
from presto_port import AUTO_PORT, BAUD_RATE, PortNotFoundError, choose_port, list_ports, local_names

# The lines that `miasma.screenshot.write_frame()` writes. Keep them in step with that module.
HEADER = "miasma-screenshot"
END_MARKER = "miasma-screenshot-end"
PIXEL_FORMAT = "rgb565-be"
CAPTURE_CODE = "from miasma.screenshot import write_screenshot\nwrite_screenshot()"
DEFAULT_DIRECTORY = "screenshots"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class ScreenshotError(Exception):
    """The Presto sent something that is not a whole screenshot."""


class Transport(Protocol):
    """The part of mpremote's SerialTransport that this script uses."""

    def enter_raw_repl(self, soft_reset: bool = True) -> None: ...
    def exit_raw_repl(self) -> None: ...
    def exec(self, command: str, data_consumer: "Callable[[bytes], None] | None" = None) -> bytes: ...


class Frame:
    """A screenshot: `width` × `height` pixels of RGB565, big-endian, two bytes each."""

    def __init__(self, width: int, height: int, pixels: bytes):
        self.width = width
        self.height = height
        self.pixels = pixels


def parse_dump(output: bytes) -> Frame:
    """Read the frame out of what `write_screenshot()` printed. Raises ScreenshotError for anything else."""
    lines = output.decode("ascii", errors="replace").splitlines()
    try:
        header_index = next(index for index, line in enumerate(lines) if line.startswith(f"{HEADER} "))
    except StopIteration:
        raise ScreenshotError("the Presto sent no screenshot header") from None
    fields = lines[header_index].split()
    if len(fields) != 5 or fields[3] != PIXEL_FORMAT:
        raise ScreenshotError(f"the screenshot header is not one this script reads: {lines[header_index]!r}")
    try:
        width, height, byte_count = int(fields[1]), int(fields[2]), int(fields[4])
    except ValueError:
        raise ScreenshotError(
            f"the screenshot header holds a size that is not a number: {lines[header_index]!r}"
        ) from None
    if width <= 0 or height <= 0 or byte_count != width * height * 2:
        raise ScreenshotError(f"the screenshot header's sizes do not agree: {lines[header_index]!r}")
    try:
        end_index = lines.index(END_MARKER, header_index + 1)
    except ValueError:
        raise ScreenshotError("the screenshot ended before its end line") from None
    try:
        pixels = b"".join(binascii.a2b_base64(line) for line in lines[header_index + 1 : end_index])
    except binascii.Error as error:
        raise ScreenshotError(f"the screenshot holds a line that is not base64: {error}") from None
    if len(pixels) != byte_count:
        raise ScreenshotError(f"the screenshot holds {len(pixels)} bytes, not the {byte_count} its header promised")
    return Frame(width, height, pixels)


def rgb565_to_rgb888(pixels: bytes) -> bytes:
    """Turn big-endian RGB565 into 8-bit RGB, repeating each channel's top bits into its new low bits, so that full
    scale stays full scale."""
    rgb = bytearray(len(pixels) // 2 * 3)
    output_index = 0
    for (value,) in struct.iter_unpack(">H", pixels):
        red = value >> 11
        green = (value >> 5) & 0x3F
        blue = value & 0x1F
        rgb[output_index] = (red << 3) | (red >> 2)
        rgb[output_index + 1] = (green << 2) | (green >> 4)
        rgb[output_index + 2] = (blue << 3) | (blue >> 2)
        output_index += 3
    return bytes(rgb)


def png_chunk(kind: bytes, data: bytes) -> bytes:
    """One PNG chunk: its length, its type, its data, and the CRC-32 of the type and the data."""
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def encode_png(width: int, height: int, rgb: bytes) -> bytes:
    """A PNG of `width` × `height` pixels of 8-bit RGB, with no filter on any row."""
    if len(rgb) != width * height * 3:
        raise ValueError(f"{len(rgb)} bytes of RGB do not make {width} x {height} pixels")
    row_bytes = width * 3
    rows = b"".join(b"\x00" + rgb[row * row_bytes : (row + 1) * row_bytes] for row in range(height))
    # Bit depth 8, colour type 2 (RGB), then the default compression, filter and interlace methods.
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + png_chunk(b"IHDR", header)
        + png_chunk(b"IDAT", zlib.compress(rows, 9))
        + png_chunk(b"IEND", b"")
    )


def capture(transport: Transport) -> Frame:
    """Stop Miasma, keeping its heap, and read the remembered display's draw buffer."""
    transport.enter_raw_repl(soft_reset=False)
    try:
        output = bytearray()
        transport.exec(CAPTURE_CODE, data_consumer=output.extend)
    finally:
        transport.exit_raw_repl()
    return parse_dump(bytes(output))


def default_output_path(now: datetime) -> str:
    """`screenshots/<UTC time>.png`, so screenshots sort by when they were taken."""
    return os.path.join(DEFAULT_DIRECTORY, f"{now.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.png")


def describe_device_error(error: TransportExecError) -> str:
    """Return the last line of the Presto's traceback, which names the exception and its message."""
    lines = error.error_output.strip().splitlines()
    return lines[-1] if lines else "the Presto raised an exception with no message"


def main(arguments: "Sequence[str]") -> int:
    parser = argparse.ArgumentParser(description="Save a PNG of what the Presto's display shows.")
    parser.add_argument(
        "--port", default=AUTO_PORT, help="the Presto's name, its identifier, its port, or `auto` for the only one"
    )
    parser.add_argument("--output", default="", help=f"PNG to write; by default {DEFAULT_DIRECTORY}/<UTC time>.png")
    options = parser.parse_args(arguments)
    output_path = options.output or default_output_path(datetime.now(timezone.utc))
    try:
        port = choose_port(options.port, list_ports(), local_names())
        transport = SerialTransport(port, baudrate=BAUD_RATE)
        try:
            frame = capture(transport)
        finally:
            transport.close()
    except TransportExecError as error:
        print(f"screenshot: the Presto raised {describe_device_error(error)}", file=sys.stderr)
        return 1
    except (ScreenshotError, PortNotFoundError, TransportError) as error:
        print(f"screenshot: {error}", file=sys.stderr)
        return 1
    directory = os.path.dirname(output_path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(output_path, "wb") as png_file:
        png_file.write(encode_png(frame.width, frame.height, rgb565_to_rgb888(frame.pixels)))
    print(f"screenshot: saved {output_path}, {frame.width} x {frame.height}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
