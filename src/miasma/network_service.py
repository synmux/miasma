"""The network service: Wi-Fi and the config file, run in small steps from the loop's background hook.

`run_live_readout()` calls `NetworkService.tick()` whenever no sensor row is due, as it calls the screen's idle hook,
and the heartbeat counts the time under `network`. Each tick polls the Wi-Fi link, which never waits, and then takes
one step of the network operation in progress, or starts the next one that is due. An operation is a generator, as
`miasma.connection` describes, so a step lasts as long as the work in it: a few milliseconds to send or read, a name
lookup of about 100 ms, or one step of a TLS handshake's arithmetic, up to 650 ms on the Presto. syn agreed on
2026-12-17 that a stall of about 2 s every 10 minutes is acceptable.

The only operation so far is the config check, which `miasma.remote_config` describes. It needs verified HTTPS, so it
waits until the DS3231 has set the clock, because mbedtls checks every certificate's dates. An operation is abandoned,
and counts as a failure, when the Wi-Fi link drops or when it runs past OPERATION_TIMEOUT_MS. Abandoning it closes its
generator, which closes its connection.
"""

import time

from micropython import const

from miasma.console import log
from miasma.http_client import http_request
from miasma.remote_config import ConfigPoller

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator
    from typing import Callable, Protocol

    from miasma.http_client import HttpResponse
    from miasma.remote_config import RemoteConfig

    class Link(Protocol):
        """What the service needs of the Wi-Fi link: WifiLink, or a stub in the tests. For the type checker only."""

        @property
        def connected(self) -> bool: ...

        def poll(self, now_ms) -> None: ...

        def status_text(self) -> str: ...


OPERATION_TIMEOUT_MS = const(60_000)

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
    `Monitor.clock_set` does. `on_config(config)` gets each new set of settings from the config file."""

    def __init__(
        self,
        wifi: "Link",
        clock_ready: "Callable[[], bool]",
        poller: "ConfigPoller | None" = None,
        request: "Callable[..., Generator[None, None, HttpResponse]]" = http_request,
        on_config: "Callable[[RemoteConfig], object] | None" = None,
        report: "Callable[[str], object]" = log,
    ):
        self.wifi = wifi
        self.clock_ready = clock_ready
        self.poller = ConfigPoller(report=report) if poller is None else poller
        self.request = request
        self.on_config = on_config
        self.report = report
        self._operation: "_Operation | None" = None
        self._told_about_clock = False
        self._config_checked_ms = None
        self._config_problem = ""

    @property
    def operation_name(self) -> "str | None":
        return None if self._operation is None else self._operation.name

    def tick(self):
        """Poll the Wi-Fi link, then take one step of the operation in progress, or start the next that is due."""
        self.wifi.poll(time.ticks_ms())
        if not self.wifi.connected:
            self._abandon("the Wi-Fi link is down")
            return
        if self._operation is not None:
            self._step()
            return
        if not self.clock_ready():
            if not self._told_about_clock:
                self._told_about_clock = True
                self.report(
                    "network: waiting for the clock, which the DS3231 sets, because HTTPS checks certificate dates"
                )
            return
        if self.poller.due():
            self._start(
                _Operation(
                    CONFIG_CHECK, self.poller.check_steps(self.request), self._config_checked, self._config_failed
                )
            )

    def status_text(self) -> str:
        """One line for the heartbeat: the Wi-Fi link, the config file, and the operation in progress."""
        parts = [self.wifi.status_text()]
        if self._config_checked_ms is None:
            parts.append("config not loaded yet" if self.poller.config is None else "config loaded")
        else:
            minutes = time.ticks_diff(time.ticks_ms(), self._config_checked_ms) // 60_000
            parts.append(f"config checked {minutes} min ago")
        if self._config_problem:
            parts.append(f"last config check failed: {self._config_problem}")
        if self._operation is not None:
            parts.append(f"{self._operation.name} running")
        return ", ".join(parts)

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
        if config is not None and self.on_config is not None:
            self.on_config(config)  # pyright: ignore[reportArgumentType] - check_steps() returns RemoteConfig or None

    def _config_failed(self, problem: str):
        delay_ms = self.poller.check_failed()
        self._config_problem = problem
        self.report(f"config: check failed: {problem}; next try in {delay_ms // 1000} s")
