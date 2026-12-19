"""Tests for miasma.mqtt_link: the MQTT session's life, from the broker's CA to TLS, plaintext, and reconnecting."""

import json

from fake_clock import advance
from fake_connection import FakeConnection, FakeConnector
from fake_http_server import FakeHttpServer, response
from sample_config import PUBLISHED, PUBLISHED_WITH_AUTH

from miasma.connection import NetworkError, run_steps
from miasma.mqtt import KEEPALIVE_S, connect_packet, publish_packet, subscribe_packet
from miasma.mqtt_link import RECONNECT_DELAYS_MS, TLS_RETRY_INTERVAL_MS, MqttLink
from miasma.remote_config import DEFAULT_MQTT_SETTINGS, parse_config

# CONNACK accepting the session, then SUBACK granting the subscription to the commands topic at QoS 0.
ACCEPTED = b"\x20\x02\x00\x00" + b"\x90\x03\x00\x01\x00"
CA_PEM = b"-----BEGIN CERTIFICATE-----\nbW9zcXVpdHRv\n-----END CERTIFICATE-----\n"
WEB_CONTEXT = "the web context"
CREDENTIALS = ("mog", "tuna and biscuits")


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)

    def containing(self, text: str) -> "list[str]":
        return [line for line in self.lines if text in line]


class Contexts:
    """Stands in for miasma.trust.tls_context(), recording each set of certificates."""

    def __init__(self):
        self.certificates = []
        self.refuse = False

    def __call__(self, certificates_pem):
        if self.refuse:
            raise ValueError("the certificates do not parse")
        self.certificates.append(certificates_pem)
        return ("context for", certificates_pem)


def settings(**changes):
    document = json.loads(PUBLISHED)
    document["mqtt"].update(changes)
    return parse_config(json.dumps(document)).mqtt


def accepting() -> FakeConnection:
    return FakeConnection([ACCEPTED], closes_after=False)


def settings_with_auth(**port_changes):
    document = json.loads(PUBLISHED_WITH_AUTH)
    document["mqtt"]["ports"]["tcp"].update(port_changes)
    return parse_config(json.dumps(document)).mqtt


def link_with(
    server: FakeHttpServer,
    connector: FakeConnector,
    contexts: "Contexts | None" = None,
    credentials: "tuple[str, str] | None" = None,
):
    messages = Messages()
    link = MqttLink(
        "miasma-test",
        credentials=credentials,
        report=messages,
        request=server,
        connect=connector,
        make_tls_context=Contexts() if contexts is None else contexts,
        web_context=lambda: WEB_CONTEXT,
    )
    return link, messages


def next_operation(link: MqttLink):
    operation = link.next_operation()
    assert operation is not None, "no operation is due"
    return operation


def session_connection(link: MqttLink) -> FakeConnection:
    """The fake connection under the link's session."""
    session = link.session
    assert session is not None, "the link has no session"
    connection = session.connection
    assert isinstance(connection, FakeConnection)
    return connection


def run_next(link: MqttLink):
    """Run the next operation to its end, as the network service would over many ticks, and report its outcome."""
    name, steps, finished, failed = next_operation(link)
    try:
        result = run_steps(steps, limit=1_000)
    except (OSError, ValueError) as error:
        failed(f"{type(error).__name__}: {error}")
        return name
    finished(result)
    return name


def test_until_a_config_file_loads_the_link_uses_test_mosquitto_org():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connection = accepting()
    link, messages = link_with(server, FakeConnector(connection), credentials=CREDENTIALS)
    assert link.settings == DEFAULT_MQTT_SETTINGS
    assert not link.from_config
    assert run_next(link) == "MQTT CA fetch"
    assert server.requests[0][:2] == ("GET", "https://test.mosquitto.org/ssl/mosquitto.org.crt")
    assert run_next(link) == "MQTT connect over TLS"
    assert len(messages.containing("mqtt: connected to test.mosquitto.org:8883 over TLS")) == 1, messages.lines
    # The built-in broker takes anyone, so the user name and password in secrets.py never go to it.
    assert bytes(connection.sent).startswith(connect_packet("miasma-test", KEEPALIVE_S))
    link.apply_settings(DEFAULT_MQTT_SETTINGS)
    assert link.from_config, "a config file that names the same broker still counts as loaded"


