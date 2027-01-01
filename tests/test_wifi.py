"""Tests for miasma.wifi: joining the network in secrets.py, and keeping the link up, without ever waiting for it."""

import sys
import time

from fake_clock import advance
from fake_wlan import (
    LINK_NO_ADDRESS,
    STAT_CONNECTING,
    STAT_GOT_IP,
    STAT_NO_AP_FOUND,
    STAT_WRONG_PASSWORD,
    FakeWlan,
)

from miasma.wifi import (
    DOWN,
    JOIN_TIMEOUT_MS,
    JOINING,
    RETRY_DELAYS_MS,
    STATUS_POLL_INTERVAL_MS,
    UP,
    WifiLink,
    open_station,
)

SSID = "Mog's network"
PASSWORD = "correct horse battery staple"


class Messages:
    def __init__(self):
        self.lines = []

    def __call__(self, line: str):
        self.lines.append(line)

    def containing(self, text: str) -> "list[str]":
        return [line for line in self.lines if text in line]


def link_with(wlan: FakeWlan) -> "tuple[WifiLink, Messages]":
    messages = Messages()
    return WifiLink(wlan, SSID, PASSWORD, report=messages), messages


def poll_for(link: WifiLink, duration_ms: int, step_ms: int = 20):
    """Poll as the loop's idle hook would, every `step_ms`, for `duration_ms`."""
    waited_ms = 0
    while waited_ms < duration_ms:
        link.poll(time.ticks_ms())
        advance(step_ms)
        waited_ms += step_ms
    link.poll(time.ticks_ms())


def test_a_join_activates_the_interface_and_connects_once_then_waits_for_an_address():
    wlan = FakeWlan()
    wlan.script_join((26, STAT_CONNECTING), (2_976, LINK_NO_ADDRESS), (22_659, STAT_GOT_IP))
    link, messages = link_with(wlan)
    assert link.state == DOWN
    poll_for(link, 10_000)
    assert wlan.is_active
    assert len(wlan.connect_calls) == 1
    assert wlan.connect_calls[0][:2] == (SSID, PASSWORD)
    assert link.state == JOINING
    assert not link.connected
    poll_for(link, 15_000)
    assert link.state == UP
    assert link.connected
    assert len(wlan.connect_calls) == 1
    joined = messages.containing("wifi: joined")
    assert len(joined) == 1, messages.lines
    assert "-84 dBm" in joined[0], joined[0]
    assert "192.0.2.195" in joined[0], joined[0]


def test_polling_never_waits_and_reads_the_status_at_most_every_poll_interval():
    wlan = FakeWlan()
    wlan.script_join((3_000, STAT_GOT_IP))
    link, _ = link_with(wlan)
    before_ms = time.ticks_ms()
    link.poll(before_ms)
    assert time.ticks_ms() == before_ms
    reads = []
    real_status = wlan.status

    def counting_status(parameter=None):
        reads.append(parameter)
        return real_status(parameter)

    wlan.status = counting_status
    poll_for(link, 1_000, step_ms=10)
    assert len([parameter for parameter in reads if parameter is None]) <= 1_000 // STATUS_POLL_INTERVAL_MS + 1, reads


def test_the_password_never_reaches_the_log():
    wlan = FakeWlan()
    wlan.script_join((3_000, STAT_WRONG_PASSWORD))
    link, messages = link_with(wlan)
    poll_for(link, 5_000)
    for line in messages.lines:
        assert PASSWORD not in line, line


def test_a_failed_join_reports_why_and_retries_after_a_growing_delay():
    wlan = FakeWlan()
    wlan.script_join((3_228, STAT_WRONG_PASSWORD))
    wlan.script_join((3_228, STAT_NO_AP_FOUND))
    link, messages = link_with(wlan)
    poll_for(link, 4_000)
    assert link.state == DOWN
    assert wlan.disconnect_count == 1
    failures = messages.containing("wifi: join failed")
    assert len(failures) == 1
    assert "wrong password" in failures[0], failures[0]
    poll_for(link, RETRY_DELAYS_MS[0] - 1_000)
    assert len(wlan.connect_calls) == 1
    poll_for(link, 1_000)
    assert len(wlan.connect_calls) == 2
    poll_for(link, 4_000)
    assert "no access point" in messages.containing("wifi: join failed")[1]
    first_retry_ms = wlan.connect_calls[1][2]
    poll_for(link, RETRY_DELAYS_MS[1] + 1_000)
    assert len(wlan.connect_calls) == 3
    assert time.ticks_diff(wlan.connect_calls[2][2], first_retry_ms) >= RETRY_DELAYS_MS[1]


def test_the_retry_delay_stops_growing_at_its_last_step():
    wlan = FakeWlan()
    link, _ = link_with(wlan)
    expected_delays_ms = list(RETRY_DELAYS_MS) + [RETRY_DELAYS_MS[-1]] * 2
    for _ in range(len(expected_delays_ms) + 1):
        wlan.script_join((3_000, STAT_NO_AP_FOUND))
    poll_for(link, sum(expected_delays_ms) + len(expected_delays_ms) * 4_000, step_ms=250)
    assert len(wlan.connect_calls) == len(expected_delays_ms) + 1, len(wlan.connect_calls)
    for index, expected_delay_ms in enumerate(expected_delays_ms):
        # Each gap is the 3 s join, up to one status poll to notice its failure, then the delay.
        gap_ms = time.ticks_diff(wlan.connect_calls[index + 1][2], wlan.connect_calls[index][2])
        assert expected_delay_ms + 3_000 <= gap_ms <= expected_delay_ms + 3_000 + STATUS_POLL_INTERVAL_MS + 250, (
            index,
            gap_ms,
        )


