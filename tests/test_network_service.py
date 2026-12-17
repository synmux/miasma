"""Tests for miasma.network_service: Wi-Fi, the config file and MQTT, run in small steps from the loop."""

from fake_clock import advance
from fake_http_server import FakeHttpServer, response
from sample_config import PUBLISHED

from miasma.connection import NetworkError
from miasma.network_service import OPERATION_TIMEOUT_MS, NetworkService
from miasma.remote_config import CHECK_INTERVAL_MS, CONFIG_URL, RETRY_DELAYS_MS, ConfigPoller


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
    assert service.status_text() == "wifi up -84 dBm, config not loaded yet", service.status_text()
    tick_times(service, 5)
    advance(120_000)
    status = service.status_text()
    assert status.startswith("wifi up -84 dBm, config checked 2 min ago"), status
    assert CONFIG_URL not in status
