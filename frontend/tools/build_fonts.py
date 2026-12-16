r"""Turn PicoGraphics' bitmap6 and bitmap8 fonts into web fonts, pixel for pixel, for the design system's specimens.

Run it on the computer, not the Presto, from the repository root, with a checkout of pimoroni-pico at v1.29.0, the
source that the Presto's firmware built:

    git clone --depth 1 --branch v1.29.0 https://github.com/pimoroni/pimoroni-pico.git /tmp/pimoroni-pico
    uv run --no-project --with fonttools --with brotli --with numpy --with colour-science \
        python frontend/tools/build_fonts.py /tmp/pimoroni-pico

It writes Bitmap6 and Bitmap8 as .woff2 and .ttf into frontend/design-system/fonts/, and the glyph tables as JSON into
frontend/tools/generated/bitmap-fonts.json, which build_bundle.py puts into the design system's canvas renderer.

Each font unit row is one pixel at scale 1, so a CSS font size of 6 px per scale step (12 px, 18 px, 30 px) draws
bitmap6 at scale 2, 3 or 5, as `display.text(..., scale)` does. bitmap6 has no lowercase: PicoGraphics draws a to z
with the capitals, and so do these fonts.
"""

import json
import re
import sys
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
FONTS_DIRECTORY = REPOSITORY_ROOT / "frontend" / "design-system" / "fonts"
GENERATED_DIRECTORY = REPOSITORY_ROOT / "frontend" / "tools" / "generated"

UNITS_PER_PIXEL = 100
LETTER_SPACING_PIXELS = 1

# The nine extra glyphs after the 96 ASCII ones, in the order font6_data.cpp and font8_data.cpp list them.
EXTRA_CHARACTERS = ["Æ", "Þ", "ß", "æ", "þ", "£", "¥", "©", "°"]

FONT_SETTINGS = {
    # name: (source file stem, rows above the baseline, rows below it)
    "Bitmap6": ("font6", 6, 2),
    "Bitmap8": ("font8", 7, 1),
}


def parse_font(source_directory, stem):
    text = (source_directory / "libraries" / "bitmap_fonts" / f"{stem}_data.cpp").read_text()
    height = int(re.search(r"\.height\s*=\s*(\d+)", text).group(1))
    max_width = int(re.search(r"\.max_width\s*=\s*(\d+)", text).group(1))
    widths_block = re.search(r"\.widths\s*=\s*\{(.*?)\}", text, re.DOTALL).group(1)
    widths = [int(value) for value in re.findall(r"\b\d+\b", re.sub(r"//.*", "", widths_block))]
    data_block = re.search(r"\.data\s*=\s*\{(.*)\}\s*;", text, re.DOTALL).group(1)
    data = [int(value, 16) for value in re.findall(r"0x[0-9a-fA-F]+", re.sub(r"//.*", "", data_block))]
    return {"height": height, "max_width": max_width, "widths": widths, "data": data}


def parse_page_194_mapping(source_directory):
    """unicode_sorta's table for UTF-8 sequences that start 0xC2 (U+00A0 to U+00BF): each maps to a base glyph."""
    text = (source_directory / "common" / "unicode_sorta.hpp").read_text()
    block = re.search(r"char_base_194\[\]\s*=\s*\{(.*?)\};", text, re.DOTALL).group(1)
    mapping = {}
    for line in block.splitlines():
        match = re.search(r"'(\\x[0-9a-fA-F]{2}|\\\\|\\'|.)',\s*//\s*\S+\s*-\s*c2\s+([0-9a-fA-F]{2})", line)
        if not match:
            continue
        literal, second_byte = match.groups()
        base = (
            chr(bytes.fromhex(literal[2:])[0])
            if literal.startswith("\\x")
            else literal.replace("\\\\", "\\").replace("\\'", "'")
        )
        mapping[chr(int(second_byte, 16))] = base
    return mapping


def glyph_index_for(character):
    if character in EXTRA_CHARACTERS:
        return 96 + EXTRA_CHARACTERS.index(character)
    return ord(character) - 32


