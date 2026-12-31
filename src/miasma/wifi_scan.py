"""A Wi-Fi scan for one network's access points that never waits for the radio, unlike `network.WLAN.scan()`.

The firmware's `scan()` returns after 640 ms to 1.5 s on the Presto, which is more than one turn of the loop may take.
The radio itself needs nobody to wait: WLC_SCAN starts a scan, and WLC_SCAN_RESULTS then gives what it has found, each
in about 1 ms. `WLAN.ioctl()` passes both on. `NameScan` starts one with `start()`, and `poll()` gives the access
points once the scan has ended.

The scan is passive: the radio listens for the beacons that every access point sends about ten times a second, and
asks nobody to answer. So it hears an access point that ignores the Presto, or that does not hear it. A join's own scan
asks, and reports such an access point as not there. On 2026-12-31 passive scans heard syn's in-room access point 21
times in 24, and active ones 16 in 24.

The results also hold what each access point's beacon says about security, which `scan()` leaves out, so
`security_of()` can tell WPA3 from WPA2.

The numbers and the layouts are the Broadcom firmware's, as its `wlioctl.h` gives them: WLC_SCAN takes a
`wl_scan_params`, and WLC_SCAN_RESULTS fills a `wl_scan_results`, 12 bytes and then one `wl_bss_info` for each access
point. `ioctl()` hides every error, so `poll()` clears the header first and believes only a version that it knows.
"""

import struct
import time

from micropython import const

# cyw43-driver takes an ioctl's number shifted left by one, with the lowest bit set for a command that sets.
SCAN = const((50 << 1) | 1)
SCAN_RESULTS = const(51 << 1)

RESULTS_VERSION = const(109)
RESULTS_HEADER_BYTES = const(12)
# Each access point takes about 600 bytes, and the driver can move about 2000 at once.
RESULTS_BYTES = const(1400)

# How often `poll()` asks the radio, and when it gives up on one that has found nothing: only a count above 0 says that
# a scan has ended.
POLL_INTERVAL_MS = const(100)
# A passive scan of every channel took 1480 to 1500 ms.
SCAN_LIMIT_MS = const(2_000)

USUAL = const(-1)
PASSIVE = const(1)
ANY_KIND_OF_NETWORK = const(2)

# Where a `wl_bss_info` keeps what Miasma reads, and the bytes it has before the beacon's elements.
RECORD_LENGTH_AT = const(4)
ADDRESS_AT = const(8)
CAPABILITY_AT = const(16)
NAME_LENGTH_AT = const(18)
NAME_AT = const(19)
SIGNAL_AT = const(78)
CHANNEL_AT = const(88)
ELEMENTS_AT = const(116)
RECORD_BYTES = const(128)

CAPABILITY_PRIVACY = const(0x10)
RSN_ELEMENT = const(48)
VENDOR_ELEMENT = const(221)
WPA_VENDOR = b"\x00\x50\xf2\x01"
RSN_VENDOR = b"\x00\x0f\xac"
# The kinds of key in an RSN element, by their numbers in IEEE 802.11. First the passwords that the Presto joins with:
# WPA2's, plain or with SHA-256, and WPA3's.
PASSWORD_KEYS = (("WPA2", (2, 6)), ("WPA3", (8, 24)))
# Then those that it does not ask for: the same passwords for fast roaming (802.11r) only, a login for each person, and
# encryption without a password.
OTHER_KEYS = (("WPA2-FT", (4,)), ("WPA3-FT", (9, 25)), ("802.1X", (1, 3, 5, 11, 12, 13)), ("no password", (18,)))


class AccessPoint:
    """An access point that sends the network's name: the last two bytes of its address, its channel, its signal
    strength in dBm and its kind of security."""

    def __init__(self, tail: str, channel: int, dbm: int, security: str):
        self.tail = tail
        self.channel = channel
        self.dbm = dbm
        self.security = security


def scan_request(name: bytes) -> bytearray:
    """The `wl_scan_params` that listen for one network's name on every channel, for the radio's usual times."""
    request = bytearray(64)
    struct.pack_into("<I", request, 0, len(name))
    request[4 : 4 + len(name)] = name
    request[36:42] = b"\xff" * 6
    request[42] = ANY_KIND_OF_NETWORK
    request[43] = PASSIVE
    # The probes to send, the times on a channel, and a count of channels, where 0 is all of them.
    struct.pack_into("<iiiii", request, 44, USUAL, USUAL, USUAL, USUAL, 0)
    return request


