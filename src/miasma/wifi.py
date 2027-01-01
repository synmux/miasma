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

The firmware gives every Presto the same name on the network, "PPP2", for the router's list and for mDNS. So
`name_station()` gives each its own. The driver reads the name when the station starts, which `presto.Presto()` does,
so it must come before both that and `open_station()`.
"""

import time

from micropython import const

from miasma.console import log
from miasma.device_identity import identifier_from, read_unique_id

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, TypeVar

    Answer = TypeVar("Answer")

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
    STAT_CONNECT_FAIL: "the access point refused the join or did not answer it",
    STAT_NO_AP_FOUND: "no access point answered",
    STAT_WRONG_PASSWORD: "wrong password",
}

STATUS_POLL_INTERVAL_MS = const(500)
JOIN_TIMEOUT_MS = const(60_000)
RETRY_DELAYS_MS = (5_000, 15_000, 30_000, 60_000, 120_000, 300_000)

DOWN = "down"
JOINING = "joining"
UP = "up"


def name_station():
    """Give this Presto a name of its own on the network, such as miasma-0abb01, before its station starts."""
    import network

    network.hostname("miasma-" + identifier_from(read_unique_id()))


def open_station():
    """Name the Presto on the network, and return its Wi-Fi station interface, `network.WLAN(network.STA_IF)`."""
    import network

    name_station()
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
        # The joins started, the joins that worked, and the links lost.
        self.tries = 0
        self.joins = 0
        self.drops = 0
        self.last_failure = ""
        # The Wi-Fi test on the engineering screen shortens them while it runs, as `miasma.wifi_test` explains.
        self.retry_delays_ms: "tuple[int, ...]" = RETRY_DELAYS_MS
        self._failures_in_a_row = 0
        self._next_attempt_ms = None
        self._next_status_ms = 0
        self._join_started_ms = 0
        # How long the latest join has taken, or took before it worked or failed.
        self.join_ms = 0
        self._now_ms = 0
        # When the link last came up, as a `time.ticks_ms()` value.
        self.joined_ms = 0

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
            delay_ms = self.retry_delays_ms[0]
            self._next_attempt_ms = time.ticks_add(now_ms, delay_ms)
            self.report(f"wifi: lost the link, status {status}; joining again in {delay_ms // 1000} s")

    def join_afresh(self, now_ms):
        """Give up any join under way and any wait for the next one, and join at the next `poll()`, with the waits
        between tries starting again from the first. Does nothing while the link is up."""
        if self.state == UP:
            return
        if self.state == JOINING:
            self._disconnect()
        self.state = DOWN
        self._failures_in_a_row = 0
        self._next_attempt_ms = now_ms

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

    # The link's details, for the engineering screen. Each reads the interface and returns None when it cannot, because
    # the screen runs from the loop, outside the network service's fault shield, and must never stop the monitor.

    def network_name(self) -> "str | None":
        """The name of the network joined. Only the screen shows it: never log it, as the module's docstring says."""
        return self._ask(lambda: self.wlan.config("ssid"))

    def signal_dbm(self) -> "int | None":
        return self._ask(lambda: self.wlan.status("rssi"))

    def channel(self) -> "int | None":
        return self._ask(lambda: self.wlan.config("channel"))

    def address_and_mask(self) -> "tuple[str, str] | None":
        answer = self._ask(lambda: self.wlan.ipconfig("addr4"))
        return None if answer is None else (answer[0], answer[1])

    def gateway(self) -> "str | None":
        return self._ask(lambda: self.wlan.ipconfig("gw4"))

    def mac_address(self) -> "str | None":
        mac = self._ask(lambda: self.wlan.config("mac"))
        return None if mac is None else ":".join(f"{byte:02x}" for byte in mac)

    def next_join_in_s(self) -> "int | None":
        """Seconds until the next join while the link is down and one is scheduled, or None."""
        if self.state != DOWN or self._next_attempt_ms is None:
            return None
        return max(0, time.ticks_diff(self._next_attempt_ms, self._now_ms)) // 1000

    def up_for_ms(self) -> "int | None":
        """How long the link has been up, or None while it is not."""
        if self.state != UP:
            return None
        return time.ticks_diff(self._now_ms, self.joined_ms)

    def _ask(self, question: "Callable[[], Answer]") -> "Answer | None":
        try:
            return question()
        except Exception:  # noqa: BLE001 - a detail the interface cannot give must never stop the monitor
            return None

    def _start_join(self, now_ms):
        self.state = JOINING
        self.tries += 1
        self._join_started_ms = now_ms
        self.join_ms = 0
        self._next_status_ms = time.ticks_add(now_ms, STATUS_POLL_INTERVAL_MS)
        try:
            self.wlan.active(True)
            self.wlan.connect(self.ssid, self.password)
        except OSError as error:
            self._fail(now_ms, f"connect() raised {error}")

    def _follow_join(self, now_ms, status: int):
        elapsed_ms = time.ticks_diff(now_ms, self._join_started_ms)
        self.join_ms = elapsed_ms
        if status == STAT_GOT_IP:
            self.state = UP
            self.joined_ms = now_ms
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

    def _disconnect(self):
        try:
            self.wlan.disconnect()
        except OSError:
            pass

    def _fail(self, now_ms, reason: str):
        self._disconnect()
        delay_ms = self.retry_delays_ms[min(self._failures_in_a_row, len(self.retry_delays_ms) - 1)]
        self._failures_in_a_row += 1
        self.state = DOWN
        self.last_failure = reason
        self._next_attempt_ms = time.ticks_add(now_ms, delay_ms)
        self.report(f"wifi: join failed, {reason}; next try in {delay_ms // 1000} s")
