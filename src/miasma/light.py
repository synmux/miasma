"""Light for Miasma's screens: colour temperature, its colour, its name, and how much of the light is blue.

Hand-written, not generated. The design system's LightTile, SpectrumChart and LightScreen draw with these functions.
frontend/tools/build_bundle.py copies the constants into the previews' bundle, and frontend/tools/bundle/miasma.js
mirrors the functions that the previews draw with.

Two steps lie outside this module. The AS7343 wrapper reports an irradiance estimate for each band, and colour
temperature needs CIE XYZ, which needs a matrix from those bands to X, Y and Z. `chromaticity()` takes that matrix as an
argument because Miasma has not chosen one yet. The blue share and its verdict need no matrix.
"""

from micropython import const

# EN 12464-1's colour appearance groups: below 3300 K is warm, 3300 K to 5300 K the middle group, above 5300 K cool.
WARM_LIMIT_K = const(3300)
COOL_LIMIT_K = const(5300)

# Kim et al.'s cubic fit to the Planckian locus holds from 1667 K to 25000 K.
LOWEST_CCT_K = const(1667)
HIGHEST_CCT_K = const(25000)

# Beyond this distance from the Planckian locus, a colour temperature says little about the light.
COLOURED_LIGHT_DUV = 0.05

# The AS7343's bands in wavelength order: name, typical peak and typical width at half height, in nm, from the
# datasheet (DS001046). The names and peaks are those of miasma.sensors.as7343, and the band-<peak> colour tokens are
# named by these peaks.
BANDS = (
    ("F1", 405, 30),
    ("F2", 425, 22),
    ("FZ", 450, 55),
    ("F3", 475, 30),
    ("F4", 515, 40),
    ("F5", 550, 35),
    ("FY", 555, 100),
    ("FXL", 600, 80),
    ("F6", 640, 50),
    ("F7", 690, 55),
    ("F8", 745, 60),
    ("NIR", 855, 54),
)

# The AS7343's bands, by name. Blue is the 450 nm and 475 nm bands, where a white LED puts its blue and near the peak
# of melanopsin's sensitivity; the violet bands at 405 nm and 425 nm are left out. Visible runs from 405 nm to 690 nm.
BLUE_CHANNELS = ("FZ", "F3")
VISIBLE_CHANNELS = ("F1", "F2", "FZ", "F3", "F4", "F5", "FY", "FXL", "F6", "F7")

# The highest blue share for each light level, at the colour temperatures where the levels change: 3300 K, 5300 K,
# 6500 K and 10000 K. Calibrated on 2026-12-17 against one tunable LED lamp of syn's, under the AS7343's curve-peak
# responsivity: 18.3% blue at its warmest, taken as 2700 K, and 29.2% at its coolest, taken as 6500 K, interpolated
# linearly in mired and extended to 10000 K. Ideal blackbodies through ideal bands gave 9%, 17%, 20% and 24%, which
# judged warm LED light stale. Recalibrate against lamps of known colour temperature when that is possible. Above the
# last limit the level is foul.
BLUE_SHARE_LIMITS = (
    ("fresh", 0.217),
    ("fair", 0.274),
    ("stale", 0.292),
    ("poor", 0.319),
)

# Below this total of the visible bands' irradiance estimates, about 5 lux of warm or daylight-white light, the light is
# too dim to judge.
DARK_LIMIT_MW_PER_M2 = 35.0

# Linear sRGB from CIE XYZ, D65 white.
_XYZ_TO_SRGB = (
    (3.2404542, -1.5371385, -0.4985314),
    (-0.9692660, 1.8760108, 0.0415560),
    (0.0556434, -0.2040259, 1.0572252),
)

_GOLDEN = 0.6180339887498949
_SEARCH_STEP_MIRED = 10.0
_SEARCH_ROUNDS = const(32)


def planckian_xy(kelvin: float) -> "tuple[float, float]":
    """Return the CIE 1931 chromaticity of a blackbody, by Kim et al.'s cubic fit, for 1667 K to 25000 K."""
    if not LOWEST_CCT_K <= kelvin <= HIGHEST_CCT_K:
        raise ValueError(f"the fit holds from {LOWEST_CCT_K} K to {HIGHEST_CCT_K} K, not {kelvin} K")
    inverse = 1000.0 / kelvin
    if kelvin <= 4000:
        x = -0.2661239 * inverse**3 - 0.2343589 * inverse**2 + 0.8776956 * inverse + 0.179910
    else:
        x = -3.0258469 * inverse**3 + 2.1070379 * inverse**2 + 0.2226347 * inverse + 0.240390
    if kelvin <= 2222:
        y = -1.1063814 * x**3 - 1.34811020 * x**2 + 2.18555832 * x - 0.20219683
    elif kelvin <= 4000:
        y = -0.9549476 * x**3 - 1.37418593 * x**2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x**3 - 5.87338670 * x**2 + 3.75112997 * x - 0.37001483
    return x, y


def _encode(channel: float) -> int:
    """Return an sRGB channel from 0 to 255 for a linear value from 0 to 1."""
    encoded = 12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055
    return min(255, max(0, round(encoded * 255)))


def xy_to_rgb(x: float, y: float) -> "tuple[int, int, int]":
    """Return the brightest sRGB colour with this chromaticity's hue: negatives clipped, the largest channel full."""
    if y <= 0:
        raise ValueError(f"y is above 0 for any light, not {y}")
    xyz = (x / y, 1.0, (1.0 - x - y) / y)
    linear = [max(0.0, sum(weight * value for weight, value in zip(row, xyz))) for row in _XYZ_TO_SRGB]
    brightest = max(linear)
    if brightest <= 0:
        raise ValueError(f"({x}, {y}) has no sRGB colour")
    return _encode(linear[0] / brightest), _encode(linear[1] / brightest), _encode(linear[2] / brightest)


