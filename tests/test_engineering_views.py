"""Tests for miasma.engineering_views: what the engineering screen's network, MQTT, system and log tabs show."""

import json
import time

from fake_boot_link import FakeBootLink
from fake_clock import advance
from fake_connection import FakeConnection, FakeConnector
from fake_http_server import FakeHttpServer, response
from fake_wlan import STAT_CONNECT_FAIL, STAT_CONNECTING, STAT_GOT_IP, STAT_NO_AP_FOUND, FakeAccessPoint, FakeWlan
from sample_config import CONFIG_URL, PUBLISHED_WITH_AUTH

from miasma import VERSION
from miasma.commands import RESTART, CommandHandler
from miasma.connection import run_steps
from miasma.device_identity import DeviceIdentity
from miasma.engineering_views import (
    BAD,
    FAINT,
    GOOD,
    HEADING,
    NORMAL,
    WARN,
    EngineeringSources,
    bytes_text,
    duration_text,
    log_rows,
    prefix_length,
    tab_lines,
    wifi_test_view,
    wrap_text,
)
from miasma.heap import CollectionSchedule
from miasma.history import HistoryStore
from miasma.live_readout import LiveReadout, ReadoutRow
from miasma.local_time import epoch_from_civil
from miasma.log_relay import LogRelay
from miasma.monitor import Monitor
from miasma.mqtt import InboundMessage
from miasma.mqtt_link import MqttLink
from miasma.navigation import LOG_TAB, MQTT_TAB, NETWORK_TAB, SENSORS_TAB, SYSTEM_TAB
from miasma.network_service import NetworkService
from miasma.network_time import NetworkTime
from miasma.release_report import ReleaseReport
from miasma.remote_config import ConfigPoller, parse_config
from miasma.trust_bundle import TrustBundle
from miasma.update_check import UpdateCheck
from miasma.wifi import WifiLink
from miasma.wifi_events import RadioTrace
from miasma.wifi_scan import SCAN_LIMIT_MS
from miasma.wifi_test import WifiTest

SSID = "Mog's network"
ACCEPTED = b"\x20\x02\x00\x00" + b"\x90\x03\x00\x01\x00"
CA_PEM = b"-----BEGIN CERTIFICATE-----\nbW9zcXVpdHRv\n-----END CERTIFICATE-----\n"


def quiet(line: str):
    pass


def presto() -> DeviceIdentity:
    return DeviceIdentity("4f1c2a7be90abb01", report=quiet)


def joined_wifi(wlan: "FakeWlan | None" = None) -> WifiLink:
    wlan = FakeWlan(rssi=-71) if wlan is None else wlan
    wlan.script_join((26, STAT_CONNECTING), (500, STAT_GOT_IP))
    link = WifiLink(wlan, SSID, "correct horse battery staple", report=quiet)
    for _ in range(100):
        link.poll(time.ticks_ms())
        advance(20)
    link.poll(time.ticks_ms())
    return link


def sources_with(
    wifi: "WifiLink | None" = None, mqtt: "MqttLink | None" = None, commands: "CommandHandler | None" = None
) -> EngineeringSources:
    wifi = joined_wifi() if wifi is None else wifi
    mqtt = MqttLink("miasma-test", report=quiet) if mqtt is None else mqtt
    network = NetworkService(
        wifi,
        lambda: True,
        presto(),
        poller=ConfigPoller(CONFIG_URL, report=quiet),
        request=FakeHttpServer(),
        report=quiet,
        mqtt=mqtt,
        log_relay=LogRelay(wall_clock=lambda: 0),
        network_time=NetworkTime(report=quiet),
        trust_bundle=TrustBundle(report=quiet, install=lambda context: None),
    )
    monitor = Monitor(HistoryStore("/nowhere/history.json", enabled=False), lambda: 0, report=quiet)
    return EngineeringSources(
        network=network,
        wifi=wifi,
        commands=commands,
        monitor=monitor,
        name_server=lambda: "192.0.2.1",
    )


def values(lines) -> "dict[str, tuple[str, str]]":
    """Each labelled line's value and tone by label, the last of each label."""
    return {label: (value, tone) for label, value, tone in lines if label and tone != HEADING}


