"""The matrix that turns the AS7343's bands into CIE 1931 XYZ, which a colour temperature needs, read from JSON files.

`choose_matrix()` tries MATRIX_FILES in order in the data folder, `src/miasma/data/`, and takes the first that is
present and valid:

1. `as7343_xyz_calibrated.json`, for this sensor measured against known light. Nothing writes it yet.
2. `esphome/as7343_xyz_esphome.json`, ESPHome's table. That folder is GPL-3.0-only, so this module only ever reads the
   file as data, and Miasma works without it.
3. `as7343_xyz_fitted.json`, Miasma's own, fitted to the datasheet's curves by frontend/tools/fit_xyz_matrix.py.

A file that is present and not valid is reported beside the choice, so that a fault in a preferred file never turns
quietly into the fallback. The application loads the matrix once, at start-up, with `load_light_matrix()`, and
`miasma.conditions` applies it to each reading. docs/AS7343.md describes the format.
"""

import errno
import json
import math

from micropython import const

from miasma.console import log
from miasma.light import BANDS, COLOURED_LIGHT_DUV, cct_and_duv, cct_colour, xy_to_rgb

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.sensors.as7343 import As7343Reading

# Beside this module, so that it is /miasma/data on the Presto and /remote/miasma/data under `just run`.
DATA_FOLDER = __file__.rsplit("/", 1)[0] + "/data"

SCHEMA = const(1)
AXES = ("X", "Y", "Z")
# The fields of an As7343Reading that a matrix's weights may apply to.
BASES = ("basic_counts", "irradiance_mw_per_m2")
MATRIX_FILES = (
    "as7343_xyz_calibrated.json",
    "esphome/as7343_xyz_esphome.json",
    "as7343_xyz_fitted.json",
)
_BAND_NAMES = tuple(name for name, _peak, _width in BANDS)


class LightMatrixError(ValueError):
    """A matrix file that is present and not valid. The message names the field."""


def _check_band_numbers(field: str, numbers: object):
    """Raise LightMatrixError unless `numbers` maps the AS7343's band names to numbers."""
    if not isinstance(numbers, dict):
        raise LightMatrixError(f"{field} is not an object")
    for band_name, number in numbers.items():
        if band_name not in _BAND_NAMES:
            raise LightMatrixError(f"{field} names an unknown band, {band_name}")
        # A bool is an int, so it needs a test of its own, and json reads 1e999 as infinity.
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
            raise LightMatrixError(f"{field}.{band_name} is not a finite number")


def load_matrix(path: str) -> dict:
    """Read and check one matrix file. Raises LightMatrixError when it is not valid, and OSError when it cannot be
    read."""
    # Reading as text raises UnicodeError, a ValueError, for bytes that are not UTF-8.
    try:
        with open(path) as matrix_file:
            matrix = json.loads(matrix_file.read())
    except ValueError as error:
        raise LightMatrixError(f"not JSON: {type(error).__name__}: {error}") from None
    if not isinstance(matrix, dict):
        raise LightMatrixError("not a JSON object")
    if matrix.get("schema") != SCHEMA:
        raise LightMatrixError(f"schema is {matrix.get('schema')}, not {SCHEMA}")
    if not isinstance(matrix.get("name"), str):
        raise LightMatrixError("name is not text")
    if matrix.get("basis") not in BASES:
        raise LightMatrixError(f"basis is {matrix.get('basis')}, not one of {', '.join(BASES)}")
    if not isinstance(matrix.get("provenance"), dict):
        raise LightMatrixError("provenance is not an object")
    tristimulus = matrix.get("tristimulus")
    if not isinstance(tristimulus, dict):
        raise LightMatrixError("tristimulus is not an object")
    for axis in AXES:
        _check_band_numbers(f"tristimulus.{axis}", tristimulus.get(axis))
    for field in ("channel_correction", "dark_current"):
        if field in matrix:
            _check_band_numbers(field, matrix[field])
    if "gain_correction" in matrix:
        gain_correction = matrix["gain_correction"]
        if not isinstance(gain_correction, dict):
            raise LightMatrixError("gain_correction is not an object")
        for gain_text, corrections in gain_correction.items():
            _check_band_numbers(f"gain_correction.{gain_text}", corrections)
    return matrix


