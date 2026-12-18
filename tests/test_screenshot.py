"""Tests for miasma.screenshot: the draw buffer written as base64 lines for `just screenshot`."""

import binascii

from assertions import expect_error

from miasma.screenshot import (
    CHUNK_BYTES,
    END_MARKER,
    HEADER,
    PIXEL_FORMAT,
    ScreenshotError,
    remember,
    remembered,
    write_frame,
    write_screenshot,
)


class FakePresto:
    """The part of a Presto that a screenshot reads: a display that offers its buffer, and its size."""

    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.display = bytearray(width * height * 2)


def frame_of(width: int, height: int) -> bytearray:
    """A frame whose every byte differs from its neighbours, so a dropped or repeated chunk shows."""
    return bytearray((index * 7 + index // 256) % 256 for index in range(width * height * 2))


def collect(write_into: list):
    return write_into.append


def decode(lines: list) -> "tuple[str, bytes, str]":
    text = "".join(lines)
    all_lines = text.split("\n")
    assert all_lines[-1] == "", "the output ends with a newline"
    header = all_lines[0]
    end = all_lines[-2]
    payload = b"".join(binascii.a2b_base64(line) for line in all_lines[1:-2])
    return header, payload, end


def test_a_frame_round_trips_through_the_lines():
    width, height = 48, 40
    frame = frame_of(width, height)
    lines = []
    write_frame(frame, width, height, collect(lines))
    header, payload, end = decode(lines)
    assert header == f"{HEADER} {width} {height} {PIXEL_FORMAT} {len(frame)}", header
    assert payload == bytes(frame)
    assert end == END_MARKER


def test_each_line_holds_one_chunk_and_the_last_holds_the_rest():
    width, height = 100, 40  # 8000 bytes: two full chunks and 1856 bytes over
    frame = frame_of(width, height)
    lines = []
    write_frame(frame, width, height, collect(lines))
    payload_lines = lines[1:-1]
    assert len(payload_lines) == 3, len(payload_lines)
    for line in payload_lines[:-1]:
        assert len(binascii.a2b_base64(line)) == CHUNK_BYTES
    assert len(binascii.a2b_base64(payload_lines[-1])) == len(frame) - 2 * CHUNK_BYTES


def test_a_full_resolution_frame_fits_whole_chunks_exactly():
    # 480 x 480 in RGB565 is 460,800 bytes, which is 150 chunks of 3072, so no line needs base64 padding.
    assert (480 * 480 * 2) % CHUNK_BYTES == 0


def test_a_frame_of_the_wrong_length_raises_and_writes_nothing():
    lines = []
    error = expect_error(ScreenshotError, lambda: write_frame(bytearray(10), 4, 4, collect(lines)))
    assert "32" in str(error), str(error)
    assert lines == []


def test_write_screenshot_reads_the_remembered_display():
    presto = FakePresto(16, 8)
    presto.display[:] = frame_of(16, 8)
    previous = remembered()
    try:
        remember(presto)
        assert remembered() is presto
        lines = []
        write_screenshot(collect(lines))
        header, payload, end = decode(lines)
        assert header == f"{HEADER} 16 8 {PIXEL_FORMAT} 256", header
        assert payload == bytes(presto.display)
        assert end == END_MARKER
    finally:
        remember(previous)


def test_write_screenshot_without_a_display_raises_and_says_so():
    previous = remembered()
    try:
        remember(None)
        lines = []
        error = expect_error(ScreenshotError, lambda: write_screenshot(collect(lines)))
        assert "nothing to capture" in str(error), str(error)
        assert lines == []
    finally:
        remember(previous)
