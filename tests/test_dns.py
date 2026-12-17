"""Tests for miasma.dns: name lookups over UDP, stepped, so that a silent name server never holds the loop.

The responses below are built by hand from RFC 1035's layout. The stepped lookups run against a real UDP socket on
127.0.0.1, as the Presto's would against its name server.
"""

import socket
import struct

import fake_clock
from assertions import expect_error
from fake_clock import advance

from miasma.connection import run_steps
from miasma.dns import (
    ADDRESS_LIFETIME_MS,
    ATTEMPT_TIMEOUT_MS,
    ATTEMPTS,
    FAILED_LOOKUP_RETRY_MS,
    AddressCache,
    DnsError,
    build_query,
    parse_response,
    resolve_steps,
)

QUERY_ID = 0x1234
FIRST_TEST_PORT = 47_411


def name(host: str) -> bytes:
    return b"".join(bytes((len(label),)) + label.encode() for label in host.split(".")) + b"\x00"


def response(
    query_id: int = QUERY_ID,
    host: str = "syn.horse",
    answers: "list[bytes] | None" = None,
    rcode: int = 0,
    question_host: "str | None" = None,
) -> bytes:
    answers = [] if answers is None else answers
    header = struct.pack(">HHHHHH", query_id, 0x8180 | rcode, 1, len(answers), 0, 0)
    question = name(question_host or host) + struct.pack(">HH", 1, 1)
    return header + question + b"".join(answers)


def a_record(address: str, owner: bytes = b"\xc0\x0c") -> bytes:
    return owner + struct.pack(">HHIH", 1, 1, 300, 4) + bytes(int(part) for part in address.split("."))


def cname_record(target: str, owner: bytes = b"\xc0\x0c") -> bytes:
    target_name = name(target)
    return owner + struct.pack(">HHIH", 5, 1, 300, len(target_name)) + target_name


def test_a_query_asks_for_the_address_with_recursion():
    assert build_query(QUERY_ID, "syn.horse") == (
        b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + b"\x03syn\x05horse\x00" + b"\x00\x01\x00\x01"
    )


def test_a_name_that_dns_cannot_carry_raises():
    expect_error(DnsError, lambda: build_query(1, "a" * 64 + ".org"))
    expect_error(DnsError, lambda: build_query(1, "."))
    expect_error(DnsError, lambda: build_query(1, ("a" * 60 + ".") * 5 + "org"))


def test_an_answer_gives_its_addresses():
    data = response(answers=[a_record("172.66.40.213"), a_record("104.20.15.2")])
    assert parse_response(data, QUERY_ID, "syn.horse") == ["172.66.40.213", "104.20.15.2"]


def test_an_alias_is_followed_through_compressed_names():
    # The alias's target starts after the question and the alias record's fixed fields, and the address record's
    # owner name points back to it, as a server compresses names.
    target_offset = len(response(host="test.mosquitto.org")) + 12
    alias = cname_record("m.org")
    address = a_record("54.36.178.49", owner=bytes((0xC0, target_offset)))
    data = response(host="test.mosquitto.org", answers=[alias, address])
    assert parse_response(data, QUERY_ID, "Test.Mosquitto.org") == ["54.36.178.49"]


def test_failures_name_the_reason():
    error = expect_error(DnsError, lambda: parse_response(response(rcode=3), QUERY_ID, "syn.horse"))
    assert "no such name" in str(error), str(error)
    error = expect_error(DnsError, lambda: parse_response(response(rcode=2), QUERY_ID, "syn.horse"))
    assert "code 2" in str(error), str(error)
    error = expect_error(DnsError, lambda: parse_response(response(), QUERY_ID, "syn.horse"))
    assert "no address" in str(error), str(error)
    expect_error(DnsError, lambda: parse_response(response(question_host="evil.example"), QUERY_ID, "syn.horse"))
    expect_error(DnsError, lambda: parse_response(response()[:20], QUERY_ID, "syn.horse"))
    looping = response(answers=[a_record("1.2.3.4", owner=b"\xc0\x1b")])[:27] + b"\xc0\x1b"
    expect_error(DnsError, lambda: parse_response(looping, QUERY_ID, "syn.horse"))


class Server:
    """A UDP socket on 127.0.0.1 that plays the name server."""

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
        raise AssertionError("no free port for the test name server")

    def take_query(self) -> "tuple[bytes, object] | None":
        try:
            return self.socket.recvfrom(512)
        except OSError:
            return None

    def answer(self, query, sender, data: bytes):
        self.socket.sendto(data, sender)

    def close(self):
        self.socket.close()


def test_a_lookup_sends_a_query_and_returns_the_first_address_without_blocking():
    server = Server()
    try:
        steps = resolve_steps("syn.horse", "127.0.0.1", port=server.port)
        next(steps)
        query, sender = None, None
        for _ in range(1_000):
            received = server.take_query()
            if received is not None:
                query, sender = received
                break
        assert query is not None, "the query never arrived"
        query_id = struct.unpack(">H", query[:2])[0]
        assert query[2:] == build_query(query_id, "syn.horse")[2:]
        server.answer(query, sender, response(query_id=query_id, answers=[a_record("172.66.40.213")]))
        assert run_steps(steps, limit=10_000) == "172.66.40.213"
    finally:
        server.close()


