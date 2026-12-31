"""Tests for miasma.wifi_events: the radio's own account of a join, read from the driver's trace lines."""

from fake_wlan import FakeWlan

from miasma.wifi_events import RadioTrace, describe_event, parse_event

# Lines as cyw43-driver's cyw43_dump_async_event() prints them: "[% 8d] ASYNC(%04x,NAME,status,reason,interface)".
JOINED_LINES = (
    b"[   52114] ASYNC(0000,AUTH,0,0,0)",
    b"[   52120] ASYNC(0000,ASSOC,0,0,0)",
    b"[   52121] ASYNC(0001,LINK,0,0,0)",
    b"[   52122] ASYNC(0000,SET_SSID,0,0,0)",
    b"[   52160] ASYNC(0000,PSK_SUP,6,0,0)",
)


def described(line: bytes) -> "str | None":
    event = parse_event(line)
    assert event is not None, line
    return describe_event(*event)


def test_a_trace_line_gives_the_flags_name_status_and_reason():
    assert parse_event(b"[   52114] ASYNC(0001,LINK,0,2,0)") == (1, "LINK", 0, 2)


def test_an_event_the_driver_has_no_name_for_keeps_its_number():
    assert parse_event(b"[  123456] ASYNC(0000,23,0,8,0)") == (0, "23", 0, 8)


def test_a_line_that_is_no_event_or_a_torn_one_gives_none():
    for line in (
        b"",
        b"2026-12-31T14:55:00Z heartbeat: 10 live",
        b"[   52114] ASYNC(0001,LINK,0",
        b"[   52114] ASYNC(0001,LINK,0,x,0)",
        b"[   52114] ASYNC(,,,,)",
        b"ASYNC(0000,AUTH,0,0,0) ASYNC(",
    ):
        event = parse_event(line)
        assert event is None or event == (0, "AUTH", 0, 0), (line, event)


def test_a_join_that_works_reads_as_its_steps():
    assert [described(line) for line in JOINED_LINES] == [
        "authenticated",
        "associated",
        "link up",
        None,
        "password accepted",
    ]


def test_no_answer_to_the_name_says_so():
    assert described(b"[1] ASYNC(0000,SET_SSID,3,0,0)") == "no access point answered to this name"


def test_an_authentication_that_gets_no_reply_is_not_called_a_wrong_password():
    text = described(b"[1] ASYNC(0000,AUTH,2,0,0)")
    assert text == "authentication failed: no reply in time"
    text = described(b"[1] ASYNC(0000,AUTH,5,0,0)")
    assert text == "authentication failed: the access point did not acknowledge"


def test_a_refused_authentication_or_association_gives_the_access_points_reason():
    assert described(b"[1] ASYNC(0000,AUTH,1,17,0)") == "authentication refused: the access point is full (17)"
    assert described(b"[1] ASYNC(0000,ASSOC,1,31,0)") == (
        "association refused: the access point requires protected management frames (31)"
    )
    assert described(b"[1] ASYNC(0000,ASSOC,1,250,0)") == "association refused: status 250"


def test_a_password_the_access_point_rejects_shows_as_the_key_exchange():
    assert described(b"[1] ASYNC(0000,PSK_SUP,4,15,0)") == (
        "key exchange timed out: wrong password, or its messages were lost"
    )
    assert described(b"[1] ASYNC(0000,PSK_SUP,1,5,0)") == "key exchange failed: the ciphers do not match (5)"
    assert described(b"[1] ASYNC(0000,PSK_SUP,1,99,0)") == "key exchange failed: status 1, reason 99"


def test_the_access_point_dropping_the_presto_gives_the_standards_reason():
    assert described(b"[1] ASYNC(0000,DEAUTH_IND,0,2,0)") == (
        "the access point dropped the Presto: the authentication is no longer valid (2)"
    )
    assert described(b"[1] ASYNC(0000,DISASSOC_IND,0,99,0)") == "the access point dropped the Presto: reason 99"


def test_an_access_point_the_radio_rules_out_says_why():
    assert described(b"[1] ASYNC(0000,23,0,8,0)") == (
        "ruled out an access point: its security is not one the Presto asked for (8)"
    )
    assert described(b"[1] ASYNC(0000,23,0,5,0)") == (
        "ruled out an access point: its channel is not allowed in this country setting (5)"
    )
    assert described(b"[1] ASYNC(0000,23,0,77,0)") == "ruled out an access point: reason 77"


