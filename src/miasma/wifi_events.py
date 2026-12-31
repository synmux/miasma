"""What the Wi-Fi radio says about each step of a join, in words.

`network.WLAN.status()` gives a failed join one of three numbers, and two of them mislead. An authentication that fails
reads as a wrong password or a refusal, even when the access point never answered, and a key exchange that times out
reads as still joining, because the driver starts the join again by itself. The radio knows more. With
`wlan.config(trace=1)`, the firmware's cyw43-driver prints every event that the radio sends it, in this form:

    [   52114] ASYNC(0000,SET_SSID,3,0,0)

The five fields are the flags, the event's name (or its number, where the driver has no name for it), a status, a
reason and the interface. No field holds the network's name or password. `parse_event()` reads one such line, and
`describe_event()` puts it in words, or gives None for an event that explains nothing.

The status and reason numbers come from several places. The status is the Broadcom firmware's own (`cyw43_ll.h` lists
the events; 1 is a failure, 2 a timeout, 5 no acknowledgement). An authentication's or an association's reason is the
access point's IEEE 802.11 status code, and the reason an access point gives as it drops the Presto is an IEEE 802.11
reason code. A lost link's reason is Broadcom's again. A number missing from the tables is shown as it is.

`RadioTrace` catches the lines. The driver prints them from an interrupt, so the stream that `os.dupterm()` attaches
must never run Python or allocate, and `micropython.RingIO`, a fixed buffer written in C, does neither. It holds
everything else that Miasma prints too, and what does not fit is dropped. While it is attached, two things need care.
MicroPython also reads its console input from it, so `stop()` must run before anything reads the console: `run()`
stops it on any way out, which includes the Ctrl-C of `just screenshot`. And a computer that holds the USB port open
without reading it can stall each printed event for up to 500 ms. So the trace runs only while syn has the Wi-Fi test
running.
"""

import os

import micropython
from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

EVENT_MARK = b"ASYNC("
FIELD_COUNT = const(5)

# Events that cyw43-driver prints by number.
RULED_OUT = "23"
FRAME_CHECK_FAILED = "49"
# Broadcom's WLC_E_MULTICAST_DECODE_ERROR. On syn's network on 2026-12-31 it came about 170 times a second between a
# join's association and the end of its key exchange, which gives the Presto the key for multicast.
MULTICAST_UNDECODED = "51"

SUCCESS = const(0)
UNSOLICITED = const(6)
# PSK_SUP's status once the keys are in place, WLC_SUP_KEYED.
KEYED = const(6)
# The PSK_SUP statuses that mean waiting for message 1, message 3 or the group key, and the reason for giving up.
KEY_WAITS = (4, 8, 10)
KEY_EXCHANGE_TIMEOUT = const(15)
LINK_IS_UP = const(1)

# Room for about 200 events. The loop reads them every 250 ms or less, but multicast alone can bring 170 a second.
TRACE_BUFFER_BYTES = const(8192)
# The longest unfinished line kept for the next read. An event's line has about 50 bytes.
LONGEST_LINE_BYTES = const(256)

STATUS_WORDS = {
    1: "the radio reported a failure",
    2: "no reply in time",
    4: "the radio gave up",
    5: "the access point did not acknowledge",
}

# IEEE 802.11 status codes, which an access point puts in its answer to an authentication or an association.
REFUSALS = {
    1: "it gave no reason",
    10: "it does not support what the Presto asked for",
    12: "a rule outside the standard, such as a block list",
    13: "it does not allow this kind of authentication",
    14: "a frame came out of order",
    16: "it waited too long for the Presto",
    17: "the access point is full",
    18: "the Presto lacks a data rate it requires",
    30: "it asked the Presto to try again later",
    31: "the access point requires protected management frames",
    40: "it found a fault in the request",
    41: "its group cipher is not one the Presto asked for",
    42: "its pairwise cipher is not one the Presto asked for",
    43: "its security type is not the one the Presto asked for",
    45: "it does not accept the Presto's security settings",
    46: "its rules forbid the cipher",
}

