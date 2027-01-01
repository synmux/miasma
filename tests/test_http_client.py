"""Tests for miasma.http_client: HTTP/1.1 HEAD and GET requests, stepped, over a plain or TLS connection."""

from assertions import expect_error
from fake_boot_link import FakeBootLink, while_linked
from fake_clock import advance
from fake_connection import FakeConnection, FakeConnector
from fake_http_server import FakeHttpServer
from fake_http_server import response as scripted_response

from miasma import VERSION
from miasma.connection import NetworkError, run_steps
from miasma.http_client import (
    MAX_HEADER_BYTES,
    RESPONSE_TIMEOUT_MS,
    HttpError,
    NotFoundError,
    ResponseReader,
    build_request,
    get_if_changed,
    http_request,
    parse_url,
)

CONFIG_BODY = b'{"mqtt": {"host": "test.mosquitto.org"}}'
OK_HEADERS = (
    b"HTTP/1.1 200 OK\r\n"
    b"Content-Type: application/json\r\n"
    b"Content-Length: " + str(len(CONFIG_BODY)).encode() + b"\r\n"
    b'ETag: "8ce939a3f9b0b591a8ac893acaaf3c75"\r\n'
    b"Connection: close\r\n"
    b"\r\n"
)


def read_all(method: str, chunks, max_body_bytes: int = 16_384) -> ResponseReader:
    reader = ResponseReader(method, max_body_bytes)
    for chunk in chunks:
        reader.feed(chunk)
        if reader.complete:
            break
    return reader


def test_urls_split_into_scheme_host_port_and_target():
    assert parse_url("https://syn.horse/miasma/config.json") == ("https", "syn.horse", 443, "/miasma/config.json")
    assert parse_url("https://syn.horse") == ("https", "syn.horse", 443, "/")
    assert parse_url("http://example.org:8080/a?b=c") == ("http", "example.org", 8080, "/a?b=c")
    assert parse_url("HTTPS://Test.Mosquitto.org/ssl/mosquitto.org.crt")[:3] == ("https", "test.mosquitto.org", 443)


def test_urls_that_miasma_cannot_fetch_raise_value_error():
    for url in ("ftp://example.org/file", "https:///path", "example.org/path", "https://example.org:port/", ""):
        expect_error(ValueError, lambda url=url: parse_url(url))


def test_a_request_asks_for_a_fresh_copy_and_closes_the_connection_after_the_response():
    request = build_request("HEAD", "syn.horse", 443, "/miasma/config.json")
    assert request == (
        b"HEAD /miasma/config.json HTTP/1.1\r\n"
        b"Host: syn.horse\r\n"
        b"User-Agent: Miasma/" + VERSION.encode() + b"\r\n"
        b"Accept: */*\r\n"
        b"Cache-Control: no-cache\r\n"
        b"Pragma: no-cache\r\n"
        b"Connection: close\r\n"
        b"\r\n"
    ), request


def test_the_host_header_carries_a_port_that_is_not_the_schemes_own():
    assert b"Host: example.org:8443\r\n" in build_request("GET", "example.org", 8443, "/", scheme="https")
    assert b"Host: example.org\r\n" in build_request("GET", "example.org", 80, "/", scheme="http")


def test_a_get_response_with_a_length_completes_when_the_body_has_arrived():
    reader = read_all("GET", [OK_HEADERS, CONFIG_BODY])
    assert reader.complete
    response = reader.response()
    assert response.status == 200
    assert response.body == CONFIG_BODY
    assert response.header("etag") == '"8ce939a3f9b0b591a8ac893acaaf3c75"'
    assert response.header("ETag") == response.header("etag")
    assert response.header("x-missing") is None


def test_a_response_split_into_single_bytes_reads_the_same():
    whole = OK_HEADERS + CONFIG_BODY
    reader = read_all("GET", [whole[index : index + 1] for index in range(len(whole))])
    assert reader.complete
    assert reader.response().body == CONFIG_BODY


