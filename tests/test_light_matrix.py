"""Tests for miasma.light_matrix: loading a matrix, choosing among the candidate files, and turning a reading into a
chromaticity.

Every weight here is made up, never ESPHome's or anyone else's: the esphome/ fixture is shaped like the real file but
holds numbers that mean nothing outside this test.
"""

import json
import os

from assertions import close_to, expect_error
from sample_light import ONE_BAND_EACH, reading_at, reading_of_colour, saturated_reading
from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.light import cct_and_duv
from miasma.light_matrix import (
    DATA_FOLDER,
    LightMatrixError,
    choose_matrix,
    chromaticity_from_reading,
    light_colour,
    load_light_matrix,
    load_matrix,
    tristimulus_from_reading,
)
from miasma.sensors.as7343 import As7343Reading


def fitted_matrix():
    return {
        "schema": 1,
        "name": "fitted",
        "description": "made up",
        "licence": "MIT",
        "basis": "irradiance_mw_per_m2",
        "tristimulus": {
            "X": {"FXL": 2.0, "FY": 1.0},
            "Y": {"F5": 3.0, "FY": 1.0},
            "Z": {"FZ": 4.0, "F1": 1.0},
        },
        "provenance": {"source": "test", "made_by": "test", "made_on": "2026-12-31"},
    }


def esphome_shaped_matrix():
    return {
        "schema": 1,
        "name": "esphome",
        "description": "made up",
        "licence": "GPL-3.0-only",
        "basis": "basic_counts",
        "channel_correction": {"FZ": 1.1},
        "gain_correction": {"256": {"FZ": 1.05}, "0.5": {"FZ": 2.0}},
        "tristimulus": {
            "X": {"FXL": 2.0},
            "Y": {"F5": 3.0},
            "Z": {"FZ": 4.0},
        },
        "provenance": {
            "source": "test",
            "made_by": "test",
            "made_on": "2026-12-31",
            "upstream_url": "u",
            "upstream_commit": "c",
            "upstream_files": ["f"],
            "modification": "m",
        },
    }


def calibrated_matrix():
    return {
        "schema": 1,
        "name": "calibrated",
        "description": "made up",
        "licence": "MIT",
        "basis": "irradiance_mw_per_m2",
        "tristimulus": {"X": {"FXL": 9.0}, "Y": {"FY": 9.0}, "Z": {"FZ": 9.0}},
        "provenance": {"source": "test", "made_by": "test", "made_on": "2026-12-31"},
    }


def reading_with(irradiance=None, basic=None, gain=256.0, saturated=False):
    return As7343Reading({}, basic, irradiance, saturated, gain, 50.04)


def matrix_folder(name, fitted=None, esphome=None, calibrated=None):
    folder = empty_scratch_folder(name)
    if esphome is not None:
        os.mkdir(folder + "/esphome")
        write_text(folder + "/esphome/as7343_xyz_esphome.json", json.dumps(esphome))
    if fitted is not None:
        write_text(folder + "/as7343_xyz_fitted.json", json.dumps(fitted))
    if calibrated is not None:
        write_text(folder + "/as7343_xyz_calibrated.json", json.dumps(calibrated))
    return folder


def expect_matrix_error(matrix, *words):
    """Loading `matrix` must fail with an error that names each of `words`."""
    path = matrix_folder("light_matrix_invalid", fitted=matrix) + "/as7343_xyz_fitted.json"
    message = str(expect_error(LightMatrixError, lambda: load_matrix(path)))
    for word in words:
        assert word in message, message


def test_loads_a_valid_file():
    folder = matrix_folder("light_matrix_valid", fitted=fitted_matrix())
    matrix = load_matrix(folder + "/as7343_xyz_fitted.json")
    assert matrix["name"] == "fitted"


