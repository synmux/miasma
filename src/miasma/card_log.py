"""The serial console's lines, copied to the microSD card in a file a day, so a soak test survives the computer.

`miasma.console.log()` passes every stamped line to `CardLog.add()`, which keeps it in RAM with the UTC time in front,
because the console's own stamp counts only from start-up. Every FLUSH_INTERVAL_MS the screen's idle hook, through
`Monitor.tick()`, appends the waiting lines to `LOG_DIRECTORY/YYYYMMDD.txt`, named for the UTC day of the lines. One
append every few seconds keeps the cost low on the card's FAT file system, where a write per line would not. syn asked
for this on 2026-12-17, so that a soak test no longer depends on the computer that runs `just logger`. A flush took
68 ms to 126 ms on the Presto on 2026-12-20, more as the day's file grows, because each one opens the file again and the
file system walks to its end. So a flush never shares an idle call with a history save or a refresh, as `miasma.ui`
explains: one that falls due with a save waits for the next tick.

Until the DS3231 sets the clock, lines wait in RAM, stamped UNKNOWN_UTC_STAMP, and the first flushes after it put them in
the file of the next line that has a date. The buffer holds BUFFER_LINES, drops the oldest past that, and says how many
it dropped. A hang loses the lines since the last flush, up to FLUSH_INTERVAL_MS of them, which a serial logger still
catches.

Lines wait in the same way while there is no card, or none that works: `Monitor.tick()` sets `enabled` to what
`miasma.card_keeper` says. After a long wait a flush takes MOST_CHARACTERS_PER_FLUSH at most, and the rest follow
CATCH_UP_INTERVAL_MS apart, because the whole buffer at once would hold the live readout's loop for over a second. A
card that still answers can refuse a write too, for example when it is full. Each such failure doubles the pause before
the next try, up to LONGEST_PAUSE_MS, and the console gets one line for all of them. Lines whose write failed are
written again, so a write that failed only at its very end can leave them in the file twice. Nothing here writes off the card:
`miasma.storage.append_file_text()` refuses that while the display runs.
"""

import time

from micropython import const

from miasma.console import log
from miasma.local_time import UNKNOWN_UTC_STAMP, utc_stamp
from miasma.storage import SD_MOUNT_POINT, append_file_text, make_directory, start_sd_card_job

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

LOG_DIRECTORY = SD_MOUNT_POINT + "/logs"
FLUSH_INTERVAL_MS = const(5000)
BUFFER_LINES = const(1000)
MOST_CHARACTERS_PER_FLUSH = const(4096)
CATCH_UP_INTERVAL_MS = const(1000)
LONGEST_PAUSE_MS = const(600_000)
# Half of the watchdog's 16 s, because nothing feeds it after a crash or at the end of a trial. At the 126 ms that a
# flush took at most on 2026-12-20, 1000 lines of 100 characters need about 3 s.
FLUSH_EVERYTHING_LIMIT_MS = const(8000)

# A stamp starts with its date, as in "2026-12-17".
_DATE_CHARACTERS = const(10)
_UNKNOWN_DATE = UNKNOWN_UTC_STAMP[:_DATE_CHARACTERS]


def day_file_name(epoch_s: int) -> str:
    return _file_name_for_date(utc_stamp(epoch_s)[:_DATE_CHARACTERS])


def _file_name_for_date(date: str) -> str:
    return date.replace("-", "") + ".txt"


