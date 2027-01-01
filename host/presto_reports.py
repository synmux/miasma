"""Listen for what the Prestos report over MQTT. Runs on the computer under CPython, never on the Presto.

`just release mog` gives a release to Mog's Presto only once the bench one has confirmed it. Every Presto says in its
telemetry which release it runs and how far the boot stage trusts it, as `miasma.release_report` describes. They all
report to one topic, so this takes the word of a single Presto, by its identifier. The name beside it would not do,
because a release from before the Prestos had names sends another one.

The broker, the topic and each Presto's name come from the config file that the Prestos read. Listening takes three kinds of MQTT 3.1.1
packet, so this sends and reads them itself: https://docs.oasis-open.org/mqtt/mqtt/v3.1.1/mqtt-v3.1.1.html
"""

import json
import math
import os
import socket
import ssl
import time
from dataclasses import dataclass

from presto_port import is_identifier

# How often the Prestos report when the config file does not say, as `miasma.network_service` has it.
REPORT_INTERVAL_SECONDS = 30
# The least and the most that the Prestos take from the config file, as `miasma.remote_config` has them.
MIN_REPORT_INTERVAL_SECONDS = 10
MAX_REPORT_INTERVAL_SECONDS = 3_600
# How long to wait for the right report at least. With rare reports the wait outlasts two of them, and a minute more.
REPORT_TIMEOUT_SECONDS = 180.0
SPARE_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 15.0

_CONNECT = 0x10
_CONNACK = 0x20
_PUBLISH = 0x30
_SUBSCRIBE = 0x82
_SUBACK = 0x90
_CLEAN_SESSION_WITH_LOGIN = 0xC2
_SUBSCRIPTION_FAILED = 0x80


class ReportError(Exception):
    """The report that was waited for did not come, or nothing could be asked. Never holds the password."""


class SharedNameError(ReportError):
    """The config file gives two Prestos one name, so the name says nothing about which of them is meant."""


@dataclass(frozen=True)
class Broker:
    """Where the Prestos report, and how often. `ca_url` holds the certificate authority's certificate, if the file names
    one."""

    host: str
    port: int
    topic: str
    ca_url: "str | None"
    report_interval_seconds: int = REPORT_INTERVAL_SECONDS

    @property
    def report_timeout_seconds(self) -> float:
        """How long a Presto that runs the right release may take to say so."""
        return max(REPORT_TIMEOUT_SECONDS, 2 * self.report_interval_seconds + SPARE_SECONDS)


def read_broker(config_text: "str | bytes") -> Broker:
    """Return the broker that the Prestos' config file names, and the topic of their telemetry. Raises ReportError for
    one that asks for no login: anybody could report a release as confirmed there, and it must not get ours."""
    try:
        mqtt = json.loads(config_text)["mqtt"]
        topic = mqtt["topic"]
        broker = Broker(
            host=mqtt["host"],
            port=mqtt["ports"]["tcp"]["tls"],
            topic=f"{topic['toplevel']}/out/{topic['subtopics']['out']['telemetry']}",
            ca_url=mqtt.get("ca"),
            report_interval_seconds=mqtt["telemetry"]["interval_s"] if "telemetry" in mqtt else REPORT_INTERVAL_SECONDS,
        )
        authentication = mqtt.get("auth")
    except (KeyError, TypeError, ValueError) as error:
        raise ReportError(f"the config file names no broker: {type(error).__name__}: {error}") from None
    if not isinstance(broker.host, str) or type(broker.port) is not int:
        raise ReportError("the config file names no broker that takes TLS")
    if type(broker.report_interval_seconds) is not int:
        raise ReportError("the config file does not say how often the Prestos report")
    if not MIN_REPORT_INTERVAL_SECONDS <= broker.report_interval_seconds <= MAX_REPORT_INTERVAL_SECONDS:
        # They keep to the config that they had, which nothing here knows.
        raise ReportError(
            f"the config file has the Prestos report every {broker.report_interval_seconds} s, and they only take "
            f"{MIN_REPORT_INTERVAL_SECONDS} to {MAX_REPORT_INTERVAL_SECONDS}"
        )
    if not isinstance(authentication, dict) or authentication.get("enabled") is not True:
        raise ReportError(f"the broker at {broker.host} asks for no login, so anybody could report there")
    return broker


def device_names(config_text: "str | bytes") -> "dict[str, str]":
    """Return the name that the Prestos' config file gives each identifier. Raises ReportError for a file that cannot
    say, and SharedNameError, which is one, for a file that gives two of them the same name, as the Prestos refuse it
    too."""
    try:
        names = json.loads(config_text).get("devices", {})
    except (AttributeError, ValueError) as error:
        raise ReportError(f"the config file gives no devices: {type(error).__name__}: {error}") from None
    if not isinstance(names, dict) or not all(
        is_identifier(identifier) and isinstance(name, str) for identifier, name in names.items()
    ):
        raise ReportError("the config file's devices must give each Presto's identifier a name")
    for name in names.values():
        sharing = [identifier for identifier, other_name in names.items() if other_name == name]
        if len(sharing) > 1:
            raise SharedNameError(f"the config file's devices calls {' and '.join(sharing)} by one name, {name}")
    return names