def test_an_invalid_file_is_an_error_that_names_the_field():
    for field, value, word in (
        ("schema", 2, "schema"),
        ("name", None, "name"),
        ("basis", "raw_counts", "raw_counts"),
        ("provenance", None, "provenance"),
        ("tristimulus", [], "tristimulus"),
        ("channel_correction", {"F9": 1.0}, "F9"),
        ("channel_correction", 1.1, "channel_correction"),
        ("dark_current", {"F1": "low"}, "dark_current.F1"),
        ("gain_correction", [], "gain_correction"),
        ("gain_correction", {"256": {"F9": 1.0}}, "gain_correction.256"),
    ):
        matrix = fitted_matrix()
        matrix[field] = value
        expect_matrix_error(matrix, word)


def test_every_axis_must_weigh_known_bands_with_numbers():
    missing_axis = fitted_matrix()
    del missing_axis["tristimulus"]["Z"]
    expect_matrix_error(missing_axis, "tristimulus.Z")
    for band_name, weight, word in (
        ("Clear", 1.0, "Clear"),
        ("FXL", "high", "FXL"),
        ("FXL", True, "FXL"),
    ):
        matrix = fitted_matrix()
        matrix["tristimulus"]["X"][band_name] = weight
        expect_matrix_error(matrix, word)


def test_a_weight_too_large_for_a_float_is_an_error():
    folder = empty_scratch_folder("light_matrix_infinite")
    text = json.dumps(fitted_matrix())
    assert "2.0" in text
    for weight in ("1e999", "1" + "0" * 400):
        write_text(folder + "/as7343_xyz_fitted.json", text.replace("2.0", weight))
        message = str(expect_error(LightMatrixError, lambda: load_matrix(folder + "/as7343_xyz_fitted.json")))
        assert "tristimulus.X.FXL" in message, message


def test_a_file_that_is_not_a_json_object_is_an_error():
    folder = empty_scratch_folder("light_matrix_not_json")
    for text in ("", "{", "[1, 2]"):
        write_text(folder + "/as7343_xyz_fitted.json", text)
        expect_error(LightMatrixError, lambda: load_matrix(folder + "/as7343_xyz_fitted.json"))


def test_a_missing_file_raises_os_error():
    folder = empty_scratch_folder("light_matrix_missing")
    expect_error(OSError, lambda: load_matrix(folder + "/as7343_xyz_fitted.json"))


def test_precedence_calibrated_then_esphome_then_fitted():
    folder = matrix_folder(
        "light_matrix_all", fitted=fitted_matrix(), esphome=esphome_shaped_matrix(), calibrated=calibrated_matrix()
    )
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "calibrated"
    assert problems == []


def test_precedence_esphome_over_fitted():
    folder = matrix_folder("light_matrix_esphome", fitted=fitted_matrix(), esphome=esphome_shaped_matrix())
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "esphome"
    assert problems == []


def test_precedence_falls_back_to_fitted():
    folder = matrix_folder("light_matrix_fitted_only", fitted=fitted_matrix())
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "fitted"
    assert problems == []


def test_no_files_gives_no_matrix_and_no_problems():
    folder = empty_scratch_folder("light_matrix_none")
    matrix, problems = choose_matrix(folder)
    assert matrix is None
    assert problems == []


def test_a_malformed_preferred_file_is_a_problem_and_falls_back():
    broken_esphome = esphome_shaped_matrix()
    broken_esphome["basis"] = "nonsense"
    folder = matrix_folder("light_matrix_malformed_esphome", fitted=fitted_matrix(), esphome=broken_esphome)
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "fitted"
    assert len(problems) == 1 and problems[0].startswith("esphome/as7343_xyz_esphome.json: basis"), problems


def test_the_basis_picks_the_reading_field():
    folder = matrix_folder("light_matrix_basis", fitted=fitted_matrix(), esphome=esphome_shaped_matrix())
    irradiance = {"FXL": 10.0, "FY": 20.0, "F5": 5.0, "FZ": 1.0, "F1": 1.0}
    reading = reading_with(irradiance=irradiance)
    fitted = load_matrix(folder + "/as7343_xyz_fitted.json")
    xyz = tristimulus_from_reading(reading, fitted)
    assert xyz == (40.0, 35.0, 5.0)
    basic = {"FXL": 100.0, "F5": 200.0, "FZ": 50.0}
    basic_reading = reading_with(basic=basic, gain=256.0)
    esphome = load_matrix(folder + "/esphome/as7343_xyz_esphome.json")
    xyz = tristimulus_from_reading(basic_reading, esphome)
    assert xyz is not None and xyz[:2] == (200.0, 600.0)
    assert close_to(xyz[2], 231.0), xyz


