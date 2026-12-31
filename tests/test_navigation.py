"""Tests for miasma.navigation: which page shows, what a tap or swipe does, the hidden engineering screen, and the
return to Home after a spell untouched."""

from miasma.layout import (
    CARD,
    HEADER_HEIGHT,
    HISTORY_RANGE_CONTROL,
    SCREEN,
    VERDICT_QUANTITIES,
    WIFI_TEST_BUTTON,
    history_chip_rect,
    home_light_tile_rect,
    home_tile_rect,
    verdict_tile_rect,
)
from miasma.navigation import (
    DAY,
    ENGINEERING_EXIT_GRACE_MS,
    ENGINEERING_TAB_NAMES,
    ENGINEERING_TABS,
    HEADER_TAP_GAP_MS,
    HISTORY,
    HOME,
    HOUR,
    IDLE_RETURN_MS,
    LIGHT,
    LOG_TAB,
    MQTT_TAB,
    NETWORK_TAB,
    OPENS_HISTORY,
    OPENS_PAGE,
    SENSORS_TAB,
    VERDICTS,
    WIFI_TAB,
    Navigator,
    target_at,
)
from miasma.touch_gestures import LIFT, PRESS, SLIDE, SWIPE_LEFT, SWIPE_RIGHT, TAP, TouchEvent


def centre(rect: "tuple[int, int, int, int]") -> "tuple[int, int]":
    x, y, width, height = rect
    return x + width // 2, y + height // 2


class Driver:
    """A navigator and a clock. Each gesture moves the clock on by `step_ms`."""

    def __init__(self):
        self.now_ms = 0
        self.navigator = Navigator(self.now_ms)

    def gesture(self, kind: str, point: "tuple[int, int]", notice_shown: bool = False, step_ms: int = 700) -> bool:
        self.now_ms += step_ms
        return self.navigator.handle(TouchEvent(kind, point[0], point[1]), self.now_ms, notice_shown)

    def tap(self, point: "tuple[int, int]", notice_shown: bool = False, step_ms: int = 700) -> bool:
        return self.gesture(TAP, point, notice_shown, step_ms)

    def page(self) -> int:
        return self.navigator.page


