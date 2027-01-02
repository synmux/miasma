"""Tests for miasma.ui, the screen after the sensor check, run whole against a fake Presto on the fake clock: every
page drawn in every state without leaving the screen, and taps, swipes and the header's three taps doing what they
should through the real gesture recogniser and navigator."""

import os
import time

import fake_clock
import scratch_files
from fake_canvas import FakePresto
from fake_wlan import FakeWlan
from sample_light import ONE_BAND_EACH, reading_at, reading_of_colour

from miasma.conditions import LIGHT_AVERAGE_MS, Conditions
from miasma.engineering_views import EngineeringSources
from miasma.history import QUARTER_S, History, HistoryStore
from miasma.layout import (
    ALL_VERDICT_QUANTITIES,
    CARD,
    HEADER_HEIGHT,
    MARGIN,
    SCREEN,
    VERDICT_QUANTITIES,
    WIFI_TEST_BUTTON,
    WIFI_TEST_STATE,
    home_light_tile_rect,
    home_tile_rect,
    verdict_tile_rect,
)
from miasma.live_readout import IDLE_HOOK_INTERVAL_MS, LiveReadout, ReadoutRow
from miasma.local_time import epoch_from_civil
from miasma.log_tail import LogTail
from miasma.monitor import Monitor
from miasma.navigation import (
    HISTORY,
    HOME,
    IDLE_RETURN_MS,
    LIGHT,
    LOG_TAB,
    MQTT_TAB,
    PAGES,
    VERDICTS,
    WIFI_TAB,
)
from miasma.pages import VERDICT_TILE, page_regions
from miasma.remote_config import VerdictLimits
from miasma.sensors import as3935, as7343, bme690, icp10125, pmsa003i, scd41
from miasma.theme import LATTE, MOCHA
from miasma.touch_gestures import CONTACT_SETTLE_MS
from miasma.ui import REFRESH_INTERVAL_MS, Ui
from miasma.verdicts import GAS_SETTLE_MS
from miasma.wifi_test import WifiTest

CLOCK_EPOCH_S = epoch_from_civil(2026, 12, 16, 21, 5, 0)
# Working out the text, writing it, and renaming the file, each in an idle call of its own.
STEPS_OF_A_SAVE = 3


class TextRow(ReadoutRow):
    def __init__(self, name: str, lines: "list[str]"):
        super().__init__(name, len(lines))
        self.lines = lines

    def run(self):
        self.due_ms = None


class WallClock:
    def __init__(self):
        self.epoch_s = CLOCK_EPOCH_S

    def __call__(self) -> int:
        return self.epoch_s


