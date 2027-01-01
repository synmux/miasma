"""The screen after the sensor check: the four pages, the engineering screen, and the touches that move between them.

`Ui` runs inside the live readout's loop. The loop calls `idle()` whenever no sensor row is due, at least every
`live_readout.IDLE_HOOK_INTERVAL_MS`, and `after_run(row)` after every row's run. `idle()` polls the touch panel, acts on
each gesture, moves the history on, saves it to the microSD card as each quarter hour closes, flushes the card log, and
once a second draws again any region of the page whose view changed. `after_run()` logs each row's announcement, and
redraws a changed row while the engineering screen shows its sensors tab. Its other tabs redraw what changed once a
second, as the pages do.

One call of `idle()` delays a row that falls due during it, so it must stay inside `readout_probes.RUN_BUDGET_MS`. On
the development Presto a whole page took 124 ms to 209 ms to work out, draw and send on 2026-12-17, and a tile about
9 ms and 3 ms. On 2026-12-20 a history save took 202 ms to 214 ms, a card log flush 68 ms to 126 ms, and a refresh of
Home 42 ms to 162 ms. When one call did all that was due, idle calls at a quarter hour reached 345 ms in that night's
soak test, and the three together could take about 490 ms. So each call does at most one of these slow jobs, in this
order: a page drawn in full, after a gesture or the return to Home; one step with the card, which `Monitor.tick()`
chooses; a refresh. On 2027-01-01 a save took up to 406 ms on the second Presto, so a save takes three steps, and the
longest took 220 ms there. A job that waits runs at the next call, IDLE_HOOK_INTERVAL_MS later, and the slowest call
leaves room for a garbage collection.

tests/test_ui.py runs the whole `Ui` on a fake Presto and the fake clock, through real taps, swipes and header taps,
and draws every page in every state on a canvas that checks each call lands on the screen. It cannot judge how the
screen looks, so check that on the device with the screenshot method in AGENTS.md.
"""

import time

from micropython import const

from miasma.console import log
from miasma.engineering_screen import EngineeringScreen
from miasma.engineering_views import EngineeringSources
from miasma.layout import NOTICE
from miasma.navigation import ENGINEERING_TAB_NAMES, PAGE_NAMES, SENSORS_TAB, Navigator, target_at
from miasma.pages import draw_region, page_regions, region_for_target, structure
from miasma.theme import MOCHA, Pens
from miasma.touch_gestures import PRESS, TouchGestures
from miasma.verdicts import ReadingVerdict
from miasma.views import NoticeView

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from presto import Presto

    from miasma.live_readout import LiveReadout, ReadoutRow
    from miasma.monitor import Monitor
    from miasma.pages import Region
    from miasma.touch_gestures import TouchEvent

# How often the page on show checks its regions for changes.
REFRESH_INTERVAL_MS = const(1000)


