"""The console's lines for MQTT: kept in RAM until the network service publishes them to the logs topic.

`miasma.console.log()` passes every stamped line to `LogRelay.add()`, as it does to the card log, with the UTC time
in front once the clock is set, because a line can wait minutes before it leaves. The serial console and the card log
get every line as before, and MQTT is an extra copy. The network service takes lines with `take()` while an MQTT
session is up, puts this Presto's name beside each, and gives back any that the session had no room for. While the
config file's `mqtt.logs.enabled` is false it takes none, and the relay carries on keeping its newest lines.

The relay holds BUFFER_LINES and drops the oldest past that, which covers start-up and a short outage. The next
batch it hands out starts with a line that counts the dropped ones. A sink must never call `log()`, which would call
the sink again, so the relay reports nothing itself.
"""

import time

from micropython import const

from miasma.local_time import UNKNOWN_UTC_STAMP, utc_stamp

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

BUFFER_LINES = const(200)


class LogRelay:
    """Stamped console lines waiting for MQTT. Set `clock_set` once the clock holds UTC."""

    def __init__(self, wall_clock: "Callable[[], int] | None" = None):
        self.wall_clock = time.time if wall_clock is None else wall_clock
        self.clock_set = False
        self._lines = []
        self._dropped = 0

    @property
    def waiting(self) -> int:
        return len(self._lines)

    def add(self, line: str):
        """Keep one console line, with the UTC time in front once the clock is set."""
        self._lines.append(f"{self._stamp()} {line}")
        self._trim()

    def take(self, count: int) -> "list[str]":
        """Hand out up to `count` lines, oldest first, led by a count of any lines dropped since the last batch."""
        if not self._lines and not self._dropped:
            return []
        lines = []
        if self._dropped:
            lines.append(f"{self._stamp()} log relay: dropped {self._dropped} lines while MQTT could not take them")
            self._dropped = 0
        room = max(0, count - len(lines))
        lines.extend(self._lines[:room])
        del self._lines[:room]
        return lines

    def give_back(self, lines: "list[str]"):
        """Put back lines that could not be published, ahead of the rest, dropping the oldest past BUFFER_LINES."""
        self._lines[0:0] = lines
        self._trim()

    def _stamp(self) -> str:
        return utc_stamp(int(self.wall_clock())) if self.clock_set else UNKNOWN_UTC_STAMP

    def _trim(self):
        excess = len(self._lines) - BUFFER_LINES
        if excess > 0:
            del self._lines[:excess]
            self._dropped += excess