class Screen:
    """A Ui on a fake Presto, with helpers that let fake time pass with the loop's idle calls."""

    def __init__(
        self,
        theme: str = MOCHA,
        clock_set: bool = True,
        sources: "EngineeringSources | None" = None,
        store: "HistoryStore | None" = None,
    ):
        self.presto = FakePresto()
        self.wall_clock = WallClock()
        if store is None:
            store = HistoryStore("/nowhere/history.json", enabled=False)
        self.monitor = Monitor(store, self.wall_clock, report=lambda line: None)
        if clock_set:
            self.monitor.clock_restored()
        rows: "list[ReadoutRow]" = [
            TextRow("ICP-10125", ["1013.25 hPa  21.4 C"]),
            TextRow("AS3935", ["storm none", "x", "y"]),
        ]
        self.readout = LiveReadout(rows)
        self.reports = []
        if sources is not None:
            sources.readout = self.readout
            sources.monitor = self.monitor
        self.ui = Ui(self.presto, self.readout, self.monitor, theme, report=self.reports.append, sources=sources)  # pyright: ignore[reportArgumentType] - a fake Presto
        self.ui.start()

    def wait(self, duration_ms: int):
        for _ in range(duration_ms // IDLE_HOOK_INTERVAL_MS):
            fake_clock.advance(IDLE_HOOK_INTERVAL_MS)
            self.ui.idle()

    def tap(self, x: int, y: int):
        self.wait(CONTACT_SETTLE_MS + 40)
        self.presto.finger(x, y)
        self.wait(80)
        self.presto.lift()
        self.wait(40)

    def swipe(self, start_x: int, end_x: int, y: int):
        self.wait(CONTACT_SETTLE_MS + 40)
        for step in range(8):
            self.presto.finger(start_x + (end_x - start_x) * step // 7, y)
            self.wait(IDLE_HOOK_INTERVAL_MS)
        self.presto.lift()
        self.wait(40)

    def page(self) -> int:
        return self.ui.navigator.page


def centre(rect: "tuple[int, int, int, int]") -> "tuple[int, int]":
    return rect[0] + rect[2] // 2, rect[1] + rect[3] // 2


def feed_everything(conditions: Conditions, pm2_5: int = 3, settling_s: int = 0, total_light: float = 900.0):
    conditions.note_icp10125(icp10125.Icp10125Reading(101_362.0, 19.5))
    conditions.note_bme690(bme690.Bme690Reading(21.4, 101_300.0, 47.0, 52_300.0, True, True))
    conditions.note_scd41(scd41.Scd41Reading(1240, 22.0, 40.0))
    conditions.note_pmsa003i(pmsa003i.Pmsa003iReading((0, 0, 0, 0, pm2_5, 0, 0, 0, 0, 0, 0, 0, 0)), settling_s)
    irradiance = {name: total_light / 10 for name in as7343.CHANNELS_BY_WAVELENGTH}
    conditions.note_as7343(as7343.As7343Reading({}, irradiance, irradiance, False, as7343.DEFAULT_GAIN, 100.0))


def draw_every_page(screen: Screen):
    for page in PAGES:
        screen.ui.navigator.page = page
        screen.ui.start()
        for quantity in ("pressure", "temperature", "humidity", "co2", "particles", "gas"):
            if page == HISTORY:
                screen.ui.navigator.history_quantity = quantity
                for range_name in ("hour", "day"):
                    screen.ui.navigator.history_range = range_name
                    screen.ui.start()


def test_it_starts_on_home_with_the_time_in_the_header():
    screen = Screen()
    assert screen.page() == HOME
    assert screen.presto.updates == 1
    assert "21:05" in screen.presto.display.texts
    assert "Wed 16 Dec" in screen.presto.display.texts


def test_without_a_clock_the_header_says_so():
    screen = Screen(clock_set=False)
    assert "--:--" in screen.presto.display.texts


def test_every_page_draws_with_no_sensors_in_both_themes():
    for theme in (MOCHA, LATTE):
        draw_every_page(Screen(theme))


def test_every_page_draws_with_every_sensor_in_both_themes():
    for theme in (MOCHA, LATTE):
        screen = Screen(theme)
        feed_everything(screen.monitor.conditions)
        for minutes_ago in range(0, 200, 7):
            screen.monitor.history.add("pressure", 1010 + minutes_ago / 50, CLOCK_EPOCH_S - minutes_ago * 60)
            screen.monitor.history.add("gas", 40 + minutes_ago / 10, CLOCK_EPOCH_S - minutes_ago * 60)
        draw_every_page(screen)


def level_on_the_verdicts_page(screen: Screen, quantity: str) -> "str | None":
    for region in page_regions(VERDICTS, screen.ui.navigator, screen.monitor):
        if region.kind == VERDICT_TILE and region.view.quantity == quantity:  # pyright: ignore[reportAttributeAccessIssue] - a ReadingVerdict
            return region.view.level  # pyright: ignore[reportAttributeAccessIssue] - a ReadingVerdict
    raise AssertionError(f"the Verdicts page has no {quantity} tile")


def card_level_on(screen: Screen, page: int) -> "str | None":
    card = page_regions(page, screen.ui.navigator, screen.monitor)[1]
    return card.view.level  # pyright: ignore[reportAttributeAccessIssue] - a CardView


def test_home_judges_with_the_bands_the_config_file_gave_the_monitor():
    screen = Screen()
    screen.monitor.conditions.note_scd41(scd41.Scd41Reading(1240, 22.0, 40.0))
    assert card_level_on(screen, HOME) == "stale"
    screen.monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(1300, 1400, 1500, 1600)))
    assert card_level_on(screen, HOME) == "fresh"
    screen.monitor.apply_verdict_limits(VerdictLimits())
    assert card_level_on(screen, HOME) == "stale"


