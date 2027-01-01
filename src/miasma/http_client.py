"""HTTP/1.1 HEAD and GET requests, stepped as `miasma.connection` describes, over a plain or TLS connection.

The firmware has two HTTP clients, and neither fits. `urllib.urequest` throws the response headers away, and the
config check needs the ETag. Both it and `requests` set `tls.CERT_NONE`, so neither checks who answered. This client
verifies the server against `miasma.trust` for an https URL, reads the headers, and never waits.

Each request asks for a fresh copy (`Cache-Control: no-cache` and `Pragma: no-cache`) and closes the connection after
the response, so a response ends at its Content-Length, at the end of its chunks, or at the end of the connection. It
sends no Accept-Encoding, so the body arrives uncompressed. It follows no redirects: the caller sees the 3xx status.
"""

import time

from micropython import const

from miasma import VERSION
from miasma.boot_link import feed as feed_watchdog
from miasma.connection import NetworkError, open_connection, send_all
from miasma.trust import web_tls_context

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from miasma.connection import ByteConnection
    from miasma.dns import AddressCache

MAX_HEADER_BYTES = const(8_192)
MAX_BODY_BYTES = const(16_384)
RESPONSE_TIMEOUT_MS = const(20_000)

DEFAULT_PORTS = {"http": 80, "https": 443}
# Statuses whose responses never carry a body, whatever their headers say.
BODILESS_STATUSES = (204, 304)


class HttpError(NetworkError):
    """A response that breaks HTTP/1.1, or one too large to keep."""


class NotFoundError(HttpError):
    """A 404: the host answered, and has nothing at that address."""


def _refuse_status(method: str, url: str, status: int):
    """Raise for a `status` other than 200."""
    if status != 200:
        raise (NotFoundError if status == 404 else HttpError)(f"{method} {url} answered {status}")


class HttpResponse:
    """A response's status, its headers by lower-case name, and its body."""

    def __init__(self, status: int, reason: str, headers: "dict[str, str]", body: bytes):
        self.status = status
        self.reason = reason
        self.headers = headers
        self.body = body

    def header(self, name: str) -> "str | None":
        """The value of the header `name`, in any case, or None when the response has none."""
        return self.headers.get(name.lower())


def parse_url(url: str) -> "tuple[str, str, int, str]":
    """Split `url` into (scheme, host, port, target), with the scheme and host in lower case and the target starting
    with "/". Raises ValueError for any scheme but http and https, and for a URL with no host."""
    scheme, separator, rest = url.partition("://")
    scheme = scheme.lower()
    if not separator or scheme not in DEFAULT_PORTS:
        raise ValueError(f"not an http or https URL: {url!r}")
    authority, slash, path = rest.partition("/")
    target = "/" + path if slash else "/"
    host, colon, port_text = authority.partition(":")
    if not host:
        raise ValueError(f"no host in URL: {url!r}")
    if colon:
        try:
            port = int(port_text)
        except ValueError:
            raise ValueError(f"bad port in URL: {url!r}") from None
        if not 0 < port < 65_536:
            raise ValueError(f"bad port in URL: {url!r}")
    else:
        port = DEFAULT_PORTS[scheme]
    return scheme, host.lower(), port, target


