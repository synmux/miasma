"""The serial console's lines, copied to the microSD card in a file a day, so a soak test survives the computer.

`miasma.console.log()` passes every stamped line to `CardLog.add()`, which keeps it in RAM with the UTC time in front,
because the console's own stamp counts only from start-up. Every FLUSH_INTERVAL_MS the screen's idle hook, through
`Monitor.tick()`, appends the waiting lines to `LOG_DIRECTORY/YYYYMMDD.txt`, named for the UTC day of the flush. One
append every few seconds keeps the cost low on the card's FAT file system, where a write per line would not. syn asked
for this on 2026-12-17, so that a soak test no longer depends on the computer that runs `just logger`. A flush took
68 ms to 126 ms on the Presto on 2026-12-20, more as the day's file grows, because each one opens the file again and the
file system walks to its end. So a flush never shares an idle call with a history save or a refresh, as `miasma.ui`
explains: one that falls due with a save waits for the next tick.

Until the DS3231 sets the clock, lines wait in RAM, stamped UNKNOWN_UTC_STAMP, and the first flush after it puts them in that
day's file. The buffer holds BUFFER_LINES, drops the oldest past that, and says how many it dropped. A hang loses the
lines since the last flush, up to FLUSH_INTERVAL_MS of them, which a serial logger still catches.

A write that fails stops the log for good, with one report, so a pulled card never slows Miasma down. Nothing here
writes off the card: `miasma.storage.append_file_text()` refuses that while the display runs.
"""

import time

from micropython import const

from miasma.console import log
from miasma.local_time import UNKNOWN_UTC_STAMP, civil_from_epoch, utc_stamp
from miasma.storage import SD_MOUNT_POINT, append_file_text, make_directory

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

LOG_DIRECTORY = SD_MOUNT_POINT + "/logs"
FLUSH_INTERVAL_MS = const(5000)
BUFFER_LINES = const(1000)


def day_file_name(epoch_s: int) -> str:
    year, month, day = civil_from_epoch(epoch_s)[:3]
    return f"{year:04d}{month:02d}{day:02d}.txt"


class CardLog:
    """Lines waiting for the card, and the day files they go to. Set `clock_set` once the clock holds UTC."""

    def __init__(
        self,
        directory: str = LOG_DIRECTORY,
        wall_clock: "Callable[[], int] | None" = None,
        report: "Callable[[str], object]" = log,
    ):
        self.directory = directory
        self.wall_clock = time.time if wall_clock is None else wall_clock
        self.report = report
        self.enabled = True
        self.clock_set = False
        self._lines = []
        self._dropped = 0
        self._directory_ready = False
        self._next_flush_ms = time.ticks_add(time.ticks_ms(), FLUSH_INTERVAL_MS)

    def add(self, line: str):
        """Keep one console line for the card, with the UTC time in front once the clock is set."""
        if not self.enabled:
            return
        stamp = utc_stamp(int(self.wall_clock())) if self.clock_set else UNKNOWN_UTC_STAMP
        self._lines.append(f"{stamp} {line}")
        if len(self._lines) > BUFFER_LINES:
            del self._lines[0]
            self._dropped += 1

    def flush(self) -> bool:
        """Append the waiting lines to today's file. Returns True when it wrote. Waits for the clock, so that the lines
        go to the right day's file."""
        if not self.enabled or not self.clock_set or not self._lines:
            return False
        now_s = int(self.wall_clock())
        lines = self._lines
        self._lines = []
        if self._dropped:
            lines.insert(0, f"{utc_stamp(now_s)} card log: dropped {self._dropped} lines while waiting")
            self._dropped = 0
        path = f"{self.directory}/{day_file_name(now_s)}"
        try:
            if not self._directory_ready:
                make_directory(self.directory)
                self._directory_ready = True
            append_file_text(path, "\n".join(lines) + "\n")
        except (OSError, RuntimeError) as error:
            self.enabled = False
            self._lines = []
            self.report(f"card log: stopped, because {path} could not be written: {type(error).__name__}: {error}")
            return False
        return True

    def flush_if_due(self) -> bool:
        """Flush once FLUSH_INTERVAL_MS has passed since the last time this ran. Returns True when it went to the card:
        when it wrote, and also when the write failed and stopped the log, because a failed write can take as long."""
        now_ms = time.ticks_ms()
        if time.ticks_diff(now_ms, self._next_flush_ms) < 0:
            return False
        self._next_flush_ms = time.ticks_add(now_ms, FLUSH_INTERVAL_MS)
        was_enabled = self.enabled
        wrote = self.flush()
        return wrote or (was_enabled and not self.enabled)
