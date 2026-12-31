"""A stand-in for the firmware's `network.WLAN(network.STA_IF)`, the Presto's CYW43 Wi-Fi station.

It follows what the development Presto did on 2026-12-17. `connect()` returns at once, and `status()` then moves
through the CYW43's link states on the clock: 1 while it joins, 2 once it has joined but has no address yet, and 3,
`STAT_GOT_IP`, once DHCP has answered, which took 20 s on a weak link. A join that fails ends in -1, -2 or -3 after
about 3.2 s. A test scripts each join with `script_join()`.

With `config(trace=1)` the driver prints each event the radio sends it to the console, and so to whatever stream
`os.dupterm()` attached. `script_join(..., events=...)` scripts those lines, and `FakeTerminal` stands in for the
console.

`ioctl()` answers WLC_SCAN and WLC_SCAN_RESULTS as the Presto's radio did on 2026-12-31: at once, with a count of 0
until the scan has ended, and then with the records of the `access_points` that it heard. It hides every error.
"""

import struct
import time

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Sequence

STAT_IDLE = 0
STAT_CONNECTING = 1
LINK_NO_ADDRESS = 2
STAT_GOT_IP = 3
STAT_CONNECT_FAIL = -1
STAT_NO_AP_FOUND = -2
STAT_WRONG_PASSWORD = -3


# The security elements that an access point's beacon carries. An RSN element (48) holds its version, the group cipher,
# the pairwise ciphers, the kinds of key it accepts (2 for a WPA2 password, 6 for the same with SHA-256, 8 for WPA3)
# and its capabilities. WPA's older element is a vendor's own (221).
_RSN_START = b"\x01\x00\x00\x0f\xac\x04\x01\x00\x00\x0f\xac\x04"
OPEN = b"\x01\x04\x82\x84\x8b\x96"
WPA2 = OPEN + b"\x30\x14" + _RSN_START + b"\x01\x00\x00\x0f\xac\x02\x00\x00"
# What syn's in-room access point sent on 2026-12-31: WPA beside WPA2, whose password may use SHA-256.
WPA_AND_WPA2 = (
    OPEN
    + (b"\x30\x18" + _RSN_START + b"\x02\x00\x00\x0f\xac\x02\x00\x0f\xac\x06\x80\x00")
    + (b"\xdd\x16\x00\x50\xf2\x01\x01\x00\x00\x50\xf2\x04\x01\x00\x00\x50\xf2\x04\x01\x00\x00\x50\xf2\x02")
)
WPA2_AND_WPA3 = OPEN + b"\x30\x18" + _RSN_START + b"\x02\x00\x00\x0f\xac\x02\x00\x0f\xac\x08\x80\x00"
WPA3 = OPEN + b"\x30\x14" + _RSN_START + b"\x01\x00\x00\x0f\xac\x08\xc0\x00"


def rsn_with_keys(*kinds: int) -> bytes:
    """A beacon's elements whose RSN element accepts these kinds of key, by their numbers in IEEE 802.11."""
    suites = b"".join(b"\x00\x0f\xac" + bytes((kind,)) for kind in kinds)
    content = _RSN_START + struct.pack("<H", len(kinds)) + suites + b"\x00\x00"
    return OPEN + bytes((0x30, len(content))) + content


WLC_SCAN = (50 << 1) | 1
WLC_SCAN_RESULTS = 51 << 1
BSS_INFO_BYTES = 128
SCAN_RESULTS_VERSION = 109


class FakeAccessPoint:
    """An access point within the fake radio's hearing."""

    def __init__(self, ssid: bytes, tail: "tuple[int, int]", channel: int, dbm: int, elements: bytes = WPA_AND_WPA2):
        self.ssid = ssid
        self.bssid = bytes((2, 0, 0, 0)) + bytes(tail)
        self.channel = channel
        self.dbm = dbm
        self.elements = elements

    def record(self) -> bytes:
        """The radio firmware's record of it, a `wl_bss_info` of version 109 with the elements behind it."""
        length = BSS_INFO_BYTES + len(self.elements)
        record = bytearray(length + -length % 4)
        struct.pack_into("<II", record, 0, SCAN_RESULTS_VERSION, len(record))
        record[8:14] = self.bssid
        struct.pack_into("<HHB", record, 14, 100, 0x0431 if self.elements != OPEN else 0x0421, len(self.ssid))
        record[19 : 19 + len(self.ssid)] = self.ssid
        struct.pack_into("<h", record, 78, self.dbm)
        record[88] = self.channel
        struct.pack_into("<HHI", record, 116, BSS_INFO_BYTES, 0, len(self.elements))
        record[BSS_INFO_BYTES : BSS_INFO_BYTES + len(self.elements)] = self.elements
        return bytes(record)


def scan_results(access_points: "Sequence[FakeAccessPoint]") -> bytes:
    """What WLC_SCAN_RESULTS answers once a scan has ended."""
    records = b"".join(point.record() for point in access_points)
    return struct.pack("<III", 12 + len(records), SCAN_RESULTS_VERSION, len(access_points)) + records


