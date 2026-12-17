"""Name lookups over UDP, stepped, so that a name server that does not answer never holds the loop.

`socket.getaddrinfo()` waits inside lwIP until the name server answers or lwIP gives up. On the development Presto on
2026-12-17, at about −85 dBm, two lookups of syn.horse failed after 6.4 s each, and held the whole loop for all of it.
`resolve_steps()` sends the query itself, as RFC 1035 lays it out, from a non-blocking UDP socket to the name server
that DHCP gave the Presto, and yields while it waits. It tries ATTEMPTS times, ATTEMPT_TIMEOUT_MS each, with a new
random query identifier each time, and takes the first address record of an answer that matches both the identifier
and the question. It asks for IPv4 addresses only, and follows an alias when the server's answer includes its target.

AddressCache keeps each server's address for ADDRESS_LIFETIME_MS, an hour, so a lookup happens about once an hour
for each server. When a lookup fails, it falls back on the last good address, and tries the name server again after
FAILED_LOOKUP_RETRY_MS. A connection that fails marks its address for a fresh lookup, but keeps it for that fallback.
"""

import errno
import os
import socket
import struct
import time

from micropython import const

from miasma.connection import NetworkError
from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

DNS_PORT = const(53)
ATTEMPTS = const(3)
ATTEMPT_TIMEOUT_MS = const(2_000)
MAX_RESPONSE_BYTES = const(512)
MAX_NAME_LENGTH = const(253)
MAX_LABEL_LENGTH = const(63)
ADDRESS_LIFETIME_MS = const(3_600_000)
FAILED_LOOKUP_RETRY_MS = const(600_000)
# How many compressed-name pointers to follow before taking a name for a loop.
MAX_POINTERS = const(16)

TYPE_A = const(1)
CLASS_IN = const(1)
FLAG_RESPONSE = const(0x8000)
FLAG_RECURSION_DESIRED = const(0x0100)
RCODE_NO_SUCH_NAME = const(3)


class DnsError(NetworkError):
    """A name that did not resolve, with the reason."""


def build_query(query_id: int, host: str) -> bytes:
    """A query for `host`'s IPv4 addresses, asking the server to recurse. Raises DnsError for a name that DNS cannot
    carry."""
    labels = [label for label in host.encode().split(b".") if label]
    if not labels or len(host) > MAX_NAME_LENGTH:
        raise DnsError(f"not a host name DNS can look up: {host!r}")
    question = bytearray()
    for label in labels:
        if len(label) > MAX_LABEL_LENGTH:
            raise DnsError(f"not a host name DNS can look up: {host!r}")
        question.append(len(label))
        question.extend(label)
    question.append(0)
    header = struct.pack(">HHHHHH", query_id, FLAG_RECURSION_DESIRED, 1, 0, 0, 0)
    return header + bytes(question) + struct.pack(">HH", TYPE_A, CLASS_IN)


def _read_name(data: bytes, offset: int) -> "tuple[str, int]":
    """The name at `offset`, following compression pointers, and the offset just after it in the record."""
    labels = []
    end = None
    pointers = 0
    while True:
        if offset >= len(data):
            raise DnsError("the answer stops inside a name")
        length = data[offset]
        if length & 0xC0 == 0xC0:
            if offset + 1 >= len(data):
                raise DnsError("the answer stops inside a name")
            pointers += 1
            if pointers > MAX_POINTERS:
                raise DnsError("the answer's names point round in a loop")
            if end is None:
                end = offset + 2
            offset = ((length & 0x3F) << 8) | data[offset + 1]
            continue
        if length == 0:
            return ".".join(labels), offset + 1 if end is None else end
        if offset + 1 + length > len(data):
            raise DnsError("the answer stops inside a name")
        labels.append(bytes(data[offset + 1 : offset + 1 + length]).decode())
        offset += 1 + length


def parse_response(data: bytes, query_id: int, host: str) -> "list[str]":
    """Every IPv4 address in an answer to the query `query_id` for `host`. Raises DnsError for an answer that says
    the name does not exist, holds no address, asks about another name, or breaks the format."""
    if len(data) < 12:
        raise DnsError("the answer is shorter than its header")
    response_id, flags, question_count, answer_count = struct.unpack(">HHHH", data[:8])
    if response_id != query_id or not flags & FLAG_RESPONSE:
        raise DnsError("the answer is not for this query")
    rcode = flags & 0x0F
    if rcode == RCODE_NO_SUCH_NAME:
        raise DnsError(f"no such name: {host}")
    if rcode:
        raise DnsError(f"the name server failed to look up {host}, with code {rcode}")
    offset = 12
    for _ in range(question_count):
        question_name, offset = _read_name(data, offset)
        if question_name.lower() != host.lower().rstrip("."):
            raise DnsError(f"the answer is about {question_name}, not {host}")
        offset += 4
    addresses = []
    for _ in range(answer_count):
        _, offset = _read_name(data, offset)
        if offset + 10 > len(data):
            raise DnsError("the answer stops inside a record")
        record_type, record_class, _, length = struct.unpack(">HHIH", data[offset : offset + 10])
        offset += 10
        if offset + length > len(data):
            raise DnsError("the answer stops inside a record")
        if record_type == TYPE_A and record_class == CLASS_IN and length == 4:
            addresses.append(".".join(str(part) for part in data[offset : offset + 4]))
        offset += length
    if not addresses:
        raise DnsError(f"the name server gave no address for {host}")
    return addresses


