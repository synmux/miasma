"""Build the design system's components/bundle.js from bundle/miasma.js and the generated font and icon tables.

Run it on the computer from the repository root, after build_tokens.py, build_fonts.py and build_icons.py. It also
copies the light constants from src/miasma/light.py, so the previews judge light as the Presto does:

    uv run --no-project python frontend/tools/build_bundle.py
"""

import json
from pathlib import Path

from device_modules import import_device_module

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIRECTORY = REPOSITORY_ROOT / "frontend" / "tools"
DESIGN_SYSTEM_DIRECTORY = REPOSITORY_ROOT / "frontend" / "design-system"
DATA_MARKER = "__MIASMA_DATA__"


def light_constants():
    """The constants that the previews' light functions share with the Presto's."""
    light = import_device_module("miasma.light")
    return {
        "bands": [list(band) for band in light.BANDS],
        "blueChannels": list(light.BLUE_CHANNELS),
        "visibleChannels": list(light.VISIBLE_CHANNELS),
        "blueShareLimits": [list(limit) for limit in light.BLUE_SHARE_LIMITS],
        "darkLimit": light.DARK_LIMIT_MW_PER_M2,
        "warmLimit": light.WARM_LIMIT_K,
        "coolLimit": light.COOL_LIMIT_K,
        "lowestCct": light.LOWEST_CCT_K,
        "highestCct": light.HIGHEST_CCT_K,
        "colouredDuv": light.COLOURED_LIGHT_DUV,
    }


def main():
    generated = TOOLS_DIRECTORY / "generated"
    fonts = json.loads((generated / "bitmap-fonts.json").read_text())
    icons = json.loads((generated / "icons.json").read_text())
    tokens = json.loads((DESIGN_SYSTEM_DIRECTORY / "tokens.json").read_text())
    data = {
        "fonts": {"Bitmap6": fonts["Bitmap6"], "Bitmap8": fonts["Bitmap8"]},
        "extraCharacters": fonts["extraCharacters"],
        "page194": fonts["page194"],
        "icons": icons,
        "colourTokens": [token["name"] for token in tokens["color"]["tokens"]],
        "light": light_constants(),
    }
    source = (TOOLS_DIRECTORY / "bundle" / "miasma.js").read_text()
    if source.count(DATA_MARKER) != 1:
        raise ValueError(f"bundle/miasma.js must hold {DATA_MARKER} exactly once")
    bundle = source.replace(DATA_MARKER, json.dumps(data, separators=(",", ":"), ensure_ascii=True))
    for forbidden in ("</script", "<!--"):
        if forbidden in bundle.lower():
            raise ValueError(f"the bundle holds {forbidden!r}, which would end the script element that inlines it")
    output = DESIGN_SYSTEM_DIRECTORY / "components" / "bundle.js"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(bundle)
    print(f"{output.relative_to(REPOSITORY_ROOT)}: {len(bundle)} bytes")


if __name__ == "__main__":
    main()
