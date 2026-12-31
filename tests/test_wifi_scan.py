"""Tests for miasma.wifi_scan: the scan for one network's access points, which never waits for the radio."""

import time

from fake_clock import advance
from fake_wlan import (
    OPEN,
    WPA2,
    WPA2_AND_WPA3,
    WPA3,
    WPA_AND_WPA2,
    FakeAccessPoint,
    FakeWlan,
    rsn_with_keys,
    scan_results,
)

from miasma.wifi_scan import SCAN_LIMIT_MS, NameScan, parse_results, scan_request, security_of

IN_ROOM = FakeAccessPoint(b"Mog's network", tail=(0x3A, 0x7F), channel=6, dbm=-48)
UPSTAIRS = FakeAccessPoint(b"Mog's network", tail=(0x11, 0x02), channel=11, dbm=-83)


def test_a_request_asks_the_radio_only_to_listen_on_every_channel_for_the_name():
    request = scan_request(b"Mog's network")
    assert request[0:4] == b"\x0d\x00\x00\x00"
    assert request[4:17] == b"Mog's network"
    assert request[17:36] == bytes(19)
    assert request[36:42] == b"\xff" * 6
    assert request[43] == 1, "a passive scan"
    assert request[60:64] == bytes(4), "every channel"


def test_results_give_each_access_point_strongest_first():
    points = parse_results(scan_results((UPSTAIRS, IN_ROOM)), b"Mog's network")
    assert [(point.tail, point.channel, point.dbm) for point in points] == [("3a:7f", 6, -48), ("11:02", 11, -83)]


def test_access_points_of_other_networks_are_left_out():
    neighbour = FakeAccessPoint(b"next door", tail=(0x99, 0x99), channel=1, dbm=-40)
    points = parse_results(scan_results((neighbour, IN_ROOM)), b"Mog's network")
    assert [point.tail for point in points] == ["3a:7f"]


def test_results_that_end_early_give_what_is_whole():
    results = scan_results((IN_ROOM, UPSTAIRS))
    assert [point.tail for point in parse_results(results[:-10], b"Mog's network")] == ["3a:7f"]
    assert parse_results(results[:100], b"Mog's network") == []
    assert parse_results(b"", b"Mog's network") == []


def test_a_record_that_gives_no_length_cannot_hang_the_loop():
    results = bytearray(scan_results((IN_ROOM, UPSTAIRS)))
    results[16:20] = bytes(4)
    assert len(parse_results(results, b"Mog's network")) <= 1


def security(rsn: bytes) -> str:
    point = FakeAccessPoint(b"Mog's network", tail=(0x3A, 0x7F), channel=6, dbm=-48, elements=rsn)
    return parse_results(scan_results((point,)), b"Mog's network")[0].security


def test_the_security_tells_wpa3_from_wpa2():
    assert security(WPA2) == "WPA2"
    assert security(WPA_AND_WPA2) == "WPA/WPA2"
    assert security(WPA2_AND_WPA3) == "WPA2/WPA3"
    assert security(WPA3) == "WPA3 only"
    assert security(OPEN) == "open"


def test_a_password_the_presto_joins_with_hides_the_other_kinds_of_key():
    assert security(rsn_with_keys(2, 4)) == "WPA2"
    assert security(rsn_with_keys(1, 6)) == "WPA2"
    assert security(rsn_with_keys(8, 9)) == "WPA3 only"


def test_security_without_such_a_password_is_named_for_what_it_asks():
    assert security(rsn_with_keys(4)) == "WPA2-FT"
    assert security(rsn_with_keys(9)) == "WPA3-FT"
    assert security(rsn_with_keys(25)) == "WPA3-FT"
    for enterprise in (1, 3, 5, 11, 12, 13):
        assert security(rsn_with_keys(enterprise)) == "802.1X", enterprise
    assert security(rsn_with_keys(18)) == "no password"
    assert security(rsn_with_keys(99)) == "key type 99"
    assert security(rsn_with_keys()) == "unknown"


def test_elements_cut_short_never_raise():
    for length in range(len(WPA_AND_WPA2) + 1):
        security_of(WPA_AND_WPA2[:length], private=True)


def scan_to_the_end(wlan: FakeWlan) -> "tuple[list, int]":
    """The access points that a scan finds, and how long it took by the fake clock."""
    scan = NameScan(wlan, b"Mog's network")
    started_ms = time.ticks_ms()
    scan.start(started_ms)
    while True:
        points = scan.poll(time.ticks_ms())
        elapsed_ms = time.ticks_diff(time.ticks_ms(), started_ms)
        if points is not None:
            return points, elapsed_ms
        assert elapsed_ms < 2 * SCAN_LIMIT_MS
        advance(20)


def test_a_scan_gives_nothing_until_it_ends_and_then_what_it_heard():
    wlan = FakeWlan()
    wlan.access_points = [IN_ROOM]
    points, elapsed_ms = scan_to_the_end(wlan)
    assert [point.tail for point in points] == ["3a:7f"]
    assert wlan.scan_ms <= elapsed_ms <= wlan.scan_ms + 200


def test_a_scan_that_hears_nothing_ends_at_its_limit():
    points, elapsed_ms = scan_to_the_end(FakeWlan())
    assert points == []
    assert SCAN_LIMIT_MS <= elapsed_ms <= SCAN_LIMIT_MS + 200


def test_a_radio_that_does_not_answer_ends_the_scan_at_its_limit():
    wlan = FakeWlan()
    wlan.access_points = [IN_ROOM]
    wlan.broken = True
    assert scan_to_the_end(wlan)[0] == []


def test_a_scan_starts_afresh_each_time():
    wlan = FakeWlan()
    wlan.access_points = [IN_ROOM]
    scan = NameScan(wlan, b"Mog's network")
    scan.start(time.ticks_ms())
    advance(SCAN_LIMIT_MS)
    assert len(scan.poll(time.ticks_ms()) or []) == 1
    wlan.access_points = []
    scan.start(time.ticks_ms())
    assert scan.poll(time.ticks_ms()) is None
    advance(SCAN_LIMIT_MS)
    assert scan.poll(time.ticks_ms()) == []
