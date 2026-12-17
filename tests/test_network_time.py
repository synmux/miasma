"""Tests for miasma.network_time: the time from an NTP server, asked over UDP in steps, and when to ask."""

import socket
import struct

import machine
from assertions import expect_error
from fake_clock import advance
from real_time import run_real_steps, until_real

from miasma.connection import run_steps
from miasma.local_time import epoch_from_civil
from miasma.network_time import (
    ATTEMPT_TIMEOUT_MS,
    ATTEMPTS,
    NTP_SERVERS,
    NTP_TO_UNIX_S,
    RETRY_DELAYS_MS,
    SYNC_INTERVAL_MS,
    NetworkTime,
    NtpError,
    build_request,
    query_steps,
    server_time_ms,
    set_system_clock,
)

NONCE = b"\x01\x23\x45\x67\x89\xab\xcd\xef"
EPOCH_S = epoch_from_civil(2026, 12, 17, 21, 30, 0)
FIRST_TEST_PORT = 47_511


def reply(
    nonce: bytes = NONCE,
    epoch_s: int = EPOCH_S,
    fraction: int = 0x80000000,
    first_byte: int = 0x24,
    stratum: int = 2,
    reference: bytes = b"GPS\x00",
) -> bytes:
    """A server's reply: leap indicator 0, version 4 and mode 4, server, by default, sent at `epoch_s` and a half."""
    head = bytes((first_byte, stratum, 6, 0xEC)) + bytes(8) + reference
    transmit = struct.pack(">II", epoch_s + NTP_TO_UNIX_S, fraction)
    return head + bytes(8) + nonce + bytes(8) + transmit


def test_a_request_is_version_4_client_mode_with_the_nonce_as_its_transmit_time():
    request = build_request(NONCE)
    assert len(request) == 48
    assert request[0] == 0x23
    assert request[1:40] == bytes(39)
    assert request[40:] == NONCE


def test_a_reply_gives_the_servers_time_in_whole_milliseconds():
    time_ms = server_time_ms(reply(), NONCE)
    assert time_ms == EPOCH_S * 1000 + 500
    # MicroPython's floats on the Presto have 24 bits, about 128 s at today's time, so the arithmetic stays integer.
    assert isinstance(time_ms, int)


def test_a_reply_that_cannot_be_trusted_raises():
    cases = (
        (reply(nonce=bytes(8)), "not to this request"),
        (reply(first_byte=0x23), "not a server"),
        (reply(stratum=0, reference=b"RATE"), "RATE"),
        (reply(first_byte=0xE4), "not synchronised"),
        (reply(stratum=16), "not synchronised"),
        (reply()[:40], "short"),
        (reply(epoch_s=-NTP_TO_UNIX_S, fraction=0), "no time"),
    )
    for data, words in cases:
        error = expect_error(NtpError, lambda data=data: server_time_ms(data, NONCE))
        assert words in str(error), (words, str(error))


def test_setting_the_system_clock_writes_utc_with_monday_as_day_0():
    set_system_clock(EPOCH_S)
    # 2026-12-17 is a Thursday, day 3.
    assert machine.RTC().datetime() == (2026, 12, 17, 3, 21, 30, 0, 0)


class Addresses:
    """Answers every host with 127.0.0.1, as miasma.dns.AddressCache would after a lookup."""

    def __init__(self):
        self.hosts = []

    def ip_steps(self, host: str):
        self.hosts.append(host)
        yield
        return "127.0.0.1"


class Server:
    """A UDP socket on 127.0.0.1 that plays the NTP server."""

    def __init__(self):
        for port in range(FIRST_TEST_PORT, FIRST_TEST_PORT + 64):
            udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                udp.bind(socket.getaddrinfo("127.0.0.1", port)[0][-1])
            except OSError:
                udp.close()
                continue
            udp.setblocking(False)
            self.socket = udp
            self.port = port
            return
        raise AssertionError("no free port for the test NTP server")

    def take(self) -> "tuple[bytes, object] | None":
        try:
            return self.socket.recvfrom(512)
        except OSError:
            return None

    def close(self):
        self.socket.close()


def test_a_query_returns_the_servers_time_plus_half_the_round_trip():
    server = Server()
    try:
        steps = query_steps("time.example.org", Addresses(), port=server.port)
        next(steps)
        next(steps)
        arrivals = []
        assert until_real(lambda: arrivals.append(server.take()) or arrivals[-1] is not None), "no request arrived"
        request, sender = arrivals[-1]
        assert len(request) == 48 and request[0] == 0x23
        advance(40)
        server.socket.sendto(reply(nonce=bytes(request[40:48])), sender)
        time_ms = run_real_steps(steps)
        assert time_ms == EPOCH_S * 1000 + 500 + 20, time_ms
    finally:
        server.close()


def test_a_reply_to_an_older_request_is_ignored():
    server = Server()
    try:
        steps = query_steps("time.example.org", Addresses(), port=server.port)
        next(steps)
        next(steps)
        arrivals = []
        assert until_real(lambda: arrivals.append(server.take()) or arrivals[-1] is not None), "no request arrived"
        request, sender = arrivals[-1]
        server.socket.sendto(reply(nonce=bytes(8), epoch_s=1), sender)
        server.socket.sendto(reply(nonce=bytes(request[40:48])), sender)
        assert run_real_steps(steps) == EPOCH_S * 1000 + 500
    finally:
        server.close()


def test_a_silent_server_gets_each_attempt_then_the_query_fails():
    server = Server()
    try:
        steps = query_steps("time.example.org", Addresses(), port=server.port)
        error = None
        for _ in range(ATTEMPTS * 10):
            try:
                next(steps)
            except NtpError as raised:
                error = raised
                break
            advance(ATTEMPT_TIMEOUT_MS // 5)
        assert error is not None
        assert "no answer from time.example.org" in str(error), str(error)
    finally:
        server.close()


class Answers:
    """Stands in for query_steps(), answering each query from a script and recording which server it asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.hosts = []

    def __call__(self, host: str, addresses):
        self.hosts.append(host)
        answer = self.answers.pop(0)
        yield
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_network_time_is_due_at_once_then_daily_and_tries_the_next_server_after_a_failure():
    answers = Answers(EPOCH_S * 1000, NtpError("no answer"), NtpError("no answer"), EPOCH_S * 1000)
    network_time = NetworkTime(query=answers, addresses=object())
    assert network_time.due()
    host, time_ms = run_steps(network_time.sync_steps(), limit=10)
    assert (host, time_ms) == (NTP_SERVERS[0], EPOCH_S * 1000)
    network_time.succeeded()
    assert not network_time.due()
    advance(SYNC_INTERVAL_MS)
    assert network_time.due()
    for delay_ms in RETRY_DELAYS_MS[:2]:
        expect_error(NtpError, lambda: run_steps(network_time.sync_steps(), limit=10))
        assert network_time.failed() == delay_ms
        advance(delay_ms - 1)
        assert not network_time.due()
        advance(1)
    run_steps(network_time.sync_steps(), limit=10)
    assert answers.hosts == [NTP_SERVERS[0], NTP_SERVERS[0], NTP_SERVERS[1], NTP_SERVERS[0]]
