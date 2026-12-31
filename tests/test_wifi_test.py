"""Tests for miasma.wifi_test: the engineering screen's Wi-Fi test, which joins over and over and says why it fails."""

import errno
import time

from fake_clock import advance
from fake_wlan import (
    LINK_NO_ADDRESS,
    STAT_CONNECT_FAIL,
    STAT_CONNECTING,
    STAT_GOT_IP,
    STAT_NO_AP_FOUND,
    FakeAccessPoint,
    FakeWlan,
)

from miasma.wifi import DOWN, JOIN_TIMEOUT_MS, JOINING, RETRY_DELAYS_MS, UP, WifiLink
from miasma.wifi_events import RadioTrace
from miasma.wifi_scan import SCAN_LIMIT_MS
from miasma.wifi_test import KEPT_LINES, TEST_RETRY_DELAY_MS, WifiTest

SSID = "Mog's network"
PASSWORD = "correct horse battery staple"
IN_ROOM = FakeAccessPoint(SSID.encode(), tail=(0x3A, 0x7F), channel=6, dbm=-48)
UPSTAIRS = FakeAccessPoint(SSID.encode(), tail=(0x11, 0x02), channel=11, dbm=-83)
NEIGHBOUR = FakeAccessPoint(b"next door", tail=(0x99, 0x99), channel=1, dbm=-70)
# The most that a scan takes, with the time between two polls, when it hears the network and when it hears nothing.
SCAN_MS = 1_500 + 200
EMPTY_SCAN_MS = SCAN_LIMIT_MS + 200
# From the start to the end of a first try that fails after 3.2 s, and before the end of the scan that follows it.
TRY_MS = SCAN_MS + 3_500


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)


class Rig:
    """A link, the test that drives it, and the fake radio under both."""

    def __init__(self, access_points=(IN_ROOM, UPSTAIRS, NEIGHBOUR)):
        self.wlan = FakeWlan(rssi=-48)
        self.wlan.access_points = list(access_points)
        self.messages = Messages()
        self.link = WifiLink(self.wlan, SSID, PASSWORD, report=self.messages)
        trace = RadioTrace(self.wlan, dupterm=self.wlan.terminal.dupterm)
        self.test = WifiTest(self.link, trace, report=self.messages)

    def start(self):
        self.test.start(time.ticks_ms())

    def stop(self):
        self.test.stop(time.ticks_ms())

    def poll_for(self, duration_ms: int, step_ms: int = 20):
        waited_ms = 0
        while waited_ms < duration_ms:
            self.test.poll(time.ticks_ms())
            advance(step_ms)
            waited_ms += step_ms
        self.test.poll(time.ticks_ms())

    def lines(self) -> "list[str]":
        """The test's log without the seconds in front of each line."""
        return [line.split(" ", 1)[1] for line in self.test.lines]


def fail_join(wlan: FakeWlan, status: int = STAT_NO_AP_FOUND, events=((3_100, "SET_SSID,3,0"),)):
    wlan.script_join((26, STAT_CONNECTING), (3_200, status), events=events)


def test_until_it_starts_the_link_joins_as_it_always_has():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (900, LINK_NO_ADDRESS), (2_000, STAT_GOT_IP))
    rig.poll_for(3_000)
    assert rig.test.connected
    assert rig.wlan.scan_requests == []
    assert rig.wlan.trace == 0
    assert rig.test.status_text() == "wifi up -48 dBm"


def test_starting_ends_a_long_wait_and_joins_at_once():
    rig = Rig()
    for _ in range(4):
        fail_join(rig.wlan)
    # Four failures leave the link waiting a minute for its fifth try.
    rig.poll_for(3_200 * 4 + sum(RETRY_DELAYS_MS[:3]) + 3_000)
    assert len(rig.wlan.connect_calls) == 4 and rig.link.state == DOWN
    rig.start()
    rig.poll_for(SCAN_MS)
    assert len(rig.wlan.connect_calls) == 5
    assert rig.test.tries == 1


def test_it_hears_the_access_points_before_it_joins():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(SCAN_MS)
    assert len(rig.wlan.scan_requests) == 1
    assert [(point.tail, point.channel, point.dbm) for point in rig.test.heard] == [
        ("3a:7f", 6, -48),
        ("11:02", 11, -83),
    ]
    assert rig.lines()[:2] == ["heard 2 with this name, best -48 dBm", "try 1"]


