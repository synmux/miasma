"""Fit Miasma's own matrix from the AS7343's bands to CIE 1931 XYZ, and write a report on how good it is.

Run it on the computer from the repository root. `--check` compares the committed matrix with what the fit gives:

    uv run --frozen python frontend/tools/fit_xyz_matrix.py [--check]

It writes src/miasma/data/as7343_xyz_fitted.json, which the Presto reads, and generated/xyz-fit-report.md. The lights and
the model of the sensor are in light_model.py, and use only the datasheet's figures and the CIE's tables. The report also
puts ESPHome's table through the model, for comparison. Nothing from ESPHome's table reaches the fit.

The fit is ridge least squares, as ams OSRAM's application note AN001052 describes it, with each band's penalty in
proportion to the light it gathers: K = T·Sᵀ·(S·Sᵀ + σ²·diag(S·Sᵀ))⁻¹, where S holds the bands' counts for each light and T
the light's XYZ. That is also the K with the smallest expected error when each band's sensitivity is off by a random
fraction with a standard deviation of σ, so the penalty stands for the spread between parts.
"""

import argparse
import types

import numpy
from device_modules import import_device_module
from light_model import (
    BAND_NAMES,
    DATA_DIRECTORY,
    LED_WIDTH_NM,
    OBSERVER,
    REPOSITORY_ROOT,
    RESPONSE,
    chromaticity_uv,
    illuminant,
    lights,
    planckian,
    temperature_and_duv,
)
from matrix_files import write_or_check

MATRIX_PATH = DATA_DIRECTORY / "as7343_xyz_fitted.json"
REPORT_PATH = REPOSITORY_ROOT / "frontend" / "tools" / "generated" / "xyz-fit-report.md"
VISIBLE_COUNT = BAND_NAMES.index("NIR")
CANDIDATE_SIGMAS = (0.0, 0.005, 0.01, 0.015, 0.02, 0.03, 0.04, 0.06, 0.1)
# See "How strong the penalty is" in the report.
SIGMA = 0.02
# The datasheet's limits are about 25% either side of typical. Read as three standard deviations, that is 8%.
PART_SPREAD = 0.08
LAMP_FAMILIES = ("FL", "FL3", "LED")
RANDOM_SEED = 20261231
SIGNIFICANT_DIGITS = 5


class TrainingSet:
    """The training lights: the family of each, its XYZ with Y = 1, and what each band counts under it."""

    def __init__(self):
        spectra, families, names = [], [], []
        for family, members in lights().items():
            for name, spectrum in members.items():
                spectra.append(spectrum / (OBSERVER[1] @ spectrum))
                families.append(family)
                names.append(name)
        columns = numpy.array(spectra).T
        self.families = numpy.array(families)
        self.names = names
        self.targets = OBSERVER @ columns
        self.counts = RESPONSE @ columns


def fit(counts, targets, sigma):
    """Return the 3-row matrix from the bands' counts to XYZ."""
    gram = counts @ counts.T
    return targets @ counts.T @ numpy.linalg.inv(gram + sigma**2 * numpy.diag(numpy.diag(gram)))


def colour_error(estimated, true):
    """The distance between two sets of XYZ in CIE 1976 u'v', where about 0.004 is just visible side by side."""
    return numpy.linalg.norm(chromaticity_uv(estimated) - chromaticity_uv(true), axis=0)


def root_mean_square(values):
    return float(numpy.sqrt(numpy.mean(numpy.square(values))))


def left_out_error(training, sigma, band_count):
    """The error on each family from a fit that never saw it, with every family counting the same."""
    counts = training.counts[:band_count]
    errors = []
    for family in dict.fromkeys(training.families):
        left_out = training.families == family
        matrix = fit(counts[:, ~left_out], training.targets[:, ~left_out], sigma)
        errors.append(root_mean_square(colour_error(matrix @ counts[:, left_out], training.targets[:, left_out])))
    return root_mean_square(errors)


def spread_error(training, matrix, spread, draw_count=400):
    """How far the matrix's answer moves when each band's sensitivity is off by a random fraction."""
    counts = training.counts[: matrix.shape[1]]
    generator = numpy.random.default_rng(RANDOM_SEED)
    settled = matrix @ counts
    return root_mean_square(
        [
            root_mean_square(colour_error(matrix @ (counts * factors[:, None]), settled))
            for factors in 1 + spread * generator.standard_normal((draw_count, counts.shape[0]))
        ]
    )


def table(headings, rows):
    """A Markdown table."""
    lines = ["| " + " | ".join(headings) + " |", "| " + " | ".join("---" for _ in headings) + " |"]
    lines.extend("| " + " | ".join(str(cell) for cell in row) + " |" for row in rows)
    return "\n".join(lines)


