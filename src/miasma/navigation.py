"""Which page shows, and what each gesture does: the four pages, the hidden engineering screen, and the return to Home.

The four pages sit side by side in this order: Home, Verdicts, History and Light. A swipe that starts below the header
moves one page, a left swipe forward and a right swipe back, and stops at either end. A tap on something that leads
somewhere opens it: Home's verdict card opens Verdicts, a reading's tile opens its History, the light's tile opens
Light, and on History a chip picks the quantity and the range control picks the last hour or the last 24 hours. A tap
on blank space below the header in the left or right third of the screen turns the page too.

Three taps on the header strip, each lifting within HEADER_TAP_GAP_MS of the one before, with no other gesture between
them, open the engineering screen, which nothing else leads to. It has the tabs in ENGINEERING_TABS: the live readout
of every sensor, the network, the Wi-Fi test, MQTT, the system, and the log. syn chose on 2026-12-18 that the tabs turn
as the pages do: a swipe moves one tab, left forward and right back, and a tap in the left or right third moves one tab
too, with no wrap. A tap in the centre third closes the screen and goes back to the page it was opened from. A lift
that is neither a tap nor a swipe does nothing. A gesture that ends within ENGINEERING_EXIT_GRACE_MS of the third
header tap does not count, so a fourth tap of an eager finger does not act as soon as the screen opens. The screen
opens on the tab it closed on, and never times out. Any other page goes back to Home after IDLE_RETURN_MS untouched.

The Wi-Fi tab has the engineering screen's only button, WIFI_TEST_BUTTON. A tap on it starts the Wi-Fi test or stops
it, in place of what a tap there does on the other tabs. Any way off the tab stops the test too, so it never runs
unseen. `Ui` starts and stops the test itself as `wifi_test_on` says.

`miasma.touch_gestures` turns the panel's polls into the gestures that `handle()` takes. Nothing here draws, so the
logic tests drive it with scripted gestures and a plain millisecond clock.
"""

import time

from micropython import const

from miasma.layout import (
    CARD,
    HEADER_HEIGHT,
    HISTORY_QUANTITIES,
    HISTORY_RANGE_CONTROL,
    HOME_TILES,
    SCREEN,
    SIDE_THIRD_WIDTH,
    VERDICT_QUANTITIES,
    WIFI_TEST_BUTTON,
    contains,
    history_chip_rect,
    home_light_tile_rect,
    home_tile_rect,
    range_segment_rect,
    verdict_tile_rect,
)
from miasma.touch_gestures import LIFT, SWIPE_LEFT, SWIPE_RIGHT, TAP

TYPE_CHECKING = False
if TYPE_CHECKING:
    from miasma.touch_gestures import TouchEvent

HOME = const(0)
VERDICTS = const(1)
HISTORY = const(2)
LIGHT = const(3)
PAGES = (HOME, VERDICTS, HISTORY, LIGHT)
PAGE_NAMES = ("Home", "Verdicts", "History", "Light")

# The engineering screen's tabs, in order.
SENSORS_TAB = const(0)
NETWORK_TAB = const(1)
WIFI_TAB = const(2)
MQTT_TAB = const(3)
SYSTEM_TAB = const(4)
LOG_TAB = const(5)
ENGINEERING_TABS = (SENSORS_TAB, NETWORK_TAB, WIFI_TAB, MQTT_TAB, SYSTEM_TAB, LOG_TAB)
ENGINEERING_TAB_NAMES = ("Sensors", "Network", "Wi-Fi test", "MQTT", "System", "Log")

HOUR = "hour"
DAY = "day"
RANGES = (HOUR, DAY)

# A page other than Home goes back to Home after this long untouched.
IDLE_RETURN_MS = const(120_000)
# The longest gap from one header tap's lift to the next for the taps to count together. The panel must read untouched
# for half a second before a press counts, so taps come no faster than about one every 0.6 s.
HEADER_TAP_GAP_MS = const(1500)
HEADER_TAPS_FOR_ENGINEERING = const(3)
# A gesture that ends this soon after the engineering screen opens does not close it.
ENGINEERING_EXIT_GRACE_MS = const(1000)

# What a tap can land on: (kind, value) pairs.
OPENS_PAGE = "page"
OPENS_HISTORY = "history"
PICKS_QUANTITY = "quantity"
PICKS_RANGE = "range"


def target_at(
    page: int,
    x: int,
    y: int,
    notice_shown: bool = False,
    verdict_quantities: "tuple[str, ...]" = VERDICT_QUANTITIES,
) -> "tuple[str, object] | None":
    """What a tap at (x, y) lands on, on `page`, or None for blank space. With `notice_shown`, a notice stands in Home's
    light tile, and a tap on it lands on nothing. `verdict_quantities` are the tiles on the Verdicts page, in order."""
    if page == HOME:
        if contains(CARD, x, y):
            return OPENS_PAGE, VERDICTS
        for quantity, column, row in HOME_TILES:
            if contains(home_tile_rect(column, row), x, y):
                return OPENS_HISTORY, quantity
        if not notice_shown and contains(home_light_tile_rect(), x, y):
            return OPENS_PAGE, LIGHT
    elif page == VERDICTS:
        for index, quantity in enumerate(verdict_quantities):
            if contains(verdict_tile_rect(index, len(verdict_quantities)), x, y):
                return (OPENS_PAGE, LIGHT) if quantity == "light" else (OPENS_HISTORY, quantity)
    elif page == HISTORY:
        for index, quantity in enumerate(HISTORY_QUANTITIES):
            if contains(history_chip_rect(index), x, y):
                return PICKS_QUANTITY, quantity
        for index, range_name in enumerate(RANGES):
            if contains(range_segment_rect(index), x, y):
                return PICKS_RANGE, range_name
    return None