# IEEE 802.11 reason codes, which an access point sends as it drops a station.
DROPS = {
    1: "it gave no reason",
    2: "the authentication is no longer valid",
    3: "it is shutting the network down",
    4: "the Presto was silent for too long",
    5: "the access point is full",
    6: "the Presto was not authenticated",
    7: "the Presto was not associated",
    8: "the Presto moved to another access point",
    9: "the Presto was not authenticated",
    13: "it found a fault in the request",
    14: "a frame failed its integrity check",
    15: "the key exchange timed out, as with a wrong password",
    16: "the group key exchange timed out",
    17: "the security details changed during the key exchange",
    18: "the group cipher does not match",
    19: "the pairwise cipher does not match",
    20: "the security type does not match",
    24: "its rules forbid the cipher",
    34: "too many frames went unacknowledged",
}

# The radio's own reasons for a link that has gone down, WLC_E_LINK_BCN_LOSS and those after it.
LINK_LOSSES = {
    1: "the access point's beacons stopped arriving",
    2: "the Presto was disconnected",
    3: "the radio could not join again by itself",
}

# The radio's reasons for passing over an access point that has the right name.
RULED_OUT_REASONS = {
    1: "it is open, or encrypted when the Presto expected otherwise",
    3: "it is on the radio's deny list",
    4: "it is not on the radio's allow list",
    5: "its channel is not allowed in this country setting",
    6: "it requires spectrum management",
    7: "its channel is reserved for radar",
    8: "its security is not one the Presto asked for",
    9: "it shares no data rate with the Presto",
    10: "it requires a data rate the Presto lacks",
    12: "its cipher is not one the Presto supports",
    16: "it says it is too busy",
    18: "it is blocked for now",
}

# The radio's reasons for a key exchange that failed.
KEY_FAILURES = {
    1: "a key would not decrypt",
    5: "the ciphers do not match",
    7: "the access point's security details changed on the way",
    10: "the group ciphers do not match",
    12: "the group key would not decrypt",
    13: "a reply could not be sent",
    14: "the access point ended it",
}


# The steps of a join that worked, as `describe_event()` words them.
AUTHENTICATED = "authenticated"
ASSOCIATED = "associated"
LINK_UP = "link up"
PASSWORD_ACCEPTED = "password accepted"
NO_ANSWER = "no access point answered to this name"
UNDECODED_MULTICAST = "multicast arrived that the radio could not decode"
# What `describe_event()` says that does not explain a failure.
NOT_FAILURES = (AUTHENTICATED, ASSOCIATED, LINK_UP, PASSWORD_ACCEPTED, UNDECODED_MULTICAST)


def parse_event(line: bytes) -> "tuple[int, str, int, int] | None":
    """The (flags, name, status, reason) of the event on one line of the driver's trace, or None when the line holds
    no whole event."""
    start = line.find(EVENT_MARK)
    if start < 0:
        return None
    end = line.find(b")", start)
    if end < 0:
        return None
    fields = line[start + len(EVENT_MARK) : end].split(b",")
    if len(fields) != FIELD_COUNT or not fields[1]:
        return None
    try:
        return int(fields[0], 16), fields[1].decode(), int(fields[2]), int(fields[3])
    except ValueError:
        return None


