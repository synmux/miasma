"""Tests for miasma.trust_bundle: the root certificates that a browser trusts, fetched at run time beside the built-in
ones."""

from assertions import expect_error
from fake_clock import advance
from fake_http_server import FakeHttpServer, response

from miasma.connection import run_steps
from miasma.trust import WEB_TRUST_ANCHORS_PEM, tls_context
from miasma.trust_bundle import (
    CERTIFICATES_PER_STEP,
    CHECK_INTERVAL_MS,
    RETRY_DELAYS_MS,
    TRUST_BUNDLE_URL,
    TrustBundle,
    pem_certificates,
)

BEGIN = b"-----BEGIN CERTIFICATE-----"
END = b"-----END CERTIFICATE-----"


def certificate(name: str) -> bytes:
    return BEGIN + b"\n" + name.encode() + b"\n" + END + b"\n"


def bundle_text(*names: str) -> bytes:
    """A bundle laid out as curl's is: a header, then each certificate under its own title and underline."""
    parts = [b"##\n## Bundle of CA Root Certificates\n##\n\n"]
    for name in names:
        parts.append(name.encode() + b"\n" + b"=" * len(name) + b"\n" + certificate(name) + b"\n")
    return b"".join(parts)


class FakeContext:
    """Stands in for an SSLContext: records each load, and refuses data that holds the word `broken`."""

    def __init__(self, first_load: str):
        self.loads: "list[str | bytes]" = [first_load]

    def load_verify_locations(self, data: "str | bytes"):
        text = data.decode() if isinstance(data, bytes) else data
        if "broken" in text:
            raise ValueError("the certificates do not parse")
        self.loads.append(data)


class Installed:
    def __init__(self):
        self.contexts = []

    def __call__(self, context):
        self.contexts.append(context)


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)


def bundle_with(installed: Installed, messages: Messages) -> TrustBundle:
    return TrustBundle(report=messages, make_context=FakeContext, install=installed)


def run_refresh(bundle: TrustBundle, server: FakeHttpServer):
    return run_steps(bundle.refresh_steps(server), limit=1_000)


def test_pem_certificates_keeps_each_certificate_and_drops_the_text_between():
    blocks = pem_certificates(bundle_text("Alpha Root", "Beta Root"))
    assert blocks == [certificate("Alpha Root"), certificate("Beta Root")], blocks


def test_a_refresh_loads_every_certificate_beside_the_built_in_ones_in_steps():
    names = [f"Root {index}" for index in range(CERTIFICATES_PER_STEP * 2 + 3)]
    installed, messages = Installed(), Messages()
    bundle = bundle_with(installed, messages)
    server = FakeHttpServer(("GET", response(etag='"one"', body=bundle_text(*names))))
    steps = bundle.refresh_steps(server)
    step_count = 0
    try:
        while True:
            next(steps)
            step_count += 1
    except StopIteration as stop:
        assert stop.value == len(names)
    assert server.requests == [("GET", TRUST_BUNDLE_URL, 262_144)], server.requests
    # The request's own step, the built-in context, and one step for each batch of certificates.
    assert step_count >= 3 + 2, step_count
    assert len(installed.contexts) == 1
    context = installed.contexts[0]
    assert context.loads[0] == WEB_TRUST_ANCHORS_PEM, "the built-in anchors come first, so the bundle only adds trust"
    loaded = b"".join(load for load in context.loads[1:] if isinstance(load, bytes))
    for name in names:
        assert certificate(name) in loaded, name
    assert len(context.loads) == 1 + 3, "three batches"
    assert bundle.certificate_count == len(names)
    assert bundle.etag == '"one"'
    assert any(f"loaded {len(names)} root certificates" in line for line in messages.lines), messages.lines


def test_a_later_check_with_the_same_etag_changes_nothing():
    installed, messages = Installed(), Messages()
    bundle = bundle_with(installed, messages)
    run_refresh(bundle, FakeHttpServer(("GET", response(etag='"one"', body=bundle_text("Alpha Root")))))
    server = FakeHttpServer(("HEAD", response(etag='"one"')))
    assert run_refresh(bundle, server) is None
    assert len(installed.contexts) == 1


def test_a_certificate_that_does_not_parse_is_skipped_and_the_rest_still_load():
    installed, messages = Installed(), Messages()
    bundle = bundle_with(installed, messages)
    body = bundle_text("Alpha Root", "broken Root", "Gamma Root")
    assert run_refresh(bundle, FakeHttpServer(("GET", response(body=body)))) == 2
    loaded = b"".join(load for load in installed.contexts[0].loads[1:] if isinstance(load, bytes))
    assert certificate("Alpha Root") in loaded and certificate("Gamma Root") in loaded
    assert b"broken" not in loaded
    assert bundle.skipped_count == 1
    assert any("skipped 1 that did not parse" in line for line in messages.lines), messages.lines


def test_a_file_without_certificates_is_refused_and_installs_nothing():
    installed, messages = Installed(), Messages()
    bundle = bundle_with(installed, messages)
    server = FakeHttpServer(("GET", response(body=b"<html>Sorry</html>")))
    error = expect_error(ValueError, lambda: run_refresh(bundle, server))
    assert "no certificates" in str(error), str(error)
    assert installed.contexts == []
    assert bundle.certificate_count == 0


def test_the_built_in_anchors_load_through_the_real_tls_module_in_batches():
    # The Unix port has the Presto's Mbed TLS, so certificates that load here in batches load there too.
    installed = Installed()
    bundle = TrustBundle(report=Messages(), make_context=tls_context, install=installed)
    body = WEB_TRUST_ANCHORS_PEM.encode()
    count = run_refresh(bundle, FakeHttpServer(("GET", response(body=body))))
    assert count == len(pem_certificates(body)) == 13, count
    assert len(installed.contexts) == 1


def test_a_check_is_due_at_once_then_daily_and_sooner_after_a_failure():
    bundle = bundle_with(Installed(), Messages())
    assert bundle.due()
    bundle.check_succeeded()
    assert not bundle.due()
    advance(CHECK_INTERVAL_MS - 1)
    assert not bundle.due()
    advance(1)
    assert bundle.due()
    delay_ms = bundle.check_failed("timed out")
    assert delay_ms == RETRY_DELAYS_MS[0]
    assert bundle.last_problem == "timed out"
    assert not bundle.due()
    advance(RETRY_DELAYS_MS[0])
    assert bundle.due()
    assert bundle.check_failed("timed out again") == RETRY_DELAYS_MS[1]