def penalty_table(training):
    rows = []
    lamps = numpy.isin(training.families, LAMP_FAMILIES)
    counts = training.counts[:VISIBLE_COUNT]
    for sigma in CANDIDATE_SIGMAS:
        matrix = fit(counts, training.targets, sigma)
        left_out = left_out_error(training, sigma, VISIBLE_COUNT)
        spread = spread_error(training, matrix, PART_SPREAD)
        lamp_errors = colour_error(matrix @ counts, training.targets)[lamps]
        rows.append(
            (
                f"**{sigma}**" if sigma == SIGMA else sigma,
                f"{left_out:.4f}",
                f"{spread:.4f}",
                f"{numpy.hypot(left_out, spread):.4f}",
                f"{numpy.median(lamp_errors):.4f}",
                f"{lamp_errors.max():.4f}",
            )
        )
    headings = ("σ", "Family left out", "Parts 8% apart", "Both", "Lamps, median", "Lamps, worst")
    return table(headings, rows)


def family_table(training, matrix):
    rows = []
    estimated = matrix @ training.counts[: matrix.shape[1]]
    errors = colour_error(estimated, training.targets)
    for family in dict.fromkeys(training.families):
        members = numpy.flatnonzero(training.families == family)
        kelvin_errors, duv_errors = [], []
        for index in members:
            true_kelvin, true_duv = temperature_and_duv(training.targets[:, index])
            kelvin, duv = temperature_and_duv(estimated[:, index])
            kelvin_errors.append(abs(kelvin / true_kelvin - 1) * 100)
            duv_errors.append(abs(duv - true_duv))
        worst = members[errors[members].argmax()]
        rows.append(
            (
                family,
                len(members),
                f"{numpy.median(errors[members]):.4f}",
                f"{errors[members].max():.4f} ({training.names[worst]})",
                f"{max(kelvin_errors):.1f}%",
                f"{max(duv_errors):.4f}",
            )
        )
    return table(("Family", "Lights", "Median Δu'v'", "Worst Δu'v'", "Worst ΔCCT", "Worst ΔDuv"), rows)


def part_table(matrix):
    """What a random part shows for three plain lights, as the middle and 95th percentile of its error."""
    generator = numpy.random.default_rng(RANDOM_SEED)
    rows = []
    for spread in (0.05, 0.1, 0.2):
        factors = 1 + spread * generator.standard_normal((2000, matrix.shape[1]))
        for kelvin in (2700, 4000, 6500):
            spectrum = planckian(kelvin)
            counts = RESPONSE[: matrix.shape[1]] @ spectrum
            settled_kelvin, _ = temperature_and_duv(matrix @ counts)
            estimated = matrix @ (factors * counts).T
            kelvins = numpy.array([device_temperature(column / column.sum()) for column in estimated.T])
            colours = colour_error(estimated, (matrix @ counts)[:, None])
            errors = numpy.abs(kelvins - settled_kelvin)
            rows.append(
                (
                    f"{spread:.0%}",
                    f"{kelvin} K",
                    f"{numpy.nanmedian(errors):.0f} K",
                    f"{numpy.nanpercentile(errors, 95):.0f} K",
                    f"{numpy.median(colours):.4f}",
                    f"{numpy.percentile(colours, 95):.4f}",
                )
            )
    headings = ("Spread", "Light", "ΔCCT, median", "ΔCCT, 95%", "Δu'v', median", "Δu'v', 95%")
    return table(headings, rows)


def device_temperature(chromaticity):
    """The colour temperature that the Presto's own code gives, or NaN when it gives none."""
    kelvin, _duv = import_device_module("miasma.light").cct_and_duv(float(chromaticity[0]), float(chromaticity[1]))
    return float("nan") if kelvin is None else kelvin


def comparison_table():
    """What the Presto's own code makes of the same modelled readings with each committed matrix file."""
    light = import_device_module("miasma.light")
    light_matrix = import_device_module("miasma.light_matrix")
    matrices = [light_matrix.load_matrix(str(MATRIX_PATH))]
    esphome_path = DATA_DIRECTORY / "esphome" / "as7343_xyz_esphome.json"
    if esphome_path.exists():
        matrices.append(light_matrix.load_matrix(str(esphome_path)))
    names = ("A", "D65", "FL2", "FL11", "LED-B1", "LED-B2", "LED-B3", "LED-B4", "LED-B5")
    trial_lights = {f"Planckian {kelvin} K": planckian(kelvin) for kelvin in (2000, 2700, 3000, 4000, 5000, 6500)}
    trial_lights.update({name: illuminant(name) for name in names})
    rows = []
    for name, spectrum in trial_lights.items():
        true_kelvin, true_duv = temperature_and_duv(OBSERVER @ spectrum)
        row = [name, f"{true_kelvin:.0f} K", f"{true_duv:+.4f}"]
        basic_counts = {band: float(count) for band, count in zip(BAND_NAMES, RESPONSE @ spectrum)}
        reading = types.SimpleNamespace(basic_counts=basic_counts, irradiance_mw_per_m2=None, gain=256.0)
        for matrix in matrices:
            chromaticity = light_matrix.chromaticity_from_reading(reading, matrix)
            kelvin, duv = light.cct_and_duv(*chromaticity)
            row.extend(("none" if kelvin is None else f"{kelvin:.0f} K", f"{duv:+.4f}"))
        rows.append(row)
    headings = ["Light", "True CCT", "True Duv"]
    for matrix in matrices:
        headings.extend((f"`{matrix['name']}` CCT", f"`{matrix['name']}` Duv"))
    return table(headings, rows)