def test_gain_correction_uses_the_exact_gain_text():
    folder = matrix_folder("light_matrix_gain", esphome=esphome_shaped_matrix())
    esphome = load_matrix(folder + "/esphome/as7343_xyz_esphome.json")
    basic = {"FXL": 0.0, "F5": 0.0, "FZ": 10.0}
    low_gain_reading = reading_with(basic=basic, gain=0.5)
    xyz = tristimulus_from_reading(low_gain_reading, esphome)
    assert xyz is not None and xyz[:2] == (0.0, 0.0)
    # 10 counts, by the band's own 1.1, by the 0.5x gain's 2.0, by the weight of 4.
    assert close_to(xyz[2], 88.0), xyz


def test_an_unknown_gain_gives_none():
    folder = matrix_folder("light_matrix_unknown_gain", esphome=esphome_shaped_matrix())
    esphome = load_matrix(folder + "/esphome/as7343_xyz_esphome.json")
    reading = reading_with(basic={"FXL": 1.0, "F5": 1.0, "FZ": 1.0}, gain=17.0)
    assert tristimulus_from_reading(reading, esphome) is None


def test_a_missing_band_gives_none():
    folder = matrix_folder("light_matrix_missing_band", fitted=fitted_matrix())
    matrix = load_matrix(folder + "/as7343_xyz_fitted.json")
    reading = reading_with(irradiance={"FXL": 1.0})
    assert tristimulus_from_reading(reading, matrix) is None


def test_a_saturated_reading_gives_none():
    folder = matrix_folder("light_matrix_saturated", fitted=fitted_matrix())
    matrix = load_matrix(folder + "/as7343_xyz_fitted.json")
    reading = reading_with(irradiance=None, saturated=True)
    assert chromaticity_from_reading(reading, matrix) is None


def test_scaling_every_band_leaves_the_chromaticity_unchanged():
    folder = matrix_folder("light_matrix_scale", fitted=fitted_matrix())
    matrix = load_matrix(folder + "/as7343_xyz_fitted.json")
    irradiance = {"FXL": 10.0, "FY": 20.0, "F5": 5.0, "FZ": 1.0, "F1": 1.0}
    reading = reading_with(irradiance=irradiance)
    doubled = reading_with(irradiance={name: value * 2 for name, value in irradiance.items()})
    first = chromaticity_from_reading(reading, matrix)
    second = chromaticity_from_reading(doubled, matrix)
    assert first is not None and second is not None
    assert abs(first[0] - second[0]) < 1e-9 and abs(first[1] - second[1]) < 1e-9


def test_dark_current_is_subtracted_and_clamped_at_zero():
    with_dark_current = fitted_matrix()
    with_dark_current["dark_current"] = {"FXL": 9.0}
    folder = matrix_folder("light_matrix_dark_current", fitted=with_dark_current)
    matrix = load_matrix(folder + "/as7343_xyz_fitted.json")
    irradiance = {"FXL": 5.0, "FY": 20.0, "F5": 5.0, "FZ": 1.0, "F1": 1.0}
    reading = reading_with(irradiance=irradiance)
    xyz = tristimulus_from_reading(reading, matrix)
    assert xyz is not None
    assert xyz[0] == 20.0


# What a typical AS7343 counts under the CIE's LED-B1, about 2700 K, and LED-B5, about 6600 K, from the model in
# frontend/tools/light_model.py, with the highest band as 1.
WARM_LED_COUNTS = {
    "F1": 0.029, "F2": 0.063, "FZ": 0.146, "F3": 0.074, "F4": 0.205, "F5": 0.289, "FY": 0.802, "FXL": 1.0, "F6": 0.583,
    "F7": 0.365, "F8": 0.019, "NIR": 0.037,
}  # fmt: skip
COOL_LED_COUNTS = {
    "F1": 0.041, "F2": 0.189, "FZ": 0.539, "F3": 0.206, "F4": 0.4, "F5": 0.468, "FY": 1.0, "FXL": 0.912, "F6": 0.361,
    "F7": 0.204, "F8": 0.012, "NIR": 0.025,
}  # fmt: skip


