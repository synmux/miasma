"""Tests for miasma.network_service: Wi-Fi, the config file and MQTT, run in small steps from the loop."""

import json

from fake_boot_link import FakeBootLink
from fake_clock import advance
from fake_connection import FakeConnection, FakeConnector
from fake_http_server import FakeHttpServer, response
from sample_config import CONFIG_URL, PUBLISHED, PUBLISHED_WITH_AUTH, WITH_COMMANDS_ALLOWED, WITH_DEVICE_NAMES
from sample_release import FIRMWARE, KEY, SEQUENCE, manifest_fields, signed

from miasma.boot_link import UPDATE
from miasma.commands import CHECK_CONFIG, CHECK_UPDATE, CommandHandler
from miasma.connection import NetworkError
from miasma.device_identity import DeviceIdentity
from miasma.local_time import epoch_from_civil
from miasma.log_relay import LogRelay
from miasma.mqtt import InboundMessage, disconnect_packet, publish_packet
from miasma.mqtt_link import MqttLink
from miasma.network_service import FAULT_PAUSE_MS, LOG_LINES_PER_TICK, OPERATION_TIMEOUT_MS, NetworkService
from miasma.network_time import NTP_SERVERS, NetworkTime, NtpError
from miasma.network_time import RETRY_DELAYS_MS as TIME_RETRY_DELAYS_MS
from miasma.remote_config import CHECK_INTERVAL_MS, RETRY_DELAYS_MS, ConfigPoller
from miasma.telemetry import TELEMETRY_INTERVAL_MS
from miasma.trust import built_in_tls_context, use_web_context, web_tls_context
from miasma.trust_bundle import TRUST_BUNDLE_URL, TrustBundle
from miasma.update_check import UpdateCheck


class StubLink:
    def __init__(self, connected: bool = True):
        self.connected = connected
        self.polls = 0

    def poll(self, now_ms: int):
        self.polls += 1

    def status_text(self) -> str:
        return "wifi up -84 dBm" if self.connected else "wifi down"


class Messages:
    """Collects the lines that the service reports. With a `relay`, it also hands each one to it, as `miasma.console`
    does for every line, so that a test can see which reports reach the broker."""

    def __init__(self):
        self.lines = []
        self.relay: "LogRelay | None" = None

    def __call__(self, line: str):
        self.lines.append(line)
        if self.relay is not None:
            self.relay.add(line)

    def containing(self, text: str) -> "list[str]":
        return [line for line in self.lines if text in line]


class Clock:
    def __init__(self, ready: bool = True):
        self.ready = ready

    def __call__(self) -> bool:
        return self.ready


def presto() -> DeviceIdentity:
    """A Presto whose identifier is 0abb01, which `WITH_DEVICE_NAMES` calls bench."""
    return DeviceIdentity("4f1c2a7be90abb01", report=lambda line: None)


def service_with(server: FakeHttpServer, link: "StubLink | None" = None, clock: "Clock | None" = None):
    messages = Messages()
    configs = []
    service = NetworkService(
        StubLink() if link is None else link,
        Clock() if clock is None else clock,
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=messages),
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
    server = FakeHttpServer(("GET", NetworkError("timed out connecting to updates.example.org:443")))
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


def test_a_failed_check_leaves_the_address_out_of_the_log_and_the_report():
    """The address comes from secrets.py, and the log reaches a public broker until the config file loads."""
    service, messages, _ = service_with(FakeHttpServer(("GET", response(status=404, body="nothing"))))
    tick_times(service, 5)
    assert "the config file answered 404" in service.config_problem, service.config_problem
    assert len(messages.containing("the config file answered 404")) == 1, messages.lines
    assert not messages.containing(CONFIG_URL), messages.lines
    assert CONFIG_URL not in service.status_text()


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
    service, connection, relay, messages, _ = mqtt_service_with_server(link)
    return service, connection, relay, messages


def mqtt_service_with_server(
    link: "StubLink | None" = None,
    reports_reach_relay: bool = False,
    config: str = PUBLISHED,
    credentials: "tuple[str, str] | None" = None,
):
    """`mqtt_service()`, and the server that answers the config check, so that a test can script later checks. With
    `reports_reach_relay`, every line that the service, the poller and the link report goes to the relay as well. The
    first check loads `config`, and the link holds `credentials` as if from secrets.py."""
    server = FakeHttpServer(("GET", response(body=config)), ("GET", response(body=CA_PEM)))
    connection = FakeConnection([ACCEPTED], closes_after=False, answers_pings=True)
    messages = Messages()
    mqtt = MqttLink(
        "miasma-test",
        credentials=credentials,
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
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=messages),
        request=server,
        mqtt=mqtt,
        telemetry=telemetry,
        log_relay=relay,
        report=messages,
    )
    if reports_reach_relay:
        messages.relay = relay
    return service, connection, relay, messages, server


def sent_publishes(connection: FakeConnection, topic: str) -> int:
    return bytes(connection.sent).count(b"\x00" + bytes((len(topic),)) + topic.encode())


def sent_payloads(connection: FakeConnection, topic: str) -> "list[bytes]":
    """The payload of every message that went to `topic`, in order, read from the packets as a broker would."""
    payloads = []
    rest = bytes(connection.sent)
    while rest:
        length, place = 0, 1
        while True:
            digit = rest[place]
            length |= (digit & 0x7F) << (7 * (place - 1))
            place += 1
            if not digit & 0x80:
                break
        content, first_byte = rest[place : place + length], rest[0]
        rest = rest[place + length :]
        name_end = 2 + int.from_bytes(content[:2], "big")
        if first_byte & 0xF0 == 0x30 and content[2:name_end] == topic.encode():
            payloads.append(content[name_end:])
    return payloads