def test_an_answer_to_another_query_is_ignored():
    server = Server()
    try:
        steps = resolve_steps("syn.horse", "127.0.0.1", port=server.port)
        next(steps)
        received = None
        for _ in range(1_000):
            received = server.take_query()
            if received is not None:
                break
        assert received is not None
        query, sender = received
        query_id = struct.unpack(">H", query[:2])[0]
        server.answer(query, sender, response(query_id=query_id ^ 0xFFFF, answers=[a_record("6.6.6.6")]))
        server.answer(query, sender, response(query_id=query_id, answers=[a_record("172.66.40.213")]))
        assert run_steps(steps, limit=10_000) == "172.66.40.213"
    finally:
        server.close()


def test_a_silent_server_gets_each_attempt_then_the_lookup_fails():
    server = Server()
    try:
        steps = resolve_steps("syn.horse", "127.0.0.1", port=server.port)
        error = None
        queries = 0
        for _ in range(ATTEMPTS * 10):
            try:
                next(steps)
            except DnsError as raised:
                error = raised
                break
            while server.take_query() is not None:
                queries += 1
            advance(ATTEMPT_TIMEOUT_MS // 5)
        assert error is not None, "the lookup never gave up"
        # A datagram on 127.0.0.1 reaches the server a moment after it leaves, so collect any still on the way.
        for _ in range(10_000):
            if queries == ATTEMPTS:
                break
            if server.take_query() is not None:
                queries += 1
        assert queries == ATTEMPTS, queries
        assert "no answer from the name server 127.0.0.1" in str(error), str(error)
    finally:
        server.close()


def test_an_address_needs_no_lookup():
    assert run_steps(resolve_steps("10.0.99.1", "127.0.0.1"), limit=1) == "10.0.99.1"


class Lookups:
    """A stand-in for `resolve_steps()` that answers from a script, one step per lookup, and records each lookup."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.lookups = []

    def __call__(self, host: str, server: str):
        self.lookups.append((host, server))
        answer = self.answers.pop(0)
        yield
        if isinstance(answer, Exception):
            raise answer
        return answer


def cache_with(lookups: Lookups) -> "tuple[AddressCache, list[str]]":
    messages = []
    return AddressCache(resolve=lookups, name_server=lambda: "10.0.99.1", report=messages.append), messages


def test_the_cache_looks_a_host_up_once_and_asks_the_dhcp_name_server():
    lookups = Lookups("172.66.40.213")
    cache, _ = cache_with(lookups)
    first = run_steps(cache.address_steps("syn.horse", 443), limit=10)
    assert first == socket.getaddrinfo("172.66.40.213", 443, 0, socket.SOCK_STREAM)[0][-1]
    assert (
        run_steps(cache.address_steps("syn.horse", 8883), limit=10)
        == socket.getaddrinfo("172.66.40.213", 8883, 0, socket.SOCK_STREAM)[0][-1]
    )
    assert lookups.lookups == [("syn.horse", "10.0.99.1")]


def test_an_address_is_looked_up_again_after_its_lifetime():
    lookups = Lookups("172.66.40.213", "104.20.15.2")
    cache, _ = cache_with(lookups)
    run_steps(cache.ip_steps("syn.horse"), limit=10)
    fake_clock.advance(ADDRESS_LIFETIME_MS)
    assert run_steps(cache.ip_steps("syn.horse"), limit=10) == "104.20.15.2"


def test_a_failed_lookup_falls_back_on_the_last_address_and_waits_before_asking_again():
    lookups = Lookups("172.66.40.213", DnsError("no answer"), "104.20.15.2")
    cache, messages = cache_with(lookups)
    run_steps(cache.ip_steps("syn.horse"), limit=10)
    fake_clock.advance(ADDRESS_LIFETIME_MS)
    assert run_steps(cache.ip_steps("syn.horse"), limit=10) == "172.66.40.213"
    assert len(messages) == 1 and "using its last address, 172.66.40.213" in messages[0], messages
    fake_clock.advance(FAILED_LOOKUP_RETRY_MS - 1)
    assert run_steps(cache.ip_steps("syn.horse"), limit=10) == "172.66.40.213"
    assert len(lookups.lookups) == 2
    fake_clock.advance(1)
    assert run_steps(cache.ip_steps("syn.horse"), limit=10) == "104.20.15.2"


def test_a_failed_lookup_with_nothing_to_fall_back_on_raises():
    cache, _ = cache_with(Lookups(DnsError("no answer")))
    expect_error(DnsError, lambda: run_steps(cache.ip_steps("syn.horse"), limit=10))


def test_an_expired_address_is_looked_up_again_but_kept_for_a_failure():
    lookups = Lookups("172.66.40.213", DnsError("no answer"))
    cache, _ = cache_with(lookups)
    run_steps(cache.ip_steps("syn.horse"), limit=10)
    cache.expire("syn.horse")
    assert run_steps(cache.ip_steps("syn.horse"), limit=10) == "172.66.40.213"
    assert len(lookups.lookups) == 2