def test_multicast_that_the_radio_cannot_decode_yet_says_so():
    assert described(b"[1] ASYNC(0000,51,0,0,0)") == "multicast arrived that the radio could not decode"


def test_link_lost_is_told_from_link_up_by_the_flag_and_says_why():
    assert described(b"[1] ASYNC(0001,LINK,0,2,0)") == "link up"
    assert described(b"[1] ASYNC(0000,LINK,0,1,0)") == "link lost: the access point's beacons stopped arriving (1)"
    assert described(b"[1] ASYNC(0000,LINK,0,2,0)") == "link lost: the Presto was disconnected (2)"
    assert described(b"[1] ASYNC(0000,LINK,0,9,0)") == "link lost: reason 9"


def test_chatter_that_explains_nothing_gives_no_line():
    for line in (
        b"[1] ASYNC(0000,ESCAN_RESULT,8,0,0)",
        b"[1] ASYNC(0000,ASSOC_REQ_IE,0,0,0)",
        b"[1] ASYNC(0000,ASSOC_RESP_IE,0,0,0)",
        b"[1] ASYNC(0000,JOIN,0,0,0)",
        b"[1] ASYNC(0000,AUTH,6,0,0)",
        b"[1] ASYNC(0000,26,0,0,0)",
        # The Presto's own disconnect(), as events 5 and 11.
        b"[1] ASYNC(0000,5,0,3,0)",
        b"[1] ASYNC(0000,DISASSOC,0,8,0)",
    ):
        assert described(line) is None, line


def test_an_unknown_failure_still_shows_with_its_numbers():
    assert described(b"[1] ASYNC(0000,SET_SSID,1,0,0)") == "join failed: the radio reported a failure (1)"
    assert described(b"[1] ASYNC(0000,SET_SSID,12,3,0)") == "join failed: status 12, reason 3"
    assert described(b"[1] ASYNC(0000,49,0,0,0)") == "a frame failed its integrity check"


def test_the_trace_hands_over_the_events_printed_since_the_last_read():
    wlan = FakeWlan()
    trace = RadioTrace(wlan, dupterm=wlan.terminal.dupterm)
    trace.start()
    assert wlan.trace == 1
    wlan.terminal.print_line(b"Miasma [      1.234] heartbeat: 10 live")
    for line in JOINED_LINES[:2]:
        wlan.terminal.print_line(line)
    assert trace.read_events() == [(0, "AUTH", 0, 0), (0, "ASSOC", 0, 0)]
    assert trace.read_events() == []
    wlan.terminal.print_line(JOINED_LINES[2])
    assert trace.read_events() == [(1, "LINK", 0, 0)]


def test_a_line_half_printed_at_a_read_is_finished_by_the_next():
    wlan = FakeWlan()
    trace = RadioTrace(wlan, dupterm=wlan.terminal.dupterm)
    trace.start()
    stream = wlan.terminal.stream
    assert stream is not None
    stream.write(b"[1] ASYNC(0000,SET_S")
    assert trace.read_events() == []
    stream.write(b"SID,3,0,0)\n")
    assert trace.read_events() == [(0, "SET_SSID", 3, 0)]


def test_stopping_the_trace_silences_the_driver_and_gives_the_console_back():
    wlan = FakeWlan()
    trace = RadioTrace(wlan, dupterm=wlan.terminal.dupterm)
    trace.start()
    trace.stop()
    assert wlan.trace == 0
    assert wlan.terminal.stream is None
    assert trace.read_events() == []
    # Stopping twice, as when the test ends and then the application does, changes nothing.
    trace.stop()
    assert wlan.terminal.stream is None


def test_the_console_comes_back_even_when_the_radio_no_longer_answers():
    wlan = FakeWlan()
    trace = RadioTrace(wlan, dupterm=wlan.terminal.dupterm)
    trace.start()
    wlan.broken = True
    trace.stop()
    assert wlan.terminal.stream is None


def test_firmware_without_a_second_console_stream_leaves_the_trace_off():
    wlan = FakeWlan()

    def dupterm(stream):
        raise AttributeError("no dupterm")

    trace = RadioTrace(wlan, dupterm=dupterm)
    trace.start()
    assert wlan.trace == 0
    assert trace.read_events() == []