def sent_log_lines(connection: FakeConnection) -> "list[tuple[str, str]]":
    """The name and the line of every message that went to the logs topic, in order."""
    messages = [json.loads(payload) for payload in sent_payloads(connection, LOGS_TOPIC)]
    assert all(sorted(message) == ["device", "line"] for message in messages), messages
    return [(message["device"], message["line"]) for message in messages]


def test_every_log_line_says_which_presto_it_came_from():
    service, connection, relay, _ = mqtt_service()
    relay.add('a line with "quotes"')
    tick_times(service, 30)
    ((device, line),) = sent_log_lines(connection)
    assert device == "0abb01", "the identifier stands in for the name until the config file gives one"
    assert line.endswith(' a line with "quotes"'), line


def test_the_name_in_the_config_file_is_in_place_before_the_first_line_goes_out():
    service, connection, relay, _, _ = mqtt_service_with_server(
        config=WITH_DEVICE_NAMES, credentials=("miasma", "a password")
    )
    relay.add("the first line")
    tick_times(service, 30)
    assert service.device.name == "bench"
    assert [device for device, _ in sent_log_lines(connection)] == ["bench"]


def test_a_new_name_applies_to_the_next_line_and_leaves_the_session_up():
    service, connection, relay, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    link = service.mqtt
    assert link is not None and link.session is not None
    session = link.session
    relay.add("before")
    tick_times(service, 2)
    document = json.loads(PUBLISHED)
    document["devices"] = {"0abb01": "bench"}
    apply_config_text(service, server, json.dumps(document))
    relay.add("after")
    tick_times(service, 2)
    lines = sent_log_lines(connection)
    assert [(device, line.split(" ", 1)[1]) for device, line in lines] == [("0abb01", "before"), ("bench", "after")]
    assert link.session is session


def test_the_lines_that_leave_as_the_relay_goes_off_carry_the_name_from_the_same_file():
    service, connection, _, _, server = mqtt_service_with_server(reports_reach_relay=True)
    tick_times(service, 30)
    document = json.loads(relay_off_text())
    document["devices"] = {"0abb01": "bench"}
    apply_config_text(service, server, json.dumps(document))
    device, line = sent_log_lines(connection)[-1]
    assert "MQTT log relay off" in line, line
    assert device == "bench"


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


def test_with_allow_commands_messages_on_the_commands_topic_go_to_the_handler_on_any_broker():
    service, connection, _, _, _ = mqtt_service_with_server(config=WITH_COMMANDS_ALLOWED)
    received = []
    service.on_message = received.append
    tick_times(service, 30)
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert [(message.topic, message.payload, message.retained) for message in received] == [
        (COMMANDS_TOPIC, b'{"action": "restart"}', False)
    ]


REFUSAL_LINE = "commands: refused a message on " + COMMANDS_TOPIC


def test_commands_are_refused_on_a_broker_that_took_no_credentials_while_the_file_does_not_allow_them():
    service, connection, _, messages = mqtt_service()
    received = []
    service.on_message = received.append
    tick_times(service, 30)
    assert service.mqtt is not None and service.mqtt.authenticated is False
    for _ in range(3):
        connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
        tick_times(service, 2)
    assert received == []
    assert service.commands_refused == 3
    refusals = messages.containing(REFUSAL_LINE)
    assert len(refusals) == 1, messages.lines
    assert "allow_commands" in refusals[0] and "credentials" in refusals[0], refusals[0]
    assert "3 commands refused" in service.status_text(), service.status_text()


def test_each_new_session_logs_its_first_refusal_again():
    service, connection, _, messages = mqtt_service()
    tick_times(service, 30)
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    link = service.mqtt
    assert link is not None
    connector = link.connect
    assert isinstance(connector, FakeConnector)
    second_connection = FakeConnection([ACCEPTED], closes_after=False, answers_pings=True)
    connector.connections.append(second_connection)
    link.drop("the test ends the session", reconnect_delay_ms=0)
    tick_times(service, 30)
    assert link.session is not None, messages.lines
    second_connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert len(messages.containing(REFUSAL_LINE)) == 2, messages.lines
    assert service.commands_refused == 2


def test_a_broker_that_took_credentials_gets_every_command_without_allow_commands():
    service, connection, _, messages, _ = mqtt_service_with_server(
        config=PUBLISHED_WITH_AUTH, credentials=("mog", "tuna and biscuits")
    )
    received = []
    service.on_message = received.append
    tick_times(service, 30)
    assert service.mqtt is not None and service.mqtt.authenticated is True, messages.lines
    assert service.allow_commands is False
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert [message.payload for message in received] == [b'{"action": "restart"}']
    assert service.commands_refused == 0
    assert not messages.containing(REFUSAL_LINE), messages.lines


def test_a_first_config_without_allow_commands_says_nothing_about_it():
    service, _, _, messages = mqtt_service()
    tick_times(service, 30)
    assert service.allow_commands is False
    assert not messages.containing("MQTT commands"), messages.lines