def test_no_step_of_a_try_waits_for_the_radio():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    for _ in range(500):
        before_ms = time.ticks_ms()
        rig.test.poll(before_ms)
        assert time.ticks_diff(time.ticks_ms(), before_ms) == 0
        advance(20)


def test_it_counts_the_scans_that_heard_the_network():
    rig = Rig()
    for _ in range(3):
        fail_join(rig.wlan)
    rig.start()
    rig.poll_for(SCAN_MS)
    assert (rig.test.scans_heard, rig.test.scans) == (1, 1)
    rig.wlan.access_points = []
    rig.poll_for(2 * (3_500 + TEST_RETRY_DELAY_MS))
    assert (rig.test.scans_heard, rig.test.scans) == (1, 3)
    rig.stop()
    rig.start()
    assert (rig.test.scans_heard, rig.test.scans) == (0, 0)


def test_the_signal_is_the_strongest_heard_until_the_link_is_up():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    assert rig.test.signal_dbm() is None
    rig.poll_for(SCAN_MS)
    assert rig.test.signal_dbm() == -48
    rig.wlan.access_points = [UPSTAIRS]
    fail_join(rig.wlan)
    rig.poll_for(3_200 + TEST_RETRY_DELAY_MS + 200)
    assert rig.test.signal_dbm() == -83
    rig.wlan.access_points = []
    fail_join(rig.wlan)
    rig.poll_for(3_200 + TEST_RETRY_DELAY_MS + 200)
    assert rig.test.signal_dbm() is None


def test_a_stopped_test_shows_no_signal_from_its_last_scan():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(TRY_MS)
    assert rig.test.signal_dbm() == -48
    rig.stop()
    assert rig.link.state != UP
    assert rig.test.signal_dbm() is None


def test_it_keeps_trying_without_ever_backing_off():
    rig = Rig()
    for _ in range(8):
        fail_join(rig.wlan)
    rig.start()
    rig.poll_for(8 * (3_500 + TEST_RETRY_DELAY_MS))
    assert len(rig.wlan.connect_calls) >= 8
    assert len(rig.wlan.scan_requests) >= 8
    assert rig.test.tries >= 8


def test_the_log_gives_the_radios_own_reason_for_each_failure():
    rig = Rig()
    fail_join(rig.wlan, STAT_CONNECT_FAIL, events=((40, "AUTH,0,0"), (60, "ASSOC,1,31"), (3_100, "SET_SSID,1,0")))
    rig.start()
    rig.poll_for(TRY_MS)
    assert rig.lines()[1:] == [
        "try 1",
        "authenticated",
        "association refused: the access point requires protected management frames (31)",
        "join failed: the radio reported a failure (1)",
        "try 1 failed after 3.5 s",
    ]


def test_no_answer_from_an_access_point_that_is_heard_is_told_from_none_in_range():
    rig = Rig()
    fail_join(rig.wlan)
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(TRY_MS)
    assert rig.lines()[2:] == ["in range, but no answer came from the access point", "try 1 failed after 3.5 s"]
    rig.wlan.access_points = []
    rig.poll_for(3_500 + TEST_RETRY_DELAY_MS)
    assert "no access point answered to this name" in rig.lines()


def test_a_failure_the_radio_does_not_explain_gives_the_links_reason():
    rig = Rig()
    fail_join(rig.wlan, STAT_CONNECT_FAIL, events=())
    rig.start()
    rig.poll_for(TRY_MS)
    assert rig.lines()[-1] == "try 1 failed after 3.5 s: the access point refused the join or did not answer it"


def test_the_same_event_over_and_over_takes_one_line():
    rig = Rig()
    events = tuple((40 + 100 * index, "23,0,8") for index in range(5))
    rig.wlan.script_join((26, STAT_CONNECTING), (3_200, STAT_NO_AP_FOUND), events=events)
    rig.start()
    rig.poll_for(TRY_MS)
    ruled_out = [line for line in rig.lines() if line.startswith("ruled out")]
    assert ruled_out == ["ruled out an access point: its security is not one the Presto asked for (8) x5"]


