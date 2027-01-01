"""The network service: Wi-Fi, the config file and MQTT, run in small steps from the loop's background hook.

`run_live_readout()` calls `NetworkService.tick()` whenever no sensor row is due, as it calls the screen's idle hook,
and the heartbeat counts the time under `network`. Each tick polls the Wi-Fi link, which never waits, and then takes
one step of the network operation in progress, or starts the next one that is due. An operation is a generator, as
`miasma.connection` describes, so a step lasts as long as the work in it: a few milliseconds to send or read, which
`miasma.dns` does for a name lookup too, or one step of a TLS handshake's arithmetic, up to about 890 ms on the Presto.
syn agreed on 2026-12-17 that a stall of about 2 s every 10 minutes is acceptable.

One operation runs at a time. Network time, which `miasma.network_time` describes, comes first whenever it is due,
because it needs no clock and the rest do: every other operation needs verified HTTPS or TLS, or settings that came
over it, and mbedtls checks every certificate's dates. So nothing else starts until network time or the DS3231 has
set the clock. Then the config check, which `miasma.remote_config` describes, comes first whenever it is due. The
update check, which `miasma.update_check` describes, comes next, before the trust bundle, because the updater that runs
before the display has only the built-in roots, and a check that needed more would hide that. Then comes the trust
bundle, which `miasma.trust_bundle` describes, so that a broker or a CA file that the new config names can be
verified against every root that a browser trusts. Otherwise the MQTT link, which `miasma.mqtt_link` describes, hands out its next step towards a session: fetching the
broker's CA, or connecting. An operation is
abandoned, and counts as a failure, when the Wi-Fi link drops or when it runs past OPERATION_TIMEOUT_MS. Abandoning it
closes its generator, which closes its connection.

While an MQTT session is up, every tick also publishes the telemetry when `telemetry_interval_ms` has passed, which is
TELEMETRY_INTERVAL_MS unless the config file says otherwise, and up to
LOG_LINES_PER_TICK of the console's lines from the log relay, while the session has less than LOG_HIGH_WATER_BYTES
waiting to go, unless the config file has switched the relay off, as `_apply_config()` below describes. Then it
services the session, which sends, reads and keeps it alive without waiting, and hands each message from the commands
topic to `on_message`. A lost Wi-Fi link ends the session.

Every message that goes out says which Presto sent it, because several share the topics. `device` holds the name that
the config file gives this one, and its identifier until then, as `miasma.device_identity` describes. The config check
comes before the first session, so a Presto that can reach the file has its name by the time it says anything.

A message from the commands topic reaches `on_message` only when the session is `authenticated`, because the broker
took the credentials in secrets.py, or when the config file's `allow_commands` is true. syn asked for this on
2026-12-19, so that nobody on a broker that takes anyone, such as the built-in test.mosquitto.org, can command the
Presto, while the private broker never depends on the file. Every other message is refused unread and counted in
`commands_refused`, and the first in each session is logged, so that a stream of them cannot flood the log.

New settings from the config file apply without a restart. `_config_checked()` gives the MQTT settings to the MqttLink,
which ends the session when they differ, and then calls `_apply_config()` for the settings that the service uses
itself, which leave the session alone. `_apply_config()` never raises, because it runs outside the operation's error
handler, so a fault in it counts as a network fault, and the poller, which already holds the new config, never offers
it again. Whatever else a config check brings goes to `on_config`. The `check_config` command's action
calls `request_config_check()`, which makes the config check due at the next tick that no other operation holds. That
check says how it ended, and a routine one that finds nothing new stays silent.

At the start of each tick the update check says whether the Presto should restart, for an update or because updates have
stopped coming. That needs no Wi-Fi link, because a lost one can be the reason. `on_update` then does the restart.

Nothing in the network may stop the monitor. An Exception that escapes anything a tick calls, whether a fault in the
Wi-Fi interface, the telemetry, a command's action or a bug, is logged with its type and message. The tick then
abandons the operation in progress, ends the MQTT session, and rests the network for FAULT_PAUSE_MS. The heartbeat
counts these faults. KeyboardInterrupt is not an Exception, so mpremote's Ctrl-C still stops Miasma.
"""

import time

from micropython import const