def test_a_broker_that_wants_credentials_gets_them_over_tls():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connection = accepting()
    connector = FakeConnector(connection)
    link, messages = link_with(server, connector, credentials=CREDENTIALS)
    link.apply_settings(settings_with_auth())
    assert run_next(link) == "MQTT CA fetch"
    assert server.requests[0][:2] == ("GET", "https://assets.emqx.com/data/emqxsl-ca.crt")
    assert run_next(link) == "MQTT connect over TLS"
    assert connector.requests == [("i38ea2a1.aka.eu-central-1.emqxsl.com", 8883, ("context for", CA_PEM))]
    assert bytes(connection.sent).startswith(connect_packet("miasma-test", KEEPALIVE_S, CREDENTIALS))
    assert link.transport == "TLS"
    for line in messages.lines:
        assert CREDENTIALS[0] not in line and CREDENTIALS[1] not in line, line


def test_a_session_that_sent_credentials_counts_as_authenticated_until_it_ends():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    link, _ = link_with(server, FakeConnector(accepting()), credentials=CREDENTIALS)
    link.apply_settings(settings_with_auth())
    assert link.authenticated is False
    run_next(link)
    run_next(link)
    assert link.session is not None and link.authenticated is True
    link.drop("the test ends the session")
    assert link.authenticated is False


def test_a_session_on_a_broker_that_wants_no_credentials_is_not_authenticated():
    # The built-in broker takes anyone, so the credentials in secrets.py never go to it.
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    link, _ = link_with(server, FakeConnector(accepting()), credentials=CREDENTIALS)
    run_next(link)
    run_next(link)
    assert link.session is not None and link.transport == "TLS"
    assert link.authenticated is False


def test_a_broker_that_wants_credentials_stays_down_without_them():
    link, messages = link_with(FakeHttpServer(), FakeConnector())
    link.apply_settings(settings_with_auth())
    assert link.next_operation() is None
    assert link.next_operation() is None
    assert len(messages.containing("secrets.py has no MQTT_USERNAME and MQTT_PASSWORD")) == 1, messages.lines
    assert "no MQTT credentials" in link.status_text(), link.status_text()


def test_without_a_plaintext_port_a_failed_tls_connection_waits_for_the_next_round():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connector = FakeConnector(FakeConnection([], closes_after=True))
    link, messages = link_with(server, connector, credentials=CREDENTIALS)
    link.apply_settings(settings_with_auth())
    run_next(link)
    assert run_next(link) == "MQTT connect over TLS"
    assert link.session is None
    assert not messages.containing("trying without TLS"), messages.lines
    assert len(messages.containing(f"next try in {RECONNECT_DELAYS_MS[0] // 1000} s")) == 1, messages.lines
    assert link.next_operation() is None
    advance(RECONNECT_DELAYS_MS[0])
    connector.connections.append(accepting())
    assert run_next(link) == "MQTT connect over TLS", "the CA is kept, so the round starts with TLS"
    assert link.transport == "TLS"


def test_without_a_plaintext_port_a_ca_that_cannot_be_fetched_waits_for_the_next_round():
    server = FakeHttpServer(("GET", NetworkError("timed out connecting")))
    link, messages = link_with(server, FakeConnector(), credentials=CREDENTIALS)
    link.apply_settings(settings_with_auth())
    assert run_next(link) == "MQTT CA fetch"
    assert len(messages.containing("could not fetch the broker's CA")) == 1, messages.lines
    assert link.next_operation() is None
    advance(RECONNECT_DELAYS_MS[0])
    assert next_operation(link)[0] == "MQTT CA fetch"