def glyph_columns(font, index):
    start = index * font["max_width"]
    return font["data"][start : start + font["widths"][index]]


def draw_glyph(columns, rows_above_baseline):
    pen = TTGlyphPen(None)
    for row in range(8):
        column = 0
        while column < len(columns):
            if not columns[column] >> row & 1:
                column += 1
                continue
            run_start = column
            while column < len(columns) and columns[column] >> row & 1:
                column += 1
            left, right = run_start * UNITS_PER_PIXEL, column * UNITS_PER_PIXEL
            top = (rows_above_baseline - row) * UNITS_PER_PIXEL
            bottom = top - UNITS_PER_PIXEL
            pen.moveTo((left, bottom))
            pen.lineTo((left, top))
            pen.lineTo((right, top))
            pen.lineTo((right, bottom))
            pen.closePath()
    return pen.glyph()


def build_font(family_name, font, rows_above, rows_below, page_194_mapping):
    character_to_index = {chr(code): code - 32 for code in range(32, 127)}
    for extra in EXTRA_CHARACTERS:
        character_to_index[extra] = glyph_index_for(extra)
    for character, base in page_194_mapping.items():
        if base in character_to_index and character not in character_to_index:
            character_to_index[character] = character_to_index[base]

    glyph_names = [".notdef"] + [f"glyph{index:03d}" for index in range(len(font["widths"]))]
    glyphs = {".notdef": TTGlyphPen(None).glyph()}
    metrics = {".notdef": (font["max_width"] * UNITS_PER_PIXEL, 0)}
    for index, width in enumerate(font["widths"]):
        name = f"glyph{index:03d}"
        glyphs[name] = draw_glyph(glyph_columns(font, index), rows_above)
        metrics[name] = ((width + LETTER_SPACING_PIXELS) * UNITS_PER_PIXEL, 0)

    units_per_em = font["height"] * UNITS_PER_PIXEL
    ascender, descender = rows_above * UNITS_PER_PIXEL, -rows_below * UNITS_PER_PIXEL
    builder = FontBuilder(units_per_em, isTTF=True)
    builder.setupGlyphOrder(glyph_names)
    builder.setupCharacterMap({ord(character): f"glyph{index:03d}" for character, index in character_to_index.items()})
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics(metrics)
    builder.setupHorizontalHeader(ascent=ascender, descent=descender, lineGap=0)
    builder.setupNameTable(
        {
            "familyName": family_name,
            "styleName": "Regular",
            "copyright": "Glyph data from pimoroni-pico v1.29.0, Copyright (c) 2021 Pimoroni Ltd, MIT License",
            "description": f"PicoGraphics {font['height']}-pixel bitmap font, converted for Miasma's design system",
        }
    )
    builder.setupOS2(
        version=4,
        sTypoAscender=ascender,
        sTypoDescender=descender,
        sTypoLineGap=0,
        usWinAscent=ascender,
        usWinDescent=-descender,
        fsSelection=0b1000000 | 0b10000000,
    )
    builder.setupPost()
    return builder.font


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: build_fonts.py PATH_TO_PIMORONI_PICO_V1_29_0")
    source_directory = Path(sys.argv[1])
    page_194_mapping = parse_page_194_mapping(source_directory)
    FONTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    GENERATED_DIRECTORY.mkdir(parents=True, exist_ok=True)
    tables = {}
    for family_name, (stem, rows_above, rows_below) in FONT_SETTINGS.items():
        font_data = parse_font(source_directory, stem)
        tables[family_name] = font_data
        font = build_font(family_name, font_data, rows_above, rows_below, page_194_mapping)
        font.save(FONTS_DIRECTORY / f"{family_name}.ttf")
        font.flavor = "woff2"
        font.save(FONTS_DIRECTORY / f"{family_name}.woff2")
        print(f"{family_name}: {len(font_data['widths'])} glyphs from {stem}_data.cpp")
    tables["extraCharacters"] = EXTRA_CHARACTERS
    tables["page194"] = page_194_mapping
    (GENERATED_DIRECTORY / "bitmap-fonts.json").write_text(json.dumps(tables, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