def test_allow_commands_applies_without_a_restart_and_says_so():
    service, connection, _, messages, server = mqtt_service_with_server()
    received = []
    service.on_message = received.append
    tick_times(service, 30)
    link = service.mqtt
    assert link is not None and link.session is not None
    connects = link.connects
    apply_config_text(service, server, WITH_COMMANDS_ALLOWED)
    assert service.allow_commands is True
    on_line = "config: MQTT commands allowed from any broker, as the config file asks"
    assert len(messages.containing(on_line)) == 1, messages.lines
    assert link.connects == connects and link.session is not None, "the session stays up"
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert len(received) == 1
    apply_config_text(service, server, PUBLISHED)
    assert service.allow_commands is False
    off_line = (
        "config: MQTT commands only from a broker that took Miasma's credentials, because the config file does not "
        "set allow_commands to true"
    )
    assert len(messages.containing(off_line)) == 1, messages.lines
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "restart"}'))
    tick_times(service, 2)
    assert len(received) == 1
    assert service.commands_refused == 1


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


NTP_EPOCH_S = epoch_from_civil(2026, 12, 17, 21, 30, 0)


class TimeAnswers:
    """Stands in for miasma.network_time.query_steps(), answering from a script, one step per query."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.hosts = []

    def __call__(self, host: str, addresses):
        self.hosts.append(host)
        answer = self.answers.pop(0)
        yield
        if isinstance(answer, Exception):
            raise answer
        return answer


def timed_service(answers: TimeAnswers, clock: Clock, server: "FakeHttpServer | None" = None):
    messages = Messages()
    times = []

    def on_network_time(epoch_s: int):
        times.append(epoch_s)
        clock.ready = True

    service = NetworkService(
        StubLink(),
        clock,
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=messages),
        request=FakeHttpServer() if server is None else server,
        report=messages,
        network_time=NetworkTime(query=answers, addresses=object(), report=messages),
        on_network_time=on_network_time,
    )
    return service, messages, times


def test_network_time_comes_first_even_before_the_clock_is_set_and_unlocks_https():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)))
    service, messages, times = timed_service(TimeAnswers(NTP_EPOCH_S * 1000 + 499), Clock(ready=False), server)
    tick_times(service, 3)
    assert times == [NTP_EPOCH_S]
    assert len(messages.containing("network time: set the clock to 2026-12-17T21:30:00Z from " + NTP_SERVERS[0])) == 1
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET"]
    assert not messages.containing("waiting for the clock")


def test_a_failed_sync_is_logged_and_tried_again_from_the_next_server():
    answers = TimeAnswers(NtpError("no answer from time.cloudflare.com after 3 tries"), NTP_EPOCH_S * 1000)
    server = FakeHttpServer(("GET", response(body=PUBLISHED)))
    service, messages, times = timed_service(answers, Clock(ready=False), server)
    tick_times(service, 3)
    failures = messages.containing("network time: NtpError: no answer")
    assert len(failures) == 1, messages.lines
    assert f"next try in {TIME_RETRY_DELAYS_MS[0] // 1000} s" in failures[0], failures[0]
    assert len(messages.containing("waiting for the clock")) == 1
    advance(TIME_RETRY_DELAYS_MS[0])
    tick_times(service, 3)
    assert times == [NTP_EPOCH_S]
    assert answers.hosts == [NTP_SERVERS[0], NTP_SERVERS[1]]


def test_a_failed_sync_blocks_nothing_once_the_ds3231_has_set_the_clock():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)))
    service, _, _ = timed_service(TimeAnswers(NtpError("no answer")), Clock(ready=True), server)
    tick_times(service, 8)
    assert [request[0] for request in server.requests] == ["GET"]


def test_the_status_text_says_when_the_time_was_last_synced():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)))
    service, _, _ = timed_service(TimeAnswers(NTP_EPOCH_S * 1000), Clock(ready=False), server)
    assert "time not synced yet" in service.status_text(), service.status_text()
    tick_times(service, 3)
    advance(180_000)
    assert "time synced 3 min ago" in service.status_text(), service.status_text()


def test_the_log_says_how_far_out_the_clock_was():
    for clock_before_s, words in (
        (NTP_EPOCH_S - 2, "the clock was 2 s slow"),
        (NTP_EPOCH_S + 5, "the clock was 5 s fast"),
        (NTP_EPOCH_S, "the clock was right"),
    ):
        service, messages, _ = timed_service(
            TimeAnswers(NTP_EPOCH_S * 1000), Clock(ready=True), FakeHttpServer(("GET", response(body=PUBLISHED)))
        )
        import time

        real_time = time.time
        time.time = lambda clock_before_s=clock_before_s: clock_before_s
        try:
            tick_times(service, 2)
        finally:
            time.time = real_time
        assert len(messages.containing(words)) == 1, (words, messages.lines)


def test_a_fault_anywhere_in_a_tick_is_logged_and_the_network_pauses_instead_of_stopping_the_loop():
    link = StubLink()
    service, connection, _, messages = mqtt_service(link)
    tick_times(service, 30)
    assert service.mqtt is not None and service.mqtt.session is not None

    def broken_telemetry() -> bytes:
        raise TypeError("a bug in the telemetry")

    service.telemetry = broken_telemetry
    advance(TELEMETRY_INTERVAL_MS)
    service.tick()
    faults = messages.containing("network: TypeError: a bug in the telemetry")
    assert len(faults) == 1, messages.lines
    assert f"pausing for {FAULT_PAUSE_MS // 1000} s" in faults[0], faults[0]
    assert connection.closed
    assert service.mqtt.session is None
    polls_before = link.polls
    tick_times(service, 10)
    assert link.polls == polls_before, "the network rests while it pauses"
    service.telemetry = lambda: b"{}"
    advance(FAULT_PAUSE_MS)
    tick_times(service, 3)
    assert link.polls > polls_before
    assert "1 fault" in service.status_text(), service.status_text()


def test_the_status_text_never_raises_into_the_heartbeat():
    link = StubLink()

    def broken_status() -> str:
        raise OSError("the radio is not answering")

    link.status_text = broken_status
    service, _, _ = service_with(FakeHttpServer(), link)
    assert service.status_text().startswith("network status unavailable: OSError"), service.status_text()


BUNDLE = (
    b"Alpha Root\n==========\n-----BEGIN CERTIFICATE-----\nQWxwaGE=\n-----END CERTIFICATE-----\n\n"
    b"Beta Root\n=========\n-----BEGIN CERTIFICATE-----\nQmV0YQ==\n-----END CERTIFICATE-----\n"
)


class RecordingContext:
    def __init__(self, first_load):
        self.loads = [first_load]

    def load_verify_locations(self, data):
        self.loads.append(data)


def bundle_service(*bundle_answers):
    """A service whose config check succeeds, then fetches the trust bundle with `bundle_answers`, then the CA."""
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), *bundle_answers, ("GET", response(body=CA_PEM)))
    messages = Messages()
    installed = []
    bundle = TrustBundle(report=messages, make_context=RecordingContext, install=installed.append)
    mqtt = MqttLink(
        "miasma-test",
        report=messages,
        request=server,
        connect=FakeConnector(FakeConnection([ACCEPTED], closes_after=False)),
        make_tls_context=lambda pem: ("context for", pem),
        web_context=lambda: "web context",
    )
    service = NetworkService(
        StubLink(),
        Clock(),
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=messages),
        request=server,
        mqtt=mqtt,
        report=messages,
        trust_bundle=bundle,
    )
    return service, server, installed, messages


def test_the_trust_bundle_loads_after_the_config_and_before_mqtt_connects():
    service, server, installed, messages = bundle_service(("GET", response(body=BUNDLE)))
    tick_times(service, 40)
    urls = [request[1] for request in server.requests]
    assert urls == [CONFIG_URL, TRUST_BUNDLE_URL, "https://test.mosquitto.org/ssl/mosquitto.org.crt"], urls
    assert len(installed) == 1
    assert service.mqtt is not None and service.mqtt.transport == "TLS", messages.lines
    assert "trust bundle 2 roots" in service.status_text(), service.status_text()


def test_a_trust_bundle_that_fails_is_retried_later_and_holds_nothing_up():
    service, server, installed, messages = bundle_service(("GET", NetworkError("timed out connecting")))
    tick_times(service, 40)
    assert [request[1] for request in server.requests][:2] == [CONFIG_URL, TRUST_BUNDLE_URL], server.requests
    assert installed == []
    assert service.mqtt is not None and service.mqtt.transport == "TLS", messages.lines
    assert len(messages.containing("trust: check failed")) == 1, messages.lines
    assert "trust bundle not loaded" in service.status_text(), service.status_text()


def test_a_fault_inside_an_operation_counts_as_its_failure_so_it_backs_off():
    # A MemoryError while loading the trust bundle is not an OSError or ValueError, so it reaches the fault shield.
    # The bundle must still count it, or it would download 189 KB again after every pause.
    service, _, _, messages = bundle_service(("GET", MemoryError("memory allocation failed")))
    tick_times(service, 40)
    bundle = service.trust_bundle
    assert bundle is not None
    assert bundle.failures == 1, messages.lines
    assert "MemoryError" in bundle.last_problem
    assert not bundle.due()
    assert len(messages.containing("network: MemoryError: memory allocation failed")) == 1, messages.lines


UPDATE_URL = "https://updates.example.org/bench/manifest.json"


def update_service(*answers, link: "StubLink | None" = None, clock: "Clock | None" = None, highest: int = SEQUENCE):
    """A service whose config check succeeds, then checks for an update with `answers`. Returns what it restarted for
    as well."""
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), *answers)
    messages = Messages()
    restarts = []
    service = NetworkService(
        StubLink() if link is None else link,
        Clock() if clock is None else clock,
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=messages),
        request=server,
        report=messages,
        update_check=UpdateCheck(
            FakeBootLink(sequence=SEQUENCE - 1_000, highest=highest),  # pyright: ignore[reportArgumentType] - a stand-in
            UPDATE_URL,
            KEY,
            FIRMWARE,
            lambda: SEQUENCE,
            messages,
        ),
        on_update=lambda reason, words: restarts.append((reason, words)),
    )
    return service, server, messages, restarts


def test_the_update_check_follows_the_config_and_uses_the_built_in_roots():
    """The updater has only those roots, so a check that needed the trust bundle would prove nothing about it."""
    service, server, messages, restarts = update_service(("GET", response(body=signed(manifest_fields()))))
    service.trust_bundle = TrustBundle(report=messages, make_context=RecordingContext, install=lambda context: None)
    server.answer(("GET", response(body=BUNDLE)))
    context_before = web_tls_context()
    use_web_context(object())  # pyright: ignore[reportArgumentType] - only its identity matters
    try:
        tick_times(service, 20)
    finally:
        use_web_context(context_before)
    assert [request[1] for request in server.requests][:3] == [CONFIG_URL, UPDATE_URL, TRUST_BUNDLE_URL]
    assert server.tls_contexts[1] is built_in_tls_context(), server.tls_contexts
    assert restarts == []
    assert "update checked 0 min ago" in service.status_text(), service.status_text()


def test_a_newer_release_restarts_the_presto_from_the_next_tick():
    service, _, _, restarts = update_service(("GET", response(body=signed(manifest_fields()))), highest=0)
    for _ in range(20):
        service.tick()
        advance(20)
        if restarts:
            break
    assert len(restarts) == 1 and restarts[0][0] == UPDATE and str(SEQUENCE) in restarts[0][1], restarts


def test_an_update_check_that_fails_holds_nothing_up_and_shows_in_the_status():
    service, _, messages, restarts = update_service(("GET", NetworkError("timed out connecting")))
    tick_times(service, 12)
    assert restarts == []
    assert "last update check failed: NetworkError: timed out connecting" in service.status_text()
    assert len(messages.containing("update: the check failed")) == 1


def test_an_update_check_waits_for_the_clock():
    service, server, _, _ = update_service(clock=Clock(ready=False))
    tick_times(service, 12)
    assert server.requests == []


def test_a_day_without_wifi_restarts_the_presto():
    """The reason for that restart is a Wi-Fi chip that has stopped answering, so it must not need Wi-Fi."""
    service, _, _, restarts = update_service(link=StubLink(connected=False))
    for _ in range(24 * 60 + 1):
        if restarts:
            break
        service.tick()
        advance(60_000)
    assert len(restarts) == 1 and "24 h" in restarts[0][1], restarts


def test_the_check_update_command_checks_at_once_and_says_how_it_went():
    service, server, messages, _ = update_service(
        ("GET", response(body=signed(manifest_fields()))), ("HEAD", response(body=b""))
    )
    tick_times(service, 12)
    handler = CommandHandler({CHECK_UPDATE: lambda command: service.request_update_check()}, service.device, messages)
    handler.handle(InboundMessage("miasma/commands", b'{"action": "check_update"}', False, 0, None))
    tick_times(service, 6)
    assert server.requests[-1][:2] == ("HEAD", UPDATE_URL)
    assert len(messages.containing("nothing newer")) == 1, messages.lines


def test_the_check_update_command_says_when_updates_are_off():
    """As under `just run`, or with no update address in secrets.py."""
    service, messages, _ = service_with(FakeHttpServer(("GET", response(body=PUBLISHED))))
    service.request_update_check()
    assert len(messages.containing("update: off")) == 1, messages.lines


def test_each_new_session_sends_the_telemetry_at_once():
    service, connection, _, _ = mqtt_service()
    tick_times(service, 30)
    assert sent_publishes(connection, TELEMETRY_TOPIC) == 1
    tick_times(service, 10, step_ms=1_000)
    link = service.mqtt
    assert link is not None
    link.drop("the test ended the session", reconnect_delay_ms=0)
    replacement = FakeConnection([ACCEPTED], closes_after=False, answers_pings=True)
    link.connect = FakeConnector(replacement)
    tick_times(service, 30)
    assert link.session is not None and link.session.connection is replacement
    assert sent_publishes(replacement, TELEMETRY_TOPIC) == 1, "the new session does not wait out the old interval"


def config_text_with(change) -> str:
    """The published file as JSON text, after `change(mqtt_object)` has altered its `mqtt` object."""
    document = json.loads(PUBLISHED)
    change(document["mqtt"])
    return json.dumps(document)


_etag_number = [1]


def script_config_change(server: FakeHttpServer, text: str):
    """Queue the answers to the next config check: a HEAD with a new ETag, then a GET of `text` with it."""
    _etag_number[0] += 1
    etag = f'"change-{_etag_number[0]}"'
    server.answer(("HEAD", response(etag=etag)), ("GET", response(etag=etag, body=text)))


def tick_until(service: NetworkService, condition, step_ms: int = 5_000, limit: int = 400):
    """Tick until `condition()` holds, or fail, so that a test can stop at a chosen step of a config check."""
    for _ in range(limit):
        if condition():
            return
        service.tick()
        advance(step_ms)
    raise AssertionError("the condition never held")


def apply_config_text(service: NetworkService, server: FakeHttpServer, text: str):
    """Wait out the check interval, then let the next config check fetch `text`, and tick until it has finished."""
    script_config_change(server, text)
    requests_before = len(server.requests)
    tick_until(service, lambda: len(server.requests) == requests_before + 2)
    tick_until(service, lambda: service.operation_name is None, step_ms=20)


def relay_off_text() -> str:
    return config_text_with(lambda mqtt: mqtt.update(logs={"enabled": False}))


def test_without_the_logs_key_the_relay_is_on_and_a_first_config_logs_nothing_about_it():
    service, connection, relay, messages = mqtt_service()
    tick_times(service, 30)
    assert service.relay_logs is True
    assert not messages.containing("log relay"), messages.lines
    relay.add("a line for the broker")
    tick_times(service, 2)
    assert b"a line for the broker" in bytes(connection.sent)


def test_a_config_that_switches_the_relay_off_flushes_what_waits_and_says_so_first():
    service, connection, relay, messages, server = mqtt_service_with_server(reports_reach_relay=True)
    tick_times(service, 30)
    script_config_change(server, relay_off_text())
    requests_before = len(server.requests)
    tick_until(service, lambda: len(server.requests) == requests_before + 2)
    # The GET's last step is next. A line that waits now would reach the broker through the next tick's ordinary
    # publishing, unless the switch itself flushed it, because the switch leaves nothing to publish.
    relay.add("a line that waits for the switch")
    assert service.relay_logs is True
    service.tick()
    assert service.relay_logs is False
    sent = bytes(connection.sent)
    waiting = sent.index(b"a line that waits for the switch")
    off_line = sent.index(b"config: MQTT log relay off, as the config file asks")
    assert waiting < off_line, "the lines that waited go first, then the line that says the relay is off"
    assert len(messages.containing("config: MQTT log relay off, as the config file asks")) == 1, messages.lines
    assert relay.waiting == 0


def test_no_log_line_goes_out_while_the_relay_is_off_and_the_relay_keeps_them():
    service, connection, relay, _, server = mqtt_service_with_server(reports_reach_relay=True)
    tick_times(service, 30)
    apply_config_text(service, server, relay_off_text())
    assert service.relay_logs is False
    sent_before = sent_publishes(connection, LOGS_TOPIC)
    for index in range(30):
        relay.add(f"held line {index:02d}")
    tick_times(service, 10)
    assert sent_publishes(connection, LOGS_TOPIC) == sent_before
    assert b"held line" not in bytes(connection.sent)
    assert relay.waiting == 30


def test_switching_the_relay_off_leaves_the_mqtt_session_up_and_the_telemetry_going():
    service, connection, _, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    link = service.mqtt
    assert link is not None
    session = link.session
    connects, drops = link.connects, link.drops
    assert session is not None
    apply_config_text(service, server, relay_off_text())
    assert service.relay_logs is False
    assert link.session is session and not connection.closed
    assert (link.connects, link.drops) == (connects, drops)
    telemetry_before = sent_publishes(connection, TELEMETRY_TOPIC)
    tick_times(service, TELEMETRY_INTERVAL_MS // 1_000 + 2, step_ms=1_000)
    assert sent_publishes(connection, TELEMETRY_TOPIC) == telemetry_before + 1


def test_switching_the_relay_back_on_sends_what_it_kept_and_the_count_it_dropped():
    service, connection, relay, messages, server = mqtt_service_with_server(reports_reach_relay=True)
    tick_times(service, 30)
    apply_config_text(service, server, relay_off_text())
    for index in range(250):
        relay.add(f"kept line {index:03d}")
    tick_times(service, 5)
    assert b"kept line" not in bytes(connection.sent)
    # Dropping the key brings back the default, which is on.
    apply_config_text(service, server, config_text_with(lambda mqtt: None))
    assert service.relay_logs is True
    assert len(messages.containing("config: MQTT log relay on, as the config file asks")) == 1, messages.lines
    tick_times(service, 40)
    sent = bytes(connection.sent)
    assert b"kept line 249" in sent, "the newest lines survive"
    assert b"kept line 000" not in sent, "the oldest were dropped past the relay's buffer"
    assert b"log relay: dropped" in sent, "the first batch counts the dropped lines"
    assert b"config: MQTT log relay on, as the config file asks" in sent
    assert relay.waiting == 0


def test_a_config_that_says_enabled_true_switches_the_relay_on_again():
    service, connection, relay, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    apply_config_text(service, server, relay_off_text())
    apply_config_text(service, server, config_text_with(lambda mqtt: mqtt.update(logs={"enabled": True})))
    assert service.relay_logs is True
    relay.add("a line after the relay came back")
    tick_times(service, 3)
    assert b"a line after the relay came back" in bytes(connection.sent)


def test_a_restart_publishes_no_log_lines_while_the_relay_is_off_and_still_says_goodbye():
    service, connection, relay, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    apply_config_text(service, server, relay_off_text())
    relay.add("commands: restart")
    service.prepare_for_restart()
    sent = bytes(connection.sent)
    assert b"commands: restart" not in sent
    assert sent.endswith(disconnect_packet())
    assert connection.closed
    assert relay.waiting == 1


def test_the_status_text_says_when_the_log_relay_is_off():
    service, _, _, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    assert "log relay off" not in service.status_text(), service.status_text()
    apply_config_text(service, server, relay_off_text())
    assert "log relay off" in service.status_text(), service.status_text()
    apply_config_text(service, server, config_text_with(lambda mqtt: mqtt.update(logs={"enabled": True})))
    assert "log relay off" not in service.status_text(), service.status_text()


def test_a_failure_while_applying_the_relay_setting_is_logged_and_never_becomes_a_network_fault():
    service, _, relay, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    script_config_change(server, relay_off_text())
    requests_before = len(server.requests)
    tick_until(service, lambda: len(server.requests) == requests_before + 2)

    def broken_take(count: int):
        raise MemoryError("no room to take the lines")

    relay.take = broken_take
    service.tick()
    assert service.faults == 0
    assert not service.paused
    assert service.relay_logs is False, "the setting applies although the flush failed, as the file is not read again"
    assert len(messages.containing("MemoryError: no room to take the lines while applying")) == 1, messages.lines
    assert service.poller.config is not None and service.poller.config.relay_logs is False
    tick_times(service, 5)
    assert service.faults == 0, "nothing takes lines from the relay while it is off"


def telemetry_text(interval_s: int) -> str:
    return config_text_with(lambda mqtt: mqtt.update(telemetry={"interval_s": interval_s}))


def count_telemetry_over(service: NetworkService, connection: FakeConnection, seconds: int) -> int:
    """Tick once a second for `seconds` and return how many telemetry messages went out meanwhile."""
    before = sent_publishes(connection, TELEMETRY_TOPIC)
    tick_times(service, seconds, step_ms=1_000)
    return sent_publishes(connection, TELEMETRY_TOPIC) - before


def test_the_telemetry_interval_starts_at_the_default_and_a_first_config_logs_nothing_about_it():
    service, connection, _, messages = mqtt_service()
    tick_times(service, 30)
    assert service.telemetry_interval_ms == TELEMETRY_INTERVAL_MS
    assert not messages.containing("config: telemetry every"), messages.lines
    assert count_telemetry_over(service, connection, TELEMETRY_INTERVAL_MS // 1_000 * 2 + 1) == 2


def test_a_config_with_a_new_interval_sends_one_message_at_once_then_follows_the_new_schedule():
    service, connection, _, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    script_config_change(server, telemetry_text(60))
    requests_before = len(server.requests)
    tick_until(service, lambda: len(server.requests) == requests_before + 2)
    sent_before = sent_publishes(connection, TELEMETRY_TOPIC)
    service.tick()
    assert service.telemetry_interval_ms == 60_000
    assert sent_publishes(connection, TELEMETRY_TOPIC) == sent_before + 1, (
        "one message goes at once, on the new schedule"
    )
    assert len(messages.containing("config: telemetry every 60 s, as the config file asks")) == 1, messages.lines
    advance(1_000)
    assert count_telemetry_over(service, connection, 59) == 0, "nothing goes out in the 59 s after it"
    assert count_telemetry_over(service, connection, 1) == 1, "the next message comes 60 s after the one at once"
    assert count_telemetry_over(service, connection, 59) == 0
    assert count_telemetry_over(service, connection, 1) == 1


def test_a_new_interval_leaves_the_mqtt_session_up():
    service, connection, _, _, server = mqtt_service_with_server()
    tick_times(service, 30)
    link = service.mqtt
    assert link is not None
    session = link.session
    connects, drops = link.connects, link.drops
    apply_config_text(service, server, telemetry_text(3_600))
    assert service.telemetry_interval_ms == 3_600_000
    assert link.session is session and not connection.closed
    assert (link.connects, link.drops) == (connects, drops)


def test_a_config_that_drops_the_interval_brings_back_the_default_and_says_so():
    service, connection, _, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    apply_config_text(service, server, telemetry_text(600))
    assert service.telemetry_interval_ms == 600_000
    apply_config_text(service, server, config_text_with(lambda mqtt: None))
    assert service.telemetry_interval_ms == TELEMETRY_INTERVAL_MS
    default_words = f"config: telemetry every {TELEMETRY_INTERVAL_MS // 1_000} s, the default"
    assert len(messages.containing(default_words)) == 1, messages.lines
    assert count_telemetry_over(service, connection, TELEMETRY_INTERVAL_MS // 1_000 * 2 + 1) >= 2


def test_an_interval_that_equals_the_default_changes_nothing_and_says_nothing():
    service, connection, _, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    apply_config_text(service, server, telemetry_text(TELEMETRY_INTERVAL_MS // 1_000))
    assert service.telemetry_interval_ms == TELEMETRY_INTERVAL_MS
    assert not messages.containing("config: telemetry every"), messages.lines
    assert count_telemetry_over(service, connection, 1) == 0, "no extra message goes out for a change that is none"


def test_an_interval_set_to_the_default_value_after_another_says_it_was_asked_for_not_defaulted():
    service, _, _, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    apply_config_text(service, server, telemetry_text(60))
    apply_config_text(service, server, telemetry_text(TELEMETRY_INTERVAL_MS // 1_000))
    assert service.telemetry_interval_ms == TELEMETRY_INTERVAL_MS
    assert len(messages.containing("config: telemetry every 30 s, as the config file asks")) == 1, messages.lines
    assert not messages.containing("the default")


def test_the_relay_and_the_interval_apply_together_from_one_config():
    service, _, _, messages, server = mqtt_service_with_server()
    tick_times(service, 30)
    both = config_text_with(lambda mqtt: mqtt.update(logs={"enabled": False}, telemetry={"interval_s": 120}))
    apply_config_text(service, server, both)
    assert service.relay_logs is False and service.telemetry_interval_ms == 120_000
    assert len(messages.containing("config: MQTT log relay off")) == 1
    assert len(messages.containing("config: telemetry every 120 s")) == 1
    assert service.faults == 0


CONFIG_CURRENT_LINE = "config: checked as the commands topic asked; the settings in use are current"


def checked_service(*script, steps_per_request: int = 1):
    """A service that has loaded the published file, over a server with `script` queued for what follows."""
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), *script, steps_per_request=steps_per_request)
    service, messages, configs = service_with(server)
    tick_times(service, 5 + 2 * steps_per_request)
    assert len(configs) == 1 and service.operation_name is None
    return service, server, messages, configs


def test_the_check_config_command_runs_the_check_at_the_next_tick_in_the_middle_of_the_interval():
    service, server, messages, _ = checked_service(("HEAD", response()), ("HEAD", response()))
    advance(CHECK_INTERVAL_MS // 2)
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET"], "without the command nothing is due yet"
    service.request_config_check()
    service.tick()
    assert service.operation_name == "config check", "the next tick starts the check"
    tick_times(service, 3)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"]
    assert len(messages.containing(CONFIG_CURRENT_LINE)) == 1, messages.lines
    advance(CHECK_INTERVAL_MS - 1_000)
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"], "the interval starts again from the check"


def test_a_routine_check_that_finds_nothing_new_stays_silent():
    service, server, messages, _ = checked_service(("HEAD", response()))
    advance(CHECK_INTERVAL_MS)
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"]
    assert not messages.containing("settings in use are current"), messages.lines
    assert not messages.containing("commands topic"), messages.lines


def test_a_commanded_check_that_finds_new_settings_applies_them_and_adds_no_current_line():
    changed = config_text_with(lambda mqtt: mqtt.update(host="broker.example.org"))
    service, server, messages, configs = checked_service(
        ("HEAD", response(etag='"two"')), ("GET", response(etag='"two"', body=changed))
    )
    service.request_config_check()
    tick_times(service, 6)
    assert [request[0] for request in server.requests] == ["GET", "HEAD", "GET"]
    assert len(configs) == 2 and configs[1].mqtt.host == "broker.example.org"
    assert len(messages.containing("config: new settings")) == 1, messages.lines
    assert not messages.containing("settings in use are current"), messages.lines


def test_a_commanded_check_that_finds_a_new_etag_with_the_same_settings_logs_both_facts():
    service, _, messages, configs = checked_service(
        ("HEAD", response(etag='"two"')), ("GET", response(etag='"two"', body=PUBLISHED))
    )
    service.request_config_check()
    tick_times(service, 6)
    assert len(configs) == 1
    assert len(messages.containing("has a new ETag")) == 1, messages.lines
    assert len(messages.containing(CONFIG_CURRENT_LINE)) == 1, messages.lines


def test_a_failed_commanded_check_logs_its_failure_and_the_request_does_not_linger():
    service, server, messages, _ = checked_service(
        ("HEAD", NetworkError("timed out connecting to updates.example.org:443")), ("HEAD", response())
    )
    service.request_config_check()
    tick_times(service, 5)
    assert len(messages.containing("config: check failed: NetworkError: timed out connecting")) == 1, messages.lines
    assert not messages.containing("settings in use are current")
    advance(RETRY_DELAYS_MS[0])
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD", "HEAD"]
    assert not messages.containing("settings in use are current"), "the later routine check stays silent"


def test_an_abandoned_commanded_check_does_not_make_the_next_one_talk():
    link = StubLink()
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), ("HEAD", response()), ("HEAD", response()))
    service, messages, _ = service_with(server, link)
    tick_times(service, 5)
    server.steps_per_request = 50
    service.request_config_check()
    tick_times(service, 5)
    assert service.operation_name == "config check"
    link.connected = False
    service.tick()
    assert service.operation_name is None and server.abandoned == 1
    link.connected = True
    server.steps_per_request = 1
    advance(RETRY_DELAYS_MS[0])
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD", "HEAD"]
    assert not messages.containing("settings in use are current"), messages.lines


def test_a_command_while_a_check_is_running_is_answered_by_that_check_and_starts_no_second():
    service, server, messages, _ = checked_service(("HEAD", response()), steps_per_request=3)
    advance(CHECK_INTERVAL_MS)
    service.tick()
    assert service.operation_name == "config check"
    service.request_config_check()
    tick_times(service, 8)
    assert service.operation_name is None
    assert [request[0] for request in server.requests] == ["GET", "HEAD"]
    assert len(messages.containing(CONFIG_CURRENT_LINE)) == 1, messages.lines
    advance(CHECK_INTERVAL_MS - 1_000)
    tick_times(service, 8)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"], "no second check follows the answer"


def test_the_check_waits_for_the_clock_like_any_other_request_and_then_answers_the_command():
    server = FakeHttpServer(("GET", response(body=PUBLISHED)), ("HEAD", response()))
    clock = Clock(ready=True)
    service, messages, _ = service_with(server, clock=clock)
    tick_times(service, 5)
    clock.ready = False
    service.request_config_check()
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET"]
    clock.ready = True
    tick_times(service, 5)
    assert [request[0] for request in server.requests] == ["GET", "HEAD"]
    assert len(messages.containing(CONFIG_CURRENT_LINE)) == 1, messages.lines


def test_a_check_config_message_on_the_commands_topic_reaches_the_check():
    service, connection, _, messages, server = mqtt_service_with_server(config=WITH_COMMANDS_ALLOWED)
    tick_times(service, 30)
    handler = CommandHandler(
        {CHECK_CONFIG: lambda command: service.request_config_check()}, service.device, report=messages
    )
    service.on_message = handler.handle
    server.answer(("HEAD", response()))
    requests_before = len(server.requests)
    connection.arrive(publish_packet(COMMANDS_TOPIC, b'{"action": "check_config"}'))
    tick_times(service, 5)
    assert len(messages.containing("commands: check_config")) == 1, messages.lines
    assert [request[0] for request in server.requests[requests_before:]] == ["HEAD"]
    assert len(messages.containing(CONFIG_CURRENT_LINE)) == 1, messages.lines
    assert service.faults == 0