class FakeTerminal:
    """The console, with the one extra stream that `os.dupterm()` attaches."""

    def __init__(self):
        self.stream = None
        self.printed = []

    def dupterm(self, stream):
        previous, self.stream = self.stream, stream
        return previous

    def print_line(self, line: bytes):
        self.printed.append(line)
        if self.stream is not None:
            self.stream.write(line + b"\n")


class FakeWlan:
    def __init__(self, rssi: int = -84, address: str = "192.0.2.195"):
        self.terminal = FakeTerminal()
        self.trace = 0
        # The FakeAccessPoints that a scan hears, how long it takes, and each request's bytes.
        self.access_points = []
        self.scan_ms = 1_500
        self.scan_requests = []
        self._scan_started_ms = 0
        self.is_active = False
        self.ssid = ""
        self.channel = 6
        self.mac = bytes((0x28, 0xCD, 0xC1, 0x0A, 0xBB, 0x01))
        self.gateway = "192.0.2.1"
        self.broken = False
        self.link_status = STAT_IDLE
        self.rssi = rssi
        self.address = address
        self.connect_calls = []
        # What `connect()` raises, as it does for a password longer than 64 characters.
        self.connect_error: "OSError | None" = None
        self.disconnect_count = 0
        # Each join takes the next script: a list of (milliseconds after connect(), status).
        self._join_scripts = []
        self._pending = []
        self._pending_events = []

    def script_join(self, *steps: "tuple[int, int]", events: "tuple[tuple[int, str], ...]" = ()):
        """Queue the status changes of the next join, each as (milliseconds after `connect()`, status), and the
        radio's events, each as (milliseconds after `connect()`, "NAME,status,reason")."""
        self._join_scripts.append((list(steps), list(events)))

    def drop_link(self, status: int = STAT_NO_AP_FOUND):
        """Lose the link, as when the access point goes away."""
        self._pending = []
        self.link_status = status

    def active(self, state: "bool | None" = None) -> "bool | None":
        if state is None:
            return self.is_active
        self.is_active = bool(state)
        return None

    def connect(self, ssid: str, password: str):
        if not self.is_active:
            raise OSError("the interface is not active")
        self.connect_calls.append((ssid, password, time.ticks_ms()))
        if self.connect_error is not None:
            raise self.connect_error
        self.ssid = ssid
        self.link_status = STAT_CONNECTING
        started_ms = time.ticks_ms()
        steps, events = self._join_scripts.pop(0) if self._join_scripts else ([], [])
        self._pending = [(time.ticks_add(started_ms, after_ms), status) for after_ms, status in steps]
        self._pending_events = [(time.ticks_add(started_ms, after_ms), event) for after_ms, event in events]

    def disconnect(self):
        self.disconnect_count += 1
        self._pending = []
        self._pending_events = []
        self.link_status = STAT_IDLE

    def status(self, parameter: "str | None" = None) -> int:
        if parameter == "rssi":
            if self.broken:
                raise OSError("the CYW43 did not answer")
            return self.rssi
        if parameter is not None:
            raise ValueError("unknown status parameter")
        now_ms = time.ticks_ms()
        while self._pending and time.ticks_diff(now_ms, self._pending[0][0]) >= 0:
            self.link_status = self._pending.pop(0)[1]
        self._print_events(now_ms)
        return self.link_status

    def _print_events(self, now_ms):
        while self._pending_events and time.ticks_diff(now_ms, self._pending_events[0][0]) >= 0:
            event_ms, event = self._pending_events.pop(0)
            if self.trace:
                self.terminal.print_line(b"[% 8d] ASYNC(0000,%s,0)" % (event_ms, event.encode()))

    def ioctl(self, command: int, buffer: bytearray):
        """The firmware's `WLAN.ioctl()` for the two scan commands. It returns None and raises nothing, whatever the
        radio said."""
        if self.broken:
            return
        if command == WLC_SCAN:
            self.scan_requests.append(bytes(buffer))
            self._scan_started_ms = time.ticks_ms()
        elif command == WLC_SCAN_RESULTS:
            heard = []
            if self.scan_requests and time.ticks_diff(time.ticks_ms(), self._scan_started_ms) >= self.scan_ms:
                request = self.scan_requests[-1]
                name = request[4 : 4 + request[0]]
                heard = [point for point in self.access_points if point.ssid == name]
            results = scan_results(heard)
            buffer[: len(results)] = results
        else:
            raise ValueError("an ioctl that this fake does not know")

    def isconnected(self) -> bool:
        return self.status() == STAT_GOT_IP

    def ipconfig(self, key: str):
        if key == "addr4":
            return (self.address, "255.255.255.0")
        if key == "gw4":
            return self.gateway
        raise ValueError("unknown ipconfig key")

    def config(self, key: "str | None" = None, trace: "int | None" = None):
        """The firmware's `WLAN.config()` for the keys the engineering screen reads, and for setting `trace`. In
        station mode, `ssid` is the network joined."""
        if self.broken:
            raise OSError("the CYW43 did not answer")
        if trace is not None:
            self.trace = trace
            return None
        if key in ("ssid", "essid"):
            return self.ssid
        if key == "channel":
            return self.channel
        if key == "mac":
            return self.mac
        raise ValueError("unknown config key")
