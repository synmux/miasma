"""Tests for frontend/device/miasma_light.py: colour temperature, its colour and name, and the blue-light verdict.

Run from the repository root, under CPython or the MicroPython Unix port:

    python3 frontend/tests/test_light.py
    micropython frontend/tests/test_light.py

The chromaticities are the CIE's own for illuminant A, D65 and FL2. The expected temperatures and Duv come from
colour-science's implementation of Ohno's 2013 method, which the module agrees with to within 10 K.
"""

import sys

import device_path  # noqa: F401
import miasma_light


def raises_value_error(function, *arguments):
    try:
        function(*arguments)
    except ValueError:
        return True
    return False


def bands(**irradiance):
    """An irradiance estimate for every visible band: 0 unless given."""
    reading = {channel_name: 0.0 for channel_name in miasma_light.VISIBLE_CHANNELS}
    reading.update(irradiance)
    return reading


def test_illuminant_a_is_about_2856_kelvin_on_the_locus():
    kelvin, duv = miasma_light.cct_and_duv(0.44757, 0.40745)
    assert abs(kelvin - 2856) < 15, kelvin
    assert abs(duv) < 0.001, duv


def test_d65_is_about_6504_kelvin_slightly_green():
    kelvin, duv = miasma_light.cct_and_duv(0.31271, 0.32902)
    assert abs(kelvin - 6504) < 10, kelvin
    assert abs(duv - 0.0032) < 0.0005, duv


def test_fluorescent_fl2_is_about_4223_kelvin():
    kelvin, duv = miasma_light.cct_and_duv(0.37208, 0.37529)
    assert abs(kelvin - 4223) < 10, kelvin
    assert abs(duv - 0.0018) < 0.0005, duv


def test_light_far_from_the_locus_has_a_large_duv():
    _, green_duv = miasma_light.cct_and_duv(0.30, 0.45)
    _, pink_duv = miasma_light.cct_and_duv(0.33, 0.25)
    assert green_duv > miasma_light.COLOURED_LIGHT_DUV, green_duv
    assert pink_duv < -miasma_light.COLOURED_LIGHT_DUV, pink_duv


def test_light_beyond_the_fit_has_no_temperature():
    kelvin, _ = miasma_light.cct_and_duv(0.62, 0.37)
    assert kelvin is None


def test_the_fit_refuses_temperatures_outside_its_range():
    assert raises_value_error(miasma_light.planckian_xy, 1000)
    assert raises_value_error(miasma_light.planckian_xy, 30000)


def test_the_cct_colour_runs_from_orange_through_white_to_blue():
    candle = miasma_light.cct_colour(1800)
    lamp = miasma_light.cct_colour(2700)
    daylight = miasma_light.cct_colour(6500)
    sky = miasma_light.cct_colour(15000)
    assert candle[0] == 255 and candle[1] < 140 and candle[2] < 20, candle
    assert lamp[0] == 255 and lamp[0] > lamp[1] > lamp[2], lamp
    assert min(daylight) >= 240, daylight
    assert sky[2] == 255 and sky[0] < sky[1] < sky[2], sky


def test_the_cct_colour_clamps_to_the_fit():
    assert miasma_light.cct_colour(500) == miasma_light.cct_colour(1667)
    assert miasma_light.cct_colour(90000) == miasma_light.cct_colour(25000)


def test_xy_to_rgb_refuses_a_chromaticity_with_no_light():
    assert raises_value_error(miasma_light.xy_to_rgb, 0.3, 0.0)


def test_descriptions_follow_en_12464_1():
    assert miasma_light.describe_cct(3299) == "warm"
    assert miasma_light.describe_cct(3300) == "neutral"
    assert miasma_light.describe_cct(5300) == "neutral"
    assert miasma_light.describe_cct(5301) == "cool"


def test_temperatures_show_to_the_nearest_hundred():
    assert miasma_light.format_cct(4231) == "4200"
    assert miasma_light.format_cct(4271) == "4300"
    assert miasma_light.format_cct(12049) == "12000"


def test_blue_share_is_the_blue_bands_over_the_visible_bands():
    reading = bands(FZ=1.0, F3=1.0, F5=6.0, FXL=2.0)
    assert abs(miasma_light.blue_share(reading) - 0.2) < 1e-9


def test_violet_and_infrared_are_not_blue():
    reading = bands(F1=5.0, F2=5.0, F5=10.0)
    reading["F8"] = 100.0
    reading["NIR"] = 100.0
    assert miasma_light.blue_share(reading) == 0.0


def test_blue_share_needs_light_and_an_unsaturated_reading():
    assert miasma_light.blue_share(None) is None
    assert miasma_light.blue_share(bands()) is None


def test_less_blue_is_better():
    limits = [limit for _, limit in miasma_light.BLUE_SHARE_LIMITS]
    assert limits == sorted(limits)
    assert miasma_light.light_level(0.06) == "fresh"
    assert miasma_light.light_level(0.09) == "fresh"
    assert miasma_light.light_level(0.0901) == "fair"
    assert miasma_light.light_level(0.19) == "stale"
    assert miasma_light.light_level(0.23) == "poor"
    assert miasma_light.light_level(0.30) == "foul"
    assert miasma_light.light_level(None) is None


def test_dim_light_is_dark_and_saturated_light_is_not():
    assert miasma_light.is_dark(bands(F5=34.0))
    assert not miasma_light.is_dark(bands(F5=36.0))
    assert not miasma_light.is_dark(None)


def test_spectral_density_divides_by_each_band_width():
    reading = bands(FZ=55.0, FY=100.0, F1=3.0)
    reading.update(F8=6.0, NIR=27.0)
    density = miasma_light.spectral_density(reading)
    assert density["FZ"] == 1.0 and density["FY"] == 1.0 and density["F1"] == 0.1
    assert density["F8"] == 0.1 and density["NIR"] == 0.5


def test_bands_run_in_wavelength_order_and_hold_the_visible_ones():
    peaks = [peak for _, peak, _ in miasma_light.BANDS]
    names = [name for name, _, _ in miasma_light.BANDS]
    assert peaks == sorted(peaks)
    assert all(name in names for name in miasma_light.VISIBLE_CHANNELS)
    assert all(name in miasma_light.VISIBLE_CHANNELS for name in miasma_light.BLUE_CHANNELS)


def test_bands_match_the_sensor_wrapper():
    sys.path.insert(0, "src")
    try:
        from miasma.sensors import as7343
    except ImportError:
        print("skip: miasma.sensors.as7343 does not import here")
        return
    assert tuple(name for name, _, _ in miasma_light.BANDS) == as7343.CHANNELS_BY_WAVELENGTH
    for name, peak, _ in miasma_light.BANDS:
        assert as7343.CHANNEL_PEAK_WAVELENGTHS_NM[name] == peak


def test_chromaticity_applies_the_matrix():
    matrix = {"X": {"F6": 1.0}, "Y": {"F5": 1.0}, "Z": {"FZ": 1.0}}
    x, y = miasma_light.chromaticity(bands(F6=2.0, F5=1.0, FZ=1.0), matrix)
    assert abs(x - 0.5) < 1e-9 and abs(y - 0.25) < 1e-9
    assert miasma_light.chromaticity(bands(), matrix) is None


def main():
    tests = [(name, test) for name, test in sorted(globals().items()) if name.startswith("test_")]
    for name, test in tests:
        test()
        print("ok", name)
    print(len(tests), "tests passed")


main()