class Ui:
    """The screen on a Presto, run from the live readout's loop. `report` gets each row's announcements and each
    change of page or tab. `sources` feeds the engineering screen's network, MQTT, system and log tabs."""

    def __init__(
        self,
        presto: "Presto",
        readout: "LiveReadout",
        monitor: "Monitor",
        theme: str = MOCHA,
        report: "Callable[[str], object]" = log,
        sources: "EngineeringSources | None" = None,
    ):
        self.presto = presto
        self.display = presto.display
        self.width = presto.width
        self.readout = readout
        self.monitor = monitor
        self.report = report
        self.pens = Pens(self.display, theme)
        started_ms = time.ticks_ms()
        self.navigator = Navigator(started_ms)
        self.gestures = TouchGestures()
        if sources is None:
            sources = EngineeringSources(readout=readout, monitor=monitor)
        self.engineering = EngineeringScreen(self.display, self.pens, self.width, readout.rows, sources)
        self.regions: "list[Region]" = []
        self._pressed_target: "tuple[str, object] | None" = None
        self._next_refresh_ms = started_ms

    # The loop's hooks

    def start(self):
        """Draw the page on show in full."""
        self._draw_everything()

    def after_run(self, row: "ReadoutRow"):
        announcement = row.take_announcement()
        if announcement is not None:
            self.report(f"live readout: {announcement}")
        if not self.navigator.engineering or self.navigator.engineering_tab != SENSORS_TAB or not row.needs_drawing:
            return
        row_index = self.readout.rows.index(row)
        x, y, width, height = self.engineering.draw_row(row_index)
        self._partial_update(x, y, width, height)

    def idle(self):
        """Poll the touch panel and act on its gesture, then do at most one slow job: a page drawn in full, a write to
        the card through `Monitor.tick()`, or a refresh, in that order. A job that waits runs at the next call."""
        now_ms = time.ticks_ms()
        touched, x, y, panel_read = self._poll_touch()
        event = self.gestures.update(touched, x, y, now_ms, panel_read)
        page_drawn = False
        if event is not None:
            page_drawn = self._handle(event, now_ms)
        if self.navigator.tick(now_ms):
            self._page_changed()
            page_drawn = True
        if page_drawn or self.monitor.tick():
            return
        if time.ticks_diff(now_ms, self._next_refresh_ms) >= 0:
            self._next_refresh_ms = time.ticks_add(now_ms, REFRESH_INTERVAL_MS)
            self.refresh()

    # Drawing

    def refresh(self):
        """Draw again each region whose view changed, or the whole page if its layout changed. On the engineering
        screen, draw again what changed on the tab in view."""
        if self.navigator.engineering:
            for rect in self.engineering.refresh(time.ticks_ms()):
                self._partial_update(*rect)
            return
        regions = page_regions(self.navigator.page, self.navigator, self.monitor)
        if structure(regions) != structure(self.regions):
            self._draw_page(regions)
            return
        for index, region in enumerate(regions):
            if region.key == self.regions[index].key:
                continue
            draw_region(self.display, self.pens, region, self._pressed_target)
            self.regions[index] = region
            self._partial_update(*region.rect)

    def _draw_everything(self):
        if self.navigator.engineering:
            self.engineering.show(self.navigator.engineering_tab)
            self.engineering.draw_all(time.ticks_ms())
            self.presto.update()
            self.regions = []
            return
        self._draw_page(page_regions(self.navigator.page, self.navigator, self.monitor))

    def _draw_page(self, regions: "list[Region]"):
        self.display.set_pen(self.pens.surface)
        self.display.clear()
        for region in regions:
            draw_region(self.display, self.pens, region, self._pressed_target)
        self.regions = regions
        self.presto.update()

    def _partial_update(self, x: int, y: int, width: int, height: int):
        self.presto.partial_update(x, y, width, height)

    # Touch

    def _poll_touch(self) -> "tuple[bool, int, int, bool]":
        """Poll the panel. Returns whether a finger is down, where, and whether the poll read the panel. The firmware's
        FT6236 driver counts down `_i2c_skip` while it backs off after a NACK, and reports no touch without reading,
        so a poll that starts or ends with the count above 0 did not read the panel."""
        touch = self.presto.touch
        skipped_before = getattr(touch, "_i2c_skip", 0)
        self.presto.touch_poll()
        panel_read = skipped_before == 0 and getattr(touch, "_i2c_skip", 0) == 0
        if touch.state:
            return True, touch.x, touch.y, panel_read
        if touch.state2:
            return True, touch.x2, touch.y2, panel_read
        return False, 0, 0, panel_read

    def _notice_shown(self) -> bool:
        """Whether a notice stands in Home's light tile, so that a tap there lands on nothing."""
        return any(region.rect == NOTICE and isinstance(region.view, NoticeView) for region in self.regions)

    def _verdict_quantities(self) -> "tuple[str, ...]":
        """The Verdicts page's tiles as they stand on the glass, which a config file can change under a finger."""
        return tuple(region.view.quantity for region in self.regions if isinstance(region.view, ReadingVerdict))

    def _handle(self, event: "TouchEvent", now_ms) -> bool:
        """Act on one gesture. Returns True when it drew the page in full."""
        kind = event.kind
        notice_shown = self._notice_shown()
        verdict_quantities = self._verdict_quantities()
        if kind == PRESS and not self.navigator.engineering:
            self._press(target_at(self.navigator.page, event.x, event.y, notice_shown, verdict_quantities))
        wifi_test = self.engineering.sources.wifi_test
        self.navigator.wifi_test_available = wifi_test is not None
        changed = self.navigator.handle(event, now_ms, notice_shown, verdict_quantities)
        if wifi_test is not None and wifi_test.running != self.navigator.wifi_test_on:
            if self.navigator.wifi_test_on:
                wifi_test.start(now_ms)
            else:
                wifi_test.stop(now_ms)
        if kind == PRESS:
            return False
        if changed:
            self._page_changed()
            return True
        self._press(None)
        return False

    def _press(self, target: "tuple[str, object] | None"):
        """Draw the region under `target` pressed, and the one pressed before as released."""
        previous = self._pressed_target
        if previous == target:
            return
        self._pressed_target = target
        for changed_target in (previous, target):
            if changed_target is None:
                continue
            region = region_for_target(self.regions, changed_target)
            if region is not None:
                draw_region(self.display, self.pens, region, self._pressed_target)
                self._partial_update(*region.rect)

    def _page_changed(self):
        self._pressed_target = None
        if self.navigator.engineering:
            self.report(f"screen: engineering, {ENGINEERING_TAB_NAMES[self.navigator.engineering_tab]} tab")
        else:
            self.report(f"screen: {PAGE_NAMES[self.navigator.page]}")
        self._draw_everything()
        self._next_refresh_ms = time.ticks_add(time.ticks_ms(), REFRESH_INTERVAL_MS)
