"""Non-blocking TCP and TLS connections, opened in steps so that the loop keeps running while they wait.

Each network operation in Miasma is a generator that yields wherever it would otherwise wait for the network. The
network service resumes it once per pass of the loop's idle hook, as `miasma.network_service` describes, so the sensor
rows and the screen run between its steps. `miasma.dns` looks each server up in steps too, because
`socket.getaddrinfo()` held the loop for 6.4 s whenever the name server did not answer. One thing still blocks,
because the firmware offers no way round it:

- mbedtls does each step of a TLS handshake's arithmetic in one call. On the Presto on 2026-12-17 the longest step
  took 347 ms to test.mosquitto.org, 603 ms to its web server, and 628 ms to syn.horse, or 1460 ms without the
  intermediate certificate of its issuer that `miasma.trust` explains. The whole handshake, waits included, took 0.9 s to 4 s on a
  weak link, and a blocking one stalled the loop for all of it, up to 5.3 s.

A TLS connection's handshake starts with its first `write_some()` or `read_some()`, and each call does one step. The
connection's socket stays non-blocking for its whole life: `write_some()` returns 0 and `read_some()` returns None
where they would wait.

A TLS write that returns 0 after the handshake has already built its record. mbedtls's rule is that the next write
must pass the same bytes: it then sends the waiting record and reports the length it was given as written, whatever
that record held. So a caller that writes from a buffer that grows, as an MQTT session does, must offer exactly the
bytes that blocked until they go. Offering more corrupted the stream on the Presto on 2026-12-17, and
test.mosquitto.org closed the session within seconds of each connect.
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

    from miasma.dns import AddressCache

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
READ_CHUNK_BYTES = const(1024)


class NetworkError(OSError):
    """A network failure, with a message that names what failed."""


def describe_error(error: BaseException) -> str:
    """An error's type and message on one line, for the log."""
    return f"{type(error).__name__}: {error}".replace("\n", " ").strip()


_default_addresses = None


def shared_addresses() -> "AddressCache":
    """The address cache that every connection shares, built on first use. `miasma.dns` imports this module, so it
    is imported here, when the first connection opens."""
    global _default_addresses
    if _default_addresses is None:
        from miasma.dns import AddressCache

        _default_addresses = AddressCache()
    return _default_addresses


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
        addresses = shared_addresses()
    address = yield from addresses.address_steps(host, port)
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
        addresses.expire(host)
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
