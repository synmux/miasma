"""The MQTT session's life: the broker's CA, TLS first, plaintext when TLS fails and the broker offers it, and
connecting again.

The link starts with `remote_config.DEFAULT_MQTT_SETTINGS`, test.mosquitto.org, which takes anyone, and uses it until
the config file loads. New settings from the config file drop the session, and the link connects with them at once,
keeping the CA unless its URL changed.

syn asked on 2026-12-17 for TLS first and plaintext when TLS fails, because the data is not secret. Each round starts
with TLS when the broker has a TLS port. When the config file gives the broker's own certificate authority as
`mqtt.ca`, the link fetches it over verified HTTPS first and checks that it parses. Without `mqtt.ca`, the broker's
certificate must come from one of the authorities in `miasma.trust`. A TLS connection that fails, or a CA that cannot
be fetched, sends the link straight to the plaintext port, when the broker has one and wants no credentials. When that
fails too, or there is no plaintext to try, the next round waits RECONNECT_DELAYS_MS, each delay longer than the last,
and starts with TLS again. A session that fails later is dropped, and the link connects again after the first delay,
15 s, which lets lwIP free the old connection's memory first. A plaintext session tries TLS again after
TLS_RETRY_INTERVAL_MS, so that one bad moment for TLS does not leave the Presto on plaintext for good.

A broker whose settings have `auth_required` gets the user name and password from secrets.py in its CONNECT, over TLS
and never otherwise, and no other broker ever gets them. Without them in secrets.py, the link stays down and says so
once, rather than connect without them. syn moved to a broker that wants them, and takes TLS alone, on 2026-12-18.

Each session subscribes to the config file's commands topic as it connects, and `service()` hands the messages that
arrive there to the network service, which lets them through only on an `authenticated` session or when the config
file's `allow_commands` is true. Each step that waits is an operation that the network service runs, as
`miasma.network_service` describes. `next_operation()` hands out the next one as (name, steps, finished, failed).
"""

import time

from micropython import const

