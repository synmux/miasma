"""The network service: Wi-Fi, the config file and MQTT, run in small steps from the loop's background hook.

`run_live_readout()` calls `NetworkService.tick()` whenever no sensor row is due, as it calls the screen's idle hook,
and the heartbeat counts the time under `network`. Each tick polls the Wi-Fi link, which never waits, and then takes
one step of the network operation in progress, or starts the next one that is due. An operation is a generator, as
`miasma.connection` describes, so a step lasts as long as the work in it: a few milliseconds to send or read, a name
lookup of about 100 ms, or one step of a TLS handshake's arithmetic, up to 650 ms on the Presto. syn agreed on
2026-12-17 that a stall of about 2 s every 10 minutes is acceptable.

One operation runs at a time. The config check, which `miasma.remote_config` describes, comes first whenever it is
due. Otherwise the MQTT link, which `miasma.mqtt_link` describes, hands out its next step towards a session: fetching
the broker's CA, or connecting. Every operation needs verified HTTPS or TLS, or settings that came over it, so nothing
starts until the DS3231 has set the clock, because mbedtls checks every certificate's dates. An operation is
abandoned, and counts as a failure, when the Wi-Fi link drops or when it runs past OPERATION_TIMEOUT_MS. Abandoning it
closes its generator, which closes its connection.

While an MQTT session is up, every tick also publishes the telemetry when TELEMETRY_INTERVAL_MS has passed, and up to
LOG_LINES_PER_TICK of the console's lines from the log relay, while the session has less than LOG_HIGH_WATER_BYTES
waiting to go. Then it services the session, which sends, reads and keeps it alive without waiting, and hands each
message from the commands topic to `on_message`. A lost Wi-Fi link ends the session.
"""

import time

from micropython import const

from miasma.console import log
from miasma.http_client import http_request
from miasma.remote_config import ConfigPoller
from miasma.telemetry import TELEMETRY_INTERVAL_MS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable, Protocol

    from miasma.http_client import HttpResponse
    from miasma.log_relay import LogRelay
    from miasma.mqtt import InboundMessage
    from miasma.mqtt_link import MqttLink
    from miasma.remote_config import RemoteConfig

    class Link(Protocol):
        """What the service needs of the Wi-Fi link: WifiLink, or a stub in the tests. For the type checker only."""

        @property
        def connected(self) -> bool: ...

        def poll(self, now_ms) -> None: ...

        def status_text(self) -> str: ...


OPERATION_TIMEOUT_MS = const(60_000)
LOG_LINES_PER_TICK = const(20)
LOG_HIGH_WATER_BYTES = const(4_096)
# The longest `prepare_for_restart()` waits for the waiting lines to leave.
RESTART_FLUSH_MS = const(500)

CONFIG_CHECK = "config check"


class _Operation:
    def __init__(
        self,
        name: str,
        steps: "Generator[None, None, object]",
        finished: "Callable[[object], object]",
        failed: "Callable[[str], object]",
    ):
        self.name = name
        self.steps = steps
        self.finished = finished
        self.failed = failed
        self.started_ms = time.ticks_ms()


def describe_error(error: BaseException) -> str:
    """An error's type and message on one line, for the log."""
    return f"{type(error).__name__}: {error}".replace("\n", " ").strip()


