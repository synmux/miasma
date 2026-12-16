"""Tests for the design system's Presto modules, `miasma.theme` and `miasma.draw`, which
frontend/tools/build_tokens.py and frontend/tools/build_icons.py generate.

A fake display records every pixel that the helpers fill, with PicoGraphics' own circle algorithm, so the tests check
what the Presto would draw.
"""

from fake_display import FakeDisplay

from miasma import draw, theme


def test_every_icon_draws_its_bitmap_at_scale_one():
    for name, (width, height, rows) in draw.ICONS.items():
        display = FakeDisplay()
        draw.draw_icon(display, name, 10, 20)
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
    draw.draw_icon(display, "paw", 0, 0, 3)
    _width, _height, rows = draw.ICONS["paw"]
    ink_pixels = sum(bin(row_bits).count("1") for row_bits in rows)
    assert len(display.filled) == ink_pixels * 9
    assert draw.icon_size("cat-fresh", 5) == (95, 65)


def test_icons_draw_one_rectangle_per_run():
    display = FakeDisplay()
    draw.draw_icon(display, "pip", 0, 0, 2)
    assert display.rectangle_calls == 3


def test_rounded_rectangle_cuts_its_corners_and_fills_its_edges():
    display = FakeDisplay()
    draw.rounded_rectangle(display, 0, 0, 40, 20, 4)
    assert (0, 0) not in display.filled
    assert (39, 19) not in display.filled
    assert (20, 0) in display.filled
    assert (0, 10) in display.filled
    assert (39, 10) in display.filled
    assert max(column for column, _row in display.filled) == 39
    assert max(row for _column, row in display.filled) == 19


def test_rounded_rectangle_fills_the_arc_of_each_corner():
    display = FakeDisplay()
    draw.rounded_rectangle(display, 0, 0, 40, 20, 4)
    for column, row in ((1, 1), (38, 1), (1, 18), (38, 18)):
        assert (column, row) in display.filled, (column, row)
    for column, row in ((0, 1), (2, 0), (39, 1), (37, 0), (0, 18), (2, 19), (39, 18), (37, 19)):
        assert (column, row) not in display.filled, (column, row)


def test_rounded_rectangle_without_a_radius_is_one_rectangle():
    display = FakeDisplay()
    draw.rounded_rectangle(display, 5, 5, 10, 10, 0)
    assert display.rectangle_calls == 1
    assert len(display.filled) == 100


def test_rounded_rectangle_clamps_a_radius_larger_than_half_its_side():
    display = FakeDisplay()
    draw.rounded_rectangle(display, 0, 0, 20, 10, 40)
    assert max(row for _column, row in display.filled) == 9
    assert min(row for _column, row in display.filled) == 0


def test_both_themes_name_the_same_colours():
    mocha_names = set(theme.COLOURS[theme.MOCHA])
    latte_names = set(theme.COLOURS[theme.LATTE])
    assert mocha_names == latte_names
    assert theme.THEMES[0] == theme.MOCHA


def test_pens_holds_one_pen_per_colour():
    for theme_name in theme.THEMES:
        display = FakeDisplay()
        pens = theme.Pens(display, theme_name)
        assert pens.theme == theme_name
        assert len(display.pens) == len(theme.COLOURS[theme_name])
        for token_name in theme.COLOURS[theme_name]:
            pen = getattr(pens, token_name.replace("-", "_"))
            assert display.pens[pen] == theme.COLOURS[theme_name][token_name], token_name
        for red, green, blue in display.pens:
            assert 0 <= red <= 255 and 0 <= green <= 255 and 0 <= blue <= 255


def test_the_lime_is_the_same_in_both_themes():
    assert theme.COLOURS[theme.MOCHA]["lime"] == theme.COLOURS[theme.LATTE]["lime"]


def test_scales_are_whole_multiples_of_the_font():
    assert theme.BODY_SCALE == 2
    assert theme.DISPLAY_SCALE == 10
    assert theme.TOUCH_MIN >= 48
