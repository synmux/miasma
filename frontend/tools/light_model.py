"""A model of what the AS7343 counts under any light, and the lights to try on it, for the tools beside this file.

The model multiplies a light's spectrum by each band's responsivity curve, from the datasheet's Figure 11, and by that
band's sensitivity. The figure's curves are each on a scale of their own, so the sensitivities come from the datasheet's
Figure 8, which counts each band under two LEDs. An LED's width is not in the datasheet, and LED_WIDTH_NM is a guess.

The result is on the scale of `As7343Reading.basic_counts`, up to one factor shared by every band, which cancels in a
chromaticity. No part number, lens or enclosure is in the model, and the datasheet allows a part's sensitivity to be
about a quarter above or below the typical one.
"""

import ast
import json
import warnings
from pathlib import Path

import numpy

with warnings.catch_warnings():
    # colour-science warns that SciPy and Matplotlib are missing. Nothing here needs them.
    warnings.simplefilter("ignore")
    import colour

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CURVES_PATH = REPOSITORY_ROOT / "frontend" / "tools" / "generated" / "as7343-band-curves.json"
WRAPPER_PATH = REPOSITORY_ROOT / "src" / "miasma" / "sensors" / "as7343.py"
DATA_DIRECTORY = REPOSITORY_ROOT / "src" / "miasma" / "data"

# The two LEDs, by peak wavelength in nm, that lit each band for the counts in Figure 8.
RESPONSIVITY_LEDS_NM = {
    "F1": (396, 408), "F2": (408, 448), "FZ": (428, 480), "F3": (448, 500), "F4": (500, 534), "F5": (531, 594),
    "FY": (534, 593), "FXL": (593, 628), "F6": (618, 665), "F7": (685, 715), "F8": (715, 766), "NIR": (849, 903),
}  # fmt: skip
LED_WIDTH_NM = 20.0
# Bands in the order of the arrays below. The last, NIR, sees no visible light.
BAND_NAMES = tuple(RESPONSIVITY_LEDS_NM)

_curves_file = json.loads(CURVES_PATH.read_text())
WAVELENGTHS_NM = numpy.arange(_curves_file["first_nm"], _curves_file["last_nm"] + 1, _curves_file["step_nm"])
_CURVES = {band_name: numpy.array(_curves_file["responsivity"][band_name]) for band_name in BAND_NAMES}


def typical_counts():
    """The wrapper's TYPICAL_RESPONSIVITY_COUNTS, Figure 8's counts, read without importing the wrapper."""
    for statement in ast.parse(WRAPPER_PATH.read_text()).body:
        if (
            isinstance(statement, ast.Assign)
            and getattr(statement.targets[0], "id", "") == "TYPICAL_RESPONSIVITY_COUNTS"
        ):
            return ast.literal_eval(statement.value)
    raise ValueError(f"{WRAPPER_PATH} has no TYPICAL_RESPONSIVITY_COUNTS")


def _led(peak_nm):
    spectrum = numpy.exp(-4 * numpy.log(2) * ((WAVELENGTHS_NM - peak_nm) / LED_WIDTH_NM) ** 2)
    return spectrum / spectrum.sum()


def band_sensitivities():
    """Figure 8's counts for each band over what its Figure 11 curve gives under the same two LEDs."""
    counts = typical_counts()
    return {
        band_name: counts[band_name] / sum((_CURVES[band_name] * _led(peak_nm)).sum() for peak_nm in led_peaks_nm)
        for band_name, led_peaks_nm in RESPONSIVITY_LEDS_NM.items()
    }


_sensitivities = band_sensitivities()
# One row a band: its response at each wavelength.
RESPONSE = numpy.array([_CURVES[band_name] * _sensitivities[band_name] for band_name in BAND_NAMES])

_observer = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"]
# One row for each of X, Y and Z.
OBSERVER = numpy.array(
    [numpy.interp(WAVELENGTHS_NM, _observer.wavelengths, column, left=0, right=0) for column in _observer.values.T]
)


def planckian(kelvin):
    """A blackbody's spectrum."""
    metres = WAVELENGTHS_NM * 1e-9
    return 1.0 / (metres**5 * (numpy.exp(1.4388e-2 / (metres * kelvin)) - 1.0)) * 1e-30


def _resampled(distribution):
    return numpy.interp(WAVELENGTHS_NM, distribution.wavelengths, distribution.values, left=0, right=0)


def daylight(kelvin):
    """A CIE daylight's spectrum, for 4000 K to 25000 K."""
    return _resampled(colour.sd_CIE_illuminant_D_series(colour.temperature.CCT_to_xy_CIE_D(kelvin)))


def illuminant(name):
    """One of the CIE's tabulated illuminants, by colour-science's name for it."""
    return _resampled(colour.SDS_ILLUMINANTS[name])


def lights():
    """The training lights, as {family: {name: spectrum}}: blackbodies, daylight, and the CIE's lamps."""
    names = list(colour.SDS_ILLUMINANTS.keys())
    return {
        "Planckian": {f"{kelvin} K": planckian(kelvin) for kelvin in range(1700, 10001, 100)},
        "Daylight": {f"{kelvin} K": daylight(kelvin) for kelvin in range(4000, 25001, 500)},
        "FL": {name: illuminant(name) for name in names if name.startswith("FL") and not name.startswith("FL3.")},
        "FL3": {name: illuminant(name) for name in names if name.startswith("FL3.")},
        "HP": {name: illuminant(name) for name in names if name.startswith("HP")},
        "LED": {name: illuminant(name) for name in names if name.startswith("LED")},
    }


def chromaticity_uv(tristimulus):
    """CIE 1976 (u', v') for an array whose first axis is X, Y, Z."""
    x_value, y_value, z_value = tristimulus
    denominator = x_value + 15 * y_value + 3 * z_value
    return numpy.array([4 * x_value / denominator, 9 * y_value / denominator])


def temperature_and_duv(tristimulus):
    """Correlated colour temperature and Duv by Ohno's 2013 method, from colour-science."""
    chromaticity = tristimulus[:2] / tristimulus.sum()
    kelvin, duv = colour.temperature.uv_to_CCT_Ohno2013(colour.xy_to_UCS_uv(chromaticity))
    return float(kelvin), float(duv)