class NetworkService:
    """Runs the network's work from the loop. `clock_ready()` says whether the clock holds the real time, as
    `Monitor.clock_set` does. `on_config(config)` gets each new set of settings from the config file, after `mqtt`,
    the MqttLink, has them. `telemetry()` returns the telemetry message's bytes, and `log_relay` holds the console's
    lines for MQTT."""

    def __init__(
        self,
        wifi: "Link",
        clock_ready: "Callable[[], bool]",
        poller: "ConfigPoller | None" = None,
        request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
        on_config: "Callable[[RemoteConfig], object] | None" = None,
        report: "Callable[[str], object]" = log,
        mqtt: "MqttLink | None" = None,
        telemetry: "Callable[[], bytes] | None" = None,
        log_relay: "LogRelay | None" = None,
        on_message: "Callable[[InboundMessage], object] | None" = None,
    ):
        self.wifi = wifi
        self.clock_ready = clock_ready
        self.poller = ConfigPoller(report=report) if poller is None else poller
        self.request = request
        self.on_config = on_config
        self.report = report
        self.mqtt = mqtt
        self.telemetry = telemetry
        self.log_relay = log_relay
        self.on_message = on_message
        self.telemetry_sent = 0
        self.telemetry_skipped = 0
        self.log_lines_sent = 0
        self._next_telemetry_ms = None
        self._slowest_tick_ms = 0
        self._operation: "_Operation | None" = None
        self._told_about_clock = False
        self._config_checked_ms = None
        self._config_problem = ""

    @property
    def operation_name(self) -> "str | None":
        return None if self._operation is None else self._operation.name

    def tick(self):
        """Poll the Wi-Fi link, take one step of the operation in progress or start the next that is due, and keep the
        MQTT session going. The slowest tick since the last status text goes into it."""
        started_ms = time.ticks_ms()
        try:
            self._tick()
        finally:
            self._slowest_tick_ms = max(self._slowest_tick_ms, time.ticks_diff(time.ticks_ms(), started_ms))

    def _tick(self):
        self.wifi.poll(time.ticks_ms())
        if not self.wifi.connected:
            self._abandon("the Wi-Fi link is down")
            if self.mqtt is not None:
                self.mqtt.drop("the Wi-Fi link is down", reconnect_delay_ms=0)
            return
        if self._operation is not None:
            self._step()
        elif not self.clock_ready():
            if not self._told_about_clock:
                self._told_about_clock = True
                self.report(
                    "network: waiting for the clock, which the DS3231 sets, because HTTPS checks certificate dates"
                )
        else:
            self._start_next()
        self._serve_mqtt()

    def status_text(self) -> str:
        """One line for the heartbeat: the Wi-Fi link, the config file, MQTT, the operation in progress, and the
        slowest tick since the last call."""
        parts = [self.wifi.status_text()]
        if self._config_checked_ms is None:
            parts.append("config not loaded yet" if self.poller.config is None else "config loaded")
        else:
            minutes = time.ticks_diff(time.ticks_ms(), self._config_checked_ms) // 60_000
            parts.append(f"config checked {minutes} min ago")
        if self._config_problem:
            parts.append(f"last config check failed: {self._config_problem}")
        if self.mqtt is not None:
            parts.append(self.mqtt.status_text())
            parts.append(f"telemetry {self.telemetry_sent} sent, {self.telemetry_skipped} skipped")
            parts.append(f"{self.log_lines_sent} log lines sent")
        if self._operation is not None:
            parts.append(f"{self._operation.name} running")
        parts.append(f"slowest tick {self._slowest_tick_ms} ms")
        self._slowest_tick_ms = 0
        return ", ".join(parts)

    def _start_next(self):
        if self.poller.due():
            steps = self.poller.check_steps(self.request)
            self._start(_Operation(CONFIG_CHECK, steps, self._config_checked, self._config_failed))
            return
        if self.mqtt is None:
            return
        operation = self.mqtt.next_operation()
        if operation is not None:
            name, steps, finished, failed = operation
            self._start(_Operation(name, steps, finished, failed))

    def _serve_mqtt(self):
        link = self.mqtt
        if link is None or link.session is None or link.settings is None:
            return
        settings = link.settings
        now_ms = time.ticks_ms()
        if self.telemetry is not None and (
            self._next_telemetry_ms is None or time.ticks_diff(now_ms, self._next_telemetry_ms) >= 0
        ):
            self._next_telemetry_ms = time.ticks_add(now_ms, TELEMETRY_INTERVAL_MS)
            if link.publish(settings.telemetry_topic, self.telemetry()):
                self.telemetry_sent += 1
            else:
                self.telemetry_skipped += 1
        session = link.session
        if session is not None and session.pending_bytes < LOG_HIGH_WATER_BYTES:
            self._publish_logs(LOG_LINES_PER_TICK)
        for message in link.service():
            if self.on_message is not None:
                self.on_message(message)

    def _publish_logs(self, count: int):
        link = self.mqtt
        relay = self.log_relay
        if link is None or relay is None or link.settings is None:
            return
        lines = relay.take(count)
        for index, line in enumerate(lines):
            if not link.publish(link.settings.logs_topic, line.encode()):
                relay.give_back(lines[index:])
                return
            self.log_lines_sent += 1

    def prepare_for_restart(self):
        """Before a restart, publish the lines that the log relay holds, wait up to RESTART_FLUSH_MS for them to
        leave, and end the MQTT session with a DISCONNECT. Does nothing without a session."""
        link = self.mqtt
        if link is None or link.session is None:
            return
        relay = self.log_relay
        self._publish_logs(0 if relay is None else relay.waiting + 1)
        deadline_ms = time.ticks_add(time.ticks_ms(), RESTART_FLUSH_MS)
        while link.session is not None and link.session.pending_bytes:
            link.service()
            if time.ticks_diff(time.ticks_ms(), deadline_ms) >= 0:
                break
            time.sleep_ms(10)
        link.drop("Miasma is restarting", reconnect_delay_ms=0)

    def _start(self, operation: _Operation):
        self._operation = operation
        self._step()

    def _step(self):
        operation = self._operation
        if operation is None:
            return
        try:
            next(operation.steps)
        except StopIteration as stop:
            self._operation = None
            operation.finished(stop.value)
            return
        except (OSError, ValueError) as error:
            self._operation = None
            operation.failed(describe_error(error))
            return
        if time.ticks_diff(time.ticks_ms(), operation.started_ms) >= OPERATION_TIMEOUT_MS:
            self._abandon(f"it ran past {OPERATION_TIMEOUT_MS // 1000} s")

    def _abandon(self, reason: str):
        operation = self._operation
        if operation is None:
            return
        self._operation = None
        operation.steps.close()
        self.report(f"network: abandoned the {operation.name}, because {reason}")
        operation.failed(f"abandoned because {reason}")

    def _config_checked(self, config: object):
        self.poller.check_succeeded()
        self._config_checked_ms = time.ticks_ms()
        self._config_problem = ""
        if config is None:
            return
        if self.mqtt is not None:
            self.mqtt.apply_settings(config.mqtt)  # pyright: ignore[reportAttributeAccessIssue] - a RemoteConfig
        if self.on_config is not None:
            self.on_config(config)  # pyright: ignore[reportArgumentType] - check_steps() returns RemoteConfig or None

    def _config_failed(self, problem: str):
        delay_ms = self.poller.check_failed()
        self._config_problem = problem
        self.report(f"config: check failed: {problem}; next try in {delay_ms // 1000} s")
