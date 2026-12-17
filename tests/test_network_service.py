"""Tests for miasma.network_service: Wi-Fi, the config file and MQTT, run in small steps from the loop."""

from fake_clock import advance
from fake_connection import FakeConnection, FakeConnector
from fake_http_server import FakeHttpServer, response
from sample_config import PUBLISHED

from miasma.connection import NetworkError
from miasma.log_relay import LogRelay
from miasma.mqtt import disconnect_packet, publish_packet
from miasma.mqtt_link import MqttLink
from miasma.network_service import LOG_LINES_PER_TICK, OPERATION_TIMEOUT_MS, NetworkService
from miasma.remote_config import CHECK_INTERVAL_MS, CONFIG_URL, RETRY_DELAYS_MS, ConfigPoller
from miasma.telemetry import TELEMETRY_INTERVAL_MS


class StubLink:
    def __init__(self, connected: bool = True):
        self.connected = connected
        self.polls = 0

    def poll(self, now_ms: int):
        self.polls += 1

    def status_text(self) -> str:
        return "wifi up -84 dBm" if self.connected else "wifi down"


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)

    def containing(self, text: str) -> "list[str]":
        return [line for line in self.lines if text in line]


class Clock:
    def __init__(self, ready: bool = True):
        self.ready = ready

    def __call__(self) -> bool:
        return self.ready


def service_with(server: FakeHttpServer, link: "StubLink | None" = None, clock: "Clock | None" = None):
    messages = Messages()
    configs = []
    service = NetworkService(
        StubLink() if link is None else link,
        Clock() if clock is None else clock,
        poller=ConfigPoller(report=messages),
        request=server,
        on_config=configs.append,
        report=messages,
    )
    return service, messages, configs


def tick_times(service: NetworkService, count: int, step_ms: int = 20):
    for _ in range(count):
        service.tick()
        advance(step_ms)


def test_nothing_goes_out_while_the_wifi_link_is_down():
    server = FakeHttpServer()
    link = StubLink(connected=False)
    service, _, _ = service_with(server, link)
    tick_times(service, 50)
    assert link.polls == 50
    assert server.requests == []


def test_https_waits_for_the_clock_and_says_so_once():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)))
    clock = Clock(ready=False)
    service, messages, _ = service_with(server, clock=clock)
    tick_times(service, 50)
    assert server.requests == []
    assert len(messages.containing("waiting for the clock")) == 1, messages.lines
    clock.ready = True
    tick_times(service, 5)
    assert len(server.requests) == 1


def test_the_config_check_runs_one_step_per_tick_and_hands_over_new_settings():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), steps_per_request=3)
    service, messages, configs = service_with(server)
    service.tick()
    assert service.operation_name == "config check"
    assert configs == []
    tick_times(service, 2)
    assert configs == [], "the request yields three times, so the fourth step finishes it"
    service.tick()
    assert service.operation_name is None
    assert len(configs) == 1
    assert configs[0].mqtt.host == "test.mosquitto.org"
    assert len(messages.containing("config: loaded")) == 1


def test_the_next_check_is_a_head_after_the_interval():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), ("HEAD", response()))
    service, _, configs = service_with(server)
    tick_times(service, 5)
    advance(CHECK_INTERVAL_MS - 1_000)
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET"]
    advance(1_000)
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"]
    assert len(configs) == 1, "an unchanged ETag hands over nothing"


def test_a_failed_check_is_reported_and_retried_later():
    server = FakeHttpServer(("GET", NetworkError("timed out connecting to syn.horse:443")))
    service, messages, configs = service_with(server)
    tick_times(service, 5)
    failures = messages.containing("config: check failed")
    assert len(failures) == 1, messages.lines
    assert "timed out connecting" in failures[0], failures[0]
    assert f"next try in {RETRY_DELAYS_MS[0] // 1000} s" in failures[0], failures[0]
    assert configs == []
    server.answer(("GET", response(body=PUBLISHED)))
    advance(RETRY_DELAYS_MS[0])
    tick_times(service, 5)
    assert len(configs) == 1


def test_a_lost_link_abandons_the_running_operation():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), steps_per_request=50)
    link = StubLink()
    service, messages, configs = service_with(server, link)
    tick_times(service, 5)
    link.connected = False
    service.tick()
    assert server.abandoned == 1
    assert service.operation_name is None
    assert configs == []
    assert len(messages.containing("network: abandoned the config check")) == 1, messages.lines
    assert service.poller.failures == 1