from miasma.connection import open_connection
from miasma.console import log
from miasma.http_client import http_request
from miasma.mqtt import MqttSession
from miasma.remote_config import DEFAULT_MQTT_SETTINGS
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
    `next_operation()` hands out the next step to connect, and `service()` keeps the session going. `credentials` is
    (user name, password) from secrets.py, or None."""

    def __init__(
        self,
        client_id: str,
        credentials: "tuple[str, str] | None" = None,
        report: "Callable[[str], object]" = log,
        request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
        connect: "Callable[..., Generator[None, None, ByteConnection]]" = open_connection,
        make_tls_context: "Callable[[bytes], object]" = tls_context,
        web_context: "Callable[[], object]" = web_tls_context,
    ):
        self.client_id = client_id
        self._credentials = credentials
        self.report = report
        self.request = request
        self.connect = connect
        self.make_tls_context = make_tls_context
        self.web_context = web_context
        self.settings: MqttSettings = DEFAULT_MQTT_SETTINGS
        # Whether the settings came from the config file, rather than DEFAULT_MQTT_SETTINGS.
        self.from_config = False
        self.session: "MqttSession | None" = None
        # Whether the session in use sent the credentials in secrets.py in its CONNECT, which the broker accepted, as
        # it must have for the session to exist. The network service lets every command through on such a session.
        self.authenticated = False
        self.transport: "str | None" = None
        self.port: "int | None" = None
        self.connects = 0
        self.drops = 0
        self.last_problem = ""
        self.connected_ms = 0
        # When the next attempt may start, as a `time.ticks_ms()` value, or None when one may start now.
        self.next_attempt_ms = None
        self._ca_context = None
        self._skip_tls = False
        self._failures_in_a_row = 0
        self._told_about_credentials = False

    @property
    def has_credentials(self) -> bool:
        return self._credentials is not None

    @property
    def missing_credentials(self) -> bool:
        """Whether the broker wants a user name and password that secrets.py does not hold."""
        return self.settings.auth_required and self._credentials is None

    def apply_settings(self, settings: "MqttSettings"):
        """Use `settings`, from the config file, from now on. New settings drop the session in use, and a new CA URL
        drops the CA."""
        self.from_config = True
        if settings == self.settings:
            return
        previous = self.settings
        self.settings = settings
        if previous.ca_url != settings.ca_url:
            self._ca_context = None
        self._skip_tls = False
        self._failures_in_a_row = 0
        self._told_about_credentials = False
        if self.session is not None:
            self.drop("the config file changed the MQTT settings", reconnect_delay_ms=0)
        self.next_attempt_ms = None

    def next_operation(self) -> "Operation | None":
        """The next step towards a session, as (name, steps, finished, failed), or None when none is due."""
        settings = self.settings
        if self.missing_credentials:
            if not self._told_about_credentials:
                self._told_about_credentials = True
                self.report(
                    f"mqtt: {settings.host} wants a user name and password, and secrets.py has no MQTT_USERNAME and"
                    " MQTT_PASSWORD, so MQTT stays down"
                )
            return None
        if self.session is not None:
            if (
                self.transport != PLAINTEXT
                or settings.tls_port is None
                or time.ticks_diff(time.ticks_ms(), self.connected_ms) < TLS_RETRY_INTERVAL_MS
            ):
                return None
            self.drop("trying TLS again", reconnect_delay_ms=0)
        if self.next_attempt_ms is not None and time.ticks_diff(time.ticks_ms(), self.next_attempt_ms) < 0:
            return None
        if self._skip_tls or settings.tls_port is None:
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
        self.authenticated = False
        self.transport = None
        self.port = None
        self.drops += 1
        self.last_problem = reason
        session.close()
        self.next_attempt_ms = time.ticks_add(time.ticks_ms(), reconnect_delay_ms)
        self.report(
            f"mqtt: session with {self.settings.host} ended: {reason}; connecting again in"
            f" {reconnect_delay_ms // 1000} s"
        )

    def status_text(self) -> str:
        """One phrase for the heartbeat."""
        settings = self.settings
        if self.missing_credentials:
            return f"mqtt down: secrets.py has no MQTT credentials for {settings.host}"
        session = self.session
        if session is not None:
            minutes = time.ticks_diff(time.ticks_ms(), self.connected_ms) // 60_000
            return f"mqtt over {self.transport} to {settings.host} for {minutes} min, {session.published} messages"
        if self.next_attempt_ms is None:
            source = "" if self.from_config else ", the built-in broker"
            return f"mqtt connecting to {settings.host}{source}"
        return f"mqtt down, next try in {self.next_try_in_s()} s ({self.last_problem})"

    def next_try_in_s(self) -> int:
        """Seconds until the next attempt may start, or 0 when one may start now."""
        if self.next_attempt_ms is None:
            return 0
        return max(0, time.ticks_diff(self.next_attempt_ms, time.ticks_ms())) // 1000

    def _plaintext_allowed(self, settings: "MqttSettings") -> bool:
        """Whether the broker can be tried without TLS: it has a plaintext port and wants no credentials, which
        Miasma never sends without TLS."""
        return settings.plaintext_port is not None and not settings.auth_required

    def _fetch_ca_steps(self, url: str) -> "Generator[None, None, object]":
        response = yield from self.request("GET", url, max_body_bytes=MAX_CA_BYTES)
        if response.status != 200:
            raise ValueError(f"GET {url} answered {response.status}")
        # Building a context parses the certificate, so a file that is not one fails here, not at the handshake.
        return self.make_tls_context(response.body)

    def _ca_fetched(self, context: object):
        self._ca_context = context
        self.report(f"mqtt: fetched the broker's CA from {self.settings.ca_url}")

    def _ca_failed(self, problem: str):
        self._tls_round_failed(f"could not fetch the broker's CA: {problem}", problem)

    def _connect_steps(self, settings: "MqttSettings", use_tls: bool) -> "Generator[None, None, object]":
        context = None
        port = settings.plaintext_port
        credentials = None
        if use_tls:
            port = settings.tls_port
            context = self._ca_context if settings.ca_url is not None else self.web_context()
            if settings.auth_required:
                credentials = self._credentials
        connection = yield from self.connect(settings.host, port, context)
        session = MqttSession(connection, self.client_id, credentials=credentials)
        try:
            yield from session.establish_steps([settings.commands_topic])
        except BaseException:
            connection.close()
            raise
        return (session, use_tls, port, credentials is not None)

    def _connected(self, result: object):
        session, use_tls, port, authenticated = result  # pyright: ignore[reportGeneralTypeIssues] - from _connect_steps()
        self.session = session
        self.authenticated = authenticated
        self.transport = TLS if use_tls else PLAINTEXT
        self.port = port
        self.connects += 1
        self._failures_in_a_row = 0
        self._skip_tls = False
        self.next_attempt_ms = None
        self.connected_ms = time.ticks_ms()
        self.report(f"mqtt: connected to {self.settings.host}:{port} {'over TLS' if use_tls else 'without TLS'}")

    def _tls_failed(self, problem: str):
        settings = self.settings
        self._tls_round_failed(f"TLS to {settings.host}:{settings.tls_port} failed: {problem}", problem)

    def _tls_round_failed(self, what: str, problem: str):
        """TLS, or the CA it needs, failed: try plaintext next, if the broker allows it, or wait for the next round."""
        self.last_problem = problem
        if self._plaintext_allowed(self.settings):
            self._skip_tls = True
            self.report(f"mqtt: {what}; trying without TLS")
            return
        delay_ms = self._back_off()
        self.report(f"mqtt: {what}; next try in {delay_ms // 1000} s")

    def _plaintext_failed(self, problem: str):
        self.last_problem = problem
        delay_ms = self._back_off()
        settings = self.settings
        also = " either" if settings.tls_port is not None else ""
        self.report(
            f"mqtt: could not connect to {settings.host}:{settings.plaintext_port} without TLS{also}: {problem}; next"
            f" try in {delay_ms // 1000} s"
        )

    def _back_off(self) -> int:
        """End the round: the next starts with TLS again after the next delay, which this returns."""
        delay_ms = RECONNECT_DELAYS_MS[min(self._failures_in_a_row, len(RECONNECT_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self._skip_tls = False
        self.next_attempt_ms = time.ticks_add(time.ticks_ms(), delay_ms)
        return delay_ms