from miasma.connection import describe_error
from miasma.console import log
from miasma.http_client import http_request
from miasma.local_time import utc_stamp
from miasma.telemetry import TELEMETRY_INTERVAL_MS

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable, Protocol

    from miasma.device_identity import DeviceIdentity
    from miasma.http_client import HttpResponse
    from miasma.log_relay import LogRelay
    from miasma.mqtt import InboundMessage
    from miasma.mqtt_link import MqttLink
    from miasma.network_time import NetworkTime
    from miasma.remote_config import ConfigPoller, RemoteConfig
    from miasma.trust_bundle import TrustBundle
    from miasma.update_check import UpdateCheck

    class Link(Protocol):
        """What the service needs of the Wi-Fi link: WifiLink, or a stub in the tests. For the type checker only."""

        @property
        def connected(self) -> bool: ...

        def poll(self, now_ms) -> None: ...

        def status_text(self) -> str: ...


OPERATION_TIMEOUT_MS = const(60_000)
FAULT_PAUSE_MS = const(30_000)
LOG_LINES_PER_TICK = const(20)
LOG_HIGH_WATER_BYTES = const(4_096)
# The longest `prepare_for_restart()` waits for the waiting lines to leave.
RESTART_FLUSH_MS = const(500)

CONFIG_CHECK = "config check"
NETWORK_TIME = "network time"
TRUST_BUNDLE = "trust bundle"
UPDATE_CHECK = "update check"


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


def _clock_error(offset_s: int) -> str:
    """How far the clock was out before network time set it, in words."""
    if offset_s == 0:
        return "the clock was right"
    return f"the clock was {abs(offset_s)} s {'slow' if offset_s > 0 else 'fast'}"


