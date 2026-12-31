"""Read the AS7343's spectral responsivity curves from its datasheet, and write generated/as7343-band-curves.json.

Figure 11 of ams OSRAM's datasheet DS001046 v6-00 is a vector drawing with a point for every nanometre from 300 nm to
1100 nm, so the curves come out exactly as they were plotted, with no tracing by eye. The file keeps every fifth one,
which is the step of the CIE's own illuminant tables. Run it on the computer from the repository root:

    uv run --no-project --python 3.13 --with pdfplumber python frontend/tools/read_band_curves.py AS7343_DS001046_6-00.pdf

https://cdn.sparkfun.com/assets/e/f/3/6/c/AS7343_DS001046_6-00.pdf is a copy of the datasheet. The datasheet itself
stays out of the repository. Only a new revision of it calls for a new run.
"""

import json
import sys
from pathlib import Path

OUTPUT_PATH = Path(__file__).resolve().parent / "generated" / "as7343-band-curves.json"
FIGURE_PAGE_INDEX = 14
# The figure draws its curves in the order of its legend. VIS is the broadband photodiode that Miasma does not read.
CURVE_ORDER = ("F1", "F2", "FZ", "F3", "F4", "FY", "F5", "FXL", "F6", "F7", "F8", "VIS", "NIR")
# Each curve must peak within PEAK_TOLERANCE_NM of the datasheet's typical peak, so that a wrong order cannot pass.
TYPICAL_PEAKS_NM = {
    "F1": 405, "F2": 425, "FZ": 450, "F3": 475, "F4": 515, "F5": 550, "FY": 555, "FXL": 600, "F6": 640, "F7": 690,
    "F8": 745, "NIR": 855,
}  # fmt: skip
PEAK_TOLERANCE_NM = 6
FIRST_NM, LAST_NM, STEP_NM = 300, 1100, 5
# Two points of each axis, in the page's points: the left edge of the grid is 350 nm and its right edge 1000 nm, and
# the foot of the grid is a responsivity of 0 and its top 0.9.
LEFT_X, LEFT_NM, RIGHT_X, RIGHT_NM = 161.44, 350.0, 533.58, 1000.0
FOOT_Y, TOP_Y, TOP_RESPONSIVITY = 427.71, 238.13, 0.9


def read_curves(datasheet_path):
    """Return {band: responsivity at every STEP_NM} from the figure's thirteen curves."""
    import pdfplumber

    with pdfplumber.open(datasheet_path) as datasheet:
        page = datasheet.pages[FIGURE_PAGE_INDEX]
        point_count = LAST_NM - FIRST_NM + 1
        drawn = [curve["pts"] for curve in page.curves if len(curve["pts"]) == point_count]
    if len(drawn) != len(CURVE_ORDER):
        raise ValueError(f"page {FIGURE_PAGE_INDEX + 1} holds {len(drawn)} curves, not {len(CURVE_ORDER)}")
    curves = {}
    for band_name, points in zip(CURVE_ORDER, drawn):
        wavelengths = [LEFT_NM + (x - LEFT_X) / (RIGHT_X - LEFT_X) * (RIGHT_NM - LEFT_NM) for x, _y in points]
        if any(abs(wavelength - (FIRST_NM + index)) > 0.2 for index, wavelength in enumerate(wavelengths)):
            raise ValueError(f"{band_name}'s points are not one for each nanometre from {FIRST_NM} nm")
        responsivity = [max(0.0, (FOOT_Y - y) / (FOOT_Y - TOP_Y) * TOP_RESPONSIVITY) for _x, y in points]
        if band_name not in TYPICAL_PEAKS_NM:
            continue
        peak_nm = FIRST_NM + responsivity.index(max(responsivity))
        if abs(peak_nm - TYPICAL_PEAKS_NM[band_name]) > PEAK_TOLERANCE_NM:
            raise ValueError(f"{band_name} peaks at {peak_nm} nm, not near {TYPICAL_PEAKS_NM[band_name]} nm")
        curves[band_name] = [round(value, 4) for value in responsivity[::STEP_NM]]
    return curves


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: read_band_curves.py <the AS7343 datasheet, DS001046 v6-00, as a PDF>")
    curves = read_curves(sys.argv[1])
    lines = ",\n".join(f"    {json.dumps(name)}: {json.dumps(curves[name])}" for name in TYPICAL_PEAKS_NM)
    OUTPUT_PATH.write_text(
        "{\n"
        '  "source": "Figure 11 of the AS7343 datasheet, ams OSRAM DS001046 v6-00, by read_band_curves.py",\n'
        f'  "first_nm": {FIRST_NM},\n  "last_nm": {LAST_NM},\n  "step_nm": {STEP_NM},\n'
        f'  "responsivity": {{\n{lines}\n  }}\n}}\n'
    )
    print(f"{OUTPUT_PATH}: {len(curves)} bands")


if __name__ == "__main__":
    main()