def test_a_join_that_never_finishes_times_out():
    wlan = FakeWlan()
    wlan.script_join((26, STAT_CONNECTING), (3_000, LINK_NO_ADDRESS))
    link, messages = link_with(wlan)
    poll_for(link, JOIN_TIMEOUT_MS + 1_000, step_ms=100)
    assert link.state == DOWN
    assert wlan.disconnect_count == 1
    assert "timed out" in messages.containing("wifi: join failed")[0]


def test_a_lost_link_is_reported_and_joined_again():
    wlan = FakeWlan()
    wlan.script_join((3_000, STAT_GOT_IP))
    wlan.script_join((3_000, STAT_GOT_IP))
    link, messages = link_with(wlan)
    poll_for(link, 4_000)
    assert link.connected
    wlan.drop_link()
    poll_for(link, 1_000)
    assert link.state == DOWN
    assert not link.connected
    assert link.drops == 1
    assert len(messages.containing("wifi: lost the link")) == 1
    poll_for(link, RETRY_DELAYS_MS[0] + 4_000)
    assert link.connected
    assert link.joins == 2


def test_a_successful_join_resets_the_retry_delay():
    wlan = FakeWlan()
    wlan.script_join((3_000, STAT_NO_AP_FOUND))
    wlan.script_join((3_000, STAT_NO_AP_FOUND))
    wlan.script_join((3_000, STAT_GOT_IP))
    wlan.script_join((3_000, STAT_NO_AP_FOUND))
    wlan.script_join((3_000, STAT_GOT_IP))
    link, _ = link_with(wlan)
    poll_for(link, 3_000 + RETRY_DELAYS_MS[0] + 3_000 + RETRY_DELAYS_MS[1] + 4_000, step_ms=100)
    assert link.connected
    wlan.drop_link()
    poll_for(link, 1_000 + RETRY_DELAYS_MS[0] + 3_000 + RETRY_DELAYS_MS[0] + 4_000, step_ms=100)
    assert link.connected, link.status_text()


def test_the_status_text_names_the_state():
    wlan = FakeWlan(rssi=-71)
    wlan.script_join((3_000, STAT_GOT_IP))
    link, _ = link_with(wlan)
    assert link.status_text().startswith("wifi down")
    poll_for(link, 100)
    assert link.status_text().startswith("wifi joining"), link.status_text()
    poll_for(link, 4_000)
    assert link.status_text() == "wifi up -71 dBm", link.status_text()


def test_a_connect_that_raises_counts_as_a_failed_join():
    wlan = FakeWlan()
    wlan.script_join((3_000, STAT_GOT_IP))
    real_connect = wlan.connect
    raised = []

    def failing_connect(ssid: str, password: str):
        if not raised:
            raised.append(True)
            raise OSError("Wifi Unknown Error 0x0101")
        real_connect(ssid, password)

    wlan.connect = failing_connect
    link, messages = link_with(wlan)
    poll_for(link, 100)
    assert link.state == DOWN
    failures = messages.containing("wifi: join failed")
    assert len(failures) == 1 and "Wifi Unknown Error" in failures[0], messages.lines
    poll_for(link, RETRY_DELAYS_MS[0] + 4_000)
    assert link.connected


def joined_link() -> "tuple[WifiLink, FakeWlan]":
    wlan = FakeWlan()
    wlan.script_join((26, STAT_CONNECTING), (500, STAT_GOT_IP))
    link, _ = link_with(wlan)
    poll_for(link, 2_000)
    assert link.state == UP
    return link, wlan


def test_the_engineering_screen_reads_the_link_details_from_the_interface():
    link, _ = joined_link()
    assert link.network_name() == SSID
    assert link.signal_dbm() == -84
    assert link.channel() == 6
    assert link.address_and_mask() == ("192.0.2.195", "255.255.255.0")
    assert link.gateway() == "192.0.2.1"
    assert link.mac_address() == "28:cd:c1:0a:bb:01"
    assert link.up_for_ms() == 1_500, link.up_for_ms()


def test_a_detail_the_interface_cannot_give_reads_as_none_rather_than_raising():
    link, wlan = joined_link()
    wlan.broken = True
    assert link.network_name() is None
    assert link.signal_dbm() is None
    assert link.mac_address() is None
    link.state = DOWN
    assert link.up_for_ms() is None


class FakeNetworkModule:
    """The firmware's `network`, as far as `miasma.wifi` opens it, with the order of the calls. The driver gives the
    hostname to DHCP and mDNS when the station starts, so a later one comes too late."""

    STA_IF = 0

    def __init__(self):
        self.calls = []

    def hostname(self, name: str):
        self.calls.append(("hostname", name))

    def WLAN(self, interface: int) -> str:  # noqa: N802 - the firmware's own name
        self.calls.append(("WLAN", interface))
        return "the station"


def test_each_presto_gives_the_network_a_name_of_its_own_before_it_opens_the_station():
    network = FakeNetworkModule()
    sys.modules["network"] = network  # pyright: ignore[reportArgumentType] - MicroPython takes any object
    try:
        assert open_station() == "the station"
    finally:
        del sys.modules["network"]
    # The fake machine's unique ID ends in 0abb01.
    assert network.calls == [("hostname", "miasma-0abb01"), ("WLAN", 0)], network.calls