def identifier_of(name: str, config_text: "str | bytes") -> str:
    """Return the identifier of the Presto with this name in the config file. Raises ReportError if it has none."""
    for identifier, found in device_names(config_text).items():
        if found == name:
            return identifier
    raise ReportError(
        f"the config file's devices names no Presto {name}, so nothing says whose report to wait for. Add its "
        'identifier, the "id" in its telemetry'
    )


def connect(broker: Broker, ca_pem: "str | None") -> ssl.SSLSocket:
    """Connect to the broker over verified TLS. `ca_pem` is what `ca_url` holds."""
    context = ssl.create_default_context(cadata=ca_pem)
    connection = socket.create_connection((broker.host, broker.port), timeout=CONNECT_TIMEOUT_SECONDS)
    try:
        return context.wrap_socket(connection, server_hostname=broker.host)
    except OSError:
        connection.close()
        raise


def _text(value: str) -> bytes:
    content = value.encode()
    return len(content).to_bytes(2, "big") + content


def _packet(first_byte: int, content: bytes) -> bytes:
    length = len(content)
    digits = bytearray()
    while True:
        length, digit = divmod(length, 128)
        digits.append(digit | (0x80 if length else 0))
        if not length:
            return bytes([first_byte]) + bytes(digits) + content


def _read(connection: socket.socket, count: int, deadline: float) -> bytes:
    content = b""
    while len(content) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        piece = connection.recv(count - len(content))
        if not piece:
            raise ReportError("the broker closed the connection")
        content += piece
    return content


def _read_packet(connection: socket.socket, deadline: float) -> "tuple[int, bytes]":
    first_byte = _read(connection, 1, deadline)[0]
    length = 0
    for place in range(4):
        digit = _read(connection, 1, deadline)[0]
        length |= (digit & 0x7F) << (7 * place)
        if not digit & 0x80:
            break
    return first_byte, _read(connection, length, deadline)


def _report(packet: bytes) -> "dict | None":
    """Return the telemetry document in a PUBLISH packet at QoS 0, or None if it holds no release."""
    topic_length = int.from_bytes(packet[:2], "big")
    try:
        document = json.loads(packet[2 + topic_length :])
    except ValueError:
        return None
    if isinstance(document, dict) and isinstance(document.get("release"), dict):
        return document
    return None


def wait_for_confirmation(
    connection: socket.socket,
    topic: str,
    username: str,
    password: str,
    sequence: int,
    identifier: str,
    timeout_seconds: float = REPORT_TIMEOUT_SECONDS,
) -> None:
    """Return once the Presto with this identifier reports that it runs release `sequence` and that the release is
    confirmed. Raises ReportError with every Presto's last report if it does not in time."""
    deadline = time.monotonic() + timeout_seconds
    # Longer than this listens, so it never has to send a ping.
    keepalive_seconds = math.ceil(timeout_seconds) + SPARE_SECONDS
    last_reports: "dict[str, str]" = {}
    client_id = f"miasma-release-{os.urandom(4).hex()}"
    try:
        connection.sendall(
            _packet(
                _CONNECT,
                _text("MQTT")
                + bytes([4, _CLEAN_SESSION_WITH_LOGIN])
                + keepalive_seconds.to_bytes(2, "big")
                + _text(client_id)
                + _text(username)
                + _text(password),
            )
        )
        kind, content = _read_packet(connection, deadline)
        if kind != _CONNACK or content[1] != 0:
            raise ReportError(f"the broker refused the connection: {content[-1]}")
        connection.sendall(_packet(_SUBSCRIBE, b"\x00\x01" + _text(topic) + b"\x00"))
        while True:
            kind, content = _read_packet(connection, deadline)
            if kind == _SUBACK and content[2] == _SUBSCRIPTION_FAILED:
                raise ReportError(f"the broker refused the subscription to {topic}")
            report = _report(content) if kind & 0xF0 == _PUBLISH else None
            if report is None:
                continue
            release = report["release"]
            wanted = (identifier, sequence, "confirmed")
            if (report.get("id"), release.get("sequence"), release.get("standing")) == wanted:
                return
            last_reports[str(report.get("id"))] = f"{release.get('sequence')}, {release.get('standing')}"
    except TimeoutError:
        seen = "; ".join(f"{device}: {last}" for device, last in last_reports.items()) or "nothing reported"
        raise ReportError(
            f"Presto {identifier} has not reported {sequence} as confirmed within {timeout_seconds:.0f} s: {seen}"
        ) from None
    except OSError as error:
        raise ReportError(f"the connection to the broker failed: {error}") from None
