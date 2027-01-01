"""A small web server on this computer for the tests in host/: it keeps what is PUT, and serves it again."""

import threading
from dataclasses import dataclass
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Request:
    method: str
    path: str
    headers: Message


class FakeWebServer:
    """Serves `files`, by path. `requests` holds every request so far, and `refuse_with`, a status and a body, answers
    all of them from when it is set. `redirects` sends a path to another address. Like Cloudflare, it refuses a client that calls itself Python's urllib."""

    def __init__(self):
        self.files: "dict[str, bytes]" = {}
        self.requests: "list[Request]" = []
        self.refuse_with: "tuple[int, bytes] | None" = None
        self.redirects: "dict[str, str]" = {}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fake.requests.append(Request("GET", self.path, self.headers))
                refusal = self.refusal()
                if refusal is not None:
                    return self.answer(*refusal)
                if self.path in fake.redirects:
                    return self.answer(302, b"", fake.redirects[self.path])
                content = fake.files.get(self.path)
                return self.answer(404, b"<Code>NoSuchKey</Code>") if content is None else self.answer(200, content)

            def do_PUT(self):
                content = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(Request("PUT", self.path, self.headers))
                refusal = self.refusal()
                if refusal is not None:
                    return self.answer(*refusal)
                fake.files[self.path] = content
                return self.answer(200, b"")

            def refusal(self) -> "tuple[int, bytes] | None":
                if self.headers.get("User-Agent", "").startswith("Python-urllib"):
                    return 403, b"error code: 1010"
                return fake.refuse_with

            def answer(self, status: int, content: bytes, location: str = ""):
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, format, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)  # DevSkim: ignore DS162092
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"  # DevSkim: ignore DS162092
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def close(self):
        """Stop answering. Calling it twice does no harm."""
        if self._thread.is_alive():
            self._server.shutdown()
            self._thread.join()
            self._server.server_close()