def infrared_sentence(training):
    """One experiment: the same fit with the NIR band as well."""
    without = left_out_error(training, SIGMA, VISIBLE_COUNT)
    including = left_out_error(training, SIGMA, VISIBLE_COUNT + 1)
    return (
        f"With the NIR band in the fit as well, the error on a family left out goes from {without:.4f} to {including:.4f}. "
        "The infrared band sees nothing that XYZ counts, so it stays out of the matrix."
    )


def rounded(value):
    return float(f"{value:.{SIGNIFICANT_DIGITS}g}")


def as_file(matrix):
    """The matrix in the format of `miasma.light_matrix`, with its largest weight scaled to 1."""
    scaled = matrix / numpy.abs(matrix).max()
    return {
        "schema": 1,
        "name": "fitted",
        "description": "CIE 1931 XYZ from the AS7343's basic counts, fitted to the datasheet's responsivity curves.",
        "licence": "MIT",
        "basis": "basic_counts",
        "tristimulus": {
            axis: {band_name: rounded(weight) for band_name, weight in zip(BAND_NAMES, weights)}
            for axis, weights in zip("XYZ", scaled)
        },
        "provenance": {
            "source": "The AS7343 datasheet, ams OSRAM DS001046 v6-00, Figures 8 and 11",
            "made_by": "frontend/tools/fit_xyz_matrix.py",
            "training_set": "Planckian 1700-10000 K, CIE D series 4000-25000 K, and CIE FL, FL3, HP and LED lamps",
            "ridge_sigma": SIGMA,
        },
    }


def report(training, matrix):
    return f"""# How well Miasma's fitted matrix does

`frontend/tools/fit_xyz_matrix.py` wrote this file. Run it again instead of editing here.

`src/miasma/data/as7343_xyz_fitted.json` turns the AS7343's basic counts into CIE 1931 XYZ, from which Miasma works out the colour temperature. Every number below comes from a model of the sensor, not from a sensor. They say how good the arithmetic is, and nobody has checked either matrix against a light of known colour.

## The model

Each band's count is the light's spectrum times the band's curve from Figure 11 of the datasheet, times the band's sensitivity. The curves are plotted on scales of their own, so the sensitivity comes from Figure 8, which gives each band's typical count under two LEDs. Three things weaken it:

- The datasheet does not give the LEDs' width, and the model takes {LED_WIDTH_NM:.0f} nm. The narrow bands depend on it most.
- A real part's bands differ from the typical ones by up to about 25%. "How much the part matters" shows what that does.
- Nothing stands for the cover over the sensor, or for light that arrives at an angle.

## How strong the penalty is

σ sets the penalty on large weights. A small one fits the training lights closely and amplifies the difference between parts, and a large one does the opposite. "Family left out" is the error in u'v' on a kind of light that the fit never saw, and "Parts 8% apart" is how far the answer moves when each band is off by a random 8%, which reads the datasheet's 25% as three standard deviations. "Lamps" are the CIE's fluorescent and LED lamps, in the final fit.

{penalty_table(training)}

"Both" is flat from 0.02 to 0.06. {SIGMA} is the largest of these that also keeps the median lamp within 0.003, the target the plan set.

## Each kind of light

{family_table(training, matrix)}

HP lamps are high-pressure discharge lamps, for streets and halls. The fit is not held to them.

## How much the part matters

Each band is off by a random fraction with the given standard deviation, 2000 times. The errors are from what a typical part would show.

{part_table(matrix)}

A calibration against known light would take most of this away, and nothing else will.

## Beside ESPHome's table

The same modelled readings, through both files and the code that runs on the Presto.

{comparison_table()}

Do not read this as a ranking. The fitted matrix was made with the model that it is tested on here, so it has to come out close. ESPHome's table was made for ams OSRAM's golden device, a real sensor, so the gap may be the model's fault. Both put warm light warm and daylight cool, with every white light near a Duv of 0, so neither has its bands or its signs mixed up. They disagree about how warm by roughly a fifth, and only a lamp of known colour temperature can settle it.

## The infrared band

{infrared_sentence(training)}
"""


def main():
    parser = argparse.ArgumentParser(description="Fit Miasma's own AS7343 XYZ matrix.")
    parser.add_argument("--check", action="store_true", help="compare with the committed matrix and write nothing")
    arguments = parser.parse_args()
    training = TrainingSet()
    matrix = fit(training.counts[:VISIBLE_COUNT], training.targets, SIGMA)
    write_or_check(MATRIX_PATH, as_file(matrix), arguments.check)
    if not arguments.check:
        REPORT_PATH.write_text(report(training, matrix))
        print(f"{REPORT_PATH}: written")


if __name__ == "__main__":
    main()