def test_durations_and_byte_counts_read_in_their_largest_short_units():
    assert duration_text(45_000) == "45 s"
    assert duration_text(12 * 60_000) == "12 min"
    assert duration_text((3 * 60 + 5) * 60_000) == "3 h 5 min"
    assert duration_text((52 * 60 + 1) * 60_000) == "2 d 4 h"
    assert bytes_text(900) == "900 bytes"
    assert bytes_text(456_789) == "446.1 KB"
    assert bytes_text(3_400_000) == "3.2 MB"
    assert prefix_length("255.255.255.0") == 24
    assert prefix_length("255.255.240.0") == 20


def test_the_network_tab_shows_the_network_joined_its_signal_and_the_address():
    lines = tab_lines(NETWORK_TAB, sources_with(), time.ticks_ms())
    shown = values(lines)
    assert shown["state"][1] == GOOD and shown["state"][0].startswith("up "), shown["state"]
    assert shown["network"][0] == SSID
    assert shown["signal"] == ("-71 dBm", "normal"), shown["signal"]
    assert shown["address"][0] == "192.0.2.195/24"
    assert shown["gateway"][0] == "192.0.2.1"
    assert shown["dns"][0] == "192.0.2.1"
    assert shown["mac"][0] == "28:cd:c1:0a:bb:01"
    assert shown["clock"] == ("not set", BAD)
    assert shown["ntp"] == ("not synced yet", FAINT)
    assert shown["file"] == ("not loaded yet", FAINT)
    assert shown["roots"] == ("13 built in only", FAINT)
    headings = [label for label, _, tone in lines if tone == HEADING]
    assert headings == ["Wi-Fi", "Time", "Config", "Trust"], headings


def test_a_weak_signal_shows_as_a_warning():
    shown = values(tab_lines(NETWORK_TAB, sources_with(joined_wifi(FakeWlan(rssi=-88))), time.ticks_ms()))
    assert shown["signal"] == ("-88 dBm", WARN), shown["signal"]


def test_a_link_that_is_down_says_when_it_joins_again_and_shows_no_network_name():
    wlan = FakeWlan()
    wifi = joined_wifi(wlan)
    wlan.drop_link(STAT_NO_AP_FOUND)
    advance(600)
    wifi.poll(time.ticks_ms())
    shown = values(tab_lines(NETWORK_TAB, sources_with(wifi), time.ticks_ms()))
    assert shown["state"] == ("down, next join in 5 s", BAD), shown["state"]
    assert "network" not in shown


IN_ROOM = FakeAccessPoint(SSID.encode(), tail=(0x3A, 0x7F), channel=6, dbm=-48)
UPSTAIRS = FakeAccessPoint(SSID.encode(), tail=(0x11, 0x02), channel=11, dbm=-83)
NEIGHBOUR = FakeAccessPoint(b"next door", tail=(0x99, 0x99), channel=1, dbm=-70)


def wifi_test_on(wlan: FakeWlan) -> "tuple[WifiTest, EngineeringSources]":
    wlan.access_points = [UPSTAIRS, NEIGHBOUR, IN_ROOM]
    link = WifiLink(wlan, SSID, "correct horse battery staple", report=quiet)
    test = WifiTest(link, RadioTrace(wlan, dupterm=wlan.terminal.dupterm), report=quiet)
    return test, EngineeringSources(wifi=link, wifi_test=test)


