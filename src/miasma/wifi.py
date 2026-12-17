"""Wi-Fi: joining the network named in secrets.py, and keeping the link up, without ever waiting for it.

The firmware's `ezwifi.connect()` would do the join, but it runs asyncio to completion, with up to 10 attempts of up to
60 s each, so it can hold the whole loop for minutes. `WifiLink` drives the same station interface instead. It calls
`connect()`, which returns at once, and then reads `status()` from the loop's idle hook, at most every
STATUS_POLL_INTERVAL_MS, until the link comes up or fails.

On the development Presto on 2026-12-17, at about −84 dBm, a join took 3 s to associate and up to 20 s more for DHCP
to answer, and one attempt ended in `STAT_NO_AP_FOUND` with the access point in plain sight. So a failed join waits
RETRY_DELAYS_MS before the next attempt, each delay longer than the last, and a lost link is joined again after the
first of them. A join that has not finished after JOIN_TIMEOUT_MS counts as failed.

The log names the reason for each failure and the signal strength of each join, never the network's name or password,
because the log also goes to MQTT.
"""

import time

from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

# The station interface's link states, as `network.WLAN.status()` gives them on the Presto's CYW43. The firmware names
# all but 2, the CYW43's state after it has joined and before DHCP has given it an address.
STAT_IDLE = const(0)
STAT_CONNECTING = const(1)
LINK_NO_ADDRESS = const(2)
STAT_GOT_IP = const(3)
STAT_CONNECT_FAIL = const(-1)
STAT_NO_AP_FOUND = const(-2)
STAT_WRONG_PASSWORD = const(-3)

FAILURE_REASONS = {
    STAT_CONNECT_FAIL: "the access point refused the join",
    STAT_NO_AP_FOUND: "no access point answered",
    STAT_WRONG_PASSWORD: "wrong password",
}

STATUS_POLL_INTERVAL_MS = const(500)
JOIN_TIMEOUT_MS = const(60_000)
RETRY_DELAYS_MS = (5_000, 15_000, 30_000, 60_000, 120_000, 300_000)

DOWN = "down"
JOINING = "joining"
UP = "up"


def read_credentials(module_name: str = "secrets") -> "tuple[str, str] | None":
    """Return (WIFI_SSID, WIFI_PASSWORD) from the module `module_name`, or None when it is missing or either is
    empty. The tests name a module of their own, so that they never read the real secrets.py."""
    try:
        module = __import__(module_name)
    except ImportError:
        return None
    ssid = getattr(module, "WIFI_SSID", "")
    password = getattr(module, "WIFI_PASSWORD", "")
    if not ssid or not password:
        return None
    return ssid, password


def open_station():
    """Return the Presto's Wi-Fi station interface, `network.WLAN(network.STA_IF)`."""
    import network

    return network.WLAN(network.STA_IF)


class WifiLink:
    """The Wi-Fi link: `poll(now_ms)` from the loop joins, notices a join's end, and notices a lost link. `wlan` is
    the station interface, or a fake in the tests."""

    def __init__(self, wlan, ssid: str, password: str, report: "Callable[[str], object]" = log):
        self.wlan = wlan
        self.ssid = ssid
        self.password = password
        self.report = report
        self.state = DOWN
        self.joins = 0
        self.drops = 0
        self.last_failure = ""
        self._failures_in_a_row = 0
        self._next_attempt_ms = None
        self._next_status_ms = 0
        self._join_started_ms = 0
        self._now_ms = 0

    @property
    def connected(self) -> bool:
        return self.state == UP

    def poll(self, now_ms):
        """Start a join when one is due, and read the link's status when STATUS_POLL_INTERVAL_MS has passed. Never
        waits."""
        self._now_ms = now_ms
        if self.state == DOWN:
            if self._next_attempt_ms is None or time.ticks_diff(now_ms, self._next_attempt_ms) >= 0:
                self._start_join(now_ms)
            return
        if time.ticks_diff(now_ms, self._next_status_ms) < 0:
            return
        self._next_status_ms = time.ticks_add(now_ms, STATUS_POLL_INTERVAL_MS)
        status = self.wlan.status()
        if self.state == JOINING:
            self._follow_join(now_ms, status)
        elif status != STAT_GOT_IP:
            self.drops += 1
            self.state = DOWN
            self._next_attempt_ms = time.ticks_add(now_ms, RETRY_DELAYS_MS[0])
            self.report(f"wifi: lost the link, status {status}; joining again in {RETRY_DELAYS_MS[0] // 1000} s")

    def status_text(self) -> str:
        """One phrase for the heartbeat: the state, and the signal strength while the link is up."""
        if self.state == UP:
            return f"wifi up {self.wlan.status('rssi')} dBm"
        if self.state == JOINING:
            return f"wifi joining {time.ticks_diff(self._now_ms, self._join_started_ms) // 1000} s"
        if self._next_attempt_ms is None:
            return "wifi down"
        wait_s = max(0, time.ticks_diff(self._next_attempt_ms, self._now_ms)) // 1000
        reason = f" ({self.last_failure})" if self.last_failure else ""
        return f"wifi down, next join in {wait_s} s{reason}"

    def _start_join(self, now_ms):
        self.state = JOINING
        self._join_started_ms = now_ms
        self._next_status_ms = time.ticks_add(now_ms, STATUS_POLL_INTERVAL_MS)
        try:
            self.wlan.active(True)
            self.wlan.connect(self.ssid, self.password)
        except OSError as error:
            self._fail(now_ms, f"connect() raised {error}")

    def _follow_join(self, now_ms, status: int):
        elapsed_ms = time.ticks_diff(now_ms, self._join_started_ms)
        if status == STAT_GOT_IP:
            self.state = UP
            self.joins += 1
            self._failures_in_a_row = 0
            self.last_failure = ""
            address = self.wlan.ipconfig("addr4")[0]
            self.report(f"wifi: joined in {elapsed_ms} ms at {self.wlan.status('rssi')} dBm, address {address}")
            return
        reason = FAILURE_REASONS.get(status)
        if reason is None and elapsed_ms >= JOIN_TIMEOUT_MS:
            reason = f"timed out after {elapsed_ms // 1000} s at status {status}"
        if reason is not None:
            self._fail(now_ms, reason)

    def _fail(self, now_ms, reason: str):
        try:
            self.wlan.disconnect()
        except OSError:
            pass
        delay_ms = RETRY_DELAYS_MS[min(self._failures_in_a_row, len(RETRY_DELAYS_MS) - 1)]
        self._failures_in_a_row += 1
        self.state = DOWN
        self.last_failure = reason
        self._next_attempt_ms = time.ticks_add(now_ms, delay_ms)
        self.report(f"wifi: join failed, {reason}; next try in {delay_ms // 1000} s")
