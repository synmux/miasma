"""A stand-in for `miasma.connection.Connection`, scripted with what arrives and when, and a connector that hands it
out as `open_connection()` would.

`arrivals` is a list of byte strings and None. Each `read_some()` takes the next item: bytes arrive, None means
nothing has arrived yet. Once the list runs out, `read_some()` returns None, or b"" when `closes_after` is True.
`write_capacity` limits how many bytes each `write_some()` takes, and 0 makes the socket full.

`tls=True` adds mbedtls's rule for a write that would block: the record is already built, so the next write must
pass exactly the same bytes, and mbedtls then reports as written the length it was given, whatever it sent. Another
buffer would corrupt the stream, so the fake raises AssertionError instead.
"""

from miasma.connection import NetworkError


class FakeConnection:
    def __init__(
        self, arrivals=None, closes_after: bool = True, write_capacity: "int | None" = None, tls: bool = False
    ):
        self.arrivals = list(arrivals or [])
        self.closes_after = closes_after
        self.write_capacity = write_capacity
        self.tls = tls
        self._blocked_write: "bytes | None" = None
        self.sent = bytearray()
        self.closed = False
        self.write_error: "Exception | None" = None
        self.read_error: "Exception | None" = None

    @property
    def is_open(self) -> bool:
        return not self.closed

    def write_some(self, data) -> int:
        if self.closed:
            raise NetworkError("the connection is closed")
        if self.write_error is not None:
            raise self.write_error
        data = bytes(data)
        if self.tls and self._blocked_write is not None and data != self._blocked_write:
            raise AssertionError("mbedtls needs the same bytes again after a write that would block")
        if self.write_capacity == 0:
            if self.tls:
                self._blocked_write = data
            return 0
        self._blocked_write = None
        if self.write_capacity is not None and not self.tls:
            data = data[: self.write_capacity]
        self.sent.extend(data)
        return len(data)

    def read_some(self, size: int = 1024) -> "bytes | None":
        if self.closed:
            raise NetworkError("the connection is closed")
        if self.read_error is not None:
            raise self.read_error
        if not self.arrivals:
            return b"" if self.closes_after else None
        item = self.arrivals[0]
        if item is None:
            self.arrivals.pop(0)
            return None
        if len(item) > size:
            self.arrivals[0] = item[size:]
            return item[:size]
        self.arrivals.pop(0)
        return item

    def arrive(self, data: bytes):
        """Let more bytes arrive, as when the server sends them later."""
        self.arrivals.append(data)

    def close(self):
        self.closed = True


class FakeConnector:
    """Hands out scripted connections in turn, and records each request to connect: (host, port, tls_context)."""

    def __init__(self, *connections: FakeConnection):
        self.connections = list(connections)
        self.requests = []
        self.failure: "Exception | None" = None

    def __call__(self, host: str, port: int, tls_context=None, addresses=None):
        self.requests.append((host, port, tls_context))
        if self.failure is not None:
            raise self.failure
        if not self.connections:
            raise NetworkError(f"no scripted connection for {host}:{port}")
        connection = self.connections.pop(0)
        yield
        return connection
