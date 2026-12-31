"""The engineering screen: the live readout of every sensor, the network, the Wi-Fi test, MQTT, the system and the log,
one tab each.

Nothing in the main pages leads here. Three taps on a page's header strip open it, as `miasma.navigation` explains,
and it never times out. A swipe, or a tap in the left or right third, turns the tab, and a tap in the centre third
closes the screen. The header names the tab, and the paw dots on its right show where it sits among the six.

The sensors tab is the live readout's rows, in channel order: the name in `ok-ink` and the lines in `ink` while
readings arrive, both in `ink-faint` while the sensor starts, and both in `fail-ink`, with the sensor check's label,
after a failure. The serial console gets the full message. Each row sits on an opaque `surface-well` panel, so a change
redraws only that panel, after the row's run.

The network, MQTT and system tabs are lines that `miasma.engineering_views` works out: a heading in `lime-ink`, then
labels in `ink-muted` and values in a colour that says how they stand. A value too wide for its column carries on in
the rows below. Each row is its own opaque strip, so `refresh()`, once a second, redraws only the rows that changed,
or the whole tab when its rows moved. The log tab shows the console's latest lines in the prose font, newest at the
bottom, and redraws when a line has arrived.

The Wi-Fi tab has the button that starts and stops the test, the signal in large figures, to be read from across the
room, the link's state, the access points heard, and the test's log, newest at the bottom. Each part is one opaque
rectangle, drawn again only when what it shows has changed.

As UI code, this module has only the smoke runs in tests/test_ui.py. Check its layout on the device, as AGENTS.md
describes, with placeholder sources, because the network tab shows the network's name.
"""

import time

from micropython import const

from miasma.components import (
    draw_button,
    draw_info_row,
    draw_log_rows,
    draw_numeral,
    draw_paw_dots,
    draw_readout_panel,
    draw_screen_header,
)
from miasma.engineering_views import (
    BAD,
    FAINT,
    GOOD,
    HEADING,
    NORMAL,
    WARN,
    EngineeringSources,
    log_rows,
    tab_lines,
    wifi_test_view,
    wrap_text,
)
from miasma.layout import (
    WIFI_TEST_BUTTON,
    WIFI_TEST_HEARD,
    WIFI_TEST_LOG,
    WIFI_TEST_SIGNAL,
    WIFI_TEST_STATE,
)
from miasma.live_readout import FAILED, LIVE
from miasma.navigation import ENGINEERING_TAB_NAMES, ENGINEERING_TABS, LOG_TAB, SENSORS_TAB, WIFI_TAB
from miasma.theme import BODY_SCALE, FONT, LINE_PITCH, PROSE_FONT, PROSE_PITCH, PROSE_SCALE

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics

    from miasma.engineering_views import WifiTestView
    from miasma.live_readout import ReadoutRow
    from miasma.theme import Pens

    Row = tuple[str, str, str, int]

TITLE = "Engineering"

# Sized for the full-resolution 480x480 framebuffer. The sensors tab's 22 lines of readings end at y = 464.
MARGIN = const(12)
HEADER_CENTRE_Y = const(22)
ROWS_TOP = const(44)
ROW_PADDING = const(2)
ROW_GAP = const(4)
NAME_GAP = const(12)
# The widest label on the network, MQTT and system tabs, which sets where their values start.
WIDEST_LABEL = "telemetry"
LOG_TEXT_INSET = const(4)
SIGNAL_UNIT = "dBm"


