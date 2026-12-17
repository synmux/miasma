"""The MQTT session's life: the broker's CA, TLS first, plaintext when TLS fails, and connecting again.

syn asked on 2026-12-17 for TLS first and plaintext when TLS fails, because the data is not secret. Each round starts
with TLS. When the config file gives the broker's own certificate authority as `mqtt.ca`, the link fetches it over
verified HTTPS first and checks that it parses. Without `mqtt.ca`, the broker's certificate must come from one of the
authorities in `miasma.trust`. A TLS connection that fails, or a CA that cannot be fetched, sends the link straight to
the plaintext port. When that fails too, the next round waits RECONNECT_DELAYS_MS, each delay longer than the last,
and starts with TLS again. A session that fails later is dropped, and the link connects again after the first delay,
15 s, which lets lwIP free the old connection's memory first.

A plaintext session tries TLS again after TLS_RETRY_INTERVAL_MS, so that one bad moment for TLS does not leave the
Presto on plaintext for good. New settings from the config file drop the session, and the link connects with them at
once, keeping the CA unless its URL changed.

Each session subscribes to the config file's commands topic as it connects, and `service()` hands the messages that
arrive there to the network service. Each step that waits is an operation that the network service runs, as `miasma.network_service` describes.
`next_operation()` hands out the next one as (name, steps, finished, failed).
"""

import time

from micropython import const

from miasma.connection import open_connection
from miasma.console import log
from miasma.http_client import http_request
from miasma.mqtt import MqttSession
from miasma.trust import tls_context, web_tls_context

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable

    from miasma.connection import ByteConnection
    from miasma.http_client import HttpResponse
    from miasma.mqtt import InboundMessage
    from miasma.remote_config import MqttSettings

    Operation = tuple[str, Generator[None, None, object], Callable[[object], object], Callable[[str], object]]

# The first delay outlasts MicroPython's abort of a TCP connection that has not finished closing, 10 s after close().
# Until then a stalled connection's unsent data can fill most of lwIP's 8000 bytes of packet memory, which TCP_SND_BUF,
# 6400 bytes, allows, and every new socket fails with ENOMEM, as on the Presto on 2026-12-17.
RECONNECT_DELAYS_MS = (15_000, 30_000, 60_000, 300_000)
TLS_RETRY_INTERVAL_MS = const(3_600_000)
MAX_CA_BYTES = const(8_192)

CA_FETCH = "MQTT CA fetch"
CONNECT_OVER_TLS = "MQTT connect over TLS"
CONNECT_WITHOUT_TLS = "MQTT connect without TLS"

TLS = "TLS"
PLAINTEXT = "plaintext"