def test_a_head_response_has_no_body_whatever_its_length_says():
    reader = read_all("HEAD", [OK_HEADERS])
    assert reader.complete
    response = reader.response()
    assert response.body == b""
    assert response.header("content-length") == str(len(CONFIG_BODY))


def test_not_modified_and_no_content_have_no_body():
    for status_line in (b"HTTP/1.1 304 Not Modified\r\n", b"HTTP/1.1 204 No Content\r\n"):
        reader = read_all("GET", [status_line + b'ETag: "x"\r\n\r\n'])
        assert reader.complete
        assert reader.response().body == b""


def test_a_chunked_body_is_decoded():
    response_bytes = (
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n"
        b"5\r\nhello\r\n"
        b"7;ext=1\r\n, world\r\n"
        b"0\r\nTrailer: yes\r\n\r\n"
    )
    reader = read_all("GET", [response_bytes[index : index + 3] for index in range(0, len(response_bytes), 3)])
    assert reader.complete
    assert reader.response().body == b"hello, world"


def test_a_body_without_length_or_chunks_runs_to_the_end_of_the_connection():
    reader = read_all("GET", [b"HTTP/1.0 200 OK\r\n\r\n", b"part one, ", b"part two"])
    assert not reader.complete
    reader.finish()
    assert reader.complete
    assert reader.response().body == b"part one, part two"