HEADER_POINT = (120, HEADER_HEIGHT // 2)
LEFT_THIRD_BLANK = (40, 300)
RIGHT_THIRD_BLANK = (440, 300)
MIDDLE_BLANK = (240, 300)


def test_it_starts_on_home():
    driver = Driver()
    assert driver.page() == HOME
    assert not driver.navigator.engineering


def test_the_verdict_card_on_home_opens_verdicts():
    driver = Driver()
    assert driver.tap(centre(CARD)) is True
    assert driver.page() == VERDICTS


def test_a_reading_tile_on_home_opens_its_history():
    driver = Driver()
    driver.tap(centre(home_tile_rect(1, 0)))
    assert driver.page() == HISTORY
    assert driver.navigator.history_quantity == "co2"
    driver.navigator.page = HOME
    driver.tap(centre(home_tile_rect(0, 0)))
    assert driver.navigator.history_quantity == "pressure"


def test_the_light_tile_on_home_opens_light():
    driver = Driver()
    driver.tap(centre(home_light_tile_rect()))
    assert driver.page() == LIGHT


def test_with_a_notice_only_the_light_tile_gives_way():
    driver = Driver()
    driver.tap(centre(home_light_tile_rect()), notice_shown=True)
    assert driver.page() == VERDICTS
    driver.navigator.page = HOME
    driver.tap(centre(home_tile_rect(0, 2)), notice_shown=True)
    assert driver.page() == HISTORY
    assert driver.navigator.history_quantity == "humidity"


def test_a_left_swipe_moves_to_the_next_page_and_stops_at_the_last():
    driver = Driver()
    for expected_page in (VERDICTS, HISTORY, LIGHT):
        assert driver.gesture(SWIPE_LEFT, MIDDLE_BLANK) is True
        assert driver.page() == expected_page
    assert driver.gesture(SWIPE_LEFT, MIDDLE_BLANK) is False
    assert driver.page() == LIGHT


def test_a_right_swipe_moves_back_and_stops_at_home():
    driver = Driver()
    assert driver.gesture(SWIPE_RIGHT, MIDDLE_BLANK) is False
    driver.navigator.page = HISTORY
    assert driver.gesture(SWIPE_RIGHT, MIDDLE_BLANK) is True
    assert driver.page() == VERDICTS


def test_a_swipe_that_starts_in_the_header_does_nothing():
    driver = Driver()
    assert driver.gesture(SWIPE_LEFT, HEADER_POINT) is False
    assert driver.page() == HOME


def test_a_tap_on_blank_space_in_a_side_third_turns_the_page():
    driver = Driver()
    driver.navigator.page = LIGHT
    assert driver.tap(LEFT_THIRD_BLANK) is True
    assert driver.page() == HISTORY
    driver.navigator.page = LIGHT
    assert driver.tap(RIGHT_THIRD_BLANK) is False
    assert driver.tap(MIDDLE_BLANK) is False
    assert driver.page() == LIGHT


def test_the_verdict_tiles_open_their_history_or_the_light_page():
    driver = Driver()
    driver.navigator.page = VERDICTS
    driver.tap(centre(verdict_tile_rect(1)))
    assert driver.page() == HISTORY
    assert driver.navigator.history_quantity == "particles"
    driver.navigator.page = VERDICTS
    driver.tap(centre(verdict_tile_rect(3)))
    assert driver.page() == LIGHT


def test_a_tap_lands_on_the_verdict_tiles_that_are_shown():
    third_row = centre(verdict_tile_rect(5, 6))
    assert target_at(VERDICTS, *third_row) == (OPENS_PAGE, LIGHT), "four tiles, the last of them the light"
    shown = VERDICT_QUANTITIES + ("humidity", "pressure")
    assert target_at(VERDICTS, *third_row, verdict_quantities=shown) == (OPENS_HISTORY, "pressure")
    assert target_at(VERDICTS, *centre(verdict_tile_rect(3, 6)), verdict_quantities=shown) == (OPENS_PAGE, LIGHT)


def test_a_chip_picks_the_history_quantity_and_the_control_its_range():
    driver = Driver()
    driver.navigator.page = HISTORY
    assert driver.tap(centre(history_chip_rect(5))) is True
    assert driver.navigator.history_quantity == "gas"
    assert driver.navigator.history_range == HOUR
    x, y, width, height = HISTORY_RANGE_CONTROL
    assert driver.tap((x + width * 3 // 4, y + height // 2)) is True
    assert driver.navigator.history_range == DAY
    assert driver.tap((x + width // 4, y + height // 2)) is True
    assert driver.navigator.history_range == HOUR
    assert driver.tap((x + width // 4, y + height // 2)) is False


def test_three_header_taps_open_the_engineering_screen_and_the_next_tap_closes_it():
    driver = Driver()
    driver.navigator.page = LIGHT
    assert driver.tap(HEADER_POINT) is False
    assert driver.tap(HEADER_POINT) is False
    assert driver.tap(HEADER_POINT) is True
    assert driver.navigator.engineering
    assert driver.tap(centre(CARD), step_ms=ENGINEERING_EXIT_GRACE_MS + 100) is True
    assert not driver.navigator.engineering
    assert driver.page() == LIGHT


def test_header_taps_too_far_apart_do_not_open_it():
    driver = Driver()
    driver.tap(HEADER_POINT)
    driver.tap(HEADER_POINT)
    driver.tap(HEADER_POINT, step_ms=HEADER_TAP_GAP_MS + 1)
    assert not driver.navigator.engineering
    driver.tap(HEADER_POINT)
    driver.tap(HEADER_POINT)
    assert driver.navigator.engineering


def test_any_other_gesture_between_header_taps_starts_the_count_again():
    driver = Driver()
    driver.tap(HEADER_POINT)
    driver.tap(HEADER_POINT)
    driver.gesture(LIFT, MIDDLE_BLANK)
    driver.tap(HEADER_POINT)
    assert not driver.navigator.engineering


def test_taps_on_the_history_range_control_do_not_count_as_header_taps():
    driver = Driver()
    driver.navigator.page = HISTORY
    control_point = centre(HISTORY_RANGE_CONTROL)
    for _ in range(3):
        driver.tap(control_point)
    assert not driver.navigator.engineering


def test_presses_and_slides_neither_count_nor_break_the_header_taps():
    driver = Driver()
    for _ in range(3):
        driver.gesture(PRESS, HEADER_POINT, step_ms=50)
        driver.tap(HEADER_POINT)
    assert driver.navigator.engineering


def test_on_the_engineering_screen_only_a_tap_in_the_centre_third_closes_it():
    driver = Driver()
    driver.navigator.engineering = True
    assert driver.gesture(PRESS, MIDDLE_BLANK, step_ms=ENGINEERING_EXIT_GRACE_MS + 100) is False
    assert driver.gesture(SLIDE, MIDDLE_BLANK) is False
    assert driver.gesture(LIFT, MIDDLE_BLANK) is False
    assert driver.navigator.engineering
    assert driver.tap((SCREEN - 10, 300)) is True
    assert driver.navigator.engineering, "a tap in the right third turns the tab"
    assert driver.tap((SCREEN // 2, 20)) is True
    assert not driver.navigator.engineering
    assert driver.page() == HOME


def test_swipes_and_side_taps_turn_the_engineering_tabs_without_wrapping():
    driver = Driver()
    driver.navigator.engineering = True
    assert driver.navigator.engineering_tab == SENSORS_TAB
    assert driver.gesture(SWIPE_RIGHT, MIDDLE_BLANK, step_ms=ENGINEERING_EXIT_GRACE_MS + 100) is False
    assert driver.gesture(SWIPE_LEFT, MIDDLE_BLANK) is True
    assert driver.navigator.engineering_tab == NETWORK_TAB
    assert driver.tap((10, 300)) is True
    assert driver.navigator.engineering_tab == SENSORS_TAB
    for _ in ENGINEERING_TABS:
        driver.tap((SCREEN - 10, 300))
    assert driver.navigator.engineering_tab == LOG_TAB
    assert driver.tap((SCREEN - 10, 300)) is False, "the last tab has nothing to its right"
    assert driver.gesture(SWIPE_LEFT, MIDDLE_BLANK) is False
    assert driver.navigator.engineering
    assert len(ENGINEERING_TAB_NAMES) == len(ENGINEERING_TABS)


def test_the_engineering_screen_opens_on_the_tab_it_closed_on():
    driver = Driver()
    for _ in range(3):
        driver.tap(HEADER_POINT)
    driver.gesture(SWIPE_LEFT, MIDDLE_BLANK, step_ms=ENGINEERING_EXIT_GRACE_MS + 100)
    driver.tap(MIDDLE_BLANK)
    assert not driver.navigator.engineering
    for _ in range(3):
        driver.tap(HEADER_POINT)
    assert driver.navigator.engineering
    assert driver.navigator.engineering_tab == NETWORK_TAB


def on_the_wifi_tab(wifi_test_available: bool = True) -> Driver:
    """A driver with the engineering screen open on its Wi-Fi tab, past the spell in which gestures do not count."""
    driver = Driver()
    driver.navigator.engineering = True
    driver.navigator.engineering_tab = WIFI_TAB
    driver.navigator.wifi_test_available = wifi_test_available
    driver.now_ms += ENGINEERING_EXIT_GRACE_MS + 100
    return driver


def test_the_wifi_tab_comes_straight_after_the_network_tab():
    assert ENGINEERING_TABS.index(WIFI_TAB) == ENGINEERING_TABS.index(NETWORK_TAB) + 1
    assert ENGINEERING_TAB_NAMES[WIFI_TAB] == "Wi-Fi test"


def test_the_button_starts_and_stops_the_wifi_test_wherever_on_it_the_tap_lands():
    left, top, width, height = WIFI_TEST_BUTTON
    for point in (centre(WIFI_TEST_BUTTON), (left, top), (left + width - 1, top + height - 1)):
        driver = on_the_wifi_tab()
        assert driver.navigator.wifi_test_on is False
        assert driver.tap(point) is True
        assert driver.navigator.wifi_test_on is True
        assert driver.navigator.engineering and driver.navigator.engineering_tab == WIFI_TAB
        assert driver.tap(point) is True
        assert driver.navigator.wifi_test_on is False
        assert driver.navigator.engineering and driver.navigator.engineering_tab == WIFI_TAB


def test_a_swipe_that_starts_on_the_button_turns_the_tab_without_pressing_it():
    driver = on_the_wifi_tab()
    assert driver.gesture(SWIPE_LEFT, centre(WIFI_TEST_BUTTON)) is True
    assert driver.navigator.engineering_tab == MQTT_TAB
    assert driver.navigator.wifi_test_on is False


def test_leaving_the_wifi_tab_by_any_way_stops_the_test():
    for leave in (
        lambda driver: driver.gesture(SWIPE_LEFT, MIDDLE_BLANK),
        lambda driver: driver.gesture(SWIPE_RIGHT, MIDDLE_BLANK),
        lambda driver: driver.tap((10, 300)),
        lambda driver: driver.tap((SCREEN - 10, 300)),
        lambda driver: driver.tap(MIDDLE_BLANK),
    ):
        driver = on_the_wifi_tab()
        driver.tap(centre(WIFI_TEST_BUTTON))
        assert driver.navigator.wifi_test_on
        assert leave(driver) is True
        assert driver.navigator.wifi_test_on is False


def test_the_buttons_place_is_blank_on_other_tabs_and_where_there_is_no_network():
    left, top, width, height = WIFI_TEST_BUTTON
    in_the_centre_third = (left + width - 5, top + height // 2)
    driver = on_the_wifi_tab(wifi_test_available=False)
    assert driver.tap(in_the_centre_third) is True
    assert not driver.navigator.engineering
    driver = on_the_wifi_tab()
    driver.navigator.engineering_tab = NETWORK_TAB
    assert driver.tap(in_the_centre_third) is True
    assert not driver.navigator.engineering
    assert driver.navigator.wifi_test_on is False


def test_pages_other_than_home_return_home_after_a_spell_untouched():
    driver = Driver()
    driver.tap(centre(CARD))
    assert driver.navigator.tick(driver.now_ms + IDLE_RETURN_MS - 1) is False
    assert driver.page() == VERDICTS
    assert driver.navigator.tick(driver.now_ms + IDLE_RETURN_MS) is True
    assert driver.page() == HOME
    assert driver.navigator.tick(driver.now_ms + 10 * IDLE_RETURN_MS) is False


def test_a_press_counts_as_a_touch_for_the_return_home():
    driver = Driver()
    driver.tap(centre(CARD))
    driver.gesture(PRESS, MIDDLE_BLANK, step_ms=IDLE_RETURN_MS - 1000)
    assert driver.navigator.tick(driver.now_ms + IDLE_RETURN_MS - 1) is False
    assert driver.page() == VERDICTS


def test_the_engineering_screen_never_times_out():
    driver = Driver()
    driver.navigator.page = HISTORY
    driver.navigator.engineering = True
    assert driver.navigator.tick(driver.now_ms + 100 * IDLE_RETURN_MS) is False
    assert driver.navigator.engineering
    assert driver.page() == HISTORY


def test_leaving_the_engineering_screen_restarts_the_spell_untouched():
    driver = Driver()
    driver.navigator.page = VERDICTS
    driver.navigator.engineering = True
    driver.now_ms += 10 * IDLE_RETURN_MS
    driver.tap(MIDDLE_BLANK)
    assert not driver.navigator.engineering
    assert driver.navigator.tick(driver.now_ms + IDLE_RETURN_MS - 1) is False
    assert driver.page() == VERDICTS


def test_the_screen_is_square():
    assert SCREEN == 480


def test_a_fourth_quick_tap_does_not_close_the_engineering_screen_as_it_opens():
    driver = Driver()
    for _ in range(3):
        driver.tap(HEADER_POINT)
    assert driver.navigator.engineering
    assert driver.tap(HEADER_POINT, step_ms=ENGINEERING_EXIT_GRACE_MS - 100) is False
    assert driver.navigator.engineering