class NetworkService:
    """Runs the network's work from the loop. `clock_ready()` says whether the clock holds the real time, as
    `Monitor.clock_set` does. `device` is this Presto's identity, which takes its name from the config file and goes with
    every log line. `poller` checks the config file. `on_config(config)` gets each new set of settings from that file,
    after `mqtt`, the MqttLink, and the service itself have taken what they use. `telemetry()` returns the telemetry
    message's bytes, and `log_relay` holds the console's lines for MQTT. `on_update(reason, words)` restarts the Presto
    when `update_check` says that it should. Without an `update_check`, updates are off."""

    def __init__(
        self,
        wifi: "Link",
        clock_ready: "Callable[[], bool]",
        device: "DeviceIdentity",
        poller: "ConfigPoller",
        request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
        on_config: "Callable[[RemoteConfig], object] | None" = None,
        report: "Callable[[str], object]" = log,
        mqtt: "MqttLink | None" = None,
        telemetry: "Callable[[], bytes] | None" = None,
        log_relay: "LogRelay | None" = None,
        on_message: "Callable[[InboundMessage], object] | None" = None,
        network_time: "NetworkTime | None" = None,
        on_network_time: "Callable[[int], object] | None" = None,
        trust_bundle: "TrustBundle | None" = None,
        update_check: "UpdateCheck | None" = None,
        on_update: "Callable[[int, str], object] | None" = None,
    ):
        self.wifi = wifi
        self.clock_ready = clock_ready
        self.device = device
        self.poller = poller
        self.request = request
        self.on_config = on_config
        self.report = report
        self.mqtt = mqtt
        self.telemetry = telemetry
        self.log_relay = log_relay
        self.on_message = on_message
        self.network_time = network_time
        self.on_network_time = on_network_time
        self.trust_bundle = trust_bundle
        self.update_check = update_check
        self.on_update = on_update
        self.telemetry_sent = 0
        self.telemetry_skipped = 0
        self.log_lines_sent = 0
        # Whether the console's lines go to the logs topic: the config file's `mqtt.logs.enabled`, true until it says
        # otherwise. The relay keeps its newest lines while this is False.
        self.relay_logs = True
        # Whether commands may come from a broker that took no credentials: the config file's `allow_commands`, false
        # until it says otherwise. An authenticated session takes them whatever this says.
        self.allow_commands = False
        # The messages on the commands topic that were refused, and the session whose first refusal was logged.
        self.commands_refused = 0
        self._refusal_logged_session = None
        # The milliseconds between telemetry messages: TELEMETRY_INTERVAL_MS, until the config file's
        # `mqtt.telemetry.interval_s` names another.
        self.telemetry_interval_ms = TELEMETRY_INTERVAL_MS
        self._next_telemetry_ms = None
        # The session that the last telemetry went to, so that each new session gets the telemetry at once.
        self._telemetry_session = None
        self._slowest_tick_ms = 0
        self.faults = 0
        self._paused_until_ms = None
        self._operation: "_Operation | None" = None
        self._told_about_clock = False
        # Whether the `check_config` command has asked for a check that has not ended yet.
        self._config_check_requested = False
        # When the last config check succeeded, as a `time.ticks_ms()` value, and why the last one failed, or "".
        self.config_checked_ms = None
        self.config_problem = ""
        # The server that last set the clock, or None.
        self.time_server: "str | None" = None

    @property
    def operation_name(self) -> "str | None":
        return None if self._operation is None else self._operation.name

    @property
    def paused(self) -> bool:
        """Whether the network rests after a fault."""
        return self._paused_until_ms is not None

    def tick(self):
        """Poll the Wi-Fi link, take one step of the operation in progress or start the next that is due, and keep the
        MQTT session going. The slowest tick since the last status text goes into it."""
        started_ms = time.ticks_ms()
        if self._paused_until_ms is not None:
            if time.ticks_diff(started_ms, self._paused_until_ms) < 0:
                return
            self._paused_until_ms = None
        try:
            self._tick()
        except Exception as error:  # noqa: BLE001 - nothing in the network may stop the monitor, as the docstring says
            self._recover_from_fault(error)
        finally:
            self._slowest_tick_ms = max(self._slowest_tick_ms, time.ticks_diff(time.ticks_ms(), started_ms))

    def _recover_from_fault(self, error: Exception):
        self.faults += 1
        self.report(
            f"network: {describe_error(error)}; dropping the operation and the MQTT session, and pausing for"
            f" {FAULT_PAUSE_MS // 1000} s"
        )
        operation = self._operation
        self._operation = None
        if operation is not None:
            self._without_raising("closing the operation", operation.steps.close)
            # The fault counts as the operation's failure, so that it backs off as a failure does, rather than
            # starting again, a trust bundle's 189 KB download included, after every pause.
            problem = describe_error(error)
            self._without_raising("counting the failure", lambda: operation.failed(problem))
        mqtt = self.mqtt
        if mqtt is not None:
            self._without_raising("ending the MQTT session", lambda: mqtt.drop("a fault in the network code"))
        self._paused_until_ms = time.ticks_add(time.ticks_ms(), FAULT_PAUSE_MS)

    def _tick(self):
        update_check = self.update_check
        if update_check is not None and self.on_update is not None:
            wanted = update_check.restart_wanted()
            if wanted is not None:
                self.on_update(*wanted)
                return
        self.wifi.poll(time.ticks_ms())
        if not self.wifi.connected:
            self._abandon("the Wi-Fi link is down")
            if self.mqtt is not None:
                self.mqtt.drop("the Wi-Fi link is down", reconnect_delay_ms=0)
            return
        if self._operation is not None:
            self._step()
        else:
            self._start_next()
        self._serve_mqtt()

    def _without_raising(self, what: str, action: "Callable[[], object]"):
        """Run a step of the recovery, and log a fault in it rather than raise from the recovery too."""
        try:
            action()
        except Exception as error:  # noqa: BLE001 - the recovery must not stop the monitor either
            self.report(f"network: {describe_error(error)} while {what}")

    def status_text(self) -> str:
        """One line for the heartbeat: the Wi-Fi link, the config file, MQTT, the operation in progress, and the
        slowest tick since the last call. It never raises, because the heartbeat calls it from the loop."""
        try:
            return self._status_text()
        except Exception as error:  # noqa: BLE001 - the heartbeat must not stop the monitor
            return f"network status unavailable: {describe_error(error)}"

    def _status_text(self) -> str:
        parts = [self.wifi.status_text()]
        network_time = self.network_time
        if network_time is not None:
            if network_time.synced_ms is None:
                parts.append("time not synced yet")
            else:
                minutes = time.ticks_diff(time.ticks_ms(), network_time.synced_ms) // 60_000
                parts.append(f"time synced {minutes} min ago")
        if self.config_checked_ms is None:
            parts.append("config not loaded yet" if self.poller.config is None else "config loaded")
        else:
            minutes = time.ticks_diff(time.ticks_ms(), self.config_checked_ms) // 60_000
            parts.append(f"config checked {minutes} min ago")
        if self.config_problem:
            parts.append(f"last config check failed: {self.config_problem}")
        if self.update_check is not None:
            parts.append(self.update_check.status_text())
        bundle = self.trust_bundle
        if bundle is not None:
            loaded = bundle.certificate_count
            parts.append(f"trust bundle {loaded} roots" if loaded else "trust bundle not loaded")
        if self.mqtt is not None:
            parts.append(self.mqtt.status_text())
            parts.append(f"telemetry {self.telemetry_sent} sent, {self.telemetry_skipped} skipped")
            parts.append(f"{self.log_lines_sent} log lines sent")
        if not self.relay_logs:
            parts.append("log relay off")
        if self.commands_refused:
            parts.append(f"{self.commands_refused} command{'' if self.commands_refused == 1 else 's'} refused")
        if self._operation is not None:
            parts.append(f"{self._operation.name} running")
        if self.faults:
            parts.append(f"{self.faults} fault{'' if self.faults == 1 else 's'}")
        if self._paused_until_ms is not None:
            parts.append("paused after a fault")
        parts.append(f"slowest tick {self._slowest_tick_ms} ms")
        self._slowest_tick_ms = 0
        return ", ".join(parts)

    def _start_next(self):
        network_time = self.network_time
        if network_time is not None and network_time.due():
            self._start(_Operation(NETWORK_TIME, network_time.sync_steps(), self._time_synced, self._time_failed))
            return
        if not self.clock_ready():
            if not self._told_about_clock:
                self._told_about_clock = True
                self.report(
                    "network: waiting for the clock, which network time or the DS3231 sets, because HTTPS checks"
                    " certificate dates"
                )
            return
        if self.poller.due():
            steps = self.poller.check_steps(self.request)
            self._start(_Operation(CONFIG_CHECK, steps, self._config_checked, self._config_failed))
            return
        update_check = self.update_check
        if update_check is not None and update_check.due():
            steps = update_check.check_steps(self.request)
            self._start(_Operation(UPDATE_CHECK, steps, update_check.check_succeeded, update_check.check_failed))
            return
        bundle = self.trust_bundle
        if bundle is not None and bundle.due():
            steps = bundle.refresh_steps(self.request)
            self._start(_Operation(TRUST_BUNDLE, steps, self._bundle_checked, self._bundle_failed))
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
            self._next_telemetry_ms is None
            or link.session is not self._telemetry_session
            or time.ticks_diff(now_ms, self._next_telemetry_ms) >= 0
        ):
            self._next_telemetry_ms = time.ticks_add(now_ms, self.telemetry_interval_ms)
            self._telemetry_session = link.session
            if link.publish(settings.telemetry_topic, self.telemetry()):
                self.telemetry_sent += 1
            else:
                self.telemetry_skipped += 1
        session = link.session
        if session is not None and session.pending_bytes < LOG_HIGH_WATER_BYTES:
            self._publish_logs(LOG_LINES_PER_TICK)
        for message in link.service():
            if not (link.authenticated or self.allow_commands):
                self._refuse(link, message)
            elif self.on_message is not None:
                self.on_message(message)

    def _refuse(self, link: "MqttLink", message: "InboundMessage"):
        """Count a message on the commands topic that may not reach the handler, and log the first in each session."""
        self.commands_refused += 1
        if link.session is self._refusal_logged_session:
            return
        self._refusal_logged_session = link.session
        self.report(
            f"commands: refused a message on {message.topic}, because the broker took no credentials and the config "
            "file does not set allow_commands to true; later ones in this session are counted, not logged"
        )

    def _publish_logs(self, count: int):
        link = self.mqtt
        relay = self.log_relay
        if not self.relay_logs or link is None or relay is None or link.settings is None:
            return
        lines = relay.take(count)
        for index, line in enumerate(lines):
            if not link.publish(link.settings.logs_topic, self.device.tagged_line(line)):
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

    def _time_synced(self, result: object):
        host, time_ms = result  # pyright: ignore[reportGeneralTypeIssues] - sync_steps() returns this tuple
        epoch_s = (time_ms + 500) // 1000
        previous_s = int(time.time())
        if self.network_time is not None:
            self.network_time.succeeded()
        self.time_server = host
        if self.on_network_time is not None:
            self.on_network_time(epoch_s)
        self.report(
            f"network time: set the clock to {utc_stamp(epoch_s)} from {host}; {_clock_error(epoch_s - previous_s)}"
        )

    def _time_failed(self, problem: str):
        if self.network_time is None:
            return
        delay_ms = self.network_time.failed()
        self.report(f"network time: {problem}; next try in {delay_ms // 1000} s")

    def request_config_check(self):
        """The `check_config` command: make the config check due at the next tick that no other operation holds,
        instead of at the end of its interval, and have the check say how it ended. It only sets flags, so it returns
        at once and cannot fail. A check already running answers the request."""
        self._config_check_requested = True
        self.poller.check_now()

    def request_update_check(self):
        """The `check_update` command: make the update check due at the next tick that no other operation holds, and
        have it say how it ended. It only sets a flag, and only the manifest says what to install."""
        if self.update_check is None:
            self.report(
                "update: off, because Miasma runs without its boot stage, or secrets.py lacks UPDATE_KEY or an"
                " UPDATE_URL with https"
            )
            return
        self.update_check.request_check()

    def _config_checked(self, config: object):
        commanded = self._config_check_requested
        self._config_check_requested = False
        self.poller.check_succeeded()
        self.config_checked_ms = time.ticks_ms()
        self.config_problem = ""
        if config is None:
            if commanded:
                self.report("config: checked as the commands topic asked; the settings in use are current")
            return
        if self.mqtt is not None:
            self.mqtt.apply_settings(config.mqtt)  # pyright: ignore[reportAttributeAccessIssue] - a RemoteConfig
        self._apply_config(config)  # pyright: ignore[reportArgumentType] - check_steps() returns RemoteConfig or None
        if self.on_config is not None:
            self.on_config(config)  # pyright: ignore[reportArgumentType] - check_steps() returns RemoteConfig or None

    def _apply_config(self, config: "RemoteConfig"):
        """Apply the settings that the service itself uses. It never raises. A fault here reaches `tick()`'s handler,
        which counts it as a network fault, and the poller already holds this config, so nothing applies it again."""
        wanted_relay_logs = config.relay_logs
        wanted_interval_s = config.telemetry_interval_s
        wanted_allow_commands = config.allow_commands
        device_names = config.device_names
        # First, so that the lines which go out as the relay is switched off carry the new name.
        self._without_raising("applying the devices' names", lambda: self.device.apply_names(device_names))
        self._without_raising("applying the log relay setting", lambda: self._apply_relay_logs(wanted_relay_logs))
        self._without_raising(
            "applying the telemetry interval", lambda: self._apply_telemetry_interval(wanted_interval_s)
        )
        self._without_raising("applying allow_commands", lambda: self._apply_allow_commands(wanted_allow_commands))

    def _apply_allow_commands(self, wanted: bool):
        """Take commands from any broker, or only from one that took the credentials, as the config file says. The
        setting is in place before the line that reports it, so a fault in the report changes nothing."""
        if wanted == self.allow_commands:
            return
        self.allow_commands = wanted
        if wanted:
            self.report("config: MQTT commands allowed from any broker, as the config file asks")
        else:
            self.report(
                "config: MQTT commands only from a broker that took Miasma's credentials, because the config file does "
                "not set allow_commands to true"
            )

    def _apply_relay_logs(self, wanted: bool):
        if wanted == self.relay_logs:
            return
        if wanted:
            self.relay_logs = True
            self.report("config: MQTT log relay on, as the config file asks")
            return
        # The last chance to send what waits, the line that says why the log stops included, so that the broker's log
        # explains its own end. A fault in that still ends in the switch, because the file is not read again.
        try:
            self.report("config: MQTT log relay off, as the config file asks")
            relay = self.log_relay
            self._publish_logs(0 if relay is None else relay.waiting + 1)
        finally:
            self.relay_logs = False

    def _apply_telemetry_interval(self, wanted_s: "int | None"):
        """Use the config file's seconds between telemetry messages, or TELEMETRY_INTERVAL_MS when the file has none.
        A change sends one message at once, so the new schedule starts from it."""
        wanted_ms = TELEMETRY_INTERVAL_MS if wanted_s is None else wanted_s * 1_000
        if wanted_ms == self.telemetry_interval_ms:
            return
        self.telemetry_interval_ms = wanted_ms
        self._next_telemetry_ms = None
        if wanted_s is None:
            self.report(f"config: telemetry every {TELEMETRY_INTERVAL_MS // 1_000} s, the default")
        else:
            self.report(f"config: telemetry every {wanted_s} s, as the config file asks")

    def _config_failed(self, problem: str):
        """Take in a config check that failed. The log and the engineering screen get `problem` without the address,
        which is a value from secrets.py."""
        if self.poller.url is not None:
            problem = problem.replace(self.poller.url, "the config file")
        self._config_check_requested = False
        delay_ms = self.poller.check_failed()
        self.config_problem = problem
        self.report(f"config: check failed: {problem}; next try in {delay_ms // 1000} s")

    def _bundle_checked(self, _loaded: object):
        if self.trust_bundle is not None:
            self.trust_bundle.check_succeeded()

    def _bundle_failed(self, problem: str):
        if self.trust_bundle is None:
            return
        delay_ms = self.trust_bundle.check_failed(problem)
        self.report(
            f"trust: check failed: {problem}; next try in {delay_ms // 1000} s, with the built-in roots meanwhile"
        )