def test_a_reading_that_the_config_file_switches_off_leaves_both_cards_and_keeps_its_tile():
    screen = Screen()
    screen.monitor.conditions.note_scd41(scd41.Scd41Reading(1240, 22.0, 40.0))
    for decides, card_level in (({"co2_ppm": False}, None), ({"co2_ppm": True}, "stale")):
        screen.monitor.apply_verdict_limits(VerdictLimits(decides=decides))
        assert card_level_on(screen, HOME) == card_level_on(screen, VERDICTS) == card_level, decides
        assert level_on_the_verdicts_page(screen, "co2") == "stale"
        draw_every_page(screen)


def test_the_pages_judge_with_the_bands_the_config_file_gave_the_monitor():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    assert level_on_the_verdicts_page(screen, "co2") == "stale"
    screen.monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(1300, 1400, 1500, 1600)))
    assert level_on_the_verdicts_page(screen, "co2") == "fresh"
    draw_every_page(screen)
    screen.monitor.apply_verdict_limits(VerdictLimits(co2_ppm=(1000, 1250, 1500, 2000)))
    assert level_on_the_verdicts_page(screen, "co2") == "fair"
    draw_every_page(screen)
    screen.monitor.apply_verdict_limits(VerdictLimits())
    assert level_on_the_verdicts_page(screen, "co2") == "stale"


def test_the_verdicts_page_judges_the_gas_only_with_the_bands_the_config_file_gave():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    # The gas plate settles for half an hour, after which everything is noted again, because readings go stale.
    fake_clock.advance(GAS_SETTLE_MS)
    feed_everything(screen.monitor.conditions)
    assert level_on_the_verdicts_page(screen, "gas") is None, "52.3 kohm has no level without boundaries"
    screen.monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(80, 60, 55, 50)))
    assert level_on_the_verdicts_page(screen, "gas") == "poor"
    draw_every_page(screen)
    screen.monitor.apply_verdict_limits(VerdictLimits(gas_kohm=(50, 30, 15, 8)))
    assert level_on_the_verdicts_page(screen, "gas") == "fresh"
    draw_every_page(screen)
    screen.monitor.apply_verdict_limits(VerdictLimits())
    assert level_on_the_verdicts_page(screen, "gas") is None


WEATHER_LIMITS = VerdictLimits(
    humidity_percent=((40, 60), (30, 65), (25, 75), (20, 85)), pressure_hpa=(1000, 1020, 1030, 1040)
)


def verdict_tiles(screen: Screen) -> list:
    regions = page_regions(VERDICTS, screen.ui.navigator, screen.monitor)
    return [region for region in regions if region.kind == VERDICT_TILE]


def test_humidity_and_pressure_tiles_join_the_verdicts_page_with_their_limits():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    assert [tile.view.quantity for tile in verdict_tiles(screen)] == list(VERDICT_QUANTITIES)
    screen.monitor.apply_verdict_limits(WEATHER_LIMITS)
    tiles = verdict_tiles(screen)
    assert [tile.view.quantity for tile in tiles] == list(ALL_VERDICT_QUANTITIES)
    assert level_on_the_verdicts_page(screen, "humidity") == "fresh"
    assert level_on_the_verdicts_page(screen, "pressure") == "fair"
    draw_every_page(screen)
    screen.monitor.apply_verdict_limits(VerdictLimits())
    assert [tile.view.quantity for tile in verdict_tiles(screen)] == list(VERDICT_QUANTITIES)


def test_six_verdict_tiles_fit_the_page_without_touching():
    screen = Screen()
    screen.monitor.apply_verdict_limits(WEATHER_LIMITS)
    rects = [tile.rect for tile in verdict_tiles(screen)]
    for index, (x, y, width, height) in enumerate(rects):
        assert x >= MARGIN and x + width <= SCREEN - MARGIN and y + height <= SCREEN - MARGIN, rects[index]
        for other_x, other_y, other_width, _other_height in rects[index + 1 :]:
            apart = other_x >= x + width or x >= other_x + other_width or other_y >= y + height
            assert apart, (rects[index], other_x, other_y)


def test_each_of_six_verdict_tiles_opens_its_own_page():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    screen.monitor.apply_verdict_limits(WEATHER_LIMITS)
    for index, quantity in enumerate(ALL_VERDICT_QUANTITIES):
        screen.ui.navigator.page = VERDICTS
        screen.ui.start()
        screen.tap(*centre(verdict_tile_rect(index, len(ALL_VERDICT_QUANTITIES))))
        if quantity == "light":
            assert screen.page() == LIGHT
        else:
            assert (screen.page(), screen.ui.navigator.history_quantity) == (HISTORY, quantity)