class MqttLink:
    """The broker's settings, its CA, and the session in use. `apply_settings()` takes settings from the config file,
    `next_operation()` hands out the next step to connect, and `service()` keeps the session going."""

    def __init__(
        self,
        client_id: str,
        report: "Callable[[str], object]" = log,
        request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
        connect: "Callable[..., Generator[None, None, ByteConnection]]" = open_connection,
        make_tls_context: "Callable[[bytes], object]" = tls_context,
        web_context: "Callable[[], object]" = web_tls_context,
    ):
        self.client_id = client_id
        self.report = report
        self.request = request
        self.connect = connect
        self.make_tls_context = make_tls_context
        self.web_context = web_context
        self.settings: "MqttSettings | None" = None
        self.session: "MqttSession | None" = None
        self.transport: "str | None" = None
        self.connects = 0
        self.drops = 0
        self.last_problem = ""
        self._ca_context = None
        self._skip_tls = False
        self._failures_in_a_row = 0
        self._next_attempt_ms = None
        self._connected_ms = 0

    def apply_settings(self, settings: "MqttSettings"):
        """Use `settings` from now on. New settings drop the session in use, and a new CA URL drops the CA."""
        if settings == self.settings:
            return
        previous = self.settings
        self.settings = settings
        if previous is None or previous.ca_url != settings.ca_url:
            self._ca_context = None
        self._skip_tls = False
        self._failures_in_a_row = 0
        if self.session is not None:
            self.drop("the config file changed the MQTT settings", reconnect_delay_ms=0)
        self._next_attempt_ms = None

    def next_operation(self) -> "Operation | None":
        """The next step towards a session, as (name, steps, finished, failed), or None when none is due."""
        settings = self.settings
        if settings is None:
            return None
        if self.session is not None:
            if (
                self.transport != PLAINTEXT
                or time.ticks_diff(time.ticks_ms(), self._connected_ms) < TLS_RETRY_INTERVAL_MS
            ):
                return None
            self.drop("trying TLS again", reconnect_delay_ms=0)
        if self._next_attempt_ms is not None and time.ticks_diff(time.ticks_ms(), self._next_attempt_ms) < 0:
            return None
        if self._skip_tls:
            return (CONNECT_WITHOUT_TLS, self._connect_steps(settings, False), self._connected, self._plaintext_failed)
        if settings.ca_url is not None and self._ca_context is None:
            return (CA_FETCH, self._fetch_ca_steps(settings.ca_url), self._ca_fetched, self._ca_failed)
        return (CONNECT_OVER_TLS, self._connect_steps(settings, True), self._connected, self._tls_failed)

    def publish(self, topic: str, payload: bytes) -> bool:
        """Queue a message on the session, and return True, or False without a session or room in its buffer."""
        if self.session is None:
            return False
        return self.session.publish(topic, payload)

    def service(self) -> "list[InboundMessage]":
        """Keep the session going, and return the messages that arrived on the commands topic. A session that fails is
        dropped."""
        session = self.session
        if session is None:
            return []
        try:
            return session.service()
        except (OSError, ValueError) as error:
            self.drop(f"{type(error).__name__}: {error}")
            return []

    def drop(self, reason: str, reconnect_delay_ms: int = RECONNECT_DELAYS_MS[0]):
        """Close the session in use, if any, and connect again after `reconnect_delay_ms`."""
        session = self.session
        if session is None:
            return
        self.session = None
        self.transport = None
        self.drops += 1
        self.last_problem = reason
        session.close()
        self._next_attempt_ms = time.ticks_add(time.ticks_ms(), reconnect_delay_ms)
        host = "the broker" if self.settings is None else self.settings.host
        self.report(f"mqtt: session with {host} ended: {reason}; connecting again in {reconnect_delay_ms // 1000} s")

    def status_text(self) -> str:
        """One phrase for the heartbeat."""
        settings = self.settings
        if settings is None:
            return "mqtt waiting for the config"
        session = self.session
        if session is not None:
            minutes = time.ticks_diff(time.ticks_ms(), self._connected_ms) // 60_000
            return f"mqtt over {self.transport} to {settings.host} for {minutes} min, {session.published} messages"
        if self._next_attempt_ms is None:
            return "mqtt connecting"
        wait_s = max(0, time.ticks_diff(self._next_attempt_ms, time.ticks_ms())) // 1000
        return f"mqtt down, next try in {wait_s} s ({self.last_problem})"

    def _fetch_ca_steps(self, url: str) -> "Generator[None, None, object]":
        response = yield from self.request("GET", url, max_body_bytes=MAX_CA_BYTES)
        if response.status != 200:
            raise ValueError(f"GET {url} answered {response.status}")
        # Building a context parses the certificate, so a file that is not one fails here, not at the handshake.
        return self.make_tls_context(response.body)

    def _ca_fetched(self, context: object):
        self._ca_context = context
        self.report(f"mqtt: fetched the broker's CA from {self.settings.ca_url if self.settings else 'its URL'}")

    def _ca_failed(self, problem: str):
        self._skip_tls = True
        self.last_problem = problem
        self.report(f"mqtt: could not fetch the broker's CA: {problem}; trying without TLS")

    def _connect_steps(self, settings: "MqttSettings", use_tls: bool) -> "Generator[None, None, object]":
        context = None
        port = settings.plaintext_port
        if use_tls:
            port = settings.tls_port
            context = self._ca_context if settings.ca_url is not None else self.web_context()
        connection = yield from self.connect(settings.host, port, context)
        session = MqttSession(connection, self.client_id)
        try:
            yield from session.establish_steps([settings.commands_topic])
        except BaseException:
            connection.close()
            raise
        return (session, use_tls, port)

    def _connected(self, result: object):
        session, use_tls, port = result  # pyright: ignore[reportGeneralTypeIssues] - _connect_steps() returns this tuple
        self.session = session
        self.transport = TLS if use_tls else PLAINTEXT
        self.connects += 1
        self._failures_in_a_row = 0
        self._skip_tls = False
        self._next_attempt_ms = None
        self._connected_ms = time.ticks_ms()
        host = self.settings.host if self.settings else "the broker"
        self.report(f"mqtt: connected to {host}:{port} {'over TLS' if use_tls else 'without TLS'}")

    def _tls_failed(self, problem: str):
        self._skip_tls = True
        self.last_problem = problem
        settings = self.settings
        where = f"{settings.host}:{settings.tls_port}" if settings else "the broker"
        self.report(f"mqtt: TLS to {where} failed: {problem}; trying without TLS")

    def _plaintext_failed(self, problem: str):
        delay_ms = RECONNECT_DELAYS_MS[min(self._failures_in_a_row, len(RECONNECT_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._skip_tls = False
        self.last_problem = problem
        self._next_attempt_ms = time.ticks_add(time.ticks_ms(), delay_ms)
        settings = self.settings
        where = f"{settings.host}:{settings.plaintext_port}" if settings else "the broker"
        self.report(
            f"mqtt: could not connect to {where} without TLS either: {problem}; next try in {delay_ms // 1000} s"
        )
