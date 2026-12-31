"""Convert ESPHome's AS7343 XYZ table from C++ to the JSON that `miasma.light_matrix` reads.

This tool is MIT, like the rest of Miasma, and holds none of ESPHome's numbers. What it writes is ESPHome's table, so it
goes to src/miasma/data/esphome/, which is GPL-3.0-only and says so in its own LICENSE and README.md. Miasma reads that
file as data while it runs. Never import it, compile it or copy its numbers into another file.

Run it on the computer from the repository root, with a checkout of https://github.com/esphome/esphome at the commit
below, kept outside this repository. `--check` compares the committed file with what the checkout gives:

    uv run --no-project python frontend/tools/convert_esphome_xyz.py <the checkout> [--check]
"""

import argparse
import ast
import hashlib
import re
from pathlib import Path

from matrix_files import write_or_check

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_PATH = REPOSITORY_ROOT / "src" / "miasma" / "data" / "esphome" / "as7343_xyz_esphome.json"
UPSTREAM_URL = "https://github.com/esphome/esphome"
UPSTREAM_COMMIT = "3d30395ffb46de5a2ce165acc3b7b11f419698e0"
TABLE_FILE = "esphome/components/as734x/as734x.cpp"
CORRECTION_FILE = "esphome/components/as734x/__init__.py"
# The two files at UPSTREAM_COMMIT. Another version may order or scale the tables differently.
UPSTREAM_SHA256 = {
    TABLE_FILE: "7f0b07565d6c705e57cadb5f96a385137ce47829953cc3e88a5ed49774b2a0a5",
    CORRECTION_FILE: "b55a9c58aca5408902f000b8a60e4c9380aced08cc44e9d77ab8c1772267db64",
}
# The rows of ESPHome's gain table, in order, written as `miasma.light_matrix` looks them up.
GAINS = ("0.5", "1", "2", "4", "8", "16", "32", "64", "128", "256", "512", "1024", "2048")
# Miasma's name for each of ESPHome's bands. Miasma does not read Clear.
MIASMA_BANDS = {
    "f1": "F1", "f2": "F2", "fz": "FZ", "f3": "F3", "f4": "F4", "fy": "FY", "f5": "F5", "fxl": "FXL", "f6": "F6",
    "f7": "F7", "f8": "F8", "nir": "NIR", "clear": None,
}  # fmt: skip
C_FLOAT = r"-?\d+(?:\.\d+)?(?:e-?\d+)?"


def read_upstream(checkout, file_name):
    """Return one upstream file's text, after checking that it is the pinned version."""
    content = (checkout / file_name).read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != UPSTREAM_SHA256[file_name]:
        raise ValueError(f"{file_name} is not the version at commit {UPSTREAM_COMMIT}: its SHA-256 is {digest}")
    return content.decode()


def array_body(source, name):
    """Return the text between the braces of a C array."""
    found = re.search(re.escape(name) + r"\[\] PROGMEM = \{(.*?)\n\};", source, re.DOTALL)
    if found is None:
        raise ValueError(f"{TABLE_FILE} has no {name}")
    return found.group(1)


def python_constant(source, name):
    """Return a literal that a Python module assigns to `name`."""
    for statement in ast.parse(source).body:
        if isinstance(statement, ast.Assign) and getattr(statement.targets[0], "id", None) == name:
            return ast.literal_eval(statement.value)
    raise ValueError(f"{CORRECTION_FILE} has no {name}")


def convert(checkout):
    """Return the matrix as `miasma.light_matrix` wants it."""
    table_source = read_upstream(checkout, TABLE_FILE)
    correction_source = read_upstream(checkout, CORRECTION_FILE)
    bands = python_constant(correction_source, "BANDS_43")
    if set(bands) != set(MIASMA_BANDS):
        raise ValueError(f"{CORRECTION_FILE} names the bands {bands}")
    read_by_miasma = [(index, MIASMA_BANDS[band]) for index, band in enumerate(bands) if MIASMA_BANDS[band]]

    # Each row ends in a comment that names its band. ESPHome puts FY before F5, so go by the name, not the position.
    row_pattern = rf"\{{({C_FLOAT})f?, ({C_FLOAT})f?, ({C_FLOAT})f?\}},\s*// (\w+)"
    rows = re.findall(row_pattern, array_body(table_source, "AS7343_TRISTIMULUS"))
    if [name.lower() for *_weights, name in rows] != list(bands):
        raise ValueError(f"AS7343_TRISTIMULUS has rows for {[row[3] for row in rows]}")
    tristimulus = {"X": {}, "Y": {}, "Z": {}}
    for index, band_name in read_by_miasma:
        weights = [float(text) for text in rows[index][:3]]
        if any(weights):
            for axis, weight in zip("XYZ", weights):
                tristimulus[axis][band_name] = weight

    without_comments = re.sub(r"//.*", "", array_body(table_source, "AS7343_GAIN_CORRECTION"))
    gain_factors = [float(text) for text in re.findall(C_FLOAT, without_comments)]
    if len(gain_factors) != len(GAINS) * len(bands):
        raise ValueError(f"AS7343_GAIN_CORRECTION holds {len(gain_factors)} numbers")
    channel_factors = python_constant(correction_source, "DEFAULT_CHANNEL_CORRECTION_43")
    if len(channel_factors) != len(bands):
        raise ValueError(f"DEFAULT_CHANNEL_CORRECTION_43 holds {len(channel_factors)} numbers")

    return {
        "schema": 1,
        "name": "esphome",
        "description": "CIE 1931 XYZ from the AS7343's basic counts, by ESPHome's table for ams OSRAM's golden device.",
        "licence": "GPL-3.0-only",
        "basis": "basic_counts",
        "tristimulus": tristimulus,
        "channel_correction": {band_name: channel_factors[index] for index, band_name in read_by_miasma},
        "gain_correction": {
            gain: {band_name: gain_factors[row * len(bands) + index] for index, band_name in read_by_miasma}
            for row, gain in enumerate(GAINS)
        },
        "provenance": {
            "source": "ESPHome's as734x component",
            "made_by": "frontend/tools/convert_esphome_xyz.py",
            "upstream_url": UPSTREAM_URL,
            "upstream_commit": UPSTREAM_COMMIT,
            "upstream_files": [TABLE_FILE, CORRECTION_FILE],
            "modification": "Converted from C++ and Python to JSON by frontend/tools/convert_esphome_xyz.py on the "
            "date in made_on, without the Clear band. The values are unchanged.",
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Convert ESPHome's AS7343 XYZ table to JSON.")
    parser.add_argument("checkout", type=Path, help=f"a checkout of {UPSTREAM_URL} at {UPSTREAM_COMMIT}")
    parser.add_argument("--check", action="store_true", help="compare with the committed file and write nothing")
    arguments = parser.parse_args()
    write_or_check(OUTPUT_PATH, convert(arguments.checkout), arguments.check)


if __name__ == "__main__":
    main()
