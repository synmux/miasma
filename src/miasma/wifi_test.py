"""The engineering screen's Wi-Fi test: it joins over and over, shows what the radio hears, and says why a join fails.

syn asked for it on 2026-12-31, to find out which settings of an access point keep the Presto from joining: change a
setting, and watch what the next try says. `start()` and `stop()` are the button on the screen's Wi-Fi tab.

`WifiTest` stands between the network service and the `WifiLink`, and passes everything through while it is not
running. While it runs, each try has the same three steps:

1. Scan for the network's name with `miasma.wifi_scan`, so that the signal shows without a join, for every access
   point that sends the name.
2. Join as the link always does, with the radio's trace on, and log each step that `miasma.wifi_events` can put in
   words.
3. After a failure, wait TEST_RETRY_DELAY_MS, however many tries have failed. The link alone would wait up to 5
   minutes.

Once a join works, the test leaves the link up, so NTP, the config file and MQTT carry on as usual, and it joins again
if the link drops. `stop()` hands the link back in whatever state it is in. A link that is up stays up, and one that
is down joins at once and then waits as usual.

`lines` is the test's log, each line behind the seconds since the test began. Every line goes to `report` as well, and
so to the card log, which keeps it for later. No line names the network or gives an access point's whole address,
because the log also goes to MQTT, and an address can be looked up on a map.
"""

import time

from micropython import const

from miasma.console import log
from miasma.wifi import DOWN, JOIN_TIMEOUT_MS, RETRY_DELAYS_MS, UP, WifiLink
from miasma.wifi_events import NO_ANSWER, NOT_FAILURES, RadioTrace, describe_event
from miasma.wifi_scan import NameScan

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.wifi_scan import AccessPoint

# The wait between a failed join and the next.
TEST_RETRY_DELAY_MS = const(3_000)
# A join that works took 0.5 s to 33 s on the weak network of 2026-12, most of it DHCP.
TEST_JOIN_TIMEOUT_MS = const(30_000)
KEPT_LINES = const(40)

# What NO_ANSWER means when the scan just before the join heard the access point: it sends its beacon, but either it
# ignores the Presto or one of them does not hear the other.
HEARD_BUT_NO_ANSWER = "in range, but no answer came from the access point"


class WifiTest:
    """The Wi-Fi link, and the test that can take it over. The network service polls this in place of the link."""

    def __init__(self, link: WifiLink, trace: RadioTrace, report: "Callable[[str], object]" = log):
        self.link = link
        self.trace = trace
        self.report = report
        self.running = False
        self.tries = 0
        # The access points with the network's name in the latest scan, strongest first.
        self.heard: "list[AccessPoint]" = []
        # The scans that have ended, and how many of them heard the network.
        self.scans = 0
        self.scans_heard = 0
        self.lines: "list[str]" = []
        self.added = 0
        self._started_ms = 0
        self._scan = NameScan(link.wlan, link.ssid.encode())
        # Between a scan's start and its end, and from its end until the join that follows it.
        self._scanning = False
        self._scanned = False
        # Whether the radio has said why the join under way failed, or why the link that was up was lost.
        self._explained = False
        self._last_event = ""
        self._event_repeats = 0

    # What the network service uses

    @property
    def connected(self) -> bool:
        return self.link.connected

    def status_text(self) -> str:
        return self.link.status_text()

    def poll(self, now_ms):
        """Move the link on, and while the test runs, scan before each join and log what the radio says of it."""
        if not self.running:
            self.link.poll(now_ms)
            return
        state_before = self.link.state
        if state_before == DOWN and not self._scanned:
            self._follow_scan(now_ms)
            return
        tries_before = self.link.tries
        self.link.poll(now_ms)
        started = self.link.tries != tries_before
        if started:
            self.tries += 1
            self._explained = False
            self._last_event = ""
            self._add(now_ms, f"try {self.tries}")
        events = self.trace.read_events()
        if state_before != DOWN:
            self._log_events(now_ms, events)
        if started or self.link.state != state_before:
            self._log_change(now_ms, state_before)

    # What the screen uses

    def start(self, now_ms):
        if self.running:
            return
        self.running = True
        self.tries = 0
        self.heard = []
        self.scans = 0
        self.scans_heard = 0
        self.lines = []
        self._started_ms = now_ms
        self._scanning = False
        self._scanned = False
        self.link.retry_delays_ms = (TEST_RETRY_DELAY_MS,)
        self.link.join_timeout_ms = TEST_JOIN_TIMEOUT_MS
        self.link.join_afresh(now_ms)
        self.trace.start()
        self.report("wifi test: started")
        if self.link.state == UP:
            self._add(now_ms, f"already joined at {self.link.signal_dbm()} dBm")

    def stop(self, now_ms):
        if not self.running:
            return
        self.running = False
        self.trace.stop()
        self.link.retry_delays_ms = RETRY_DELAYS_MS
        self.link.join_timeout_ms = JOIN_TIMEOUT_MS
        self.link.join_afresh(now_ms)
        self._add(now_ms, f"stopped after {self.tries} {'try' if self.tries == 1 else 'tries'}")

    def signal_dbm(self) -> "int | None":
        """The link's signal strength while it is up, and otherwise that of the strongest access point with the
        network's name in the latest scan. None when nothing has been heard."""
        if self.link.state == UP:
            return self.link.signal_dbm()
        return self.heard[0].dbm if self.heard else None

    # The steps of a try

    def _follow_scan(self, now_ms):
        """Start a scan, or see whether the one under way has ended."""
        if not self._scanning:
            self._scan.start(now_ms)
            self._scanning = True
            return
        heard = self._scan.poll(now_ms)
        if heard is None:
            return
        self._scanning = False
        self._scanned = True
        self.heard = heard
        self.scans += 1
        if heard:
            self.scans_heard += 1
            self._add(now_ms, f"heard {len(heard)} with this name, best {heard[0].dbm} dBm")
        else:
            self._add(now_ms, "heard no access point with this name")

    def _log_events(self, now_ms, events: "list[tuple[int, str, int, int]]"):
        """Log what the radio said of a join. The caller drops what it says while the link is down, which is only the
        link leaving after a failure."""
        for event in events:
            text = describe_event(*event)
            if text is None:
                continue
            if text == NO_ANSWER and self.heard:
                text = HEARD_BUT_NO_ANSWER
            if text not in NOT_FAILURES:
                self._explained = True
            if text == self._last_event:
                self._event_repeats += 1
                self._replace_last(f"{text} x{self._event_repeats}")
                continue
            self._last_event = text
            self._event_repeats = 1
            self._add(now_ms, text)

    def _log_change(self, now_ms, state_before: str):
        link = self.link
        if link.state == UP:
            self._explained = False
            self._add(now_ms, f"joined in {link.join_ms / 1000:.1f} s at {link.signal_dbm()} dBm")
            return
        if link.state != DOWN:
            return
        self._scanned = False
        if state_before == UP:
            if not self._explained:
                self._add(now_ms, "lost the link")
            return
        reason = "" if self._explained else f": {link.last_failure}"
        self._add(now_ms, f"try {self.tries} failed after {link.join_ms / 1000:.1f} s{reason}")

    def _add(self, now_ms, text: str):
        self.report(f"wifi test: {text}")
        self.lines.append(f"{time.ticks_diff(now_ms, self._started_ms) // 1000} {text}")
        if len(self.lines) > KEPT_LINES:
            del self.lines[0]
        self.added += 1

    def _replace_last(self, text: str):
        self.lines[-1] = self.lines[-1].split(" ", 1)[0] + " " + text
        self.added += 1
