"""Network time: the time from an NTP server, asked over UDP in steps, and when to ask.

HTTPS needs the real time, because mbedtls checks every certificate's dates, and the Presto's clock reads 2021-01-01
after power-up until something sets it. The DS3231 sets it at start-up when it holds a good time, but a missing
DS3231, or one whose coin cell has run down, would leave Miasma joined to Wi-Fi with no way to load its config. So
once Wi-Fi is up, the network service asks an NTP server for the time, sets the Presto's clock, and has the DS3231's
row copy it into the DS3231. It asks again every SYNC_INTERVAL_MS, because the RP2350's own clock drifts further than
the DS3231's. syn asked for this on 2026-12-17.

The firmware's `ntptime.settime()` blocks for up to a second per try, and three of its tries timed out on syn's
network on 2026-12-17. `query_steps()` sends the request itself, from a non-blocking UDP socket, and yields while it
waits: ATTEMPTS tries of ATTEMPT_TIMEOUT_MS each. Each request carries 8 random bytes as its transmit time, which a
server copies into its reply, so a reply to an older request, or a forged one, is ignored. A reply from a server whose
own clock is not synchronised, or a refusal (a "kiss of death"), fails the try. A failed sync tries the next server in
NTP_SERVERS after RETRY_DELAYS_MS.

The time is worked out in whole milliseconds, never in floats. MicroPython's floats on the Presto have 24 bits, which
hold today's time in seconds only to the nearest 128 s. The server's transmit time, plus half the round trip, sets the
clock to the second.
"""

import errno
import os
import socket
import struct
import time

import machine
from micropython import const

from miasma.connection import NetworkError
from miasma.console import log
from miasma.local_time import civil_from_epoch

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

NTP_SERVERS = ("time.cloudflare.com", "pool.ntp.org")
NTP_PORT = const(123)
# Seconds from NTP's epoch, 1900-01-01, to Unix's, 1970-01-01.
NTP_TO_UNIX_S = const(2_208_988_800)
ATTEMPTS = const(3)
ATTEMPT_TIMEOUT_MS = const(2_000)
SYNC_INTERVAL_MS = const(86_400_000)
RETRY_DELAYS_MS = (30_000, 120_000, 600_000, 3_600_000)
REPLY_BYTES = const(48)

MODE_CLIENT = const(3)
MODE_SERVER = const(4)
VERSION = const(4)
LEAP_ALARM = const(3)
MAX_STRATUM = const(15)


class NtpError(NetworkError):
    """A time server that did not answer, or whose answer cannot be trusted."""


def build_request(nonce: bytes) -> bytes:
    """A version 4 client request whose transmit time is `nonce`, 8 random bytes that the reply must echo."""
    return bytes(((VERSION << 3) | MODE_CLIENT,)) + bytes(39) + nonce


def server_time_ms(data: bytes, nonce: bytes) -> int:
    """The server's transmit time in milliseconds since 1970, from a reply to the request carrying `nonce`. Raises
    NtpError for a reply that is short, to another request, not from a server, a refusal, from a server that is not
    synchronised itself, or without a time."""
    if len(data) < REPLY_BYTES:
        raise NtpError(f"the reply is short, {len(data)} bytes")
    if bytes(data[24:32]) != nonce:
        raise NtpError("the reply is not to this request")
    if data[0] & 0x07 != MODE_SERVER:
        raise NtpError("the reply is not a server's")
    stratum = data[1]
    if stratum == 0:
        raise NtpError(f"the server refused, with the code {bytes(data[12:16]).decode()}")
    if data[0] >> 6 == LEAP_ALARM or stratum > MAX_STRATUM:
        raise NtpError("the server's own clock is not synchronised")
    seconds, fraction = struct.unpack(">II", data[40:48])
    if seconds == 0:
        raise NtpError("the reply holds no time")
    return (seconds - NTP_TO_UNIX_S) * 1000 + (fraction * 1000 >> 32)


