"""AS7343 readings of light of a chosen colour, and a made-up matrix that gives that colour back."""

from miasma.light import VISIBLE_CHANNELS, planckian_xy
from miasma.sensors import as7343

# Each of X, Y and Z is one band's basic count, so `reading_of_colour()` can set all three directly.
ONE_BAND_EACH = {
    "schema": 1,
    "name": "made up",
    "basis": "basic_counts",
    "tristimulus": {"X": {"FXL": 1.0}, "Y": {"FY": 1.0}, "Z": {"FZ": 1.0}},
    "provenance": {},
}


def reading_of_colour(
    x: float, y: float, blue_share: float = 0.2, total: float = 1000.0, gain: float = 256.0
) -> as7343.As7343Reading:
    """A reading that ONE_BAND_EACH turns into CIE 1931 (x, y). Its irradiance has the blue share and total given."""
    basic = {name: 0.0 for name in as7343.CHANNELS_BY_WAVELENGTH}
    basic.update({"FXL": x, "FY": y, "FZ": 1.0 - x - y})
    irradiance = {name: 0.0 for name in as7343.CHANNELS_BY_WAVELENGTH}
    irradiance.update({name: total * (1.0 - blue_share) / (len(VISIBLE_CHANNELS) - 2) for name in VISIBLE_CHANNELS})
    irradiance.update({"FZ": total * blue_share / 2, "F3": total * blue_share / 2})
    return as7343.As7343Reading({}, basic, irradiance, False, gain, 50.04)


def reading_at(kelvin: float, blue_share: float = 0.2, total: float = 1000.0) -> as7343.As7343Reading:
    """A reading that ONE_BAND_EACH turns into the colour of a blackbody at `kelvin`."""
    x, y = planckian_xy(kelvin)
    return reading_of_colour(x, y, blue_share, total)


def saturated_reading() -> as7343.As7343Reading:
    return as7343.As7343Reading({}, None, None, True, 256.0, 50.04)