def choose_matrix(directory: str) -> "tuple[dict | None, list[str]]":
    """The first valid matrix of MATRIX_FILES in `directory`, or None, and a line for each file passed over that is
    present and cannot be used. A file that is absent is no problem."""
    problems: "list[str]" = []
    for file_name in MATRIX_FILES:
        try:
            return load_matrix(f"{directory}/{file_name}"), problems
        except LightMatrixError as error:
            problems.append(f"{file_name}: {error}")
        except OSError as error:
            if error.errno != errno.ENOENT:
                problems.append(f"{file_name}: {type(error).__name__}: {error}")
    return None, problems


def load_light_matrix(
    directory: str = DATA_FOLDER, report: "Callable[[str], object]" = log
) -> "tuple[dict | None, list[str]]":
    """`choose_matrix()`, with a line to `report` for each file passed over and one for the choice."""
    matrix, problems = choose_matrix(directory)
    for problem in problems:
        report(f"light: skipped {problem}")
    if matrix is None:
        report("light: no matrix, so no colour temperature")
    else:
        report(f"light: colour temperature by the {matrix['name']} matrix")
    return matrix, problems


def _gain_text(gain: float) -> str:
    """A gain as the files write it: `256`, and `0.5`."""
    return str(int(gain)) if gain == int(gain) else str(gain)


def tristimulus_from_reading(reading: "As7343Reading", matrix: dict) -> "tuple[float, float, float] | None":
    """CIE 1931 (X, Y, Z) for a reading, on the matrix's own scale. None when the reading is saturated, lacks a band
    that the matrix weighs, or used a gain that the matrix's corrections leave out."""
    levels = reading.basic_counts if matrix["basis"] == "basic_counts" else reading.irradiance_mw_per_m2
    if levels is None:
        return None
    gain_correction = {}
    if "gain_correction" in matrix:
        gain_correction = matrix["gain_correction"].get(_gain_text(reading.gain))
        if gain_correction is None:
            return None
    channel_correction = matrix.get("channel_correction", {})
    dark_current = matrix.get("dark_current", {})
    totals = []
    for axis in AXES:
        total = 0.0
        for band_name, weight in matrix["tristimulus"][axis].items():
            if band_name not in levels:
                return None
            level = max(0.0, levels[band_name] - dark_current.get(band_name, 0.0))
            level *= gain_correction.get(band_name, 1.0) * channel_correction.get(band_name, 1.0)
            total += weight * level
        totals.append(total)
    return totals[0], totals[1], totals[2]


def chromaticity_from_reading(reading: "As7343Reading", matrix: dict) -> "tuple[float, float] | None":
    """CIE 1931 (x, y) for a reading, or None when it has no XYZ or none of the three is above 0. No real light has an
    X, Y or Z under 0, but weights under 0 can put a strongly coloured one there, such as a violet lamp's Y, so those
    count as 0. Then x and y are never negative, which `cct_and_duv()` and `xy_to_rgb()` need."""
    tristimulus = tristimulus_from_reading(reading, matrix)
    # Weights near a float's limit overflow to infinity or to no number at all, and nothing past here takes either.
    if tristimulus is None or not all(math.isfinite(value) for value in tristimulus):
        return None
    x_level, y_level, z_level = (max(0.0, value) for value in tristimulus)
    total = x_level + y_level + z_level
    if total <= 0 or not math.isfinite(total):
        return None
    return x_level / total, y_level / total


class LightColour:
    """The colour of a reading's light. `kelvin` is its correlated colour temperature, or None for a light too far from
    white to have one. `duv` is how far it lies from the blackbody line, above 0 towards green and below 0 towards pink.
    `rgb` is the colour to draw: that of the temperature, or the light's own when it has none."""

    def __init__(self, kelvin: "float | None", duv: float, rgb: "tuple[int, int, int]"):
        self.kelvin = kelvin
        self.duv = duv
        self.rgb = rgb


def light_colour(reading: "As7343Reading", matrix: "dict | None") -> "LightColour | None":
    """The colour of a reading's light, or None without a matrix or a chromaticity."""
    chromaticity = None if matrix is None else chromaticity_from_reading(reading, matrix)
    if chromaticity is None:
        return None
    kelvin, duv = cct_and_duv(*chromaticity)
    if kelvin is None or abs(duv) > COLOURED_LIGHT_DUV:
        return LightColour(None, duv, xy_to_rgb(*chromaticity))
    return LightColour(kelvin, duv, cct_colour(kelvin))