def test_undecoded_multicast_is_counted_but_never_taken_for_the_reason():
    rig = Rig()
    events = tuple((40 + 10 * index, "51,0,0") for index in range(300))
    rig.wlan.script_join((26, STAT_CONNECTING), (3_200, STAT_CONNECT_FAIL), events=events)
    rig.start()
    rig.poll_for(TRY_MS)
    assert rig.lines()[2] == "multicast arrived that the radio could not decode x300"
    assert rig.lines()[3] == "try 1 failed after 3.5 s: the access point refused the join or did not answer it"


def test_the_links_own_leaving_is_not_logged_as_a_loss():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(TRY_MS)
    # The driver reports the disconnect() that follows a failed join a few milliseconds after it.
    rig.wlan.terminal.print_line(b"[1] ASYNC(0000,LINK,0,2,0)")
    rig.poll_for(TEST_RETRY_DELAY_MS + 200)
    assert not any(line.startswith("link lost") for line in rig.lines()), rig.lines()


def test_a_join_that_works_stays_up_and_shows_the_live_signal():
    rig = Rig()
    rig.wlan.script_join(
        (26, STAT_CONNECTING),
        (900, LINK_NO_ADDRESS),
        (2_000, STAT_GOT_IP),
        events=((40, "AUTH,0,0"), (60, "ASSOC,0,0"), (90, "PSK_SUP,6,0")),
    )
    rig.start()
    rig.poll_for(60_000)
    assert rig.test.connected and rig.link.state == UP
    assert len(rig.wlan.connect_calls) == 1
    assert len(rig.wlan.scan_requests) == 1
    assert rig.lines()[-1] == "joined in 2.0 s at -48 dBm"
    rig.wlan.rssi = -61
    assert rig.test.signal_dbm() == -61


def test_a_lost_link_is_logged_and_joined_again():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP))
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(5_000)
    rig.wlan.drop_link()
    rig.poll_for(600)
    assert rig.lines()[-1] == "lost the link"
    rig.poll_for(TEST_RETRY_DELAY_MS + 200)
    assert len(rig.wlan.connect_calls) == 2


def test_an_event_that_repeats_after_a_join_leaves_the_joins_line_alone():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP), events=((40, "51,0,0"), (1_000, "51,0,0")))
    rig.start()
    rig.poll_for(SCAN_MS + 2_500)
    rig.wlan.terminal.print_line(b"[1] ASYNC(0000,51,0,0,0)")
    rig.poll_for(100)
    log = rig.lines()
    assert log[-3].endswith(" x2"), log
    assert log[-2].startswith("joined in 2."), log
    assert log[-1] == log[-3][: -len(" x2")], log


def test_a_loss_that_the_radio_explains_takes_one_line():
    rig = Rig()
    # A failure on the way to a join that works must not stand in for the reason of a later loss.
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP), events=((40, "PSK_SUP,4,15"),))
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP))
    rig.start()
    rig.poll_for(5_000)
    rig.wlan.drop_link()
    rig.poll_for(600)
    assert rig.lines()[-1] == "lost the link"
    rig.poll_for(TEST_RETRY_DELAY_MS + 5_000)
    assert rig.lines()[-1].startswith("joined in"), rig.lines()
    rig.wlan.terminal.print_line(b"[1] ASYNC(0000,LINK,0,1,0)")
    rig.poll_for(100)
    rig.wlan.drop_link()
    rig.poll_for(600)
    assert rig.lines()[-1] == "link lost: the access point's beacons stopped arriving (1)"


def test_a_slow_address_does_not_fail_a_join_that_the_usual_link_would_make():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (900, LINK_NO_ADDRESS), (33_000, STAT_GOT_IP))
    rig.start()
    rig.poll_for(SCAN_MS + 34_000)
    assert rig.link.state == UP, rig.lines()
    assert rig.test.tries == 1


def test_a_join_that_hangs_is_given_up_when_the_usual_link_would_give_it_up():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING))
    rig.start()
    rig.poll_for(JOIN_TIMEOUT_MS)
    assert rig.link.state == JOINING
    rig.poll_for(SCAN_MS + 500)
    assert rig.link.state == DOWN
    assert rig.lines()[-1] == "try 1 failed after 60.0 s: timed out after 60 s at status 1"