def test_an_operation_that_runs_too_long_is_abandoned():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), steps_per_request=1_000_000)
    service, messages, _ = service_with(server)
    tick_times(service, OPERATION_TIMEOUT_MS // 1_000 + 2, step_ms=1_000)
    assert server.abandoned == 1
    assert len(messages.containing("network: abandoned the config check")) == 1, messages.lines


def test_the_status_text_names_the_link_and_the_config():
    server = FakeHttpServer(("GET", response(body=PUBLISHED, etag='"8ce939a3f9b0b591a8ac893acaaf3c75"')))
    service, _, _ = service_with(server)
    assert service.status_text().startswith("wifi up -84 dBm, config not loaded yet, slowest tick"), (
        service.status_text()
    )
    tick_times(service, 5)
    advance(120_000)
    status = service.status_text()
    assert status.startswith("wifi up -84 dBm, config checked 2 min ago"), status
    assert CONFIG_URL not in status


# CONNACK accepting the session, then SUBACK granting the subscription to the commands topic at QoS 0.
ACCEPTED = b"\x20\x02\x00\x00" + b"\x90\x03\x00\x01\x00"
CA_PEM = b"-----BEGIN CERTIFICATE-----\nbW9zcXVpdHRv\n-----END CERTIFICATE-----\n"
TELEMETRY_TOPIC = "syn.horse/miasma/out/telemetry"
LOGS_TOPIC = "syn.horse/miasma/out/logs"


def mqtt_service(link: "StubLink | None" = None):
    """A service whose config check, CA fetch and TLS connection all succeed, with a relay and a telemetry source."""
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), ("GET", response(body=CA_PEM)))
    connection = FakeConnection([ACCEPTED], closes_after=False)
    messages = Messages()
    mqtt = MqttLink(
        "miasma-test",
        report=messages,
        request=server,
        connect=FakeConnector(connection),
        make_tls_context=lambda pem: ("context for", pem),
        web_context=lambda: "web context",
    )
    relay = LogRelay(wall_clock=lambda: 0)
    telemetry_payloads = []

    def telemetry() -> bytes:
        telemetry_payloads.append(b'{"n":%d}' % len(telemetry_payloads))
        return telemetry_payloads[-1]

    service = NetworkService(
        StubLink() if link is None else link,
        Clock(),
        poller=ConfigPoller(report=messages),
        request=server,
        mqtt=mqtt,
        telemetry=telemetry,
        log_relay=relay,
        report=messages,
    )
    return service, connection, relay, messages


def sent_publishes(connection: FakeConnection, topic: str) -> int:
    return bytes(connection.sent).count(b"\x00" + bytes((len(topic),)) + topic.encode())


def test_the_config_leads_to_the_ca_then_a_tls_session_then_telemetry():
    service, connection, _, messages = mqtt_service()
    tick_times(service, 30)
    assert service.mqtt is not None and service.mqtt.transport == "TLS", messages.lines
    assert sent_publishes(connection, TELEMETRY_TOPIC) == 1
    assert publish_packet(TELEMETRY_TOPIC, b'{"n":0}') in bytes(connection.sent)


def test_telemetry_goes_out_every_interval():
    service, connection, _, _ = mqtt_service()
    tick_times(service, 30)
    tick_times(service, TELEMETRY_INTERVAL_MS // 1_000 * 3 + 2, step_ms=1_000)
    assert sent_publishes(connection, TELEMETRY_TOPIC) == 4


def test_waiting_log_lines_go_out_in_order_a_batch_per_tick():
    service, connection, relay, _ = mqtt_service()
    for index in range(LOG_LINES_PER_TICK + 5):
        relay.add(f"line {index:02d}")
    tick_times(service, 30)
    sent = bytes(connection.sent)
    assert sent_publishes(connection, LOGS_TOPIC) >= LOG_LINES_PER_TICK + 5
    positions = [sent.index(f"line {index:02d}".encode()) for index in range(LOG_LINES_PER_TICK + 5)]
    assert positions == sorted(positions)
    assert relay.waiting == 0


def test_log_lines_wait_while_the_session_is_backed_up():
    service, connection, relay, _ = mqtt_service()
    tick_times(service, 30)
    connection.write_capacity = 0
    for index in range(500):
        relay.add(f"line {index:03d} " + "x" * 100)
    tick_times(service, 20)
    assert relay.waiting > 0, "the relay kept what the session had no room for"
    connection.write_capacity = None
    tick_times(service, 200)
    assert relay.waiting == 0


def test_a_lost_wifi_link_ends_the_mqtt_session():
    link = StubLink()
    service, connection, _, messages = mqtt_service(link)
    tick_times(service, 30)
    assert service.mqtt is not None and service.mqtt.session is not None
    link.connected = False
    service.tick()
    assert connection.closed
    assert service.mqtt.session is None
    assert len(messages.containing("the Wi-Fi link is down")) == 1, messages.lines


def test_the_status_text_includes_mqtt():
    service, _, _, _ = mqtt_service()
    tick_times(service, 30)
    assert "mqtt over TLS to test.mosquitto.org" in service.status_text(), service.status_text()


def test_the_status_text_names_the_slowest_tick_since_the_last_one():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), steps_per_request=3)
    service, _, _ = service_with(server)
    real_request = server.__call__

    def slow_request(method, url, tls_context=None, max_body_bytes=0):
        steps = real_request(method, url, tls_context, max_body_bytes)
        result = None
        while True:
            advance(250)
            try:
                next(steps)
            except StopIteration as stop:
                result = stop.value
                break
            yield
        return result

    service.request = slow_request
    tick_times(service, 6)
    assert "slowest tick 250 ms" in service.status_text(), service.status_text()
    tick_times(service, 3)
    assert "slowest tick 0 ms" in service.status_text(), service.status_text()


COMMANDS_TOPIC = "syn.horse/miasma/in/commands"


def test_messages_on_the_commands_topic_go_to_the_handler():
    service, connection, _, _ = mqtt_service()
    received = []
    service.on_message = received.append
    tick_times(service, 30)
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert [(message.topic, message.payload, message.retained) for message in received] == [
        (COMMANDS_TOPIC, b'{"action": "restart"}', False)
    ]


def test_before_a_restart_the_waiting_lines_go_out_and_the_session_ends_cleanly():
    service, connection, relay, _ = mqtt_service()
    tick_times(service, 30)
    relay.add("commands: restart")
    service.prepare_for_restart()
    sent = bytes(connection.sent)
    assert b"commands: restart" in sent
    assert sent.endswith(disconnect_packet())
    assert connection.closed
    assert service.mqtt is not None and service.mqtt.session is None


def test_preparing_for_a_restart_without_a_session_does_nothing():
    service, connection, _, _ = mqtt_service()
    service.prepare_for_restart()
    assert bytes(connection.sent) == b""