def test_a_broker_without_a_tls_port_is_reached_without_tls_and_never_asked_for_it():
    connector = FakeConnector(accepting())
    link, _ = link_with(FakeHttpServer(), connector)
    link.apply_settings(settings(ports={"tcp": {"plaintext": 1883, "tls": None}}))
    assert run_next(link) == "MQTT connect without TLS"
    assert connector.requests == [("test.mosquitto.org", 1883, None)]
    advance(TLS_RETRY_INTERVAL_MS)
    assert link.next_operation() is None
    assert link.session is not None


def test_the_broker_ca_is_fetched_then_tls_connects_with_it():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connection = accepting()
    connector = FakeConnector(connection)
    contexts = Contexts()
    link, messages = link_with(server, connector, contexts)
    link.apply_settings(settings())
    assert run_next(link) == "MQTT CA fetch"
    assert server.requests[0][:2] == ("GET", "https://test.mosquitto.org/ssl/mosquitto.org.crt")
    assert run_next(link) == "MQTT connect over TLS"
    assert connector.requests == [("test.mosquitto.org", 8883, ("context for", CA_PEM))]
    assert link.transport == "TLS"
    assert link.session is not None
    assert link.next_operation() is None
    assert len(messages.containing("mqtt: connected to test.mosquitto.org:8883 over TLS")) == 1, messages.lines


def test_a_broker_without_a_ca_url_is_verified_against_the_web_roots():
    document = json.loads(PUBLISHED)
    del document["mqtt"]["ca"]
    connector = FakeConnector(accepting())
    link, _ = link_with(FakeHttpServer(), connector)
    link.apply_settings(parse_config(json.dumps(document)).mqtt)
    assert run_next(link) == "MQTT connect over TLS"
    assert connector.requests == [("test.mosquitto.org", 8883, WEB_CONTEXT)]


def test_a_failed_tls_connection_falls_back_to_plaintext_at_once():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    refused = FakeConnection([], closes_after=True)
    connector = FakeConnector(refused, accepting())
    link, messages = link_with(server, connector)
    link.apply_settings(settings())
    run_next(link)
    assert run_next(link) == "MQTT connect over TLS"
    assert link.session is None
    assert len(messages.containing("trying without TLS")) == 1, messages.lines
    assert run_next(link) == "MQTT connect without TLS"
    assert connector.requests[-1] == ("test.mosquitto.org", 1883, None)
    assert link.transport == "plaintext"


def test_a_ca_that_cannot_be_fetched_or_parsed_means_plaintext():
    for outcome, refuse in ((NetworkError("timed out connecting"), False), (response(body=b"not a certificate"), True)):
        server = FakeHttpServer(("GET", outcome))
        contexts = Contexts()
        contexts.refuse = refuse
        connector = FakeConnector(accepting())
        link, messages = link_with(server, connector, contexts)
        link.apply_settings(settings())
        assert run_next(link) == "MQTT CA fetch"
        assert len(messages.containing("could not fetch the broker's CA")) == 1, messages.lines
        assert run_next(link) == "MQTT connect without TLS"
        assert link.transport == "plaintext"


def test_when_both_fail_the_next_round_waits_and_starts_with_tls_again():
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connector = FakeConnector(FakeConnection([], closes_after=True), FakeConnection([], closes_after=True), accepting())
    link, messages = link_with(server, connector)
    link.apply_settings(settings())
    run_next(link)
    run_next(link)
    run_next(link)
    assert link.session is None
    assert len(messages.containing(f"next try in {RECONNECT_DELAYS_MS[0] // 1000} s")) == 1, messages.lines
    advance(RECONNECT_DELAYS_MS[0] - 1)
    assert link.next_operation() is None
    advance(1)
    assert run_next(link) == "MQTT connect over TLS", "the CA is kept, so the round starts with TLS"
    assert link.transport == "TLS"