def poll_test(test: WifiTest, duration_ms: int):
    for _ in range(duration_ms // 20):
        test.poll(time.ticks_ms())
        advance(20)


def test_the_wifi_tab_waits_for_the_button_and_still_shows_the_link():
    wlan = FakeWlan(rssi=-71)
    wlan.script_join((26, STAT_CONNECTING), (500, STAT_GOT_IP))
    test, sources = wifi_test_on(wlan)
    poll_test(test, 2_000)
    view = wifi_test_view(sources, time.ticks_ms())
    assert view.button == "Start the test" and not view.running
    assert (view.signal, view.signal_tone) == ("-71", NORMAL)
    assert view.state == ("joined, 192.0.2.195", GOOD)
    assert view.network == f'"{SSID}"'
    assert view.heard == [] and view.log == []


def test_the_wifi_tab_shows_the_access_points_heard_and_the_log_while_the_test_runs():
    wlan = FakeWlan()
    wlan.script_join((26, STAT_CONNECTING), (3_200, STAT_CONNECT_FAIL), events=((40, "AUTH,2,0"),))
    test, sources = wifi_test_on(wlan)
    test.start(time.ticks_ms())
    view = wifi_test_view(sources, time.ticks_ms())
    assert view.state == ("scanning", NORMAL) and view.heard == []
    poll_test(test, 3_000)
    view = wifi_test_view(sources, time.ticks_ms())
    assert view.button == "Stop the test" and view.running
    assert (view.signal, view.signal_tone) == ("-48", GOOD)
    assert view.state == ("try 1, joining for 1 s", NORMAL), view.state
    assert view.heard == [
        ("Heard 2 now, in 1 of 1 scans", "", HEADING),
        ("ch 6", "-48 dBm  WPA/WPA2  ends 3a:7f", GOOD),
        ("ch 11", "-83 dBm  WPA/WPA2  ends 11:02", WARN),
    ], view.heard
    assert view.log[-1] == "2 authentication failed: no reply in time", view.log
    poll_test(test, 2_500)
    view = wifi_test_view(sources, time.ticks_ms())
    assert view.state[0].startswith("not joined, try 2 in "), view.state
    assert view.state[1] == BAD


def test_the_wifi_tab_with_nothing_heard_shows_no_signal():
    wlan = FakeWlan()
    test, sources = wifi_test_on(wlan)
    wlan.access_points = [NEIGHBOUR]
    test.start(time.ticks_ms())
    poll_test(test, SCAN_LIMIT_MS + 200)
    view = wifi_test_view(sources, time.ticks_ms())
    assert (view.signal, view.signal_tone) == ("--", FAINT)
    assert view.heard == [("Heard none now, in 0 of 1 scans", "", HEADING)]


def test_the_wifi_tab_without_a_network_says_so_and_offers_no_button():
    view = wifi_test_view(EngineeringSources(), time.ticks_ms())
    assert view.button == ""
    assert view.state == ("off: secrets.py has no network", BAD)


def test_a_fault_on_the_wifi_tab_shows_instead_of_stopping_the_monitor():
    test, sources = wifi_test_on(FakeWlan())
    test.link = None  # pyright: ignore[reportAttributeAccessIssue] - a fault on purpose
    view = wifi_test_view(sources, time.ticks_ms())
    assert view.state[1] == BAD
    assert "AttributeError" in view.state[0]


def test_without_a_network_each_tab_says_so():
    sources = EngineeringSources()
    for tab in (NETWORK_TAB, MQTT_TAB):
        lines = tab_lines(tab, sources, time.ticks_ms())
        assert any(tone == BAD and "secrets.py" in value for _, value, tone in lines), lines


def test_the_mqtt_tab_names_the_built_in_broker_until_the_config_loads():
    shown_lines = tab_lines(MQTT_TAB, sources_with(), time.ticks_ms())
    assert ("", "test.mosquitto.org", "normal") in shown_lines
    shown = values(shown_lines)
    assert shown["from"][0] == "built in, until the config loads"
    assert shown["auth"][0] == "none"
    assert shown["state"] == ("connecting", FAINT)
    assert ("", "syn.horse/miasma/in/commands", "normal") in shown_lines


def broker_settings():
    return parse_config(PUBLISHED_WITH_AUTH).mqtt


def test_the_mqtt_tab_says_when_the_broker_wants_credentials_that_secrets_py_lacks():
    link = MqttLink("miasma-test", report=quiet)
    link.apply_settings(broker_settings())
    shown = values(tab_lines(MQTT_TAB, sources_with(mqtt=link), time.ticks_ms()))
    assert shown["from"][0] == "config file"
    assert shown["auth"] == ("missing from secrets.py", BAD)
    assert shown["state"] == ("down: no credentials", BAD)


def test_the_mqtt_tab_follows_a_session_and_the_commands():
    connection = FakeConnection([ACCEPTED], closes_after=False)
    link = MqttLink(
        "miasma-test",
        credentials=("mog", "tuna"),
        report=quiet,
        request=FakeHttpServer(("GET", response(body=CA_PEM))),
        connect=FakeConnector(connection),
        make_tls_context=lambda pem: ("context for", pem),
    )
    link.apply_settings(broker_settings())
    for _ in range(2):
        operation = link.next_operation()
        assert operation is not None
        _, steps, finished, _ = operation
        finished(run_steps(steps, limit=1_000))
    commands = CommandHandler({RESTART: lambda command: None}, presto(), report=quiet)
    commands.handle(
        InboundMessage("syn.horse/miasma/in/commands", json.dumps({"action": "restart"}).encode(), False, 0, None)
    )
    link.publish("syn.horse/miasma/out/logs", b"x" * 100)
    link.service()
    advance(125_000)
    sources = sources_with(mqtt=link, commands=commands)
    network = sources.network
    assert network is not None
    network.commands_refused = 3
    shown = values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))
    assert shown["state"] == ("up 2 min", GOOD), shown["state"]
    assert shown["port"][0] == "8883 over TLS"
    assert shown["auth"][0] == "user name and password"
    assert shown["sent"][0].startswith("1 message, "), shown["sent"]
    assert shown["commands"][0] == "1 run, 0 ignored, 3 refused"
    assert shown["last"][0] == "restart 2 min ago"


