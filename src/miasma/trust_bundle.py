"""The root certificates that a browser trusts, fetched at run time and added to the built-in ones.

syn asked on 2026-12-18 that anything a browser trusts should work without a code change: a config file that names a
new broker, a CA file on another site, or a broker whose certificate a public authority issued. The built-in anchors in
`miasma.trust` cover only the update bucket's authorities and the CA file of the broker of 2026-12-18. So once the clock is
set, the network service fetches TRUST_BUNDLE_URL, curl's extract of the root certificates that Mozilla trusts for
websites, over HTTPS that the built-in anchors verify: curl.se's certificate chains to ISRG Root X1. It builds a new
context from the built-in anchors, adds the bundle's certificates CERTIFICATES_PER_STEP at a time, one batch a step, so
that no step holds the loop for long, and then makes it the web context. On the Presto on 2026-12-18 a batch of 8 took
up to 92 ms, all 113 took about 1 s, and the context kept about 248 KB of heap. Every later HTTPS request, and every broker
without a CA of its own, uses it.

The bundle only adds trust. The built-in anchors come first in every context, so the bucket stays reachable whatever the
bundle holds, and a bundle that fails to download or parse leaves the built-in context in use. A certificate that
mbedtls cannot parse is skipped and counted, rather than losing the rest. A daily HEAD compares the ETag, and only a
new one brings the file again, as for the config file.

The bundle never enters the repository. Mozilla's store and curl's extract of it are under the MPL, and the repository
is MIT alone, as AGENTS.md says, so Miasma downloads it at run time, as a browser keeps its own store current. On
2026-12-18 the file held 113 certificates in 189,475 bytes.
"""

import time

from micropython import const

from miasma.console import log
from miasma.http_client import get_if_changed, http_request
from miasma.trust import TRUST_ANCHOR_FINGERPRINTS, WEB_TRUST_ANCHORS_PEM, tls_context, use_web_context

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Any, Callable, Protocol

    from miasma.http_client import HttpResponse

    class TrustContext(Protocol):
        """What the bundle needs of a TLS context: an SSLContext, or a stand-in in the tests. For the type checker
        only."""

        def load_verify_locations(self, __certificates: "str | bytes") -> None: ...


TRUST_BUNDLE_URL = "https://curl.se/ca/cacert.pem"
MAX_BUNDLE_BYTES = const(262_144)
CERTIFICATES_PER_STEP = const(8)
CHECK_INTERVAL_MS = const(86_400_000)
RETRY_DELAYS_MS = (60_000, 300_000, 1_800_000, 3_600_000)
BUILT_IN_COUNT = len(TRUST_ANCHOR_FINGERPRINTS)

BEGIN = b"-----BEGIN CERTIFICATE-----"
END = b"-----END CERTIFICATE-----"


def certificate_batches(text: bytes, batch_size: int) -> "Generator[list[bytes], None, None]":
    """Each run of up to `batch_size` PEM certificates in `text`, each from its BEGIN line to its END line and a
    newline, without the titles and comments between them. It finds them as they are asked for, because splitting
    the whole of curl's bundle at once took 300 ms on the Presto on 2026-12-18."""
    batch = []
    start = text.find(BEGIN)
    while start >= 0:
        end = text.find(END, start)
        if end < 0:
            break
        end += len(END)
        batch.append(text[start:end] + b"\n")
        if len(batch) == batch_size:
            yield batch
            batch = []
        start = text.find(BEGIN, end)
    if batch:
        yield batch


def pem_certificates(text: bytes) -> "list[bytes]":
    """Every PEM certificate in `text`, as `certificate_batches()` finds them."""
    return [certificate for batch in certificate_batches(text, 16) for certificate in batch]


class TrustBundle:
    """The bundle's state: its ETag, how many certificates it added and skipped, when it loaded, and when the next
    check is due. `refresh_steps()` is the check itself, stepped. The network service runs it when `due()`, and calls
    `check_succeeded()` or `check_failed()` after."""

    def __init__(
        self,
        url: str = TRUST_BUNDLE_URL,
        report: "Callable[[str], object]" = log,
        make_context: "Callable[[str], TrustContext]" = tls_context,
        install: "Callable[[Any], object]" = use_web_context,
    ):
        self.url = url
        self.report = report
        self.make_context = make_context
        self.install = install
        self.etag: "str | None" = None
        self.certificate_count = 0
        self.skipped_count = 0
        self.loaded_ms = None
        self.checks = 0
        self.failures = 0
        self.last_problem = ""
        self._failures_in_a_row = 0
        self._next_check_ms = None

    def due(self) -> bool:
        return self._next_check_ms is None or time.ticks_diff(time.ticks_ms(), self._next_check_ms) >= 0

    def check_succeeded(self):
        self.checks += 1
        self._failures_in_a_row = 0
        self.last_problem = ""
        self._next_check_ms = time.ticks_add(time.ticks_ms(), CHECK_INTERVAL_MS)

    def check_failed(self, problem: str) -> int:
        """Count a failed check, and return how long until the next, in milliseconds."""
        self.failures += 1
        self.last_problem = problem
        delay_ms = RETRY_DELAYS_MS[min(self._failures_in_a_row, len(RETRY_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._next_check_ms = time.ticks_add(time.ticks_ms(), delay_ms)
        return delay_ms

    def refresh_steps(
        self, request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request
    ) -> "Generator[None, None, int | None]":
        """Fetch the bundle if its ETag changed, load it beside the built-in anchors one batch a step, and put the new
        context in use. Returns how many certificates it loaded, or None when the bundle had not changed. Raises
        ValueError for a file with no certificate that parses, and whatever `get_if_changed()` raises. A failure
        leaves the context in use as it was."""
        response = yield from get_if_changed(self.url, self.etag, MAX_BUNDLE_BYTES, request)
        if response is None:
            return None
        etag = response.header("etag")
        body = response.body
        response = None
        yield
        context = self.make_context(WEB_TRUST_ANCHORS_PEM)
        loaded = 0
        skipped = 0
        for batch in certificate_batches(body, CERTIFICATES_PER_STEP):
            yield
            try:
                context.load_verify_locations(b"".join(batch))
                loaded += len(batch)
            except (OSError, ValueError):
                # One certificate that does not parse fails the whole batch, so load the batch's one at a time. Those
                # that parsed before the bad one may now be in the context twice, which changes nothing.
                for certificate in batch:
                    try:
                        context.load_verify_locations(certificate)
                        loaded += 1
                    except (OSError, ValueError):
                        skipped += 1
        body = None
        if not loaded and not skipped:
            raise ValueError(f"{self.url} holds no certificates")
        if not loaded:
            raise ValueError(f"none of the {skipped} certificates in {self.url} parsed")
        self.install(context)
        self.etag = etag
        self.certificate_count = loaded
        self.skipped_count = skipped
        self.loaded_ms = time.ticks_ms()
        skipped_text = f", and skipped {skipped} that did not parse" if skipped else ""
        self.report(
            f"trust: loaded {loaded} root certificates from {self.url} beside the {BUILT_IN_COUNT} built in, ETag"
            f" {etag}{skipped_text}"
        )
        return loaded