def build_request(method: str, host: str, port: int, target: str, scheme: str = "https") -> bytes:
    """The bytes of a request for `target` on `host` that asks for a fresh copy and closes the connection after."""
    host_header = host if port == DEFAULT_PORTS.get(scheme) else f"{host}:{port}"
    return (
        f"{method} {target} HTTP/1.1\r\n"
        f"Host: {host_header}\r\n"
        f"User-Agent: Miasma/{VERSION}\r\n"
        "Accept: */*\r\n"
        "Cache-Control: no-cache\r\n"
        "Pragma: no-cache\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode()


# How the body of a response ends.
_NO_BODY = const(0)
_BY_LENGTH = const(1)
_BY_CHUNKS = const(2)
_BY_CLOSE = const(3)


class ResponseReader:
    """Reads a response as its bytes arrive. `feed()` each chunk, and `finish()` when the connection closes.
    `complete` turns True once the whole response is in, and then `response()` returns it."""

    def __init__(self, method: str, max_body_bytes: int = MAX_BODY_BYTES):
        self.method = method
        self.max_body_bytes = max_body_bytes
        self.complete = False
        self._buffer = bytearray()
        self._status = 0
        self._reason = ""
        self._headers = {}
        self._body_kind = None
        self._content_length = 0
        self._body = bytearray()
        # While reading chunks: the bytes still to come of the current chunk, or None between chunks.
        self._chunk_remaining = None
        self._in_trailers = False

    def feed(self, data: bytes):
        if self.complete:
            return
        self._buffer.extend(data)
        if self._body_kind is None:
            self._read_head()
        if self._body_kind is not None:
            self._read_body()

    def finish(self):
        """The connection has closed. Raises HttpError when the response stopped short."""
        if self.complete:
            return
        if self._body_kind == _BY_CLOSE:
            self.complete = True
            return
        if self._body_kind is None:
            raise HttpError("the connection closed before the headers ended")
        raise HttpError(f"the connection closed after {len(self._body)} bytes of the body")

    def response(self) -> HttpResponse:
        if not self.complete:
            raise HttpError("the response is not complete")
        return HttpResponse(self._status, self._reason, self._headers, bytes(self._body))

    def _read_head(self):
        end = self._buffer.find(b"\r\n\r\n")
        if end < 0:
            if len(self._buffer) > MAX_HEADER_BYTES:
                raise HttpError(f"the headers run past {MAX_HEADER_BYTES} bytes")
            return
        head = bytes(self._buffer[:end]).decode()
        self._buffer = self._buffer[end + 4 :]
        lines = head.split("\r\n")
        self._parse_status_line(lines[0])
        for line in lines[1:]:
            name, colon, value = line.partition(":")
            if not colon:
                raise HttpError(f"a header line has no colon: {line[:40]!r}")
            name = name.strip().lower()
            value = value.strip()
            self._headers[name] = f"{self._headers[name]}, {value}" if name in self._headers else value
        self._choose_body_kind()

    def _parse_status_line(self, line: str):
        parts = line.split(" ", 2)
        if len(parts) < 2 or not parts[0].startswith("HTTP/1."):
            raise HttpError(f"not an HTTP/1 status line: {line[:40]!r}")
        try:
            self._status = int(parts[1])
        except ValueError:
            raise HttpError(f"not an HTTP/1 status line: {line[:40]!r}") from None
        self._reason = parts[2] if len(parts) > 2 else ""

    def _choose_body_kind(self):
        if self.method == "HEAD" or self._status in BODILESS_STATUSES or 100 <= self._status < 200:
            self._body_kind = _NO_BODY
        elif "chunked" in self._headers.get("transfer-encoding", "").lower():
            self._body_kind = _BY_CHUNKS
        elif "content-length" in self._headers:
            try:
                self._content_length = int(self._headers["content-length"])
            except ValueError:
                raise HttpError(f"bad Content-Length: {self._headers['content-length'][:20]!r}") from None
            if self._content_length < 0:
                raise HttpError("negative Content-Length")
            if self._content_length > self.max_body_bytes:
                raise HttpError(f"the body is {self._content_length} bytes, over {self.max_body_bytes}")
            self._body_kind = _BY_LENGTH
        else:
            self._body_kind = _BY_CLOSE

    def _read_body(self):
        kind = self._body_kind
        if kind == _NO_BODY:
            self.complete = True
        elif kind == _BY_LENGTH:
            self._take_body(self._buffer[: self._content_length - len(self._body)])
            self._buffer = bytearray()
            if len(self._body) == self._content_length:
                self.complete = True
        elif kind == _BY_CLOSE:
            self._take_body(self._buffer)
            self._buffer = bytearray()
        else:
            self._read_chunks()

    def _take_body(self, data):
        if len(self._body) + len(data) > self.max_body_bytes:
            raise HttpError(f"the body runs past {self.max_body_bytes} bytes")
        self._body.extend(data)

    def _read_chunks(self):
        while not self.complete:
            if self._in_trailers:
                end = self._buffer.find(b"\r\n")
                if end < 0:
                    return
                line = self._buffer[:end]
                self._buffer = self._buffer[end + 2 :]
                if not line:
                    self.complete = True
                continue
            if self._chunk_remaining is None:
                end = self._buffer.find(b"\r\n")
                if end < 0:
                    if len(self._buffer) > 64:
                        raise HttpError("a chunk size line runs too long")
                    return
                size_text = bytes(self._buffer[:end]).decode().split(";", 1)[0].strip()
                self._buffer = self._buffer[end + 2 :]
                try:
                    size = int(size_text, 16)
                except ValueError:
                    raise HttpError(f"bad chunk size: {size_text[:20]!r}") from None
                if size == 0:
                    self._in_trailers = True
                    continue
                if len(self._body) + size > self.max_body_bytes:
                    raise HttpError(f"the body runs past {self.max_body_bytes} bytes")
                self._chunk_remaining = size
            # The chunk's data, then its CRLF.
            needed = self._chunk_remaining + 2
            if len(self._buffer) < needed:
                return
            self._take_body(self._buffer[: self._chunk_remaining])
            if self._buffer[self._chunk_remaining : needed] != b"\r\n":
                raise HttpError("a chunk does not end in CRLF")
            self._buffer = self._buffer[needed:]
            self._chunk_remaining = None


def http_request(
    method: str,
    url: str,
    tls_context=None,
    max_body_bytes: int = MAX_BODY_BYTES,
    addresses: "AddressCache | None" = None,
    connect: "Callable[..., Generator[None, None, ByteConnection]]" = open_connection,
    timeout_ms: int = RESPONSE_TIMEOUT_MS,
) -> "Generator[None, None, HttpResponse]":
    """Send one request and return the response, stepping as `miasma.connection` describes. An https URL connects
    with `tls_context`, or with `miasma.trust.web_tls_context()` when it is None. Waits up to `timeout_ms` for the whole
    response after sending, and always closes the connection. While bytes keep arriving it does not yield, so it feeds
    the watchdog itself. Raises ValueError for a bad URL or a certificate that
    fails verification, and OSError, HttpError included, for a failed connection or response."""
    scheme, host, port, target = parse_url(url)
    context = None
    if scheme == "https":
        context = web_tls_context() if tls_context is None else tls_context
    connection = yield from connect(host, port, context, addresses)
    try:
        yield from send_all(connection, build_request(method, host, port, target, scheme))
        reader = ResponseReader(method, max_body_bytes)
        waiting_since_ms = time.ticks_ms()
        while not reader.complete:
            chunk = connection.read_some()
            if chunk is None:
                if time.ticks_diff(time.ticks_ms(), waiting_since_ms) >= timeout_ms:
                    raise NetworkError(f"timed out waiting for {host} to answer")
                yield
                continue
            if not chunk:
                reader.finish()
                break
            reader.feed(chunk)
            feed_watchdog()
        return reader.response()
    finally:
        connection.close()


def get_if_changed(
    url: str,
    etag: "str | None",
    max_body_bytes: int = MAX_BODY_BYTES,
    request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
) -> "Generator[None, None, HttpResponse | None]":
    """GET `url` and return the response, unless `etag` is not None and a HEAD finds the same ETag, when it returns
    None. The config file and the trust bundle both check this way: a HEAD costs a few hundred bytes, and only a new
    ETag brings the whole file. Raises HttpError, naming the status, for one other than 200, NotFoundError if that is a
    404, and whatever `request` raises."""
    if etag is not None:
        head = yield from request("HEAD", url)
        _refuse_status("HEAD", url, head.status)
        if head.header("etag") == etag:
            return None
    response = yield from request("GET", url, max_body_bytes=max_body_bytes)
    _refuse_status("GET", url, response.status)
    return response