def describe_event(flags: int, name: str, status: int, reason: int) -> "str | None":
    """One event in words, or None for an event that says nothing about why a join works or fails."""
    if name == "SET_SSID":
        if status == SUCCESS:
            return None
        if status == 3 and reason == 0:
            return NO_ANSWER
        return f"join failed: {_status_text(status, reason)}"
    if name == "AUTH":
        if status == UNSOLICITED:
            return None
        return AUTHENTICATED if status == SUCCESS else _refusal("authentication", status, reason)
    if name == "ASSOC":
        return ASSOCIATED if status == SUCCESS else _refusal("association", status, reason)
    if name == "LINK":
        return LINK_UP if flags & LINK_IS_UP else f"link lost: {_reason_text(LINK_LOSSES, reason)}"
    if name == "PSK_SUP":
        if status == KEYED:
            return PASSWORD_ACCEPTED
        if status in KEY_WAITS and reason == KEY_EXCHANGE_TIMEOUT:
            return "key exchange timed out: wrong password, or its messages were lost"
        if reason in KEY_FAILURES:
            return f"key exchange failed: {KEY_FAILURES[reason]} ({reason})"
        return f"key exchange failed: status {status}, reason {reason}"
    if name in ("DEAUTH_IND", "DISASSOC_IND"):
        return f"the access point dropped the Presto: {_reason_text(DROPS, reason)}"
    if name == RULED_OUT:
        return f"ruled out an access point: {_reason_text(RULED_OUT_REASONS, reason)}"
    if name == FRAME_CHECK_FAILED:
        return "a frame failed its integrity check"
    if name == MULTICAST_UNDECODED:
        return UNDECODED_MULTICAST
    return None


def _reason_text(words: "dict[int, str]", reason: int) -> str:
    return f"{words[reason]} ({reason})" if reason in words else f"reason {reason}"


def _status_text(status: int, reason: int) -> str:
    if status in STATUS_WORDS and reason == 0:
        return f"{STATUS_WORDS[status]} ({status})"
    return f"status {status}, reason {reason}"


def _refusal(step: str, status: int, reason: int) -> str:
    """A failed authentication or association: the access point's own reason where it answered with one, and otherwise
    what the radio saw."""
    if reason:
        words = REFUSALS.get(reason)
        return f"{step} refused: status {reason}" if words is None else f"{step} refused: {words} ({reason})"
    words = STATUS_WORDS.get(status)
    return f"{step} failed: status {status}" if words is None else f"{step} failed: {words}"


class RadioTrace:
    """The radio's events, caught from the driver's trace between `start()` and `stop()`. `wlan` is the station
    interface. `dupterm` stands in for `os.dupterm` in the tests: MicroPython's Unix port has none."""

    def __init__(self, wlan, dupterm: "Callable[[object | None], object] | None" = None):
        self._wlan = wlan
        self._dupterm = dupterm
        self._ring: "micropython.RingIO | None" = None
        self._console_before: "object | None" = None
        self._unfinished = b""

    def start(self):
        """Attach the buffer to the console and turn the driver's trace on. Where the firmware can do neither, the
        trace stays off, and `read_events()` gives nothing."""
        if self._ring is not None:
            return
        ring = micropython.RingIO(TRACE_BUFFER_BYTES)
        try:
            self._console_before = self._attach(ring)
        except (AttributeError, OSError):
            return
        self._ring = ring
        self._unfinished = b""
        try:
            self._wlan.config(trace=1)
        except (OSError, ValueError):
            self.stop()

    def stop(self):
        """Turn the trace off and take the buffer off the console. Safe to call at any time, and more than once."""
        if self._ring is None:
            return
        try:
            self._wlan.config(trace=0)
        except (OSError, ValueError):
            pass
        finally:
            self._attach(self._console_before)
            self._ring = None
            self._console_before = None

    def read_events(self) -> "list[tuple[int, str, int, int]]":
        """The events printed since the last read, oldest first, each as `parse_event()` gives it."""
        if self._ring is None:
            return []
        lines = (self._unfinished + (self._ring.read() or b"")).split(b"\n")
        self._unfinished = lines.pop()[-LONGEST_LINE_BYTES:]
        events = (parse_event(line) for line in lines)
        return [event for event in events if event is not None]

    def _attach(self, stream: "object | None") -> "object | None":
        if self._dupterm is not None:
            return self._dupterm(stream)
        return os.dupterm(stream)