class CardLog:
    """Lines waiting for the card, and the day files they go to. Set `clock_set` once the clock holds UTC, and `enabled`
    to whether a card is mounted. Without one, the lines wait for it."""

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
        self._failing = False
        self._pause_ms = FLUSH_INTERVAL_MS
        self._next_flush_ms = time.ticks_add(time.ticks_ms(), FLUSH_INTERVAL_MS)

    @property
    def waiting(self) -> int:
        """How many lines wait for the card."""
        return len(self._lines)

    def add(self, line: str):
        """Keep one console line for the card, with the UTC time in front once the clock is set."""
        stamp = utc_stamp(int(self.wall_clock())) if self.clock_set else UNKNOWN_UTC_STAMP
        self._lines.append(f"{stamp} {line}")
        if len(self._lines) > BUFFER_LINES:
            del self._lines[0]
            self._dropped += 1

    def _can_flush(self) -> bool:
        """Lines wait for the clock, so that they go to the right day's file."""
        return self.enabled and self.clock_set and bool(self._lines)

    def _next_batch(self, room: int) -> "tuple[int, str]":
        """How many of the waiting lines go to the card next, and the date of the file that they go to. That is at
        least one line, and then as many as fit in `room` characters and are of the same day. Lines from before the
        clock was set go with the next one that has a date, even if that has to wait for another flush."""
        batch_date = _UNKNOWN_DATE
        count = 0
        for line in self._lines:
            date = line[:_DATE_CHARACTERS]
            room -= len(line) + 1
            if room < 0 and count:
                break
            if date != batch_date and date != _UNKNOWN_DATE:
                if batch_date != _UNKNOWN_DATE:
                    break
                batch_date = date
            count += 1
        if batch_date == _UNKNOWN_DATE:
            for line in self._lines[count:]:
                if line[:_DATE_CHARACTERS] != _UNKNOWN_DATE:
                    return count, line[:_DATE_CHARACTERS]
        return count, batch_date

    def flush(self) -> bool:
        """Append waiting lines of one day to that day's file: as many whole lines as fit in MOST_CHARACTERS_PER_FLUSH,
        and at least one. Returns True when it wrote. Lines that could not be written stay, for the next try."""
        if not self._can_flush():
            return False
        now_s = int(self.wall_clock())
        text = ""
        if self._dropped:
            text = f"{utc_stamp(now_s)} card log: dropped {self._dropped} lines while waiting\n"
        count, date = self._next_batch(MOST_CHARACTERS_PER_FLUSH - len(text))
        text += "\n".join(self._lines[:count]) + "\n"
        file_name = day_file_name(now_s) if date == _UNKNOWN_DATE else _file_name_for_date(date)
        path = f"{self.directory}/{file_name}"
        try:
            if not self._directory_ready:
                make_directory(self.directory)
                self._directory_ready = True
            append_file_text(path, text)
        except (OSError, RuntimeError) as error:
            # The next card may have no such folder.
            self._directory_ready = False
            if not self._failing:
                self._failing = True
                self.report(f"card log: could not write {path}: {type(error).__name__}: {error}")
            return False
        del self._lines[:count]
        self._dropped = 0
        if self._failing:
            self._failing = False
            self.report("card log: writing again")
        return True

    def flush_everything(self) -> None:
        """Flush until nothing waits, a write fails, or FLUSH_EVERYTHING_LIMIT_MS has passed, for the moment before a
        restart, when nothing else has to run. Each flush is a job of its own for the card, as `miasma.sd_card` counts
        them."""
        started_ms = time.ticks_ms()
        wrote = True
        while wrote and time.ticks_diff(time.ticks_ms(), started_ms) < FLUSH_EVERYTHING_LIMIT_MS:
            start_sd_card_job()
            wrote = self.flush()

    def flush_if_due(self) -> bool:
        """Flush up to MOST_CHARACTERS_PER_FLUSH once that is due. Returns True when it went to the card, a write that
        failed included, because a failed write can take as long. It is due FLUSH_INTERVAL_MS after the last flush,
        CATCH_UP_INTERVAL_MS after one that left lines behind, and after a growing pause while the writes fail."""
        now_ms = time.ticks_ms()
        if not self.enabled:
            # The next card gets the lines as soon as it is there, whatever the last one did or held.
            self._directory_ready = False
            self._pause_ms = FLUSH_INTERVAL_MS
            self._next_flush_ms = now_ms
            return False
        if time.ticks_diff(now_ms, self._next_flush_ms) < 0:
            return False
        interval_ms = FLUSH_INTERVAL_MS
        tried = self._can_flush()
        if tried:
            if self.flush():
                self._pause_ms = FLUSH_INTERVAL_MS
                if self._lines:
                    interval_ms = CATCH_UP_INTERVAL_MS
            else:
                self._pause_ms = min(2 * self._pause_ms, LONGEST_PAUSE_MS)
                interval_ms = self._pause_ms
        self._next_flush_ms = time.ticks_add(now_ms, interval_ms)
        return tried