def cct_colour(kelvin: float) -> "tuple[int, int, int]":
    """Return the colour of light at this colour temperature, as sRGB from 0 to 255, clamped to 1667 K to 25000 K."""
    return xy_to_rgb(*planckian_xy(min(HIGHEST_CCT_K, max(LOWEST_CCT_K, kelvin))))


def describe_cct(kelvin: float) -> str:
    """Return "warm", "neutral" or "cool", by EN 12464-1's colour appearance groups."""
    if kelvin < WARM_LIMIT_K:
        return "warm"
    if kelvin <= COOL_LIMIT_K:
        return "neutral"
    return "cool"


def format_cct(kelvin: float) -> str:
    """Return a colour temperature to the nearest 100 K, as the screens show it: "4200"."""
    return str(round(kelvin / 100) * 100)


def _uv(x: float, y: float) -> "tuple[float, float]":
    """Return CIE 1960 (u, v) for CIE 1931 (x, y)."""
    denominator = -2.0 * x + 12.0 * y + 3.0
    return 4.0 * x / denominator, 6.0 * y / denominator


def _distance_squared(u: float, v: float, mired: float) -> float:
    locus_u, locus_v = _uv(*planckian_xy(1e6 / mired))
    return (u - locus_u) ** 2 + (v - locus_v) ** 2


def cct_and_duv(x: float, y: float) -> "tuple[float | None, float]":
    """Return the correlated colour temperature in kelvin and Duv for a chromaticity.

    The temperature is that of the nearest point on the Planckian locus in CIE 1960 (u, v), and Duv the distance to it,
    positive above the locus, towards green, and negative below it, towards pink. The temperature is None when the
    nearest point is an end of the fit, 1667 K or 25000 K, because the light then lies beyond it.
    """
    u, v = _uv(x, y)
    lowest_mired, highest_mired = 1e6 / HIGHEST_CCT_K, 1e6 / LOWEST_CCT_K
    best_mired, best_distance = lowest_mired, _distance_squared(u, v, lowest_mired)
    mired = lowest_mired
    while mired < highest_mired:
        mired = min(highest_mired, mired + _SEARCH_STEP_MIRED)
        distance = _distance_squared(u, v, mired)
        if distance < best_distance:
            best_mired, best_distance = mired, distance
    low = max(lowest_mired, best_mired - _SEARCH_STEP_MIRED)
    high = min(highest_mired, best_mired + _SEARCH_STEP_MIRED)
    for _ in range(_SEARCH_ROUNDS):
        inner_low = high - _GOLDEN * (high - low)
        inner_high = low + _GOLDEN * (high - low)
        if _distance_squared(u, v, inner_low) <= _distance_squared(u, v, inner_high):
            high = inner_high
        else:
            low = inner_low
    best_mired = (low + high) / 2
    kelvin = 1e6 / best_mired
    locus_u, locus_v = _uv(*planckian_xy(kelvin))
    duv = ((u - locus_u) ** 2 + (v - locus_v) ** 2) ** 0.5
    if v < locus_v:
        duv = -duv
    at_an_end = best_mired - lowest_mired < 0.01 or highest_mired - best_mired < 0.01
    return (None if at_an_end else kelvin), duv


def chromaticity(irradiance: "dict[str, float]", matrix: "dict[str, dict[str, float]]") -> "tuple[float, float] | None":
    """Return CIE 1931 (x, y) from the bands' irradiance estimates and a matrix of weights for X, Y and Z.

    `matrix` maps "X", "Y" and "Z" to a weight for each band name. Returns None when X + Y + Z is not above 0.
    """
    tristimulus = [
        sum(weight * irradiance.get(channel_name, 0.0) for channel_name, weight in matrix[axis].items())
        for axis in ("X", "Y", "Z")
    ]
    total = sum(tristimulus)
    if total <= 0:
        return None
    return tristimulus[0] / total, tristimulus[1] / total


def visible_irradiance(irradiance: "dict[str, float] | None") -> "float | None":
    """Return the total of the visible bands' irradiance estimates in mW/m², or None for a saturated reading."""
    if irradiance is None:
        return None
    return sum(irradiance[channel_name] for channel_name in VISIBLE_CHANNELS)


def is_dark(irradiance: "dict[str, float] | None") -> bool:
    """Return True when the visible bands add up to less than DARK_LIMIT_MW_PER_M2. A saturated reading is not dark."""
    total = visible_irradiance(irradiance)
    return total is not None and total < DARK_LIMIT_MW_PER_M2


def blue_share(irradiance: "dict[str, float] | None") -> "float | None":
    """Return the blue bands' share of the visible bands, from 0 to 1.

    None for a saturated reading or when the visible bands add up to nothing.
    """
    total = visible_irradiance(irradiance)
    # `irradiance is None` repeats what `total is None` says, so that the type checker sees the dictionary below.
    if irradiance is None or total is None or total <= 0:
        return None
    return sum(irradiance[channel_name] for channel_name in BLUE_CHANNELS) / total


def spectral_density(irradiance: "dict[str, float]") -> "dict[str, float]":
    """Return each band's irradiance estimate over its width, in mW/m² per nm: a coarse spectrum.

    A wide band such as FY gathers more light than a narrow one under the same lamp, so the Light screen draws these
    values, which compare from band to band, and not the estimates themselves.
    """
    return {channel_name: irradiance[channel_name] / width for channel_name, _, width in BANDS}


def light_level(share: "float | None") -> "str | None":
    """Return the verdict level for a blue share: less blue is better. None when there is no share to judge."""
    if share is None:
        return None
    for level, limit in BLUE_SHARE_LIMITS:
        if share <= limit:
            return level
    return "foul"