def _elements(data):
    """Each whole element of a beacon, as its number and its bytes."""
    offset = 0
    while offset + 2 <= len(data):
        end = offset + 2 + data[offset + 1]
        if end > len(data):
            return
        yield data[offset], data[offset + 2 : end]
        offset = end


def _key_kinds(rsn) -> "list[int]":
    """The kinds of key that an RSN element accepts: they follow the version, the group cipher and the other ciphers."""
    if len(rsn) < 8:
        return []
    offset = 8 + 4 * struct.unpack_from("<H", rsn, 6)[0]
    if offset + 2 > len(rsn):
        return []
    count = struct.unpack_from("<H", rsn, offset)[0]
    suites = (rsn[start : start + 4] for start in range(offset + 2, offset + 2 + 4 * count, 4))
    return [suite[3] for suite in suites if len(suite) == 4 and bytes(suite[:3]) == RSN_VENDOR]


def _names_of(kinds: "list[int]", names) -> "list[str]":
    return [name for name, numbers in names if any(kind in numbers for kind in kinds)]


def _rsn_security(kinds: "list[int]") -> "list[str]":
    """The passwords that the Presto joins with, or, where there is none of those, what the access point asks for."""
    known = _names_of(kinds, PASSWORD_KEYS) or _names_of(kinds, OTHER_KEYS)
    if known:
        return known
    return [f"key type {kinds[0]}" if kinds else "unknown"]


def security_of(elements, private: bool) -> str:
    """The security that a beacon offers. `private` is its privacy flag, which any encryption sets."""
    offers = []
    for number, content in _elements(elements):
        if number == VENDOR_ELEMENT and bytes(content[:4]) == WPA_VENDOR:
            offers.insert(0, "WPA")
        elif number == RSN_ELEMENT:
            offers.extend(_rsn_security(_key_kinds(content)))
    if offers == ["WPA3"]:
        return "WPA3 only"
    if offers:
        return "/".join(offers)
    return "WEP" if private else "open"


def parse_results(results, name: bytes) -> "list[AccessPoint]":
    """The access points in a `wl_scan_results` that send `name`, strongest first. A record cut short is left out."""
    points = []
    view = memoryview(results)
    offset = RESULTS_HEADER_BYTES
    while offset + RECORD_BYTES <= len(view):
        record_bytes = struct.unpack_from("<I", view, offset + RECORD_LENGTH_AT)[0]
        if record_bytes < RECORD_BYTES or offset + record_bytes > len(view):
            break
        record = view[offset : offset + record_bytes]
        offset += record_bytes
        if bytes(record[NAME_AT : NAME_AT + record[NAME_LENGTH_AT]]) != name:
            continue
        address = record[ADDRESS_AT : ADDRESS_AT + 6]
        capability = struct.unpack_from("<H", record, CAPABILITY_AT)[0]
        elements_offset, _, elements_bytes = struct.unpack_from("<HHI", record, ELEMENTS_AT)
        elements = record[elements_offset : elements_offset + elements_bytes]
        points.append(
            AccessPoint(
                f"{address[4]:02x}:{address[5]:02x}",
                record[CHANNEL_AT],
                struct.unpack_from("<h", record, SIGNAL_AT)[0],
                security_of(elements, bool(capability & CAPABILITY_PRIVACY)),
            )
        )
    points.sort(key=lambda point: -point.dbm)
    return points


class NameScan:
    """Scans for the access points that send one network's name. `wlan` is the station interface."""

    def __init__(self, wlan, name: bytes):
        self._wlan = wlan
        self._name = name
        self._results = bytearray(RESULTS_BYTES)
        self._started_ms = 0
        self._next_poll_ms = 0

    def start(self, now_ms):
        """Start a scan. One that is still running is given up."""
        self._wlan.ioctl(SCAN, scan_request(self._name))
        self._started_ms = now_ms
        self._next_poll_ms = time.ticks_add(now_ms, POLL_INTERVAL_MS)

    def poll(self, now_ms) -> "list[AccessPoint] | None":
        """The access points heard, strongest first, once the scan has ended, and None until then."""
        if time.ticks_diff(now_ms, self._next_poll_ms) < 0:
            return None
        self._next_poll_ms = time.ticks_add(now_ms, POLL_INTERVAL_MS)
        struct.pack_into("<III", self._results, 0, len(self._results), 0, 0)
        self._wlan.ioctl(SCAN_RESULTS, self._results)
        used_bytes, version, count = struct.unpack_from("<III", self._results, 0)
        if version == RESULTS_VERSION and count:
            return parse_results(memoryview(self._results)[:used_bytes], self._name)
        if time.ticks_diff(now_ms, self._started_ms) >= SCAN_LIMIT_MS:
            return []
        return None
