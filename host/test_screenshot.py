"""Tests for host/screenshot.py. Run on the computer with `just test-host`, never on the Presto.

The fake transport stands in for mpremote's SerialTransport. It prints what `miasma.screenshot.write_frame()` prints,
built here the same way, and records whether the script asked for a soft reset, which would free the display.
"""

import binascii
import struct
import unittest
import zlib
from collections.abc import Callable
from datetime import datetime, timezone

from mpremote.transport import TransportExecError
from screenshot import (
    CAPTURE_CODE,
    END_MARKER,
    HEADER,
    PIXEL_FORMAT,
    PNG_SIGNATURE,
    ScreenshotError,
    capture,
    default_output_path,
    describe_device_error,
    encode_png,
    parse_dump,
    rgb565_to_rgb888,
)

# Raw bytes on each line, as in miasma.screenshot.
CHUNK_BYTES = 3072


def dump_of(width: int, height: int, pixels: bytes) -> bytes:
    """What `write_frame()` prints for `pixels`."""
    lines = [f"{HEADER} {width} {height} {PIXEL_FORMAT} {len(pixels)}\n".encode()]
    for start in range(0, len(pixels), CHUNK_BYTES):
        lines.append(binascii.b2a_base64(pixels[start : start + CHUNK_BYTES]))
    lines.append(f"{END_MARKER}\n".encode())
    return b"".join(lines)