def test_the_mqtt_tab_shows_what_this_presto_is_called():
    sources = sources_with()
    assert sources.network is not None
    assert values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))["device"] == ("0abb01", NORMAL)
    sources.network.device.apply_names({"0abb01": "bench"})
    assert values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))["device"] == ("bench (0abb01)", NORMAL)


def test_the_mqtt_tab_shows_off_instead_of_the_waiting_lines_while_the_log_relay_is_off():
    sources = sources_with()
    assert sources.network is not None and sources.network.log_relay is not None
    sources.network.log_relay.add("a line that waits")
    assert values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))["logs"] == ("0 sent, 1 waiting", NORMAL)
    sources.network.relay_logs = False
    assert values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))["logs"] == ("0 sent, off", NORMAL)
    sources.network.relay_logs = True
    assert values(tab_lines(MQTT_TAB, sources, time.ticks_ms()))["logs"] == ("0 sent, 1 waiting", NORMAL)


def test_the_system_tab_shows_the_version_the_rows_and_storage():
    sources = sources_with()
    rows = [ReadoutRow("ICP-10125", 1), ReadoutRow("AS3935", 1)]
    rows[0].status = "live"
    rows[1].status = "failed"
    sources.readout = LiveReadout(rows, collection=measured_schedule(3_400_000))
    sources.boot_count = 3
    sources.reset_cause = 3
    shown = values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))
    assert shown["version"][0] == VERSION
    assert shown["rows"] == ("1 live, 1 failed, 0 starting", BAD), shown["rows"]
    assert shown["boots"][0] == "3"
    assert shown["memory"][0] == "3.2 MB free after gc"
    assert shown["card"] == ("none", WARN)
    assert shown["history"][0] == "RAM only"
    assert shown["running"][0] == "nothing"


class StandInCard:
    def __init__(self, mounted: bool, losses: int = 0, problem: "str | None" = None, next_try_ms: "int | None" = None):
        self.mounted = mounted
        self.losses = losses
        self.problem = problem
        self.next_try = next_try_ms

    def next_try_ms(self) -> "int | None":
        return self.next_try


def test_the_system_tab_follows_the_card():
    for card, expected, problem in (
        (StandInCard(True), ("mounted", GOOD), None),
        (StandInCard(True, losses=1), ("mounted, lost once", WARN), None),
        (StandInCard(True, losses=4), ("mounted, lost 4 times", WARN), None),
        (StandInCard(False, next_try_ms=5_000), ("none, next try in 5 s", WARN), None),
        (StandInCard(False, losses=1, next_try_ms=5_000), ("lost once, next try in 5 s", WARN), None),
        (
            StandInCard(False, losses=2, problem="OSError: no SD card", next_try_ms=240_000),
            ("lost 2 times, next try in 4 min", WARN),
            ("OSError: no SD card", WARN),
        ),
        (
            StandInCard(False, problem="no module named 'sdcard'"),
            ("none", WARN),
            ("no module named 'sdcard'", WARN),
        ),
    ):
        sources = sources_with()
        sources.card = card  # pyright: ignore[reportAttributeAccessIssue] - a stand-in with the same members
        shown = values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))
        assert shown["card"] == expected, shown["card"]
        assert shown.get("card fault") == problem, shown.get("card fault")