def connected_link(transport: str = "TLS"):
    server = FakeHttpServer(("GET", response(body=CA_PEM)))
    connections = [accepting()] if transport == "TLS" else [FakeConnection([], closes_after=True), accepting()]
    connector = FakeConnector(*connections)
    link, messages = link_with(server, connector)
    link.apply_settings(settings())
    run_next(link)
    run_next(link)
    if transport != "TLS":
        run_next(link)
    assert link.transport == transport
    return link, messages, connector


def test_publish_goes_to_the_session_and_service_sends_it():
    link, _, _ = connected_link()
    connection = session_connection(link)
    connection.sent = bytearray()
    assert link.publish("syn.horse/miasma/out/telemetry", b"{}")
    link.service()
    assert bytes(connection.sent) == publish_packet("syn.horse/miasma/out/telemetry", b"{}")


def test_publish_without_a_session_refuses():
    link, _ = link_with(FakeHttpServer(), FakeConnector())
    assert not link.publish("a/b", b"x")


def test_a_session_that_fails_is_dropped_and_connected_again_after_a_delay():
    link, messages, connector = connected_link()
    session_connection(link).closes_after = True
    link.service()
    assert link.session is None
    assert link.drops == 1
    assert len(messages.containing("mqtt: session with test.mosquitto.org ended")) == 1, messages.lines
    assert link.next_operation() is None
    advance(RECONNECT_DELAYS_MS[0])
    connector.connections.append(accepting())
    assert run_next(link) == "MQTT connect over TLS"


def test_new_settings_drop_the_session_and_connect_to_the_new_broker():
    link, _, connector = connected_link()
    old_connection = session_connection(link)
    link.apply_settings(settings(host="broker.example.org"))
    assert old_connection.closed
    assert link.session is None
    connector.connections.append(accepting())
    server = FakeHttpServer()
    link.request = server
    assert run_next(link) == "MQTT connect over TLS", "the CA URL is the same, so the CA is kept"
    assert connector.requests[-1][:2] == ("broker.example.org", 8883)


def test_the_same_settings_again_change_nothing():
    link, _, _ = connected_link()
    session = link.session
    link.apply_settings(settings())
    assert link.session is session


def test_a_new_ca_url_fetches_the_ca_again():
    link, _, _ = connected_link()
    link.apply_settings(settings(ca="https://example.org/other-ca.crt"))
    name, _, _, _ = next_operation(link)
    assert name == "MQTT CA fetch"


def test_a_plaintext_session_tries_tls_again_after_a_while():
    link, messages, connector = connected_link("plaintext")
    advance(TLS_RETRY_INTERVAL_MS - 1)
    assert link.next_operation() is None
    advance(1)
    connector.connections.append(accepting())
    assert run_next(link) == "MQTT connect over TLS"
    assert link.transport == "TLS"
    assert len(messages.containing("trying TLS again")) == 1, messages.lines


def test_drop_closes_the_session_and_says_why():
    link, messages, _ = connected_link()
    connection = session_connection(link)
    link.drop("the Wi-Fi link is down")
    assert connection.closed
    assert "the Wi-Fi link is down" in messages.lines[-1]


def test_the_status_text_follows_the_session():
    link, _ = link_with(FakeHttpServer(("GET", response(body=CA_PEM))), FakeConnector(accepting()))
    assert link.status_text() == "mqtt connecting to test.mosquitto.org, the built-in broker", link.status_text()
    link.apply_settings(settings())
    run_next(link)
    run_next(link)
    advance(125_000)
    assert link.status_text().startswith("mqtt over TLS to test.mosquitto.org for 2 min"), link.status_text()


def test_each_session_subscribes_to_the_commands_topic_and_hands_on_its_messages():
    link, _, _ = connected_link()
    connection = session_connection(link)
    assert subscribe_packet(1, "syn.horse/miasma/in/commands") in bytes(connection.sent)
    connection.arrive(publish_packet("syn.horse/miasma/in/commands", b'{"action": "restart"}'))
    messages = link.service()
    assert [(message.topic, message.payload) for message in messages] == [
        ("syn.horse/miasma/in/commands", b'{"action": "restart"}')
    ]