def test_each_committed_matrix_puts_a_warm_lamp_warm_and_a_cool_one_cool():
    for file_name in ("as7343_xyz_fitted.json", "esphome/as7343_xyz_esphome.json"):
        matrix = load_matrix(DATA_FOLDER + "/" + file_name)
        temperatures = []
        for counts in (WARM_LED_COUNTS, COOL_LED_COUNTS):
            chromaticity = chromaticity_from_reading(reading_with(basic=counts), matrix)
            assert chromaticity is not None
            kelvin, duv = cct_and_duv(*chromaticity)
            assert kelvin is not None and abs(duv) < 0.01, (file_name, kelvin, duv)
            temperatures.append(kelvin)
        warm, cool = temperatures
        assert 2000 < warm < 3300 and 5000 < cool < 7500, (file_name, warm, cool)


def test_the_committed_esphome_matrix_is_preferred():
    matrix, problems = choose_matrix(DATA_FOLDER)
    assert matrix is not None and matrix["name"] == "esphome"
    assert problems == []


def test_the_esphome_folder_holds_only_gpl_files_and_says_so():
    folder = DATA_FOLDER + "/esphome"
    names = sorted(name for name in os.listdir(folder) if not name.startswith("."))
    assert names == ["LICENSE", "README.md", "as7343_xyz_esphome.json", "as7343_xyz_esphome.json.license"], names
    assert "GPL-3.0-only" in read_text(folder + "/as7343_xyz_esphome.json.license")
    assert read_text(folder + "/LICENSE").split("\n")[0].strip() == "GNU GENERAL PUBLIC LICENSE"
    assert load_matrix(folder + "/as7343_xyz_esphome.json")["licence"] == "GPL-3.0-only"
    assert load_matrix(DATA_FOLDER + "/as7343_xyz_fitted.json")["licence"] == "MIT"


def test_the_data_folder_is_beside_the_module():
    # `/miasma/data` on the Presto, and `/remote/miasma/data` under `just run`.
    assert DATA_FOLDER.endswith("miasma/data"), DATA_FOLDER


def test_a_negative_axis_counts_as_no_light_of_that_kind():
    # Weights below 0 can take a deep red's Z under 0, where no real light can be.
    matrix = fitted_matrix()
    matrix["tristimulus"] = {"X": {"FXL": 1.0}, "Y": {"FXL": 0.5}, "Z": {"FXL": -0.1}}
    chromaticity = chromaticity_from_reading(reading_with(irradiance={"FXL": 3.0}), matrix)
    assert chromaticity is not None
    assert close_to(chromaticity[0], 2 / 3) and close_to(chromaticity[1], 1 / 3), chromaticity


def test_light_with_no_xyz_above_zero_has_no_chromaticity():
    matrix = fitted_matrix()
    for weight in (-0.5, 0.0):
        matrix["tristimulus"] = {axis: {"FXL": weight} for axis in "XYZ"}
        assert chromaticity_from_reading(reading_with(irradiance={"FXL": 3.0}), matrix) is None


def test_violet_light_is_coloured_even_when_the_weights_put_its_brightness_under_zero():
    # Real violet has a little X, almost no Y and a lot of Z, and weights below 0 can take that Y under 0.
    matrix = fitted_matrix()
    for bright_weight in (-0.05, 0.0):
        matrix["tristimulus"] = {"X": {"F1": 0.2}, "Y": {"F1": bright_weight}, "Z": {"F1": 1.0}}
        colour = light_colour(reading_with(irradiance={"F1": 3.0}), matrix)
        assert colour is not None
        assert colour.kelvin is None, colour.kelvin
        red, green, blue = colour.rgb
        assert blue == 255 and blue > red > green, colour.rgb


