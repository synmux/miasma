"""Tests for host/network_clock.py. Run on the computer with `just test-host`, never on the Presto.

A real UDP socket on this computer answers as a time server would, with whatever clock the test gives it.
"""

import socket
import struct
import threading
import time
import unittest
from collections.abc import Callable

from network_clock import NTP_EPOCH_OFFSET_SECONDS, ClockCheckError, require_good_clock


def timestamp(seconds: float) -> bytes:
    whole = int(seconds)
    return struct.pack("!II", whole + NTP_EPOCH_OFFSET_SECONDS, int((seconds - whole) * 2**32))


def answer(request: bytes, clock_seconds: float, stratum: int = 2, first_byte: int = 0x24) -> bytes:
    """What a server sends back: its state, the request's own timestamp, and its clock twice."""
    header = struct.pack("!BBbb", first_byte, stratum, 6, -20) + bytes(20)
    return header + request[40:48] + timestamp(clock_seconds) + timestamp(clock_seconds)


class TimeServer:
    """Answers one request with what `reply` makes of it. A reply of None is silence."""

    def __init__(self, reply: "Callable[[bytes], bytes | None]"):
        self.reply = reply
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.socket.bind(("127.0.0.1", 0))  # DevSkim: ignore DS162092
        self.address = self.socket.getsockname()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self):
        request, sender = self.socket.recvfrom(512)
        content = self.reply(request)
        if content is not None:
            self.socket.sendto(content, sender)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.thread.join(2)
        self.socket.close()


class RequireGoodClock(unittest.TestCase):
    def check(self, reply: "Callable[[bytes], bytes | None]"):
        with TimeServer(reply) as server:
            require_good_clock(servers=[server.address], timeout_seconds=0.3)

    def test_a_clock_that_agrees_passes(self):
        self.check(lambda request: answer(request, time.time() + 0.5))

    def test_a_clock_that_is_ahead_stops_the_release(self):
        with self.assertRaisesRegex(ClockCheckError, r"this computer's clock is 3600\.\d s ahead"):
            self.check(lambda request: answer(request, time.time() - 3600))

    def test_a_clock_that_is_behind_stops_the_release(self):
        with self.assertRaisesRegex(ClockCheckError, r"this computer's clock is \d+\.\d s behind"):
            self.check(lambda request: answer(request, time.time() + 3600))

    def test_no_answer_stops_the_release(self):
        with self.assertRaisesRegex(ClockCheckError, "no time server answered"):
            self.check(lambda request: None)

    def test_a_server_that_has_no_time_itself_is_no_answer(self):
        for changes in ({"stratum": 0}, {"stratum": 16}, {"first_byte": 0xE4}):
            with self.subTest(changes), self.assertRaisesRegex(ClockCheckError, "no time server answered"):
                self.check(lambda request, changes=changes: answer(request, time.time(), **changes))

    def test_an_answer_to_another_request_is_no_answer(self):
        with self.assertRaisesRegex(ClockCheckError, "no time server answered"):
            self.check(lambda request: answer(bytes(48), time.time()))

    def test_the_next_server_is_asked_when_one_is_silent(self):
        with (
            TimeServer(lambda request: None) as silent,
            TimeServer(lambda request: answer(request, time.time())) as good,
        ):
            require_good_clock(servers=[silent.address, good.address], timeout_seconds=0.3)


if __name__ == "__main__":
    unittest.main()