def pixels_of(width: int, height: int) -> bytes:
    return bytes((index * 7 + index // 256) % 256 for index in range(width * height * 2))


class FakeTransport:
    """mpremote's SerialTransport, seen from the script: it hands the dump to the data consumer in small pieces."""

    def __init__(self, output: bytes, error_output: str = ""):
        self.output = output
        self.error_output = error_output
        self.soft_resets: "list[bool]" = []
        self.commands: "list[str]" = []
        self.in_raw_repl = False

    def enter_raw_repl(self, soft_reset: bool = True) -> None:
        self.soft_resets.append(soft_reset)
        self.in_raw_repl = True

    def exit_raw_repl(self) -> None:
        self.in_raw_repl = False

    def exec(self, command: str, data_consumer: "Callable[[bytes], None] | None" = None) -> bytes:
        self.commands.append(command)
        if data_consumer is not None:
            for start in range(0, len(self.output), 1000):
                data_consumer(self.output[start : start + 1000])
        if self.error_output:
            raise TransportExecError(b"", self.error_output)
        return b"" if data_consumer is not None else self.output


def png_rows(png: bytes) -> "tuple[int, int, bytes]":
    """Read back what `encode_png()` wrote: the width, the height, and the decompressed rows."""
    assert png.startswith(PNG_SIGNATURE)
    position = len(PNG_SIGNATURE)
    width = height = 0
    data = b""
    while position < len(png):
        (length,) = struct.unpack(">I", png[position : position + 4])
        kind = png[position + 4 : position + 8]
        body = png[position + 8 : position + 8 + length]
        (crc,) = struct.unpack(">I", png[position + 8 + length : position + 12 + length])
        assert crc == zlib.crc32(kind + body), kind
        if kind == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
            assert body[8:] == bytes([8, 2, 0, 0, 0])
        elif kind == b"IDAT":
            data += body
        position += 12 + length
    return width, height, zlib.decompress(data)


class ParseDumpTest(unittest.TestCase):
    def test_a_dump_round_trips(self):
        pixels = pixels_of(48, 40)
        frame = parse_dump(dump_of(48, 40, pixels))
        self.assertEqual((frame.width, frame.height), (48, 40))
        self.assertEqual(frame.pixels, pixels)

    def test_text_before_the_header_is_ignored(self):
        pixels = pixels_of(4, 4)
        frame = parse_dump(b"leftover output\r\n" + dump_of(4, 4, pixels))
        self.assertEqual(frame.pixels, pixels)

    def test_carriage_returns_from_the_serial_console_are_ignored(self):
        pixels = pixels_of(64, 64)
        frame = parse_dump(dump_of(64, 64, pixels).replace(b"\n", b"\r\n"))
        self.assertEqual(frame.pixels, pixels)

    def test_a_dump_without_a_header_raises(self):
        with self.assertRaisesRegex(ScreenshotError, "no screenshot header"):
            parse_dump(b"Traceback (most recent call last):\n")

    def test_a_dump_cut_short_raises(self):
        dump = dump_of(64, 64, pixels_of(64, 64))
        with self.assertRaisesRegex(ScreenshotError, "end line"):
            parse_dump(dump[: len(dump) // 2])

    def test_a_dump_missing_a_line_raises(self):
        lines = dump_of(64, 64, pixels_of(64, 64)).splitlines(keepends=True)
        with self.assertRaisesRegex(ScreenshotError, "promised"):
            parse_dump(b"".join(lines[:2] + lines[3:]))

    def test_a_header_whose_sizes_disagree_raises(self):
        with self.assertRaisesRegex(ScreenshotError, "do not agree"):
            parse_dump(f"{HEADER} 4 4 {PIXEL_FORMAT} 33\n{END_MARKER}\n".encode())

    def test_another_pixel_format_raises(self):
        with self.assertRaisesRegex(ScreenshotError, "not one this script reads"):
            parse_dump(f"{HEADER} 4 4 rgb888 48\n{END_MARKER}\n".encode())


class ColourTest(unittest.TestCase):
    def test_full_scale_and_zero_stay_full_scale_and_zero(self):
        self.assertEqual(rgb565_to_rgb888(b"\xff\xff\x00\x00"), b"\xff\xff\xff\x00\x00\x00")

    def test_each_channel_lands_in_its_own_byte(self):
        red, green, blue = b"\xf8\x00", b"\x07\xe0", b"\x00\x1f"
        self.assertEqual(rgb565_to_rgb888(red + green + blue), b"\xff\x00\x00\x00\xff\x00\x00\x00\xff")

    def test_the_bytes_are_big_endian(self):
        # Read big-endian, 00 10 is blue 16 of 31 and nothing else. Read little-endian, it would be red 2.
        self.assertEqual(rgb565_to_rgb888(b"\x00\x10"), bytes([0, 0, (16 << 3) | (16 >> 2)]))


class PngTest(unittest.TestCase):
    def test_the_png_holds_the_pixels_row_by_row(self):
        rgb = bytes(range(2 * 3 * 3))  # 3 wide, 2 high
        width, height, rows = png_rows(encode_png(3, 2, rgb))
        self.assertEqual((width, height), (3, 2))
        self.assertEqual(rows, b"\x00" + rgb[:9] + b"\x00" + rgb[9:])

    def test_rgb_of_the_wrong_length_raises(self):
        with self.assertRaises(ValueError):
            encode_png(3, 2, b"\x00" * 17)


class CaptureTest(unittest.TestCase):
    def test_capture_keeps_the_heap_and_reads_the_frame(self):
        pixels = pixels_of(48, 40)
        transport = FakeTransport(dump_of(48, 40, pixels))
        frame = capture(transport)
        self.assertEqual(transport.soft_resets, [False], "a soft reset would free the display")
        self.assertEqual(transport.commands, [CAPTURE_CODE])
        self.assertFalse(transport.in_raw_repl)
        self.assertEqual(frame.pixels, pixels)

    def test_capture_leaves_the_raw_repl_when_the_presto_raises(self):
        transport = FakeTransport(
            b"", "Traceback (most recent call last):\nImportError: no module named 'miasma.screenshot'\n"
        )
        with self.assertRaises(TransportExecError) as raised:
            capture(transport)
        self.assertFalse(transport.in_raw_repl)
        self.assertEqual(describe_device_error(raised.exception), "ImportError: no module named 'miasma.screenshot'")


class OutputPathTest(unittest.TestCase):
    def test_the_default_path_is_the_utc_time_in_the_screenshots_folder(self):
        moment = datetime(2026, 12, 18, 11, 5, 9, tzinfo=timezone.utc)
        self.assertEqual(default_output_path(moment), "screenshots/20261218T110509Z.png")


if __name__ == "__main__":
    unittest.main()