class EngineeringScreen:
    """Where each tab's rows go, worked out from the screen width and the rows, and the drawing of the whole screen,
    of one sensor row, or of what changed on the tab in view. `sources` feeds every tab but the sensors'."""

    def __init__(
        self,
        display: "PicoGraphics",
        pens: "Pens",
        screen_width: int,
        rows: "list[ReadoutRow]",
        sources: "EngineeringSources | None" = None,
    ):
        self.display = display
        self.pens = pens
        self.screen_width = screen_width
        self.rows = rows
        self.sources = EngineeringSources() if sources is None else sources
        self.tab = SENSORS_TAB
        widest_name = max(display.measure_text(row.name, BODY_SCALE) for row in rows)
        self.value_x = MARGIN + widest_name + NAME_GAP
        self.panel_rects = []
        panel_top = ROWS_TOP
        for row in rows:
            panel_height = row.line_count * LINE_PITCH + 2 * ROW_PADDING
            self.panel_rects.append((MARGIN // 2, panel_top, screen_width - MARGIN, panel_height))
            panel_top += panel_height + ROW_GAP
        self.content_rect = (MARGIN // 2, ROWS_TOP, screen_width - MARGIN, screen_width - ROWS_TOP - MARGIN // 2)
        self.info_value_x = MARGIN + display.measure_text(WIDEST_LABEL, BODY_SCALE) + NAME_GAP
        self.info_row_limit = self.content_rect[3] // LINE_PITCH
        self._shown_rows: "list[Row]" = []
        self._shown_log_count = -1
        self._shown_wifi_parts: "dict[tuple[int, int, int, int], object]" = {}

    def show(self, tab: int):
        """Make `tab` the tab in view. `draw_all()` then draws it."""
        self.tab = tab
        self._shown_rows = []
        self._shown_log_count = -1
        self._shown_wifi_parts = {}

    def draw_all(self, now_ms=None):
        """Clear the screen and draw the header and the tab in view. `now_ms` is a `time.ticks_ms()` value, or None
        for now."""
        if now_ms is None:
            now_ms = time.ticks_ms()
        display = self.display
        display.set_pen(self.pens.surface)
        display.clear()
        self._draw_header()
        if self.tab == SENSORS_TAB:
            for row_index in range(len(self.rows)):
                self.draw_row(row_index)
        elif self.tab == LOG_TAB:
            self._draw_log()
        elif self.tab == WIFI_TAB:
            self._draw_wifi_test(now_ms)
        else:
            self._draw_info(self._info_rows(now_ms))

    def draw_row(self, row_index: int) -> "tuple[int, int, int, int]":
        """Draw one sensor row's panel and return its rectangle, for `partial_update()`."""
        row = self.rows[row_index]
        pens = self.pens
        if row.status == LIVE:
            name_pen, lines_pen = pens.ok_ink, pens.ink
        elif row.status == FAILED:
            name_pen, lines_pen = pens.fail_ink, pens.fail_ink
        else:
            name_pen, lines_pen = pens.ink_faint, pens.ink_faint
        rect = self.panel_rects[row_index]
        draw_readout_panel(
            self.display,
            pens,
            rect,
            MARGIN,
            self.value_x,
            row.name,
            row.lines[: row.line_count],
            name_pen,
            lines_pen,
            ROW_PADDING,
        )
        row.mark_drawn()
        return rect

    def refresh(self, now_ms) -> "list[tuple[int, int, int, int]]":
        """Draw what changed on the tab in view, and return the rectangles to send with `partial_update()`. The sensors
        tab redraws its rows after their runs instead, so it returns none."""
        if self.tab == SENSORS_TAB:
            return []
        if self.tab == WIFI_TAB:
            return self._draw_wifi_test(now_ms)
        if self.tab == LOG_TAB:
            tail = self.sources.log_tail
            if tail is None or tail.added == self._shown_log_count:
                return []
            self._draw_log()
            return [self.content_rect]
        rows = self._info_rows(now_ms)
        if len(rows) != len(self._shown_rows) or any(
            (row[3], row[2] == HEADING) != (shown[3], shown[2] == HEADING) for row, shown in zip(rows, self._shown_rows)
        ):
            self._draw_info(rows)
            return [self.content_rect]
        rects = []
        for index, row in enumerate(rows):
            if row != self._shown_rows[index]:
                rects.append(self._draw_info_row(index, row))
                self._shown_rows[index] = row
        return rects

    def _draw_header(self):
        display = self.display
        pens = self.pens
        draw_screen_header(display, pens, MARGIN, HEADER_CENTRE_Y, TITLE, ENGINEERING_TAB_NAMES[self.tab])
        draw_paw_dots(display, pens, self.screen_width - MARGIN, HEADER_CENTRE_Y, len(ENGINEERING_TABS), self.tab)

    def _info_rows(self, now_ms) -> "list[Row]":
        """The tab's lines laid out in rows: each value at its column, and one too wide for it carried on in the rows
        below, up to as many rows as fit."""
        display = self.display
        rows: "list[Row]" = []
        for label, value, tone in tab_lines(self.tab, self.sources, now_ms):
            value_x = self.info_value_x if label else MARGIN
            width = self.content_rect[0] + self.content_rect[2] - value_x - MARGIN // 2
            if tone == HEADING:
                rows.append((label, "", HEADING, MARGIN))
                continue
            pieces = wrap_text(value, width, lambda text: display.measure_text(text, BODY_SCALE))
            rows.append((label, pieces[0], tone, value_x))
            rows.extend(("", piece, tone, value_x) for piece in pieces[1:])
        return rows[: self.info_row_limit]

    def _draw_info(self, rows: "list[Row]"):
        display = self.display
        x, y, width, height = self.content_rect
        display.set_pen(self.pens.surface)
        display.rectangle(x, y, width, height)
        for index, row in enumerate(rows):
            self._draw_info_row(index, row)
        self._shown_rows = list(rows)

    def _draw_info_row(self, index: int, row: "Row") -> "tuple[int, int, int, int]":
        label, value, tone, value_x = row
        x, top, width, _ = self.content_rect
        rect = (x, top + index * LINE_PITCH, width, LINE_PITCH)
        draw_info_row(
            self.display, self.pens, rect, MARGIN, value_x, label, value, self._pen_for(tone), tone == HEADING
        )
        return rect

    def _pen_for(self, tone: str) -> int:
        pens = self.pens
        if tone == GOOD:
            return pens.ok_ink
        if tone == WARN:
            return pens.warn_ink
        if tone == BAD:
            return pens.fail_ink
        if tone == FAINT:
            return pens.ink_faint
        return pens.ink

    def _draw_wifi_test(self, now_ms) -> "list[tuple[int, int, int, int]]":
        """Draw each part of the Wi-Fi tab that has changed since it was last drawn, and return their rectangles."""
        view = wifi_test_view(self.sources, now_ms)
        drawn = []
        for rect, shows, draw in (
            (WIFI_TEST_BUTTON, (view.button, view.running), self._draw_wifi_button),
            (WIFI_TEST_SIGNAL, (view.signal, view.signal_tone), self._draw_wifi_signal),
            (WIFI_TEST_STATE, (view.state, view.network), self._draw_wifi_state),
            (WIFI_TEST_HEARD, view.heard, self._draw_wifi_heard),
            (WIFI_TEST_LOG, view.log, self._draw_wifi_log),
        ):
            if self._shown_wifi_parts.get(rect) != shows:
                draw(view)
                self._shown_wifi_parts[rect] = shows
                drawn.append(rect)
        return drawn

    def _draw_wifi_button(self, view: "WifiTestView"):
        if view.button:
            draw_button(self.display, self.pens, WIFI_TEST_BUTTON, view.button, not view.running)

    def _draw_wifi_signal(self, view: "WifiTestView"):
        draw_numeral(
            self.display, self.pens, WIFI_TEST_SIGNAL, view.signal, SIGNAL_UNIT, self._pen_for(view.signal_tone)
        )

    def _draw_wifi_state(self, view: "WifiTestView"):
        text, tone = view.state
        self._draw_wifi_rows(WIFI_TEST_STATE, [("state", text, tone), ("network", view.network, NORMAL)])

    def _draw_wifi_heard(self, view: "WifiTestView"):
        self._draw_wifi_rows(WIFI_TEST_HEARD, view.heard)

    def _draw_wifi_rows(self, rect: "tuple[int, int, int, int]", lines: "list[tuple[str, str, str]]"):
        """`lines` one to a row from the top of `rect`, as many as fit, with any rows left over cleared."""
        x, y, width, height = rect
        self.display.set_pen(self.pens.surface)
        self.display.rectangle(x, y, width, height)
        for index, (label, value, tone) in enumerate(lines[: height // LINE_PITCH]):
            row_rect = (x, y + index * LINE_PITCH, width, LINE_PITCH)
            value_x = MARGIN if tone == HEADING else self.info_value_x
            draw_info_row(
                self.display,
                self.pens,
                row_rect,
                MARGIN,
                value_x,
                label,
                value,
                self._pen_for(tone),
                tone == HEADING,
            )

    def _draw_wifi_log(self, view: "WifiTestView"):
        self._draw_log_lines(WIFI_TEST_LOG, view.log)

    def _draw_log_lines(self, rect: "tuple[int, int, int, int]", lines: "list[str]"):
        """The last of `lines` that fit in `rect`, newest at the bottom, in the prose font."""
        display = self.display
        text_x = rect[0] + LOG_TEXT_INSET
        width = rect[2] - 2 * LOG_TEXT_INSET
        row_limit = (rect[3] - 2) // PROSE_PITCH
        display.set_font(PROSE_FONT)
        rows = log_rows(lines, row_limit, width, lambda text: display.measure_text(text, PROSE_SCALE))
        display.set_font(FONT)
        draw_log_rows(display, self.pens, rect, text_x, rows, PROSE_PITCH)

    def _draw_log(self):
        tail = self.sources.log_tail
        lines = ["The log is not kept on this screen."] if tail is None else tail.lines()
        self._draw_log_lines(self.content_rect, lines)
        self._shown_log_count = -1 if tail is None else tail.added
