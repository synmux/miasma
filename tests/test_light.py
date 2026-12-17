"""Tests for miasma.light: colour temperature, its colour and name, and the blue-light verdict.

The chromaticities are the CIE's own for illuminant A, D65 and FL2. The expected temperatures and Duv come from
colour-science's implementation of Ohno's 2013 method, which the module agrees with to within 10 K.
"""

from assertions import expect_error

from miasma import light
from miasma.sensors import as7343


def bands(**irradiance):
    """An irradiance estimate for every visible band: 0 unless given."""
    reading = {channel_name: 0.0 for channel_name in light.VISIBLE_CHANNELS}
    reading.update(irradiance)
    return reading


def test_illuminant_a_is_about_2856_kelvin_on_the_locus():
    kelvin, duv = light.cct_and_duv(0.44757, 0.40745)
    assert kelvin is not None
    assert abs(kelvin - 2856) < 15, kelvin
    assert abs(duv) < 0.001, duv


def test_d65_is_about_6504_kelvin_slightly_green():
    kelvin, duv = light.cct_and_duv(0.31271, 0.32902)
    assert kelvin is not None
    assert abs(kelvin - 6504) < 10, kelvin
    assert abs(duv - 0.0032) < 0.0005, duv


def test_fluorescent_fl2_is_about_4223_kelvin():
    kelvin, duv = light.cct_and_duv(0.37208, 0.37529)
    assert kelvin is not None
    assert abs(kelvin - 4223) < 10, kelvin
    assert abs(duv - 0.0018) < 0.0005, duv


def test_light_far_from_the_locus_has_a_large_duv():
    _, green_duv = light.cct_and_duv(0.30, 0.45)
    _, pink_duv = light.cct_and_duv(0.33, 0.25)
    assert green_duv > light.COLOURED_LIGHT_DUV, green_duv
    assert pink_duv < -light.COLOURED_LIGHT_DUV, pink_duv


def test_light_beyond_the_fit_has_no_temperature():
    kelvin, _ = light.cct_and_duv(0.62, 0.37)
    assert kelvin is None


def test_the_fit_refuses_temperatures_outside_its_range():
    expect_error(ValueError, lambda: light.planckian_xy(1000))
    expect_error(ValueError, lambda: light.planckian_xy(30000))


def test_the_cct_colour_runs_from_orange_through_white_to_blue():
    candle = light.cct_colour(1800)
    lamp = light.cct_colour(2700)
    daylight = light.cct_colour(6500)
    sky = light.cct_colour(15000)
    assert candle[0] == 255 and candle[1] < 140 and candle[2] < 20, candle
    assert lamp[0] == 255 and lamp[0] > lamp[1] > lamp[2], lamp
    assert min(daylight) >= 240, daylight
    assert sky[2] == 255 and sky[0] < sky[1] < sky[2], sky


def test_the_cct_colour_clamps_to_the_fit():
    assert light.cct_colour(500) == light.cct_colour(1667)
    assert light.cct_colour(90000) == light.cct_colour(25000)


def test_xy_to_rgb_refuses_a_chromaticity_with_no_light():
    expect_error(ValueError, lambda: light.xy_to_rgb(0.3, 0.0))


def test_descriptions_follow_en_12464_1():
    assert light.describe_cct(3299) == "warm"
    assert light.describe_cct(3300) == "neutral"
    assert light.describe_cct(5300) == "neutral"
    assert light.describe_cct(5301) == "cool"


def test_temperatures_show_to_the_nearest_hundred():
    assert light.format_cct(4231) == "4200"
    assert light.format_cct(4271) == "4300"
    assert light.format_cct(12049) == "12000"


def test_blue_share_is_the_blue_bands_over_the_visible_bands():
    reading = bands(FZ=1.0, F3=1.0, F5=6.0, FXL=2.0)
    share = light.blue_share(reading)
    assert share is not None
    assert abs(share - 0.2) < 1e-9


def test_violet_and_infrared_are_not_blue():
    reading = bands(F1=5.0, F2=5.0, F5=10.0)
    reading["F8"] = 100.0
    reading["NIR"] = 100.0
    assert light.blue_share(reading) == 0.0


def test_blue_share_needs_light_and_an_unsaturated_reading():
    assert light.blue_share(None) is None
    assert light.blue_share(bands()) is None


def test_less_blue_is_better():
    limits = [limit for _, limit in light.BLUE_SHARE_LIMITS]
    assert limits == sorted(limits)
    assert light.light_level(0.06) == "fresh"
    assert light.light_level(0.217) == "fresh"
    assert light.light_level(0.2171) == "fair"
    assert light.light_level(0.28) == "stale"
    assert light.light_level(0.30) == "poor"
    assert light.light_level(0.33) == "foul"
    assert light.light_level(None) is None


def test_the_limits_place_syns_lamp_where_its_colour_temperature_belongs():
    # On 2026-12-17 a tunable LED lamp read 18.3% blue at its warmest, taken as 2700 K, and 29.2% at its coolest,
    # taken as 6500 K, with the AS7343's curve-peak responsivity.
    assert light.light_level(0.183) == "fresh"
    assert light.light_level(0.292) == "stale"


def test_dim_light_is_dark_and_saturated_light_is_not():
    assert light.is_dark(bands(F5=34.0))
    assert not light.is_dark(bands(F5=36.0))
    assert not light.is_dark(None)


def test_spectral_density_divides_by_each_band_width():
    reading = bands(FZ=55.0, FY=100.0, F1=3.0)
    reading.update(F8=6.0, NIR=27.0)
    density = light.spectral_density(reading)
    assert density["FZ"] == 1.0 and density["FY"] == 1.0 and density["F1"] == 0.1
    assert density["F8"] == 0.1 and density["NIR"] == 0.5


def test_bands_run_in_wavelength_order_and_hold_the_visible_ones():
    peaks = [peak for _, peak, _ in light.BANDS]
    names = [name for name, _, _ in light.BANDS]
    assert peaks == sorted(peaks)
    assert all(name in names for name in light.VISIBLE_CHANNELS)
    assert all(name in light.VISIBLE_CHANNELS for name in light.BLUE_CHANNELS)


def test_bands_match_the_sensor_wrapper():
    assert tuple(name for name, _, _ in light.BANDS) == as7343.CHANNELS_BY_WAVELENGTH
    for name, peak, _ in light.BANDS:
        assert as7343.CHANNEL_PEAK_WAVELENGTHS_NM[name] == peak


def test_chromaticity_applies_the_matrix():
    matrix = {"X": {"F6": 1.0}, "Y": {"F5": 1.0}, "Z": {"FZ": 1.0}}
    chromaticity = light.chromaticity(bands(F6=2.0, F5=1.0, FZ=1.0), matrix)
    assert chromaticity is not None
    chromaticity_x, chromaticity_y = chromaticity
    assert abs(chromaticity_x - 0.5) < 1e-9 and abs(chromaticity_y - 0.25) < 1e-9
    assert light.chromaticity(bands(), matrix) is None