def test_the_system_tab_names_the_release_and_what_keeps_updates_away():
    """So that somebody in the room can read it out."""
    sources = sources_with()
    link = FakeBootLink(sequence=1_798_761_600, standing="trial", last_end="hung")
    link.rejected = {"sequence": 1_798_761_000, "reason": "crashed"}
    sources.release = ReleaseReport(link, "1798761000 ValueError: no such cat", None)  # pyright: ignore[reportArgumentType] - a stand-in
    shown = values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))
    assert shown["release"] == ("1798761600, trial", WARN)
    assert shown["proved"] == ("nothing yet", NORMAL)
    assert shown["last run"] == ("hung", BAD)
    assert shown["rejected"] == ("1798761000, crashed", BAD)
    assert shown["crash"] == ("1798761000 ValueError: no such cat", BAD)
    assert "off" in shown["updates"][0] and shown["updates"][1] == BAD


def test_the_release_comes_last_on_the_system_tab():
    """A crash or a failed install takes several rows, and the screen cuts off whatever no longer fits."""
    sources = sources_with()
    link = FakeBootLink(sequence=1_798_761_000)
    sources.release = ReleaseReport(link, "1798761000 " + "x" * 180, None)  # pyright: ignore[reportArgumentType] - a stand-in
    labels = [line[0] for line in tab_lines(SYSTEM_TAB, sources, time.ticks_ms())]
    assert labels.index("Network") < labels.index("Release") < labels.index("release"), labels
    assert labels[-1] == "crash", labels


def test_the_system_tab_says_when_there_is_no_boot_stage():
    sources = sources_with()
    sources.release = ReleaseReport(None, None, None)
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["release"] == ("none, no boot stage", NORMAL)


def test_a_good_release_shows_when_it_last_checked():
    sources = sources_with()
    link = FakeBootLink(sequence=1_798_761_600)
    check = UpdateCheck(link, "https://updates.example.org/m.json", "key", "firmware")  # pyright: ignore[reportArgumentType] - a stand-in
    check.check_succeeded()
    sources.release = ReleaseReport(link, None, check)  # pyright: ignore[reportArgumentType] - as above
    shown = values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))
    assert shown["release"] == ("1798761600, confirmed", GOOD)
    assert shown["last run"] == ("power lost", NORMAL)
    assert shown["updates"] == ("update checked 0 min ago", NORMAL)
    assert "rejected" not in shown and "crash" not in shown


def test_the_system_tab_names_the_light_matrix_and_every_file_passed_over():
    sources = sources_with()
    assert sources.monitor is not None
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["light"] == ("no XYZ matrix", WARN)
    sources.monitor.conditions.light_matrix = {"name": "esphome", "licence": "GPL-3.0-only"}
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["light"] == ("esphome XYZ matrix", NORMAL)
    sources.light_matrix_problems = ["as7343_xyz_calibrated.json: schema is 3, not 1"]
    lines = tab_lines(SYSTEM_TAB, sources, time.ticks_ms())
    assert ("skipped", "as7343_xyz_calibrated.json: schema is 3, not 1", BAD) in lines, lines


def measured_schedule(free_bytes: int) -> CollectionSchedule:
    """Return a collection schedule that has collected and then found `free_bytes` free."""
    schedule = CollectionSchedule(collect=lambda: None, mem_free=lambda: free_bytes)
    schedule.collect()
    schedule.measure()
    return schedule


