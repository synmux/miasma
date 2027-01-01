"""Tests for miasma.update_page: what the screen shows before a restart for an update."""

from fake_boot_link import FakeBootLink, while_linked
from fake_canvas import FakePresto
from fake_clock import now_ms

from miasma.update_page import HOLD_MS, show_update_page


def test_the_page_says_that_the_screen_goes_dark_and_stays_long_enough_to_read():
    presto = FakePresto()
    started = now_ms()
    link = FakeBootLink()
    while_linked(link, lambda: show_update_page(presto))  # pyright: ignore[reportArgumentType] - a stand-in
    words = " ".join(presto.display.texts)
    assert "update" in words and "dark" in words and "plugged in" in words, words
    assert presto.updates == 1
    assert now_ms() - started == HOLD_MS
    assert link.feed_count >= 1
