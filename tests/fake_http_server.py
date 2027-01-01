"""A scripted stand-in for `miasma.http_client.http_request()`: each request gets the next scripted answer.

`FakeHttpServer(("GET", response), ("HEAD", error), ...)` answers requests in order. Each answer is an HttpResponse
or an exception to raise. A request takes `steps_per_request` steps before it answers, as a real one yields while it
waits for the network, and the server records each request as (method, url, max_body_bytes). `tls_contexts` and
`timeouts_ms` hold what else each request came with, None for what it left out.
"""

from miasma.http_client import HttpResponse


class FakeHttpServer:
    def __init__(self, *script, steps_per_request: int = 1):
        self.script = list(script)
        self.requests = []
        self.tls_contexts = []
        self.timeouts_ms: "list[int | None]" = []
        self.steps_per_request = steps_per_request
        self.abandoned = 0

    def answer(self, *script):
        """Queue more answers."""
        self.script.extend(script)

    def __call__(
        self, method: str, url: str, tls_context=None, max_body_bytes: int = 0, timeout_ms: "int | None" = None
    ):
        self.requests.append((method, url, max_body_bytes))
        self.tls_contexts.append(tls_context)
        self.timeouts_ms.append(timeout_ms)
        if not self.script:
            raise AssertionError(f"no scripted answer for {method} {url}")
        expected_method, outcome = self.script.pop(0)
        assert method == expected_method, (method, expected_method)
        try:
            for _ in range(self.steps_per_request):
                yield
        except GeneratorExit:
            self.abandoned += 1
            raise
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def response(status: int = 200, etag: "str | None" = '"one"', body: "str | bytes" = b"") -> HttpResponse:
    """An HttpResponse with an ETag header unless `etag` is None."""
    headers = {} if etag is None else {"etag": etag}
    return HttpResponse(status, "", headers, body.encode() if isinstance(body, str) else body)