def is_ipv4_address(host: str) -> bool:
    parts = host.split(".")
    return len(parts) == 4 and all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)


def name_server() -> str:
    """The name server that DHCP gave the Presto."""
    import network

    return network.ipconfig("dns")


def resolve_steps(
    host: str,
    server: str,
    port: int = DNS_PORT,
    new_socket: "Callable[[], object] | None" = None,
    random_bytes: "Callable[[int], bytes]" = os.urandom,
) -> "Generator[None, None, str]":
    """Look `host` up at the name server `server`, yielding while it waits, and return its first IPv4 address. An
    address needs no lookup. Raises DnsError when no attempt brings a matching answer, or the answer says the name
    has no address."""
    if is_ipv4_address(host):
        return host
    # The server is an address, so getaddrinfo() only parses it, which it does at once on both ports.
    server_address = socket.getaddrinfo(server, port, 0, socket.SOCK_DGRAM)[0][-1]
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if new_socket is None else new_socket()
    try:
        udp.setblocking(False)  # pyright: ignore[reportAttributeAccessIssue] - a socket, or the tests' stand-in
        for _ in range(ATTEMPTS):
            query_id = int.from_bytes(random_bytes(2), "big")
            udp.sendto(build_query(query_id, host), server_address)  # pyright: ignore[reportAttributeAccessIssue]
            started_ms = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), started_ms) < ATTEMPT_TIMEOUT_MS:
                try:
                    data = udp.recv(MAX_RESPONSE_BYTES)  # pyright: ignore[reportAttributeAccessIssue]
                except OSError as error:
                    if error.errno != errno.EAGAIN:
                        raise
                    yield
                    continue
                if len(data) >= 2 and struct.unpack(">H", data[:2])[0] == query_id:
                    return parse_response(data, query_id, host)[0]
        raise DnsError(f"no answer from the name server {server} for {host} after {ATTEMPTS} tries")
    finally:
        udp.close()  # pyright: ignore[reportAttributeAccessIssue]


class AddressCache:
    """Each server's address, looked up in steps and kept. `resolve(host, server)` does a lookup, and defaults to
    `resolve_steps()`. `name_server()` gives the server to ask, and defaults to the one DHCP gave the Presto."""

    def __init__(
        self,
        resolve: "Callable[[str, str], Generator[None, None, str]]" = resolve_steps,
        name_server: "Callable[[], str]" = name_server,
        report: "Callable[[str], object]" = log,
    ):
        self._resolve = resolve
        self._name_server = name_server
        self.report = report
        # {host: [address, when the address is due for a fresh lookup]}
        self._entries = {}

    def address_steps(self, host: str, port: int) -> "Generator[None, None, tuple]":
        """The socket address of `host` on `port`, looking the host up when its address is due for a fresh lookup.
        Raises DnsError when the lookup fails and there is no earlier address to fall back on."""
        address = yield from self.ip_steps(host)
        return socket.getaddrinfo(address, port, 0, socket.SOCK_STREAM)[0][-1]

    def ip_steps(self, host: str) -> "Generator[None, None, str]":
        entry = self._entries.get(host)
        if entry is not None and time.ticks_diff(time.ticks_ms(), entry[1]) < 0:
            return entry[0]
        try:
            address = yield from self._resolve(host, self._name_server())
        except (OSError, ValueError) as error:
            if entry is None:
                raise
            entry[1] = time.ticks_add(time.ticks_ms(), FAILED_LOOKUP_RETRY_MS)
            self.report(f"dns: {host} did not resolve ({error}); using its last address, {entry[0]}")
            return entry[0]
        self._entries[host] = [address, time.ticks_add(time.ticks_ms(), ADDRESS_LIFETIME_MS)]
        return address

    def expire(self, host: str):
        """Mark `host`'s address for a fresh lookup next time, keeping it in case the lookup fails."""
        entry = self._entries.get(host)
        if entry is not None:
            entry[1] = time.ticks_ms()
