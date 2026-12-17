"""Tests for miasma.connection: non-blocking TCP and TLS connections, stepped like coroutines.

The Unix port has real sockets, so most of these connect to a listening socket on 127.0.0.1 in the same process. The
connection never blocks, so a test can step it and serve the other end in turn.
"""

import socket

from assertions import expect_error
from fake_clock import advance
from real_time import run_real_steps, wait_real_ms

from miasma.connection import (
    CONNECT_TIMEOUT_MS,
    Connection,
    NetworkError,
    open_connection,
    run_steps,
    send_all,
)
from miasma.dns import AddressCache

FIRST_TEST_PORT = 47_311
TEST_PORT_COUNT = 64


def listening_server() -> "tuple[socket.socket, int]":
    """A socket listening on 127.0.0.1, and its port. The Unix port's sockets have no getsockname(), so this binds
    the first free port of a fixed range rather than asking the kernel for any port."""
    for port in range(FIRST_TEST_PORT, FIRST_TEST_PORT + TEST_PORT_COUNT):
        server = socket.socket()
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind(socket.getaddrinfo("127.0.0.1", port)[0][-1])
        except OSError:
            server.close()
            continue
        server.listen(1)
        return server, port
    raise AssertionError("no free port for the test server")


def resolve_to(address: str):
    """A stand-in for `miasma.dns.resolve_steps()` that answers `address` for every host, after one step."""

    def resolve(host: str, server: str):
        yield
        return address

    return resolve


def local_addresses() -> AddressCache:
    return AddressCache(resolve=resolve_to("127.0.0.1"), name_server=lambda: "192.0.2.53")


def connect_locally(port: int, tls_context=None) -> Connection:
    connection = run_real_steps(open_connection("localhost", port, tls_context, local_addresses()))
    assert isinstance(connection, Connection)
    return connection


def test_a_connection_opens_without_blocking_and_carries_bytes_both_ways():
    server, port = listening_server()
    try:
        connection = connect_locally(port)
        peer, _ = server.accept()
        try:
            run_real_steps(send_all(connection, b"ping"))
            assert peer.recv(16) == b"ping"
            assert connection.read_some() is None, "nothing has arrived yet"
            peer.send(b"pong")
            received = b""
            for _ in range(5_000):
                chunk = connection.read_some()
                if chunk:
                    received += chunk
                if received == b"pong":
                    break
                wait_real_ms(1)
            assert received == b"pong"
        finally:
            peer.close()
        chunk = None
        for _ in range(5_000):
            chunk = connection.read_some()
            if chunk is not None:
                break
            wait_real_ms(1)
        assert chunk == b"", "a closed peer reads as the end of the stream"
        connection.close()
        connection.close()
    finally:
        server.close()


def test_a_refused_connection_raises_while_stepping():
    server, port = listening_server()
    server.close()
    error = None
    try:
        connect_locally(port)
    except OSError as raised:
        error = raised
    assert error is not None, "a refused connection opened"


class SilentPoll:
    """A poll that never reports the socket ready, as when a SYN goes unanswered."""

    def register(self, obj, eventmask=None):
        pass

    def poll(self, timeout_ms=-1) -> list:
        return []


class PendingSocket:
    def __init__(self):
        self.closed = False

    def setblocking(self, flag):
        pass

    def connect(self, address):
        import errno

        raise OSError(errno.EINPROGRESS)

    def close(self):
        self.closed = True


def test_a_connection_that_never_completes_times_out_and_closes_its_socket():
    pending = PendingSocket()
    steps = open_connection(
        "example.org",
        443,
        None,
        AddressCache(resolve=resolve_to("192.0.2.1"), name_server=lambda: "192.0.2.53"),
        new_socket=lambda: pending,
        new_poll=SilentPoll,
    )
    next(steps)  # the name lookup's step
    next(steps)  # the connection starts, and waits
    advance(CONNECT_TIMEOUT_MS - 1)
    next(steps)
    advance(1)
    error = expect_error(NetworkError, lambda: next(steps))
    assert "timed out" in str(error), str(error)
    assert pending.closed


class RecordingContext:
    def __init__(self):
        self.wrapped = []

    def wrap_socket(self, raw, **options):
        self.wrapped.append(options)
        return raw


def test_tls_wraps_the_socket_for_the_host_without_a_blocking_handshake():
    server, port = listening_server()
    try:
        context = RecordingContext()
        connection = connect_locally(port, context)
        assert context.wrapped == [{"server_hostname": "localhost", "do_handshake_on_connect": False}], context.wrapped
        connection.close()
    finally:
        server.close()


def test_run_steps_gives_up_after_its_limit():
    def forever():
        while True:
            yield

    expect_error(NetworkError, lambda: run_steps(forever(), limit=5))
