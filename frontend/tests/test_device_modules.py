"""Tests for the design system's Presto modules, frontend/device/miasma_theme.py and frontend/device/miasma_draw.py.

Run from the repository root, under CPython or the MicroPython Unix port:

    python3 frontend/tests/test_device_modules.py
    micropython frontend/tests/test_device_modules.py

A fake display records every pixel that the helpers fill, with PicoGraphics' own circle algorithm, so the tests check
what the Presto would draw.
"""

import device_path  # noqa: F401
import miasma_draw
import miasma_theme


class FakeDisplay:
    """Records filled pixels and created pens, the way PicoGraphics fills them."""

    def __init__(self):
        self.filled = set()
        self.rectangle_calls = 0
        self.pens = []

    def create_pen(self, red, green, blue):
        self.pens.append((red, green, blue))
        return len(self.pens) - 1

    def rectangle(self, x, y, width, height):
        self.rectangle_calls += 1
        for row in range(y, y + height):
            for column in range(x, x + width):
                self.filled.add((column, row))

    def pixel_span(self, x, y, length):
        for column in range(x, x + length):
            self.filled.add((column, y))

    def circle(self, centre_x, centre_y, radius):
        """PicoGraphics::circle from pimoroni-pico v1.29.0."""
        offset_x, offset_y, error = radius, 0, -radius
        while offset_x >= offset_y:
            last_offset_y = offset_y
            error += offset_y
            offset_y += 1
            error += offset_y
            self.pixel_span(centre_x - offset_x, centre_y + last_offset_y, offset_x * 2 + 1)
            if last_offset_y != 0:
                self.pixel_span(centre_x - offset_x, centre_y - last_offset_y, offset_x * 2 + 1)
            if error >= 0 and offset_x != last_offset_y:
                self.pixel_span(centre_x - last_offset_y, centre_y + offset_x, last_offset_y * 2 + 1)
                if offset_x != 0:
                    self.pixel_span(centre_x - last_offset_y, centre_y - offset_x, last_offset_y * 2 + 1)
                error -= offset_x
                offset_x -= 1
                error -= offset_x


def test_every_icon_draws_its_bitmap_at_scale_one():
    for name, (width, height, rows) in miasma_draw.ICONS.items():
        display = FakeDisplay()
        miasma_draw.draw_icon(display, name, 10, 20)
        expected = {
            (10 + column, 20 + row_index)
            for row_index, row_bits in enumerate(rows)
            for column in range(width)
            if (row_bits >> column) & 1
        }
        assert display.filled == expected, name
        assert len(rows) == height, name


def test_icons_scale_by_whole_pixels():
    display = FakeDisplay()
    miasma_draw.draw_icon(display, "paw", 0, 0, 3)
    _width, _height, rows = miasma_draw.ICONS["paw"]
    ink_pixels = sum(bin(row_bits).count("1") for row_bits in rows)
    assert len(display.filled) == ink_pixels * 9
    assert miasma_draw.icon_size("cat-fresh", 5) == (95, 65)


def test_icons_draw_one_rectangle_per_run():
    display = FakeDisplay()
    miasma_draw.draw_icon(display, "pip", 0, 0, 2)
    assert display.rectangle_calls == 3


def test_rounded_rectangle_cuts_its_corners_and_fills_its_edges():
    display = FakeDisplay()
    miasma_draw.rounded_rectangle(display, 0, 0, 40, 20, 4)
    assert (0, 0) not in display.filled
    assert (39, 19) not in display.filled
    assert (20, 0) in display.filled
    assert (0, 10) in display.filled
    assert (39, 10) in display.filled
    assert max(x for x, _y in display.filled) == 39
    assert max(y for _x, y in display.filled) == 19


def test_rounded_rectangle_without_a_radius_is_one_rectangle():
    display = FakeDisplay()
    miasma_draw.rounded_rectangle(display, 5, 5, 10, 10, 0)
    assert display.rectangle_calls == 1
    assert len(display.filled) == 100


def test_rounded_rectangle_clamps_a_radius_larger_than_half_its_side():
    display = FakeDisplay()
    miasma_draw.rounded_rectangle(display, 0, 0, 20, 10, 40)
    assert max(y for _x, y in display.filled) == 9
    assert min(y for _x, y in display.filled) == 0


def test_both_themes_name_the_same_colours():
    mocha_names = set(miasma_theme.COLOURS[miasma_theme.MOCHA])
    latte_names = set(miasma_theme.COLOURS[miasma_theme.LATTE])
    assert mocha_names == latte_names
    assert miasma_theme.THEMES[0] == miasma_theme.MOCHA


def test_pens_holds_one_pen_per_colour():
    for theme in miasma_theme.THEMES:
        display = FakeDisplay()
        pens = miasma_theme.Pens(display, theme)
        assert pens.theme == theme
        assert len(display.pens) == len(miasma_theme.COLOURS[theme])
        for name in miasma_theme.COLOURS[theme]:
            pen = getattr(pens, name.replace("-", "_"))
            assert display.pens[pen] == miasma_theme.COLOURS[theme][name], name
        for red, green, blue in display.pens:
            assert 0 <= red <= 255 and 0 <= green <= 255 and 0 <= blue <= 255


def test_the_lime_is_the_same_in_both_themes():
    assert miasma_theme.COLOURS[miasma_theme.MOCHA]["lime"] == miasma_theme.COLOURS[miasma_theme.LATTE]["lime"]


def test_scales_are_whole_multiples_of_the_font():
    assert miasma_theme.BODY_SCALE == 2
    assert miasma_theme.DISPLAY_SCALE == 10
    assert miasma_theme.TOUCH_MIN >= 48


def main():
    tests = [(name, test) for name, test in sorted(globals().items()) if name.startswith("test_")]
    for name, test in tests:
        test()
        print("ok", name)
    print(len(tests), "tests passed")


main()