def test_white_light_has_a_temperature_and_the_colour_of_that_temperature():
    colour = light_colour(reading_at(2700), ONE_BAND_EACH)
    assert colour is not None and colour.kelvin is not None
    assert abs(colour.kelvin - 2700) < 10, colour.kelvin
    assert abs(colour.duv) < 0.001
    red, green, blue = colour.rgb
    assert red == 255 and red > green > blue


def test_coloured_light_has_no_temperature_but_keeps_its_colour():
    # A green lamp, far above the blackbody line, and a red one, beyond its warm end.
    for x, y, brightest in ((0.30, 0.60, 1), (0.68, 0.31, 0)):
        colour = light_colour(reading_of_colour(x, y), ONE_BAND_EACH)
        assert colour is not None
        assert colour.kelvin is None, (x, y, colour.kelvin)
        assert colour.rgb[brightest] == 255, colour.rgb


def test_there_is_no_colour_without_light_or_a_matrix():
    assert light_colour(saturated_reading(), ONE_BAND_EACH) is None
    assert light_colour(reading_at(2700), None) is None


def test_a_problem_names_the_file_in_the_data_folder_and_the_reason():
    broken = fitted_matrix()
    broken["schema"] = 3
    matrix, problems = choose_matrix(matrix_folder("light_matrix_problem", fitted=broken))
    assert matrix is None
    assert problems == ["as7343_xyz_fitted.json: schema is 3, not 1"]


def test_a_file_that_cannot_be_read_is_a_problem_too():
    folder = empty_scratch_folder("light_matrix_unreadable")
    os.mkdir(folder + "/as7343_xyz_calibrated.json")
    write_text(folder + "/as7343_xyz_fitted.json", json.dumps(fitted_matrix()))
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "fitted"
    assert len(problems) == 1 and problems[0].startswith("as7343_xyz_calibrated.json: "), problems


def test_a_file_that_is_not_text_is_a_problem_too():
    folder = matrix_folder("light_matrix_bytes", fitted=fitted_matrix())
    with open(folder + "/as7343_xyz_calibrated.json", "wb") as matrix_file:
        matrix_file.write(b'{"schema": "\xff\xfe"}')
    matrix, problems = choose_matrix(folder)
    assert matrix is not None and matrix["name"] == "fitted"
    assert len(problems) == 1 and problems[0].startswith("as7343_xyz_calibrated.json: "), problems


def test_weights_that_overflow_give_no_colour_and_never_raise():
    matrix = fitted_matrix()
    matrix["basis"] = "basic_counts"
    matrix["tristimulus"] = {"X": {"FXL": 1e308, "F6": 1e308}, "Y": {"FY": 1.0}, "Z": {"FZ": -1e308, "F3": -1e308}}
    counts = {band_name: 100.0 for band_name in ("FXL", "F6", "FY", "FZ", "F3")}
    reading = As7343Reading({}, counts, None, False, 256.0, 50.04)
    assert chromaticity_from_reading(reading, matrix) is None
    assert light_colour(reading, matrix) is None
    # Infinity less infinity is not a number, and `max()` would turn that into a plain 0.
    matrix["tristimulus"] = {"X": {"FXL": 1.0}, "Y": {"FXL": 1e308, "F6": -1e308}, "Z": {"FZ": 1.0}}
    assert chromaticity_from_reading(reading, matrix) is None
    assert light_colour(reading, matrix) is None


def test_the_log_names_the_matrix_and_every_file_it_passed_over():
    broken = esphome_shaped_matrix()
    broken["schema"] = 3
    lines = []
    folder = matrix_folder("light_matrix_log", fitted=fitted_matrix(), esphome=broken)
    matrix, problems = load_light_matrix(folder, report=lines.append)
    assert matrix is not None and matrix["name"] == "fitted" and len(problems) == 1
    assert lines == [
        "light: skipped esphome/as7343_xyz_esphome.json: schema is 3, not 1",
        "light: colour temperature by the fitted matrix",
    ]
    lines.clear()
    assert load_light_matrix(empty_scratch_folder("light_matrix_log_none"), report=lines.append) == (None, [])
    assert lines == ["light: no matrix, so no colour temperature"]
