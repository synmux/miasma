"""Non-blocking TCP and TLS connections, opened in steps so that the loop keeps running while they wait.

Each network operation in Miasma is a generator that yields wherever it would otherwise wait for the network. The
network service resumes it once per pass of the loop's idle hook, as `miasma.network_service` describes, so the sensor
rows and the screen run between its steps. Two things still block, because the firmware offers no way round them:

- `socket.getaddrinfo()` waits for the name server: about 100 ms on 2026-12-17, and 7 s when no answer came.
  AddressCache keeps each answer for ADDRESS_LIFETIME_MS, so a lookup happens about once an hour for each server.
- mbedtls does each step of a TLS handshake's arithmetic in one call. On the Presto on 2026-12-17 the longest step
  took 347 ms to test.mosquitto.org, 603 ms to its web server, and 628 ms to syn.horse, or 1460 ms without the
  intermediate certificate that `miasma.trust` explains. The whole handshake, waits included, took 0.9 s to 4 s on a
  weak link, and a blocking one stalled the loop for all of it, up to 5.3 s.

A TLS connection's handshake starts with its first `write_some()` or `read_some()`, and each call does one step. The
connection's socket stays non-blocking for its whole life: `write_some()` returns 0 and `read_some()` returns None
where they would wait.
"""

import errno
import select
import socket
import time

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable, Protocol

    class ByteConnection(Protocol):
        """What the protocols need of a connection: Connection, or a fake in the tests. For the type checker only."""

        @property
        def is_open(self) -> bool: ...

        def write_some(self, data) -> int: ...

        def read_some(self, size: int = ...) -> "bytes | None": ...

        def close(self) -> None: ...

    class RawSocket(Protocol):
        """What `open_connection()` needs of a socket. For the type checker only."""

        # A leading __ makes a parameter positional-only for the type checker; MicroPython rejects /.
        def setblocking(self, __flag: bool) -> None: ...

        def connect(self, __address) -> None: ...

        def close(self) -> None: ...

    class Poller(Protocol):
        """What `open_connection()` needs of `select.poll()`. For the type checker only."""

        def register(self, obj, eventmask=...) -> None: ...

        def poll(self, __timeout=...) -> list: ...


CONNECT_TIMEOUT_MS = const(10_000)
SEND_TIMEOUT_MS = const(20_000)
ADDRESS_LIFETIME_MS = const(3_600_000)
READ_CHUNK_BYTES = const(1024)


class NetworkError(OSError):
    """A network failure, with a message that names what failed."""


def _resolve_with_getaddrinfo(host: str, port: int) -> tuple:
    return socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)[0][-1]


class AddressCache:
    """Each server's address, looked up once and kept for ADDRESS_LIFETIME_MS. `resolve(host, port)` does the lookup,
    and defaults to `socket.getaddrinfo()`, which blocks."""

    def __init__(self, resolve: "Callable[[str, int], tuple] | None" = None):
        self._resolve = _resolve_with_getaddrinfo if resolve is None else resolve
        self._entries = {}

    def address(self, host: str, port: int) -> tuple:
        now_ms = time.ticks_ms()
        entry = self._entries.get((host, port))
        if entry is not None and time.ticks_diff(now_ms, entry[1]) < ADDRESS_LIFETIME_MS:
            return entry[0]
        address = self._resolve(host, port)
        self._entries[(host, port)] = (address, now_ms)
        return address

    def forget(self, host: str, port: int):
        """Drop the kept address, so that the next connection looks it up again, as after a failure."""
        self._entries.pop((host, port), None)


_default_addresses = AddressCache()


class Connection:
    """An open connection, plain or TLS, whose socket never blocks."""

    def __init__(self, stream, raw_socket):
        self._stream = stream
        self._raw_socket = raw_socket

    @property
    def is_open(self) -> bool:
        return self._stream is not None

    def write_some(self, data) -> int:
        """Send what the socket takes now, and return how many bytes that was: 0 while the socket is full, or while a
        TLS handshake is still going. Raises OSError, or ValueError for a certificate that fails verification."""
        if self._stream is None:
            raise NetworkError("the connection is closed")
        written = self._stream.write(data)
        return 0 if written is None else written

    def read_some(self, size: int = READ_CHUNK_BYTES) -> "bytes | None":
        """Return the bytes that have arrived, up to `size`: None when none have, and b"" once the other end has
        closed. Raises as `write_some()` does."""
        if self._stream is None:
            raise NetworkError("the connection is closed")
        return self._stream.read(size)

    def close(self):
        """Close the connection. Closing it again does nothing."""
        stream = self._stream
        if stream is None:
            return
        self._stream = None
        for closable in (stream, self._raw_socket):
            try:
                closable.close()
            except OSError:
                pass


def open_connection(
    host: str,
    port: int,
    tls_context=None,
    addresses: "AddressCache | None" = None,
    new_socket: "Callable[[], RawSocket] | None" = None,
    new_poll: "Callable[[], Poller] | None" = None,
) -> "Generator[None, None, Connection]":
    """Open a connection to `host` on `port`, yielding while the TCP connection waits for the server, for up to
    CONNECT_TIMEOUT_MS. With `tls_context`, wrap it in TLS for `host`, whose handshake then runs in steps as the
    connection is used. `new_socket` and `new_poll` stand in for the `socket` and `select` modules in the tests."""
    if addresses is None:
        addresses = _default_addresses
    address = addresses.address(host, port)
    raw_socket: "RawSocket" = socket.socket() if new_socket is None else new_socket()
    try:
        raw_socket.setblocking(False)
        try:
            raw_socket.connect(address)
        except OSError as error:
            if error.errno != errno.EINPROGRESS:
                raise
        poller: "Poller" = select.poll() if new_poll is None else new_poll()
        poller.register(raw_socket, select.POLLOUT)
        started_ms = time.ticks_ms()
        while True:
            events = poller.poll(0)
            if events:
                if events[0][1] & (select.POLLERR | select.POLLHUP):
                    raise NetworkError(f"could not connect to {host}:{port}")
                break
            if time.ticks_diff(time.ticks_ms(), started_ms) >= CONNECT_TIMEOUT_MS:
                raise NetworkError(f"timed out connecting to {host}:{port}")
            yield
        if tls_context is None:
            stream = raw_socket
        else:
            stream = tls_context.wrap_socket(raw_socket, server_hostname=host, do_handshake_on_connect=False)
    except OSError:
        raw_socket.close()
        addresses.forget(host, port)
        raise
    except BaseException:
        # GeneratorExit, when the network service abandons the connection, or a ValueError from the TLS module.
        raw_socket.close()
        raise
    return Connection(stream, raw_socket)


def send_all(connection: "ByteConnection", data, timeout_ms: int = SEND_TIMEOUT_MS) -> "Generator[None, None, None]":
    """Send every byte of `data`, yielding while the socket is full or a TLS handshake is still going, for up to
    `timeout_ms`."""
    view = memoryview(data)
    sent = 0
    started_ms = time.ticks_ms()
    while sent < len(view):
        written = connection.write_some(view[sent:])
        if written:
            sent += written
            continue
        if time.ticks_diff(time.ticks_ms(), started_ms) >= timeout_ms:
            raise NetworkError(f"timed out after sending {sent} of {len(view)} bytes")
        yield


def run_steps(steps: "Generator[None, None, object]", limit: int):
    """Run a stepped operation to its end, at most `limit` steps, and return its result. For scripts and tests only:
    the loop must never run an operation to its end in one go."""
    for _ in range(limit):
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value
    steps.close()
    raise NetworkError(f"still waiting after {limit} steps")