def set_system_clock(epoch_s: int):
    """Set the Presto's clock to `epoch_s`, UTC seconds since 1970, as `machine.RTC()` takes it: Monday is day 0."""
    year, month, day, hour, minute, second, weekday = civil_from_epoch(epoch_s)
    machine.RTC().datetime((year, month, day, weekday, hour, minute, second, 0))


def query_steps(
    host: str,
    addresses,
    port: int = NTP_PORT,
    new_socket: "Callable[[], object] | None" = None,
    random_bytes: "Callable[[int], bytes]" = os.urandom,
) -> "Generator[None, None, int]":
    """Ask `host` for the time, yielding while it waits, and return it in milliseconds since 1970, with half the
    round trip added. `addresses` looks the host up in steps, as `miasma.dns.AddressCache` does. Raises NtpError when
    no try brings a reply that can be trusted."""
    address = yield from addresses.ip_steps(host)
    server_address = socket.getaddrinfo(address, port, 0, socket.SOCK_DGRAM)[0][-1]
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM) if new_socket is None else new_socket()
    try:
        udp.setblocking(False)  # pyright: ignore[reportAttributeAccessIssue] - a socket, or the tests' stand-in
        for _ in range(ATTEMPTS):
            nonce = random_bytes(8)
            sent_ms = time.ticks_ms()
            udp.sendto(build_request(nonce), server_address)  # pyright: ignore[reportAttributeAccessIssue]
            while time.ticks_diff(time.ticks_ms(), sent_ms) < ATTEMPT_TIMEOUT_MS:
                try:
                    data = udp.recv(REPLY_BYTES * 2)  # pyright: ignore[reportAttributeAccessIssue]
                except OSError as error:
                    if error.errno != errno.EAGAIN:
                        raise
                    yield
                    continue
                if len(data) < 32 or bytes(data[24:32]) != nonce:
                    continue
                round_trip_ms = time.ticks_diff(time.ticks_ms(), sent_ms)
                return server_time_ms(data, nonce) + round_trip_ms // 2
        raise NtpError(f"no answer from {host} after {ATTEMPTS} tries")
    finally:
        udp.close()  # pyright: ignore[reportAttributeAccessIssue]


class NetworkTime:
    """When to ask for the time, and which server. `sync_steps()` asks, and returns (server, milliseconds since
    1970). The network service runs it when `due()`, and calls `succeeded()` or `failed()` after."""

    def __init__(
        self,
        servers: "tuple[str, ...]" = NTP_SERVERS,
        addresses=None,
        query: "Callable[..., Generator[None, None, int]]" = query_steps,
        report: "Callable[[str], object]" = log,
    ):
        self.servers = servers
        self.addresses = addresses
        self.query = query
        self.report = report
        self.syncs = 0
        self.failures = 0
        self.synced_ms = None
        self._server_index = 0
        self._failures_in_a_row = 0
        self._next_sync_ms = None

    def due(self) -> bool:
        return self._next_sync_ms is None or time.ticks_diff(time.ticks_ms(), self._next_sync_ms) >= 0

    def sync_steps(self) -> "Generator[None, None, tuple[str, int]]":
        host = self.servers[self._server_index]
        addresses = self.addresses
        if addresses is None:
            from miasma.connection import shared_addresses

            addresses = shared_addresses()
        time_ms = yield from self.query(host, addresses)
        return host, time_ms

    def succeeded(self):
        self.syncs += 1
        self._failures_in_a_row = 0
        self.synced_ms = time.ticks_ms()
        self._next_sync_ms = time.ticks_add(self.synced_ms, SYNC_INTERVAL_MS)

    def failed(self) -> int:
        """Count a failed sync, move to the next server, and return how long until the next try, in milliseconds."""
        self.failures += 1
        delay_ms = RETRY_DELAYS_MS[min(self._failures_in_a_row, len(RETRY_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._server_index = (self._server_index + 1) % len(self.servers)
        self._next_sync_ms = time.ticks_add(time.ticks_ms(), delay_ms)
        return delay_ms