def test_limits_that_arrive_while_the_verdicts_page_shows_draw_it_again_in_full():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    screen.tap(*centre(CARD))
    updates = screen.presto.updates
    assert "Humidity" not in screen.presto.display.texts[-40:]
    screen.monitor.apply_verdict_limits(WEATHER_LIMITS)
    screen.presto.display.texts.clear()
    screen.wait(REFRESH_INTERVAL_MS + IDLE_HOOK_INTERVAL_MS)
    assert screen.presto.updates == updates + 1
    for text in ("Humidity", "47 %RH", "Pressure", "1014 hPa"):
        assert text in screen.presto.display.texts, (text, screen.presto.display.texts)


def test_settling_particles_dark_and_saturated_light_and_a_notice_all_draw():
    screen = Screen()
    feed_everything(screen.monitor.conditions, pm2_5=80, settling_s=12, total_light=10.0)
    for _ in range(40):
        screen.monitor.conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_DISTURBER))
    draw_every_page(screen)
    screen.monitor.conditions.note_as7343(as7343.As7343Reading({}, None, None, True, as7343.DEFAULT_GAIN, 100.0))
    draw_every_page(screen)


def test_the_temperature_and_a_coloured_light_both_draw():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    screen.monitor.conditions.light_matrix = ONE_BAND_EACH
    for reading, words in ((reading_at(2720), ("2700", "warm")), (reading_of_colour(0.30, 0.60), ("--", "coloured"))):
        fake_clock.advance(LIGHT_AVERAGE_MS)
        screen.monitor.conditions.note_as7343(reading)
        for page in (HOME, LIGHT):
            screen.presto.display.texts.clear()
            screen.ui.navigator.page = page
            screen.ui.start()
            for word in words:
                assert word in screen.presto.display.texts, (page, word, screen.presto.display.texts)


def test_the_config_files_light_limits_reach_the_light_page():
    screen = Screen()
    screen.monitor.conditions.light_matrix = ONE_BAND_EACH
    screen.monitor.conditions.note_as7343(reading_at(4400, blue_share=0.1))
    screen.monitor.apply_verdict_limits(VerdictLimits(light_kelvin=(2700, 3500, 4500, 5500)))
    screen.ui.navigator.page = LIGHT
    screen.ui.start()
    assert "Light 4400 K" in screen.presto.display.texts, screen.presto.display.texts


def test_a_tap_on_the_verdict_card_opens_verdicts():
    screen = Screen()
    screen.tap(*centre(CARD))
    assert screen.page() == VERDICTS
    assert screen.presto.updates == 2
    assert "Verdicts" in screen.presto.display.texts
    assert "screen: Verdicts" in screen.reports


def test_a_finger_on_a_tile_draws_it_pressed_then_opens_its_history():
    screen = Screen()
    rect = home_tile_rect(1, 0)
    screen.wait(CONTACT_SETTLE_MS + 40)
    screen.presto.finger(*centre(rect))
    screen.wait(40)
    assert rect in screen.presto.partial_updates
    screen.presto.lift()
    screen.wait(40)
    assert screen.page() == HISTORY
    assert screen.ui.navigator.history_quantity == "co2"


def test_swipes_move_through_the_pages():
    screen = Screen()
    screen.swipe(400, 200, 300)
    assert screen.page() == VERDICTS
    screen.swipe(400, 200, 300)
    screen.swipe(400, 200, 300)
    assert screen.page() == LIGHT
    screen.swipe(100, 400, 300)
    assert screen.page() == HISTORY