def test_a_body_cut_short_raises_at_the_end_of_the_connection():
    reader = read_all("GET", [OK_HEADERS, CONFIG_BODY[:5]])
    assert not reader.complete
    expect_error(HttpError, reader.finish)
    chunked = read_all("GET", [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhel"])
    expect_error(HttpError, chunked.finish)
    headers_only = read_all("GET", [b"HTTP/1.1 200 OK\r\nContent-"])
    expect_error(HttpError, headers_only.finish)


def test_a_body_over_the_limit_raises():
    expect_error(HttpError, lambda: read_all("GET", [OK_HEADERS, CONFIG_BODY], max_body_bytes=10))
    unbounded = b"HTTP/1.0 200 OK\r\n\r\n"
    expect_error(HttpError, lambda: read_all("GET", [unbounded, b"x" * 11], max_body_bytes=10))
    chunked = b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n20\r\n"
    expect_error(HttpError, lambda: read_all("GET", [chunked], max_body_bytes=10))


def test_headers_over_the_limit_raise():
    endless = b"HTTP/1.1 200 OK\r\nX-Padding: " + b"a" * MAX_HEADER_BYTES
    expect_error(HttpError, lambda: read_all("GET", [endless]))


def test_a_malformed_status_line_or_length_raises():
    expect_error(HttpError, lambda: read_all("GET", [b"SSH-2.0-OpenSSH_9.6\r\n\r\n"]))
    expect_error(HttpError, lambda: read_all("GET", [b"HTTP/1.1 OK\r\n\r\n"]))
    expect_error(HttpError, lambda: read_all("GET", [b"HTTP/1.1 200 OK\r\nContent-Length: lots\r\n\r\n"]))
    expect_error(HttpError, lambda: read_all("GET", [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nzz\r\n"]))


def test_a_request_sends_the_request_and_returns_the_response_then_closes():
    connection = FakeConnection([None, OK_HEADERS[:20], None, OK_HEADERS[20:], CONFIG_BODY], closes_after=False)
    connector = FakeConnector(connection)
    context = object()
    response = run_steps(
        http_request("GET", "https://syn.horse/miasma/config.json", tls_context=context, connect=connector),
        limit=100,
    )
    assert response.status == 200
    assert response.body == CONFIG_BODY
    assert connector.requests == [("syn.horse", 443, context)]
    assert bytes(connection.sent) == build_request("GET", "syn.horse", 443, "/miasma/config.json")
    assert connection.closed


def test_a_plain_http_url_connects_without_tls():
    connection = FakeConnection([b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n"])
    connector = FakeConnector(connection)
    run_steps(http_request("GET", "http://example.org/", tls_context=object(), connect=connector), limit=100)
    assert connector.requests == [("example.org", 80, None)]


def test_a_server_that_never_answers_times_out_and_the_connection_is_closed():
    connection = FakeConnection([], closes_after=False)
    steps = http_request("HEAD", "https://syn.horse/miasma/config.json", connect=FakeConnector(connection))
    for _ in range(5):
        next(steps)
    advance(RESPONSE_TIMEOUT_MS)
    error = expect_error(NetworkError, lambda: next(steps))
    assert "timed out" in str(error), str(error)
    assert connection.closed


class SlowConnection(FakeConnection):
    """A connection whose every read finds more bytes and takes a second, as a large file does on a good link."""

    def read_some(self, size: int = 1024) -> "bytes | None":
        advance(1_000)
        return super().read_some(size)


def test_a_long_download_feeds_the_watchdog_and_may_take_longer_than_other_requests():
    body = bytes(40 * 1024)

    def download(**settings):
        # The pause after the first half comes more than RESPONSE_TIMEOUT_MS after the start, and only a pause can time
        # out.
        header = b"HTTP/1.1 200 OK\r\nContent-Length: 40960\r\n\r\n"
        connection = SlowConnection([header, None, body[: 30 * 1024], None, body[30 * 1024 :], None])
        url = "https://example.org/pack"
        steps = http_request("GET", url, connect=FakeConnector(connection), max_body_bytes=65_536, **settings)
        return run_steps(steps, limit=100)

    link = FakeBootLink()
    assert while_linked(link, lambda: download(timeout_ms=60_000)).body == body
    assert link.feed_count >= 40, link.feed_count
    error = expect_error(NetworkError, download)
    assert "timed out" in str(error), str(error)


def test_an_abandoned_request_closes_its_connection():
    connection = FakeConnection([], closes_after=False)
    steps = http_request("HEAD", "https://syn.horse/miasma/config.json", connect=FakeConnector(connection))
    for _ in range(3):
        next(steps)
    steps.close()
    assert connection.closed


def test_a_failure_while_sending_closes_the_connection():
    connection = FakeConnection([])
    connection.write_error = ValueError("The certificate is not correctly signed by the trusted CA")
    steps = http_request("HEAD", "https://syn.horse/miasma/config.json", connect=FakeConnector(connection))
    expect_error(ValueError, lambda: run_steps(steps, limit=10))
    assert connection.closed


def run_check(server: FakeHttpServer, etag: "str | None"):
    return run_steps(get_if_changed("https://example.org/file", etag, 4_096, server), limit=100)


def test_get_if_changed_gets_the_file_when_no_etag_is_known():
    server = FakeHttpServer(("GET", scripted_response(etag='"one"', body=b"text")))
    result = run_check(server, None)
    assert result is not None and result.body == b"text"
    assert server.requests == [("GET", "https://example.org/file", 4_096)]


def test_get_if_changed_stops_after_a_head_with_the_same_etag():
    server = FakeHttpServer(("HEAD", scripted_response(etag='"one"')))
    assert run_check(server, '"one"') is None
    assert [request[0] for request in server.requests] == ["HEAD"]


def test_get_if_changed_gets_the_file_after_a_head_with_a_new_etag():
    server = FakeHttpServer(
        ("HEAD", scripted_response(etag='"two"')), ("GET", scripted_response(etag='"two"', body=b"new"))
    )
    result = run_check(server, '"one"')
    assert result is not None and result.body == b"new"
    assert [request[0] for request in server.requests] == ["HEAD", "GET"]


def test_get_if_changed_raises_http_error_naming_a_status_other_than_200():
    for script in (("HEAD", scripted_response(status=503)), ("GET", scripted_response(status=404))):
        server = FakeHttpServer(script)
        etag = '"one"' if script[0] == "HEAD" else None
        error = expect_error(HttpError, lambda server=server, etag=etag: run_check(server, etag))
        assert str(script[1].status) in str(error), str(error)
        assert isinstance(error, NotFoundError) == (script[1].status == 404), error