def test_a_join_the_driver_refuses_to_start_is_a_failed_try_too():
    rig = Rig()
    rig.wlan.connect_error = OSError(errno.EINVAL)
    rig.start()
    rig.poll_for(SCAN_MS + TEST_RETRY_DELAY_MS + 200)
    assert rig.lines()[1] == "try 1"
    assert rig.lines()[2].startswith("try 1 failed after 0.0 s: "), rig.lines()
    assert rig.test.tries == 2 and rig.test.scans == 2


def test_a_name_no_access_point_sends_is_still_tried():
    rig = Rig(access_points=(NEIGHBOUR,))
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(EMPTY_SCAN_MS)
    assert rig.lines()[0] == "heard no access point with this name"
    assert len(rig.wlan.connect_calls) == 1


def test_stopping_hands_a_link_that_is_up_back_untouched():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP))
    rig.start()
    rig.poll_for(5_000)
    disconnects = rig.wlan.disconnect_count
    rig.stop()
    rig.poll_for(60_000)
    assert rig.link.state == UP
    assert len(rig.wlan.connect_calls) == 1
    assert rig.wlan.disconnect_count == disconnects
    assert rig.wlan.trace == 0 and rig.wlan.terminal.stream is None


def test_stopping_while_down_goes_back_to_the_usual_waits_from_the_first():
    rig = Rig()
    for _ in range(6):
        fail_join(rig.wlan)
    rig.start()
    rig.poll_for(3 * (3_500 + TEST_RETRY_DELAY_MS))
    rig.stop()
    assert not rig.test.running
    before = len(rig.wlan.connect_calls)
    scans = len(rig.wlan.scan_requests)
    rig.poll_for(3_600)
    assert len(rig.wlan.connect_calls) == before + 1
    rig.poll_for(RETRY_DELAYS_MS[0] - 1_000)
    assert len(rig.wlan.connect_calls) == before + 1
    assert len(rig.wlan.scan_requests) == scans
    assert "next try in 5 s" in rig.messages.lines[-1]


def test_starting_on_a_link_that_is_up_leaves_it_up():
    rig = Rig()
    rig.wlan.script_join((26, STAT_CONNECTING), (2_000, STAT_GOT_IP))
    rig.poll_for(3_000)
    rig.start()
    rig.poll_for(1_000)
    assert rig.link.state == UP
    assert len(rig.wlan.connect_calls) == 1
    assert rig.wlan.scan_requests == []
    assert rig.lines() == ["already joined at -48 dBm"]


def test_starting_or_stopping_twice_does_nothing_more():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(SCAN_MS)
    rig.start()
    assert rig.test.tries == 1
    rig.stop()
    rig.stop()
    assert rig.wlan.terminal.stream is None


def test_the_log_ends_by_saying_that_the_test_stopped():
    rig = Rig()
    fail_join(rig.wlan)
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(TRY_MS)
    rig.stop()
    assert rig.lines()[-1] == "stopped after 1 try"
    assert rig.messages.lines[-1] == "wifi test: stopped after 1 try"
    rig.start()
    rig.poll_for(TRY_MS + 3_500 + TEST_RETRY_DELAY_MS)
    rig.stop()
    assert rig.lines()[-1] == "stopped after 2 tries"


def test_the_log_keeps_only_its_latest_lines_and_counts_them_all():
    rig = Rig()
    for _ in range(20):
        fail_join(rig.wlan)
    rig.start()
    rig.poll_for(20 * (3_500 + TEST_RETRY_DELAY_MS))
    assert len(rig.test.lines) == KEPT_LINES
    assert rig.test.added > KEPT_LINES


def test_neither_the_name_the_password_nor_a_whole_address_reaches_the_console():
    rig = Rig()
    fail_join(rig.wlan)
    rig.start()
    rig.poll_for(8_000)
    rig.stop()
    everything = "\n".join(rig.messages.lines) + "\n".join(rig.test.lines)
    assert SSID not in everything and PASSWORD not in everything
    assert "02:00:00" not in everything
    assert any("wifi test: " in line for line in rig.messages.lines)