def test_three_header_taps_open_the_engineering_screen_and_the_next_tap_closes_it():
    screen = Screen()
    for _ in range(3):
        screen.tap(240, HEADER_HEIGHT // 2)
    assert screen.ui.navigator.engineering
    assert "Engineering" in screen.presto.display.texts
    assert "screen: engineering, Sensors tab" in screen.reports
    screen.wait(1_000)
    screen.tap(240, 300)
    assert not screen.ui.navigator.engineering
    assert screen.page() == HOME


def test_the_engineering_screen_redraws_a_row_after_its_run():
    screen = Screen()
    for _ in range(3):
        screen.tap(240, HEADER_HEIGHT // 2)
    row = screen.readout.rows[0]
    row.lines = ["1013.30 hPa  21.5 C"]
    row.needs_drawing = True
    partial_count = len(screen.presto.partial_updates)
    screen.ui.after_run(row)
    assert len(screen.presto.partial_updates) == partial_count + 1
    assert "1013.30 hPa  21.5 C" in screen.presto.display.texts


def test_rows_are_not_drawn_while_a_page_shows():
    screen = Screen()
    row = screen.readout.rows[0]
    row.needs_drawing = True
    partial_count = len(screen.presto.partial_updates)
    screen.ui.after_run(row)
    assert len(screen.presto.partial_updates) == partial_count


def test_a_new_reading_redraws_only_its_tile():
    screen = Screen()
    feed_everything(screen.monitor.conditions)
    screen.wait(1_100)
    updates_before = screen.presto.updates
    partial_count = len(screen.presto.partial_updates)
    screen.monitor.conditions.note_scd41(scd41.Scd41Reading(700, 22.0, 40.0))
    screen.wait(1_100)
    assert screen.presto.updates == updates_before
    new_partials = screen.presto.partial_updates[partial_count:]
    assert home_tile_rect(1, 0) in new_partials
    assert home_tile_rect(0, 0) not in new_partials


def test_a_page_other_than_home_returns_home_after_two_minutes():
    screen = Screen()
    screen.tap(*centre(CARD))
    assert screen.page() == VERDICTS
    screen.wait(IDLE_RETURN_MS + 100)
    assert screen.page() == HOME


def test_the_idle_hook_is_quick_when_nothing_changes():
    screen = Screen()
    screen.wait(2_000)
    started_ms = time.ticks_ms()
    screen.ui.idle()
    assert time.ticks_diff(time.ticks_ms(), started_ms) == 0


def history_saved(store: HistoryStore, now_s: int) -> bool:
    """Whether the file itself is there. A load on its own would also find the temporary file, before its rename."""
    folder, file_name = store.path.rsplit("/", 1)
    return file_name in os.listdir(folder) and store.load(History(), now_s)


def test_the_idle_call_that_saves_the_history_leaves_the_refresh_to_the_next_call():
    # On the Presto on 2026-12-20 a save took about 205 ms, a card log flush up to 126 ms and a refresh up to 162 ms,
    # and idle calls that did more than one of them reached 345 ms of RUN_BUDGET_MS's 350. One idle call does one.
    store = HistoryStore(scratch_files.empty_scratch_folder("miasma-ui-tests") + "/history.json", enabled=True)
    screen = Screen(store=store)
    feed_everything(screen.monitor.conditions)
    screen.wait(1_100)
    partial_count = len(screen.presto.partial_updates)
    screen.monitor.conditions.note_scd41(scd41.Scd41Reading(700, 22.0, 40.0))
    screen.wall_clock.epoch_s += QUARTER_S
    fake_clock.advance(REFRESH_INTERVAL_MS)
    for _ in range(STEPS_OF_A_SAVE):
        assert not history_saved(store, screen.wall_clock.epoch_s)
        screen.ui.idle()
        assert len(screen.presto.partial_updates) == partial_count
        fake_clock.advance(IDLE_HOOK_INTERVAL_MS)
    assert history_saved(store, screen.wall_clock.epoch_s)
    screen.ui.idle()
    assert home_tile_rect(1, 0) in screen.presto.partial_updates[partial_count:]


def test_the_idle_call_that_turns_the_page_leaves_the_history_save_to_the_next_call():
    store = HistoryStore(scratch_files.empty_scratch_folder("miasma-ui-tests") + "/history.json", enabled=True)
    screen = Screen(store=store)
    screen.tap(*centre(CARD))
    assert screen.page() == VERDICTS
    screen.wait(IDLE_RETURN_MS - 200)
    assert screen.page() == VERDICTS
    screen.wall_clock.epoch_s += QUARTER_S
    fake_clock.advance(400)
    updates_before = screen.presto.updates
    screen.ui.idle()
    assert screen.page() == HOME
    assert screen.presto.updates == updates_before + 1
    assert os.listdir(store.path.rsplit("/", 1)[0]) == []
    for _ in range(STEPS_OF_A_SAVE):
        assert not history_saved(store, screen.wall_clock.epoch_s)
        fake_clock.advance(IDLE_HOOK_INTERVAL_MS)
        screen.ui.idle()
    assert history_saved(store, screen.wall_clock.epoch_s)


def test_a_dropped_sample_under_a_resting_finger_does_not_tap():
    screen = Screen()
    screen.wait(CONTACT_SETTLE_MS + 40)
    screen.presto.finger(*centre(CARD))
    screen.wait(200)
    screen.presto.drop_sample()
    screen.wait(600)
    assert screen.page() == HOME
    screen.presto.lift()
    screen.wait(40)
    assert screen.page() == VERDICTS


def test_header_taps_every_half_second_open_the_engineering_screen():
    screen = Screen()
    screen.wait(CONTACT_SETTLE_MS + 40)
    for _ in range(3):
        screen.presto.finger(240, HEADER_HEIGHT // 2)
        screen.wait(100)
        screen.presto.lift()
        screen.wait(400)
    assert screen.ui.navigator.engineering


def test_the_notice_comes_and_goes_in_the_light_tile_without_a_full_redraw():
    screen = Screen()
    for _ in range(40):
        screen.monitor.conditions.note_as3935_event(as3935.As3935Event(as3935.INTERRUPT_DISTURBER))
    wall_clock = screen.monitor.wall_clock
    assert isinstance(wall_clock, WallClock)
    wall_clock.epoch_s = CLOCK_EPOCH_S + 30
    screen.wait(1_100)
    updates_before = screen.presto.updates
    partial_count = len(screen.presto.partial_updates)
    wall_clock.epoch_s = CLOCK_EPOCH_S + 60
    screen.wait(1_100)
    assert "Interference" in screen.presto.display.texts
    wall_clock.epoch_s = CLOCK_EPOCH_S + 70
    screen.wait(1_100)
    assert screen.presto.updates == updates_before
    assert screen.presto.partial_updates[partial_count:].count(home_light_tile_rect()) == 2


def open_engineering(screen: Screen):
    for _ in range(3):
        screen.tap(240, HEADER_HEIGHT // 2)
    assert screen.ui.navigator.engineering
    screen.wait(1_000)


def test_swipes_and_side_taps_turn_the_engineering_tabs_and_each_draws_on_the_screen():
    from test_engineering_views import sources_with

    sources = sources_with()
    sources.log_tail = LogTail()
    sources.log_tail.add("Miasma [     12.345] wifi: joined in 518 ms at -84 dBm, address 192.0.2.195")
    screen = Screen(sources=sources)
    open_engineering(screen)
    for expected in ("Network", "Wi-Fi test", "MQTT", "System", "Log"):
        screen.swipe(400, 200, 300)
        assert f"screen: engineering, {expected} tab" in screen.reports, screen.reports
        assert expected in screen.presto.display.texts
    assert "[12.345] wifi: joined in 518 ms at -84 dBm, address" in " ".join(screen.presto.display.texts)
    screen.tap(20, 300)
    assert "screen: engineering, System tab" in screen.reports[-1]
    assert "Miasma" in screen.presto.display.texts
    screen.tap(240, 300)
    assert not screen.ui.navigator.engineering


def test_the_network_tab_redraws_only_the_rows_that_changed():
    from test_engineering_views import sources_with

    sources = sources_with()
    screen = Screen(sources=sources)
    open_engineering(screen)
    screen.swipe(400, 200, 300)
    assert "Wi-Fi" in screen.presto.display.texts
    screen.wait(2_100)
    updates_before = screen.presto.updates
    partial_count = len(screen.presto.partial_updates)
    wifi = sources.wifi
    assert wifi is not None
    wifi.wlan.rssi = -60
    screen.wait(1_100)
    assert screen.presto.updates == updates_before
    # The signal's row, and the clock's, whose seconds move on: rows 3 and 11 below the header at y = 44.
    assert screen.presto.partial_updates[partial_count:] == [(6, 44 + 3 * 16, 468, 16), (6, 44 + 11 * 16, 468, 16)], (
        screen.presto.partial_updates[partial_count:]
    )
    assert "-60 dBm" in screen.presto.display.texts


def wifi_tab_screen() -> "tuple[Screen, WifiTest, FakeWlan]":
    """A screen open on the Wi-Fi tab, on a fake radio that hears the network but never joins it."""
    from test_engineering_views import wifi_test_on

    wlan = FakeWlan()
    test, sources = wifi_test_on(wlan)
    screen = Screen(sources=sources)
    open_engineering(screen)
    for _ in range(2):
        screen.swipe(400, 200, 300)
    assert screen.ui.navigator.engineering_tab == WIFI_TAB
    return screen, test, wlan


def poll_for(test: "WifiTest", duration_ms: int):
    """What the network service does for the Wi-Fi test on every turn of the loop."""
    for _ in range(duration_ms // 20):
        test.poll(time.ticks_ms())
        fake_clock.advance(20)


def test_a_tap_on_the_button_starts_the_wifi_test_and_another_stops_it():
    screen, test, wlan = wifi_tab_screen()
    assert "Start the test" in screen.presto.display.texts
    assert not test.running
    screen.tap(*centre(WIFI_TEST_BUTTON))
    assert test.running and wlan.trace == 1
    assert "Stop the test" in screen.presto.display.texts
    poll_for(test, 1_700)
    screen.wait(REFRESH_INTERVAL_MS + 100)
    texts = screen.presto.display.texts
    assert "-48" in texts and "Heard 2 now, in 1 of 1 scans" in texts, texts
    assert "1 try 1" in texts
    screen.tap(*centre(WIFI_TEST_BUTTON))
    assert not test.running and wlan.trace == 0
    assert "Start the test" in screen.presto.display.texts


def test_leaving_the_wifi_tab_stops_the_test():
    screen, test, wlan = wifi_tab_screen()
    screen.tap(*centre(WIFI_TEST_BUTTON))
    assert test.running
    screen.swipe(400, 200, 300)
    assert not test.running and wlan.trace == 0
    assert screen.ui.navigator.engineering_tab == MQTT_TAB


def test_the_wifi_tab_redraws_only_the_parts_that_changed():
    screen, test, _wlan = wifi_tab_screen()
    screen.tap(*centre(WIFI_TEST_BUTTON))
    poll_for(test, 1_700)
    screen.wait(REFRESH_INTERVAL_MS + 100)
    updates_before = screen.presto.updates
    partial_count = len(screen.presto.partial_updates)
    screen.wait(REFRESH_INTERVAL_MS + 100)
    assert screen.presto.partial_updates[partial_count:] == [], "nothing new, nothing drawn"
    # A second into the join, only the state's row has moved on.
    fake_clock.advance(1_000)
    test.poll(time.ticks_ms())
    screen.wait(REFRESH_INTERVAL_MS + 100)
    assert screen.presto.partial_updates[partial_count:] == [WIFI_TEST_STATE]
    assert screen.presto.updates == updates_before


def test_the_wifi_tab_without_a_network_draws_no_button_and_a_tap_there_closes_the_screen():
    screen = Screen(sources=EngineeringSources())
    open_engineering(screen)
    for _ in range(2):
        screen.swipe(400, 200, 300)
    assert "off: secrets.py has no network" in screen.presto.display.texts
    assert "Start the test" not in screen.presto.display.texts
    screen.tap(200, WIFI_TEST_BUTTON[1] + 10)
    assert not screen.ui.navigator.engineering


def test_the_log_tab_redraws_when_a_line_arrives():
    tail = LogTail()
    screen = Screen(sources=EngineeringSources(log_tail=tail))
    open_engineering(screen)
    for _ in range(5):
        screen.swipe(400, 200, 300)
    assert screen.ui.navigator.engineering_tab == LOG_TAB
    screen.wait(2_100)
    partial_count = len(screen.presto.partial_updates)
    screen.wait(1_100)
    assert len(screen.presto.partial_updates) == partial_count, "nothing new, nothing drawn"
    tail.add("Miasma [     99.000] commands: restart")
    screen.wait(1_100)
    assert len(screen.presto.partial_updates) == partial_count + 1
    assert "[99.000] commands: restart" in screen.presto.display.texts


def test_sensor_rows_are_not_drawn_while_another_engineering_tab_shows():
    screen = Screen()
    open_engineering(screen)
    screen.swipe(400, 200, 300)
    row = screen.readout.rows[0]
    row.needs_drawing = True
    partial_count = len(screen.presto.partial_updates)
    screen.ui.after_run(row)
    assert len(screen.presto.partial_updates) == partial_count
