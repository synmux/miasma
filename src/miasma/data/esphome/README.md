# ESPHome's AS7343 table

Everything in this folder is licensed under the GNU General Public License, version 3 only (GPL-3.0-only), copyright (c) 2019 ESPHome. `LICENSE` holds its text. The MIT licence at the root of the Miasma repository does not cover this folder.

| File                              | What it is                                                                                    |
| --------------------------------- | --------------------------------------------------------------------------------------------- |
| `as7343_xyz_esphome.json`         | ESPHome's matrix from the AS7343's bands to CIE 1931 XYZ, with its gain and band corrections. |
| `as7343_xyz_esphome.json.license` | The copyright and licence of the JSON file, for tools that follow the REUSE convention.       |
| `LICENSE`                         | The licence's text, from <https://www.gnu.org/licenses/gpl-3.0.txt>, unedited.                |
| `README.md`                       | This file.                                                                                    |

## Where it came from

The numbers are from <https://github.com/esphome/esphome> at commit `3d30395ffb46de5a2ce165acc3b7b11f419698e0`, in `esphome/components/as734x/as734x.cpp` and `esphome/components/as734x/__init__.py`. `frontend/tools/convert_esphome_xyz.py` converted them to JSON on 2026-12-31. It left out the Clear band, which Miasma does not read, and changed no value.

To make the file again, or to check it with `--check`, run this from the root of the repository with a checkout of ESPHome at that commit:

```bash
uv run --no-project python frontend/tools/convert_esphome_xyz.py <the checkout> --check
```

## How Miasma uses it

Miasma reads the JSON file as data while it runs, and never imports it or compiles it into code. `miasma.light_matrix` looks for three files and takes the first that is present and valid:

1. `../as7343_xyz_calibrated.json`, for a sensor measured against known light. Nothing makes it yet.
2. `as7343_xyz_esphome.json`, in this folder.
3. `../as7343_xyz_fitted.json`, Miasma's own matrix, under the MIT licence.

Without this folder, Miasma is all MIT and uses its own matrix. A Presto that already has the folder keeps using it until someone deletes it from the flash, because `just deploy` copies files and never deletes them.

Keep Miasma's own files out of this folder, because its `LICENSE` covers everything here.
