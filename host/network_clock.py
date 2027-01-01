"""Check this computer's clock against the network's. Runs on the computer under CPython, never on the Presto.

A release's sequence is the time at which it was built, and a Presto takes only a higher one. So a release built by a
computer whose clock is ahead would stand in the way of every later release until the real time caught up. `just
release` and `just deploy` call `require_good_clock()` before they stamp one.
"""

import socket
import struct
import time
from collections.abc import Sequence

# Time servers of three different owners, asked in this order until one answers.
TIME_SERVERS = (("time.cloudflare.com", 123), ("time.apple.com", 123), ("pool.ntp.org", 123))
TOLERANCE_SECONDS = 5.0
# NTP counts seconds from 1900 and this computer from 1970.
NTP_EPOCH_OFFSET_SECONDS = 2_208_988_800

# Version 4, mode 3, which is a client's request.
_REQUEST_FIRST_BYTE = 0x23
_SERVER_MODE = 4
_NOT_SYNCHRONISED = 3
_HIGHEST_STRATUM = 15


class ClockCheckError(Exception):
    """A clock that is wrong, or that could not be checked."""


def _to_timestamp(seconds: float) -> bytes:
    whole = int(seconds)
    return struct.pack("!II", whole + NTP_EPOCH_OFFSET_SECONDS, int((seconds - whole) * 2**32))


def _from_timestamp(content: bytes) -> float:
    whole, fraction = struct.unpack("!II", content)
    return whole - NTP_EPOCH_OFFSET_SECONDS + fraction / 2**32


def _clock_offset(server: "tuple[str, int]", timeout_seconds: float) -> float:
    """Return how far this computer's clock is behind the server's, in seconds. Raises OSError without a good answer,
    as RFC 4330 describes one."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        connection.settimeout(timeout_seconds)
        connection.connect(server)
        sent_at = time.time()
        sent_timestamp = _to_timestamp(sent_at)
        connection.send(bytes([_REQUEST_FIRST_BYTE]) + bytes(39) + sent_timestamp)
        reply = connection.recv(512)
        received_at = time.time()
    if len(reply) < 48 or reply[24:32] != sent_timestamp:
        raise OSError("the answer belongs to another request")
    if reply[0] & 7 != _SERVER_MODE or reply[0] >> 6 == _NOT_SYNCHRONISED or not 1 <= reply[1] <= _HIGHEST_STRATUM:
        raise OSError("the server has no good time itself")
    server_received_at = _from_timestamp(reply[32:40])
    server_sent_at = _from_timestamp(reply[40:48])
    return ((server_received_at - sent_at) + (server_sent_at - received_at)) / 2


def require_good_clock(
    servers: "Sequence[tuple[str, int]]" = TIME_SERVERS,
    timeout_seconds: float = 3.0,
    tolerance_seconds: float = TOLERANCE_SECONDS,
) -> None:
    """Return if the first server to answer agrees with this computer's clock. Raises ClockCheckError if it does not,
    or if none answers."""
    failures = []
    for server in servers:
        try:
            offset = _clock_offset(server, timeout_seconds)
        except OSError as error:
            failures.append(f"{server[0]}: {error}")
            continue
        if abs(offset) > tolerance_seconds:
            direction = "behind" if offset > 0 else "ahead"
            raise ClockCheckError(f"this computer's clock is {abs(offset):.1f} s {direction}, says {server[0]}")
        return
    raise ClockCheckError(f"no time server answered, so the clock could not be checked: {'; '.join(failures)}")
