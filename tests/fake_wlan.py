"""A stand-in for the firmware's `network.WLAN(network.STA_IF)`, the Presto's CYW43 Wi-Fi station.

It follows what the development Presto did on 2026-12-17. `connect()` returns at once, and `status()` then moves
through the CYW43's link states on the clock: 1 while it joins, 2 once it has joined but has no address yet, and 3,
`STAT_GOT_IP`, once DHCP has answered, which took 20 s on a weak link. A join that fails ends in -1, -2 or -3 after
about 3.2 s. A test scripts each join with `script_join()`.
"""

import time

STAT_IDLE = 0
STAT_CONNECTING = 1
LINK_NO_ADDRESS = 2
STAT_GOT_IP = 3
STAT_CONNECT_FAIL = -1
STAT_NO_AP_FOUND = -2
STAT_WRONG_PASSWORD = -3


class FakeWlan:
    def __init__(self, rssi: int = -84, address: str = "192.0.2.195"):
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
        self.disconnect_count = 0
        # Each join takes the next script: a list of (milliseconds after connect(), status).
        self._join_scripts = []
        self._pending = []

    def script_join(self, *steps: "tuple[int, int]"):
        """Queue the status changes of the next join, each as (milliseconds after `connect()`, status)."""
        self._join_scripts.append(list(steps))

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
        self.ssid = ssid
        self.link_status = STAT_CONNECTING
        started_ms = time.ticks_ms()
        steps = self._join_scripts.pop(0) if self._join_scripts else []
        self._pending = [(time.ticks_add(started_ms, after_ms), status) for after_ms, status in steps]

    def disconnect(self):
        self.disconnect_count += 1
        self._pending = []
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
        return self.link_status

    def isconnected(self) -> bool:
        return self.status() == STAT_GOT_IP

    def ipconfig(self, key: str):
        if key == "addr4":
            return (self.address, "255.255.255.0")
        if key == "gw4":
            return self.gateway
        raise ValueError("unknown ipconfig key")

    def config(self, key: str):
        """The firmware's `WLAN.config()` for the keys the engineering screen reads. In station mode, `ssid` is the
        network joined."""
        if self.broken:
            raise OSError("the CYW43 did not answer")
        if key in ("ssid", "essid"):
            return self.ssid
        if key == "channel":
            return self.channel
        if key == "mac":
            return self.mac
        raise ValueError("unknown config key")