def _in_header(y: int) -> bool:
    return y < HEADER_HEIGHT


class Navigator:
    """The page on show, History's quantity and range, whether the engineering screen covers the page, and whether the
    Wi-Fi test should run. `wifi_test_available` is False where there is no network to test, and the button then does
    not count.
    `started_ms` is the `time.ticks_ms()` value at creation, from which the first spell untouched counts. Every time
    the navigator takes is a `time.ticks_ms()` value."""

    def __init__(self, started_ms):
        self.page = HOME
        self.engineering = False
        self.engineering_tab = SENSORS_TAB
        self.wifi_test_available = False
        self.wifi_test_on = False
        self.history_quantity = HISTORY_QUANTITIES[0]
        self.history_range = HOUR
        self._last_touch_ms = started_ms
        self._header_taps = 0
        self._last_header_tap_ms = started_ms
        self._engineering_opened_ms = started_ms

    def handle(
        self,
        event: "TouchEvent",
        now_ms,
        notice_shown: bool = False,
        verdict_quantities: "tuple[str, ...]" = VERDICT_QUANTITIES,
    ) -> bool:
        """Act on one gesture. Returns True when the screen changed and must be drawn again in full. `notice_shown` and
        `verdict_quantities` say what stands on the page, as `target_at()` takes them."""
        self._last_touch_ms = now_ms
        kind = event.kind
        if self.engineering:
            return self._handle_on_engineering_screen(event, now_ms)
        if kind not in (TAP, SWIPE_LEFT, SWIPE_RIGHT, LIFT):
            return False
        if kind == TAP and _in_header(event.y) and not self._on_range_control(event.x, event.y):
            return self._count_header_tap(now_ms)
        self._header_taps = 0
        if kind == SWIPE_LEFT and not _in_header(event.y):
            return self._go_to(self.page + 1)
        if kind == SWIPE_RIGHT and not _in_header(event.y):
            return self._go_to(self.page - 1)
        if kind == TAP:
            return self._tap(event.x, event.y, notice_shown, verdict_quantities)
        return False

    def tick(self, now_ms) -> bool:
        """Go back to Home after IDLE_RETURN_MS untouched, unless the engineering screen is open. Returns True when the
        page changed."""
        if self.engineering or self.page == HOME:
            return False
        if time.ticks_diff(now_ms, self._last_touch_ms) < IDLE_RETURN_MS:
            return False
        self.page = HOME
        return True

    def _handle_on_engineering_screen(self, event: "TouchEvent", now_ms) -> bool:
        kind = event.kind
        if kind not in (TAP, SWIPE_LEFT, SWIPE_RIGHT):
            return False
        if time.ticks_diff(now_ms, self._engineering_opened_ms) < ENGINEERING_EXIT_GRACE_MS:
            return False
        if kind == SWIPE_LEFT:
            return self._go_to_tab(self.engineering_tab + 1)
        if kind == SWIPE_RIGHT:
            return self._go_to_tab(self.engineering_tab - 1)
        if self._on_wifi_test_button(event.x, event.y):
            self.wifi_test_on = not self.wifi_test_on
            return True
        if event.x < SIDE_THIRD_WIDTH:
            return self._go_to_tab(self.engineering_tab - 1)
        if event.x >= SCREEN - SIDE_THIRD_WIDTH:
            return self._go_to_tab(self.engineering_tab + 1)
        self.engineering = False
        self.wifi_test_on = False
        return True

    def _on_wifi_test_button(self, x: int, y: int) -> bool:
        return self.wifi_test_available and self.engineering_tab == WIFI_TAB and contains(WIFI_TEST_BUTTON, x, y)

    def _go_to_tab(self, tab: int) -> bool:
        if tab < ENGINEERING_TABS[0] or tab > ENGINEERING_TABS[-1] or tab == self.engineering_tab:
            return False
        self.engineering_tab = tab
        self.wifi_test_on = False
        return True

    def _on_range_control(self, x: int, y: int) -> bool:
        return self.page == HISTORY and contains(HISTORY_RANGE_CONTROL, x, y)

    def _count_header_tap(self, now_ms) -> bool:
        if self._header_taps and time.ticks_diff(now_ms, self._last_header_tap_ms) <= HEADER_TAP_GAP_MS:
            self._header_taps += 1
        else:
            self._header_taps = 1
        self._last_header_tap_ms = now_ms
        if self._header_taps < HEADER_TAPS_FOR_ENGINEERING:
            return False
        self._header_taps = 0
        self.engineering = True
        self._engineering_opened_ms = now_ms
        return True

    def _go_to(self, page: int) -> bool:
        if page < PAGES[0] or page > PAGES[-1] or page == self.page:
            return False
        self.page = page
        return True

    def _tap(self, x: int, y: int, notice_shown: bool, verdict_quantities: "tuple[str, ...]") -> bool:
        target = target_at(self.page, x, y, notice_shown, verdict_quantities)
        if target is None:
            if x < SIDE_THIRD_WIDTH:
                return self._go_to(self.page - 1)
            if x >= SCREEN - SIDE_THIRD_WIDTH:
                return self._go_to(self.page + 1)
            return False
        kind, value = target
        if kind == OPENS_PAGE and isinstance(value, int):
            return self._go_to(value)
        if kind == OPENS_HISTORY and isinstance(value, str):
            self.history_quantity = value
            self.page = HISTORY
            return True
        if kind == PICKS_QUANTITY and isinstance(value, str):
            if value == self.history_quantity:
                return False
            self.history_quantity = value
            return True
        if kind == PICKS_RANGE and isinstance(value, str):
            if value == self.history_range:
                return False
            self.history_range = value
            return True
        return False
