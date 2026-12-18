"""The console's latest lines, kept for the engineering screen's log tab.

`run()` adds a LogTail as a console sink, as it does the card log and the log relay. It keeps the last `capacity`
lines, each without the `Miasma ` in front of its stamp, and counts every line it has been given, so that the screen
redraws the tab only when a line has arrived. A sink must never call `log()`, so it reports nothing itself.
"""

from micropython import const

# Enough for the tab, which shows about 24 rows of text, with room for lines that wrap.
LOG_TAIL_LINES = const(40)
STAMP_PREFIX = "Miasma ["


class LogTail:
    """The last `capacity` console lines, oldest first, and a count of every line added."""

    def __init__(self, capacity: int = LOG_TAIL_LINES):
        self.capacity = capacity
        self.added = 0
        self._lines: "list[str]" = []

    def add(self, line: str):
        self.added += 1
        self._lines.append(_shorten(line))
        if len(self._lines) > self.capacity:
            del self._lines[0]

    def lines(self) -> "list[str]":
        return list(self._lines)


def _shorten(line: str) -> str:
    """`Miasma [     12.345] text` as `[12.345] text`, and any other line as it is."""
    if not line.startswith(STAMP_PREFIX):
        return line
    close = line.find("]", len(STAMP_PREFIX))
    if close < 0:
        return line
    return "[" + line[len(STAMP_PREFIX) : close].strip() + line[close:]