def test_the_free_memory_is_the_reading_after_the_last_collection():
    sources = sources_with()
    sources.readout = LiveReadout([ReadoutRow("ICP-10125", 1)])
    sources.readout.take_heartbeat()
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["memory"][0] == "--"
    schedule = CollectionSchedule(collect=lambda: None, mem_free=lambda: 4_503_456)
    sources.readout = LiveReadout([ReadoutRow("ICP-10125", 1)], collection=schedule)
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["memory"][0] == "--"
    schedule.collect()
    schedule.measure()
    assert values(tab_lines(SYSTEM_TAB, sources, time.ticks_ms()))["memory"][0] == (
        f"{bytes_text(4_503_456)} free after gc"
    )


def test_a_long_etag_shows_its_start_alone():
    sources = sources_with()
    network = sources.network
    assert network is not None
    network.poller.etag = '"cdca4319e02ec55992b79e575cea452b"'
    shown = values(tab_lines(NETWORK_TAB, sources, time.ticks_ms()))
    assert shown["etag"][0] == "cdca4319e02ec559", shown["etag"]


def test_the_clock_shows_in_utc_once_set():
    sources = sources_with()
    monitor = sources.monitor
    assert monitor is not None
    monitor.wall_clock = lambda: epoch_from_civil(2026, 12, 18, 5, 23, 16)
    monitor.clock_restored()
    shown = values(tab_lines(NETWORK_TAB, sources, time.ticks_ms()))
    assert shown["clock"][1] == GOOD
    assert shown["clock"][0].endswith(" UTC"), shown["clock"]


class BrokenWifi(WifiLink):
    @property
    def state(self):
        raise RuntimeError("the interface went away")

    @state.setter
    def state(self, value):
        pass


def test_a_fault_while_working_out_a_tab_becomes_a_line_instead_of_stopping_the_loop():
    wifi = BrokenWifi(FakeWlan(), SSID, "password", report=quiet)
    lines = tab_lines(NETWORK_TAB, sources_with(wifi=wifi), time.ticks_ms())
    assert lines[0] == ("Fault", "", HEADING), lines
    assert "RuntimeError: the interface went away" in lines[1][1]
    assert tab_lines(SENSORS_TAB, sources_with(), time.ticks_ms()) == []
    assert tab_lines(LOG_TAB, sources_with(), time.ticks_ms()) == []


def twelve_per_character(text: str) -> int:
    return 12 * len(text)


def test_wrapping_breaks_at_spaces_and_inside_a_word_only_when_it_must():
    assert wrap_text("alpha beta gamma", 120, twelve_per_character) == ["alpha beta", "gamma"]
    assert wrap_text("x" * 25, 120, twelve_per_character) == ["x" * 10, "x" * 10, "x" * 5]
    assert wrap_text("", 120, twelve_per_character) == [""]


def test_the_log_keeps_the_newest_rows_at_the_bottom():
    lines = ["[1.000] first line", "[2.000] second line that wraps over the edge", "[3.000] third"]
    rows = log_rows(lines, 4, 120, twelve_per_character)
    # "[3.000] third" is 13 characters, wider than 10, so it wraps onto two rows.
    assert rows[-2:] == ["[3.000]", "third"], rows
    assert len(rows) == 4
    assert "[1.000] first" not in rows, "the oldest line has scrolled off"
    assert log_rows(lines, 0, 120, twelve_per_character) == []


class OddWifi(WifiLink):
    """An interface that answers with bytes and numbers where strings belong."""

    def network_name(self) -> "str | None":
        return b"Mog's network"  # pyright: ignore[reportReturnType] - an odd interface on purpose

    def gateway(self) -> "str | None":
        return 3232235521  # pyright: ignore[reportReturnType] - an odd interface on purpose


def test_every_value_reaches_the_screen_as_a_string_whatever_the_interface_answers():
    wlan = FakeWlan(rssi=-71)
    wlan.script_join((26, STAT_CONNECTING), (500, STAT_GOT_IP))
    wifi = OddWifi(wlan, SSID, "password", report=quiet)
    for _ in range(100):
        wifi.poll(time.ticks_ms())
        advance(20)
    for tab in (NETWORK_TAB, MQTT_TAB, SYSTEM_TAB):
        for label, value, tone in tab_lines(tab, sources_with(wifi=wifi), time.ticks_ms()):
            assert isinstance(label, str) and isinstance(value, str) and isinstance(tone, str), (label, value, tone)
