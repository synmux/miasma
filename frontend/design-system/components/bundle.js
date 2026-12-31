/* @ds-bundle: {"format":4,"namespace":"Miasma","components":[]} */
/*
 * Miasma's design system, drawn the way the Presto draws it.
 *
 * A Display here mirrors the PicoGraphics calls that Miasma makes (create_pen, set_pen, clear, rectangle, circle,
 * line, text, measure_text, set_font, set_clip) into a 480 by 480 buffer, quantised to RGB565 like the Presto's
 * framebuffer, with the firmware's own bitmap6 and bitmap8 glyphs. Each component below is a function of
 * (display, pens, ...) that draws what its MicroPython counterpart draws, so a preview is the screen, pixel for
 * pixel, and the recipe in each component's README is the same code in Python.
 *
 * Generated: frontend/tools/build_bundle.py puts the font and icon tables in place of the data marker.
 */
(function () {
  "use strict";

  var DATA = {
    fonts: {
      Bitmap6: {
        height: 6,
        max_width: 6,
        widths: [
          3, 1, 3, 5, 5, 5, 6, 1, 2, 2, 3, 3, 1, 3, 1, 3, 5, 2, 4, 4, 5, 4, 5,
          5, 5, 5, 1, 1, 3, 3, 3, 4, 6, 5, 5, 4, 5, 4, 4, 5, 4, 3, 4, 4, 4, 5,
          5, 5, 5, 5, 5, 4, 5, 5, 5, 5, 4, 4, 4, 2, 3, 2, 3, 3, 2, 5, 5, 4, 5,
          4, 4, 5, 4, 3, 4, 4, 4, 5, 5, 5, 5, 5, 5, 4, 5, 5, 5, 5, 4, 4, 4, 3,
          1, 3, 3, 1, 5, 5, 4, 5, 5, 4, 4, 4, 3,
        ],
        data: [
          0, 0, 0, 0, 0, 0, 46, 0, 0, 0, 0, 0, 6, 0, 6, 0, 0, 0, 20, 62, 20, 62,
          20, 0, 4, 42, 62, 42, 16, 0, 34, 16, 8, 4, 34, 0, 20, 42, 42, 44, 16,
          40, 6, 0, 0, 0, 0, 0, 28, 34, 0, 0, 0, 0, 34, 28, 0, 0, 0, 0, 20, 8,
          20, 0, 0, 0, 8, 28, 8, 0, 0, 0, 96, 0, 0, 0, 0, 0, 8, 8, 8, 0, 0, 0,
          32, 0, 0, 0, 0, 0, 48, 12, 2, 0, 0, 0, 28, 34, 34, 34, 30, 0, 2, 62,
          0, 0, 0, 0, 50, 42, 42, 36, 0, 0, 42, 42, 42, 22, 0, 0, 14, 16, 16,
          62, 16, 0, 46, 42, 42, 18, 0, 0, 60, 42, 42, 42, 18, 0, 6, 2, 34, 18,
          14, 0, 20, 42, 42, 42, 22, 0, 4, 42, 42, 42, 30, 0, 36, 0, 0, 0, 0, 0,
          100, 0, 0, 0, 0, 0, 8, 20, 34, 0, 0, 0, 20, 20, 20, 0, 0, 0, 34, 20,
          8, 0, 0, 0, 2, 42, 10, 4, 0, 0, 60, 2, 26, 42, 34, 30, 60, 18, 18, 18,
          62, 0, 60, 42, 42, 46, 16, 0, 28, 34, 34, 34, 0, 0, 60, 34, 34, 34,
          28, 0, 60, 42, 42, 42, 0, 0, 60, 18, 18, 18, 0, 0, 60, 34, 34, 42, 26,
          0, 62, 8, 8, 62, 0, 0, 34, 62, 34, 0, 0, 0, 48, 34, 34, 30, 0, 0, 62,
          8, 12, 50, 0, 0, 62, 32, 32, 32, 0, 0, 60, 2, 60, 2, 60, 0, 60, 2, 2,
          2, 62, 0, 28, 34, 34, 34, 30, 0, 60, 18, 18, 18, 14, 0, 28, 34, 34,
          98, 30, 0, 60, 18, 18, 50, 14, 0, 36, 42, 42, 18, 0, 0, 2, 2, 62, 2,
          2, 0, 30, 32, 32, 32, 30, 0, 14, 16, 32, 16, 14, 0, 62, 32, 30, 32,
          30, 0, 54, 8, 8, 54, 0, 0, 38, 40, 40, 30, 0, 0, 50, 42, 42, 38, 0, 0,
          62, 34, 0, 0, 0, 0, 2, 12, 48, 0, 0, 0, 34, 62, 0, 0, 0, 0, 4, 2, 4,
          0, 0, 0, 32, 32, 32, 0, 0, 0, 2, 4, 0, 0, 0, 0, 60, 18, 18, 18, 62, 0,
          60, 42, 42, 46, 16, 0, 28, 34, 34, 34, 0, 0, 60, 34, 34, 34, 28, 0,
          60, 42, 42, 42, 0, 0, 60, 18, 18, 18, 0, 0, 60, 34, 34, 42, 26, 0, 62,
          8, 8, 62, 0, 0, 34, 62, 34, 0, 0, 0, 48, 34, 34, 30, 0, 0, 62, 8, 12,
          50, 0, 0, 62, 32, 32, 32, 0, 0, 60, 2, 60, 2, 62, 0, 60, 2, 2, 2, 62,
          0, 28, 34, 34, 34, 30, 0, 60, 18, 18, 18, 14, 0, 28, 34, 34, 98, 30,
          0, 60, 18, 18, 50, 14, 0, 36, 42, 42, 18, 0, 0, 2, 2, 62, 2, 2, 0, 30,
          32, 32, 32, 30, 0, 14, 16, 32, 16, 14, 0, 62, 32, 30, 32, 30, 0, 54,
          8, 8, 54, 0, 0, 38, 40, 40, 30, 0, 0, 50, 42, 42, 38, 0, 0, 8, 62, 34,
          0, 0, 0, 62, 0, 0, 0, 0, 0, 34, 62, 8, 0, 0, 0, 4, 2, 2, 0, 0, 0, 0,
          0, 0, 0, 0, 0, 60, 18, 60, 42, 42, 0, 63, 18, 18, 18, 14, 0, 62, 10,
          42, 52, 0, 0, 60, 18, 60, 42, 42, 0, 63, 18, 18, 18, 14, 0, 8, 60, 42,
          42, 0, 0, 38, 40, 40, 30, 0, 0, 28, 34, 34, 34, 0, 0, 2, 5, 2, 0, 0,
          0, 0, 0, 1, 2, 0, 0, 0, 0, 2, 1, 0, 0, 0, 2, 1, 2, 0, 0, 0, 1, 2, 1,
          2, 0, 0, 1, 0, 1, 0, 0, 0, 2, 5, 2, 0, 0, 0, 64, 32, 16, 0, 0, 0, 0,
          40, 16, 0, 0,
        ],
      },
      Bitmap8: {
        height: 8,
        max_width: 5,
        widths: [
          3, 1, 3, 5, 4, 4, 4, 1, 3, 3, 3, 3, 2, 3, 2, 4, 4, 3, 4, 4, 4, 4, 4,
          4, 4, 4, 1, 2, 3, 3, 3, 4, 4, 4, 4, 4, 4, 4, 4, 4, 4, 3, 4, 4, 4, 5,
          4, 4, 4, 4, 4, 4, 5, 4, 4, 5, 4, 4, 4, 2, 4, 2, 3, 3, 4, 4, 4, 4, 4,
          4, 4, 4, 4, 3, 4, 4, 3, 5, 4, 4, 4, 4, 4, 4, 4, 4, 4, 5, 4, 4, 4, 3,
          1, 3, 4, 1, 5, 4, 4, 5, 4, 4, 4, 4, 3,
        ],
        data: [
          0, 0, 0, 0, 0, 95, 0, 0, 0, 0, 3, 0, 3, 0, 0, 40, 124, 40, 124, 40,
          36, 122, 47, 18, 0, 102, 16, 8, 102, 0, 54, 73, 73, 124, 0, 3, 0, 0,
          0, 0, 28, 34, 65, 0, 0, 65, 34, 28, 0, 0, 84, 56, 84, 0, 0, 16, 56,
          16, 0, 0, 128, 96, 0, 0, 0, 16, 16, 16, 0, 0, 96, 96, 0, 0, 0, 96, 24,
          6, 1, 0, 62, 65, 65, 62, 0, 66, 127, 64, 0, 0, 98, 81, 73, 70, 0, 33,
          73, 77, 51, 0, 24, 22, 17, 127, 0, 79, 73, 73, 49, 0, 60, 74, 73, 48,
          0, 1, 97, 25, 7, 0, 54, 73, 73, 54, 0, 6, 73, 41, 30, 0, 51, 0, 0, 0,
          0, 128, 108, 0, 0, 0, 16, 40, 68, 0, 0, 40, 40, 40, 0, 0, 68, 40, 16,
          0, 0, 2, 81, 9, 6, 0, 62, 73, 85, 94, 0, 126, 9, 9, 126, 0, 127, 73,
          73, 54, 0, 62, 65, 65, 34, 0, 127, 65, 65, 62, 0, 127, 73, 73, 65, 0,
          127, 9, 9, 1, 0, 62, 65, 73, 121, 0, 127, 8, 8, 127, 0, 65, 127, 65,
          0, 0, 48, 64, 64, 63, 0, 127, 8, 20, 99, 0, 127, 64, 64, 64, 0, 127,
          2, 4, 2, 127, 127, 2, 4, 127, 0, 62, 65, 65, 62, 0, 127, 9, 9, 6, 0,
          62, 65, 33, 94, 0, 127, 9, 25, 102, 0, 70, 73, 73, 49, 0, 1, 1, 127,
          1, 1, 63, 64, 64, 63, 0, 127, 64, 32, 31, 0, 63, 64, 32, 64, 63, 119,
          8, 8, 119, 0, 71, 72, 72, 63, 0, 113, 73, 69, 67, 0, 127, 65, 0, 0, 0,
          1, 6, 24, 96, 0, 65, 127, 0, 0, 0, 4, 2, 4, 0, 0, 64, 64, 64, 0, 0, 1,
          1, 0, 0, 0, 32, 84, 84, 120, 0, 127, 68, 68, 56, 0, 56, 68, 68, 40, 0,
          56, 68, 68, 127, 0, 56, 84, 84, 88, 0, 126, 9, 9, 2, 0, 24, 164, 164,
          124, 0, 127, 4, 4, 120, 0, 4, 125, 64, 0, 0, 96, 128, 128, 125, 0,
          127, 16, 40, 68, 0, 1, 127, 64, 0, 0, 124, 4, 120, 4, 120, 124, 4, 4,
          120, 0, 56, 68, 68, 56, 0, 252, 36, 36, 24, 0, 24, 36, 36, 252, 0,
          124, 8, 4, 4, 0, 72, 84, 84, 36, 0, 62, 68, 68, 32, 0, 60, 64, 64,
          124, 0, 124, 64, 32, 28, 0, 60, 64, 32, 64, 60, 108, 16, 16, 108, 0,
          28, 160, 160, 124, 0, 100, 84, 76, 0, 0, 8, 62, 65, 0, 0, 127, 0, 0,
          0, 0, 65, 62, 8, 0, 0, 8, 4, 8, 4, 0, 0, 0, 0, 0, 0, 126, 9, 127, 73,
          73, 126, 36, 36, 24, 0, 126, 9, 73, 54, 0, 32, 84, 120, 84, 88, 127,
          36, 36, 24, 0, 8, 126, 73, 65, 0, 71, 72, 72, 63, 0, 56, 68, 68, 40,
          0, 2, 5, 2, 0, 0, 0, 0, 1, 2, 0, 0, 0, 2, 1, 0, 0, 2, 1, 2, 0, 0, 1,
          2, 1, 2, 0, 1, 0, 1, 0, 0, 2, 5, 2, 0, 0, 128, 64, 0, 0, 0, 0, 160,
          64, 0,
        ],
      },
    },
    extraCharacters: [
      "\u00c6",
      "\u00de",
      "\u00df",
      "\u00e6",
      "\u00fe",
      "\u00a3",
      "\u00a5",
      "\u00a9",
      "\u00b0",
    ],
    page194: {
      "\u00a1": "i",
      "\u00a2": " ",
      "\u00a3": "\u0085",
      "\u00a4": " ",
      "\u00a5": "\u0086",
      "\u00a6": " ",
      "\u00a7": "S",
      "\u00a8": " ",
      "\u00a9": "\u0087",
      "\u00aa": "a",
      "\u00ab": "<",
      "\u00ac": " ",
      "\u00ad": " ",
      "\u00ae": "R",
      "\u00af": " ",
      "\u00b0": "\u0088",
      "\u00b1": " ",
      "\u00b2": "2",
      "\u00b3": "3",
      "\u00b4": " ",
      "\u00b5": " ",
      "\u00b6": " ",
      "\u00b7": " ",
      "\u00b8": " ",
      "\u00b9": " ",
      "\u00ba": " ",
      "\u00bb": " ",
      "\u00bc": " ",
      "\u00bd": " ",
      "\u00be": " ",
      "\u00bf": " ",
    },
    icons: {
      "cat-fresh": [
        "...#...........#...",
        "...##.........##...",
        "...###.......###...",
        "...#############...",
        "..###############..",
        "..####.#####.####..",
        "..###.#.###.#.###..",
        "###################",
        "..#######.#######..",
        "#######.#.#.#######",
        "...#####.#.#####...",
        "....###########....",
        "......#######......",
      ],
      "cat-fair": [
        "...#...........#...",
        "...##.........##...",
        "...###.......###...",
        "...#############...",
        "..###############..",
        "..###..#####..###..",
        "..###..#####..###..",
        "###################",
        "..#######.#######..",
        "########.#.########",
        "...#############...",
        "....###########....",
        "......#######......",
      ],
      "cat-stale": [
        "...#...........#...",
        "...##.........##...",
        "...###.......###...",
        "...#############...",
        "..###############..",
        "..###############..",
        "..##...#####...##..",
        "###################",
        "..#######.#######..",
        "########...########",
        "...#############...",
        "....###########....",
        "......#######......",
      ],
      "cat-poor": [
        "...#...........#...",
        "...##.........##...",
        "...###.......###...",
        "...#############...",
        "..##.#########.##..",
        "..###.#######.###..",
        "..###..#####..###..",
        "###################",
        "..#######.#######..",
        "########...########",
        "...####.###.####...",
        "....###########....",
        "......#######......",
      ],
      "cat-foul": [
        "...................",
        "...................",
        "..##...........##..",
        "...#############...",
        "..##.#########.##..",
        "..###.#######.###..",
        "..##.#########.##..",
        "###################",
        "..#####.#.#.#####..",
        "#######.....#######",
        "...#####...#####...",
        "....###########....",
        "......#######......",
      ],
      "cat-asleep": [
        "...#...........#...",
        "...##.........##...",
        "...###.......###...",
        "...#############...",
        "..###############..",
        "..###.#.###.#.###..",
        "..####.#####.####..",
        "###################",
        "..#######.#######..",
        "########.#.########",
        "...#############...",
        "....###########....",
        "......#######......",
      ],
      "cat-alert": [
        "..#.............#..",
        "..##...........##..",
        "...###.......###...",
        "...#############...",
        "..###..#####..###..",
        "..###..#####..###..",
        "..###..#####..###..",
        "###################",
        "..#######.#######..",
        "#########.#########",
        "...#############...",
        "....###########....",
        "......#######......",
      ],
      temperature: [
        ".....###.....",
        "....#...#....",
        "....#.#.#....",
        "....#.#.#.##.",
        "....#.#.#....",
        "....#.#.#.##.",
        "....#.#.#....",
        "...#..#..#...",
        "..#..###..#..",
        "..#.#####.#..",
        "..#..###..#..",
        "...#.....#...",
        "....#####....",
      ],
      humidity: [
        "......#......",
        "......#......",
        ".....###.....",
        ".....###.....",
        "....#####....",
        "...#######...",
        "..#########..",
        "..#########..",
        ".##.########.",
        ".##.########.",
        "..##.######..",
        "...#######...",
        ".....###.....",
      ],
      pressure: [
        ".............",
        "....#####....",
        "..##.....##..",
        ".#.........#.",
        ".#.#.....#.#.",
        "#.......#...#",
        "#......#....#",
        "#.....#.....#",
        "#....###....#",
        ".#...###...#.",
        ".#.........#.",
        "..##.....##..",
        "....#####....",
      ],
      co2: [
        ".............",
        ".....###.....",
        "....#...#....",
        "..###...###..",
        ".#.........#.",
        "#...........#",
        "#...........#",
        ".###########.",
        ".............",
        ".##..##..###.",
        "#...#..#...#.",
        "#...#..#..#..",
        ".##..##..###.",
      ],
      particles: [
        ".............",
        "..##.....#...",
        "..##.........",
        "........###..",
        ".#......###..",
        "........###..",
        "....##.......",
        "....##.....#.",
        "..#..........",
        ".........##..",
        ".###.....##..",
        ".###..#......",
        ".###.........",
      ],
      gas: [
        ".............",
        "...#...#...#.",
        "..#...#...#..",
        "..#...#...#..",
        "...#...#...#.",
        "....#...#...#",
        "....#...#...#",
        "...#...#...#.",
        "..#...#...#..",
        "..#...#...#..",
        "...#...#...#.",
        ".............",
        "#############",
      ],
      light: [
        "......#......",
        ".#....#....#.",
        "..#.......#..",
        ".....###.....",
        "....#####....",
        "...#######...",
        "##.#######.##",
        "...#######...",
        "....#####....",
        ".....###.....",
        "..#.......#..",
        ".#....#....#.",
        "......#......",
      ],
      lightning: [
        "......#####..",
        ".....#####...",
        ".....####....",
        "....####.....",
        "...####......",
        "..#########..",
        "..########...",
        "......###....",
        ".....###.....",
        "....###......",
        "....##.......",
        "...##........",
        "...#.........",
      ],
      clock: [
        "....#####....",
        "..##.....##..",
        ".#....#....#.",
        ".#....#....#.",
        "#.....#.....#",
        "#.....#.....#",
        "#.....####..#",
        "#...........#",
        "#...........#",
        ".#.........#.",
        ".#.........#.",
        "..##.....##..",
        "....#####....",
      ],
      paw: [
        "..#.#..",
        "..#.#..",
        "#.....#",
        "#.###.#",
        ".#####.",
        ".#####.",
        "..###..",
      ],
      pip: [
        ".......",
        ".......",
        "..###..",
        "..###..",
        "..###..",
        ".......",
        ".......",
      ],
      "trend-up": [
        "...#...",
        "..###..",
        ".#.#.#.",
        "#..#..#",
        "...#...",
        "...#...",
        "...#...",
      ],
      "trend-down": [
        "...#...",
        "...#...",
        "...#...",
        "#..#..#",
        ".#.#.#.",
        "..###..",
        "...#...",
      ],
      "trend-flat": [
        ".......",
        "....#..",
        ".....#.",
        "#######",
        ".....#.",
        "....#..",
        ".......",
      ],
    },
    colourTokens: [
      "surface",
      "surface-well",
      "surface-tile",
      "surface-pressed",
      "line",
      "line-strong",
      "ink",
      "ink-muted",
      "ink-faint",
      "lime",
      "on-lime",
      "lime-ink",
      "lime-wash",
      "ok",
      "on-ok",
      "ok-ink",
      "warn",
      "on-warn",
      "warn-ink",
      "fail",
      "on-fail",
      "fail-ink",
      "warn-wash",
      "pending",
      "on-pending",
      "verdict-fresh",
      "verdict-fresh-wash",
      "verdict-fair",
      "verdict-fair-wash",
      "verdict-stale",
      "verdict-stale-wash",
      "verdict-poor",
      "verdict-poor-wash",
      "verdict-foul",
      "verdict-foul-wash",
      "series-temperature",
      "series-humidity",
      "series-pressure",
      "series-co2",
      "series-particles",
      "series-gas",
      "series-light",
      "series-lightning",
      "spectrum-well",
      "spectrum-pressed",
      "spectrum-ink",
      "spectrum-ink-muted",
      "spectrum-ink-faint",
      "band-405",
      "band-425",
      "band-450",
      "band-475",
      "band-515",
      "band-550",
      "band-555",
      "band-600",
      "band-640",
      "band-690",
      "band-745",
      "band-855",
    ],
    light: {
      bands: [
        ["F1", 405, 30],
        ["F2", 425, 22],
        ["FZ", 450, 55],
        ["F3", 475, 30],
        ["F4", 515, 40],
        ["F5", 550, 35],
        ["FY", 555, 100],
        ["FXL", 600, 80],
        ["F6", 640, 50],
        ["F7", 690, 55],
        ["F8", 745, 60],
        ["NIR", 855, 54],
      ],
      blueChannels: ["FZ", "F3"],
      visibleChannels: [
        "F1",
        "F2",
        "FZ",
        "F3",
        "F4",
        "F5",
        "FY",
        "FXL",
        "F6",
        "F7",
      ],
      blueShareLimits: [
        ["fresh", 0.217],
        ["fair", 0.274],
        ["stale", 0.292],
        ["poor", 0.319],
      ],
      darkLimit: 35.0,
      warmLimit: 3300,
      coolLimit: 5300,
      lowestCct: 1667,
      highestCct: 25000,
      colouredDuv: 0.05,
    },
  };
  var SCREEN = 480;
  var MARGIN = 24;
  var COLOUR_TOKENS = DATA.colourTokens;

  // -------------------------------------------------------------------------------------------------------------------
  // Colour

  function parseHex(hex) {
    var digits = hex.trim().replace("#", "");
    if (digits.length === 3)
      digits =
        digits[0] + digits[0] + digits[1] + digits[1] + digits[2] + digits[2];
    return [
      parseInt(digits.slice(0, 2), 16),
      parseInt(digits.slice(2, 4), 16),
      parseInt(digits.slice(4, 6), 16),
    ];
  }

  function parseCssColour(text) {
    var value = text.trim();
    if (value.charAt(0) === "#") return parseHex(value);
    var match = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/.exec(value);
    if (match)
      return [
        Math.round(+match[1]),
        Math.round(+match[2]),
        Math.round(+match[3]),
      ];
    return [255, 0, 255];
  }

  /** The colour the Presto's RGB565 framebuffer holds, each channel widened back to 8 bits. */
  function quantise(rgb) {
    var red = rgb[0] >> 3,
      green = rgb[1] >> 2,
      blue = rgb[2] >> 3;
    return [
      (red << 3) | (red >> 2),
      (green << 2) | (green >> 4),
      (blue << 3) | (blue >> 2),
    ];
  }

  function toHex(rgb) {
    return (
      "#" +
      rgb
        .map(function (channel) {
          return ("0" + channel.toString(16)).slice(-2);
        })
        .join("")
    );
  }

  /** One pen per colour token for the theme the page shows now, named with underscores as in miasma.theme.Pens. */
  function pens(element) {
    var style = getComputedStyle(element || document.documentElement);
    var result = {};
    COLOUR_TOKENS.forEach(function (name) {
      var value = style.getPropertyValue("--" + name);
      result[name.replace(/-/g, "_")] = quantise(
        parseCssColour(value || "#ff00ff"),
      );
    });
    return result;
  }

  // -------------------------------------------------------------------------------------------------------------------
  // The display

  function Display(canvas, width, height) {
    this.canvas = canvas;
    this.width = width || SCREEN;
    this.height = height || SCREEN;
    canvas.width = this.width;
    canvas.height = this.height;
    this.context = canvas.getContext("2d");
    this.image = this.context.createImageData(this.width, this.height);
    this.pixels = this.image.data;
    this.pen = [0, 0, 0];
    this.font = DATA.fonts.Bitmap6;
    this.removeClip();
  }

  Display.prototype.createPen = function (red, green, blue) {
    return quantise([red, green, blue]);
  };
  Display.prototype.setPen = function (pen) {
    this.pen = pen;
  };
  Display.prototype.setFont = function (name) {
    this.font = name === "bitmap8" ? DATA.fonts.Bitmap8 : DATA.fonts.Bitmap6;
  };
  Display.prototype.setClip = function (x, y, width, height) {
    var left = Math.max(0, x),
      top = Math.max(0, y);
    this.clip = {
      x: left,
      y: top,
      w: Math.min(this.width, x + width) - left,
      h: Math.min(this.height, y + height) - top,
    };
  };
  Display.prototype.removeClip = function () {
    this.clip = { x: 0, y: 0, w: this.width, h: this.height };
  };

  Display.prototype.pixelSpan = function (x, y, length) {
    var clip = this.clip;
    if (y < clip.y || y >= clip.y + clip.h) return;
    var start = Math.max(x, clip.x),
      end = Math.min(x + length, clip.x + clip.w);
    for (var column = start; column < end; column++) {
      var offset = (y * this.width + column) * 4;
      this.pixels[offset] = this.pen[0];
      this.pixels[offset + 1] = this.pen[1];
      this.pixels[offset + 2] = this.pen[2];
      this.pixels[offset + 3] = 255;
    }
  };
  Display.prototype.pixel = function (x, y) {
    this.pixelSpan(x, y, 1);
  };
  Display.prototype.rectangle = function (x, y, width, height) {
    for (var row = 0; row < height; row++) this.pixelSpan(x, y + row, width);
  };
  Display.prototype.clear = function () {
    this.rectangle(this.clip.x, this.clip.y, this.clip.w, this.clip.h);
  };

  // PicoGraphics::circle, line for line, so a corner drawn here is the corner the Presto draws.
  Display.prototype.circle = function (centreX, centreY, radius) {
    var offsetX = radius,
      offsetY = 0,
      error = -radius;
    while (offsetX >= offsetY) {
      var lastOffsetY = offsetY;
      error += offsetY;
      offsetY++;
      error += offsetY;
      this.pixelSpan(centreX - offsetX, centreY + lastOffsetY, offsetX * 2 + 1);
      if (lastOffsetY !== 0)
        this.pixelSpan(
          centreX - offsetX,
          centreY - lastOffsetY,
          offsetX * 2 + 1,
        );
      if (error >= 0 && offsetX !== lastOffsetY) {
        this.pixelSpan(
          centreX - lastOffsetY,
          centreY + offsetX,
          lastOffsetY * 2 + 1,
        );
        if (offsetX !== 0)
          this.pixelSpan(
            centreX - lastOffsetY,
            centreY - offsetX,
            lastOffsetY * 2 + 1,
          );
        error -= offsetX;
        offsetX--;
        error -= offsetX;
      }
    }
  };

  // PicoGraphics::line: spans for horizontal lines, then 16.16 fixed-point steps along the longer axis.
  Display.prototype.line = function (x1, y1, x2, y2) {
    if (y1 === y2) {
      this.pixelSpan(Math.min(x1, x2), y1, Math.abs(x2 - x1) + 1);
      return;
    }
    if (x1 === x2) {
      for (var y = Math.min(y1, y2); y <= Math.max(y1, y2); y++)
        this.pixel(x1, y);
      return;
    }
    var deltaX = x2 - x1,
      deltaY = y2 - y1,
      steps,
      x,
      yFixed,
      stepX,
      stepY;
    if (Math.abs(deltaX) > Math.abs(deltaY)) {
      steps = Math.abs(deltaX);
      stepX = deltaX < 0 ? -1 : 1;
      stepY = Math.trunc((deltaY * 65536) / steps);
      x = x1;
      yFixed = y1 * 65536;
      while (steps--) {
        this.pixel(x, yFixed >> 16);
        yFixed += stepY;
        x += stepX;
      }
    } else {
      steps = Math.abs(deltaY);
      stepY = deltaY < 0 ? -1 : 1;
      stepX = Math.trunc((deltaX * 65536) / steps);
      var xFixed = x1 * 65536;
      y = y1;
      while (steps--) {
        this.pixel(xFixed >> 16, y);
        xFixed += stepX;
        y += stepY;
      }
    }
  };

  function glyphIndex(character) {
    var code = character.charCodeAt(0);
    if (code >= 32 && code < 127) return code - 32;
    var extra = DATA.extraCharacters.indexOf(character);
    if (extra >= 0) return 96 + extra;
    var base = DATA.page194[character];
    if (base !== undefined) return base.charCodeAt(0) - 32;
    var stripped = character.normalize("NFD").charAt(0);
    if (stripped !== character) return glyphIndex(stripped);
    return -1;
  }

  Display.prototype.measureCharacter = function (character, scale) {
    var index = glyphIndex(character);
    return index < 0 ? 0 : this.font.widths[index] * scale;
  };

  /** display.measure_text(): every glyph and its one-pixel letter spacing, less the spacing after the last. */
  Display.prototype.measureText = function (text, scale) {
    scale = scale || 2;
    var width = 0;
    for (var index = 0; index < text.length; index++)
      width += this.measureCharacter(text[index], scale) + scale;
    return width > 0 ? width - scale : 0;
  };

  Display.prototype.character = function (character, x, y, scale) {
    var index = glyphIndex(character);
    if (index < 0) return;
    var font = this.font,
      start = index * font.max_width;
    for (var column = 0; column < font.widths[index]; column++) {
      var bits = font.data[start + column];
      for (var row = 0; row < 8; row++) {
        if ((bits >> row) & 1)
          this.rectangle(x + column * scale, y + row * scale, scale, scale);
      }
    }
  };

  /** display.text(): words wrap at `wrap` pixels, "\n" breaks, and each line is (height + 1) * scale below the last. */
  Display.prototype.text = function (text, x, y, wrap, scale) {
    scale = scale || 2;
    wrap = wrap === undefined ? 4096 : wrap;
    var font = this.font,
      characterOffset = 0,
      lineOffset = 0;
    var spaceWidth = this.measureCharacter(" ", scale) + scale;
    var index = 0;
    while (index < text.length) {
      var nextSpace = text.indexOf(" ", index + 1);
      if (nextSpace < 0) nextSpace = text.length;
      var nextBreak = text.indexOf("\n", index + 1);
      if (nextBreak < 0) nextBreak = text.length;
      var wordEnd = Math.min(nextSpace, nextBreak),
        wordWidth = 0;
      for (var probe = index; probe < wordEnd; probe++)
        wordWidth += this.measureCharacter(text[probe], scale) + scale;
      if (characterOffset !== 0 && characterOffset + wordWidth > wrap) {
        characterOffset = 0;
        lineOffset += (font.height + 1) * scale;
      }
      for (
        var drawn = index;
        drawn < Math.min(wordEnd + 1, text.length);
        drawn++
      ) {
        var character = text[drawn];
        if (character === "\n") {
          lineOffset += (font.height + 1) * scale;
          characterOffset = 0;
        } else if (character === " ") characterOffset += spaceWidth;
        else {
          this.character(character, x + characterOffset, y + lineOffset, scale);
          characterOffset += this.measureCharacter(character, scale) + scale;
        }
      }
      index = wordEnd + 1;
    }
  };

  Display.prototype.update = function () {
    this.context.putImageData(this.image, 0, 0);
  };

  // -------------------------------------------------------------------------------------------------------------------
  // Shared drawing helpers, the same as src/miasma/draw.py

  function drawIcon(display, name, x, y, scale) {
    var rows = DATA.icons[name];
    scale = scale || 1;
    rows.forEach(function (row, rowIndex) {
      var column = 0;
      while (column < row.length) {
        if (row[column] !== "#") {
          column++;
          continue;
        }
        var start = column;
        while (column < row.length && row[column] === "#") column++;
        display.rectangle(
          x + start * scale,
          y + rowIndex * scale,
          (column - start) * scale,
          scale,
        );
      }
    });
  }

  function iconSize(name, scale) {
    var rows = DATA.icons[name];
    return [rows[0].length * (scale || 1), rows.length * (scale || 1)];
  }

  function roundedRectangle(display, x, y, width, height, radius) {
    // A circle of radius r covers 2r + 1 pixels, so a radius past (side - 1) / 2 would spill over the edge.
    radius = Math.min(radius, Math.floor((Math.min(width, height) - 1) / 2));
    if (radius <= 0) {
      display.rectangle(x, y, width, height);
      return;
    }
    display.rectangle(x + radius, y, width - 2 * radius, height);
    display.rectangle(x, y + radius, width, height - 2 * radius);
    [x + radius, x + width - radius - 1].forEach(function (centreX) {
      [y + radius, y + height - radius - 1].forEach(function (centreY) {
        display.circle(centreX, centreY, radius);
      });
    });
  }

  /** A frame of `thickness` pixels inside the rectangle, its corners cut to `radius`: an outer fill and an inner one. */
  function roundedFrame(
    display,
    x,
    y,
    width,
    height,
    radius,
    thickness,
    framePen,
    innerPen,
  ) {
    display.setPen(framePen);
    roundedRectangle(display, x, y, width, height, radius);
    display.setPen(innerPen);
    roundedRectangle(
      display,
      x + thickness,
      y + thickness,
      width - 2 * thickness,
      height - 2 * thickness,
      Math.max(radius - thickness, 0),
    );
  }

  /** Text whose glyph rows 1 to 5 (bitmap6's capitals) sit centred on `centreY`. */
  function textCentredOn(display, text, x, centreY, scale) {
    display.text(text, x, centreY - Math.round(3.5 * scale), 4096, scale);
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Components

  var STATUS_PENS = {
    ok: ["ok", "on_ok"],
    warn: ["warn", "on_warn"],
    fail: ["fail", "on_fail"],
    pending: ["pending", "on_pending"],
  };
  var BADGE_HEIGHT = 26,
    BADGE_PADDING = 10,
    LABEL_SCALE = 2;
  var BADGE_LABELS = [
    "checking",
    "OK",
    "not found",
    "no driver",
    "no response",
  ];

  function badgeWidth(display) {
    var widest = 0;
    BADGE_LABELS.forEach(function (label) {
      widest = Math.max(widest, display.measureText(label, LABEL_SCALE));
    });
    return widest + 2 * BADGE_PADDING;
  }

  /** StatusBadge: a fixed-width pill-less badge, radius-sm, label centred in the matching on- colour. */
  function statusBadge(display, pen, x, y, label, status, width) {
    var pair = STATUS_PENS[status];
    width = width || badgeWidth(display);
    display.setPen(pen[pair[0]]);
    roundedRectangle(display, x, y, width, BADGE_HEIGHT, 4);
    display.setPen(pen[pair[1]]);
    var labelWidth = display.measureText(label, LABEL_SCALE);
    display.text(
      label,
      x + Math.floor((width - labelWidth) / 2),
      y + Math.floor((BADGE_HEIGHT - LABEL_SCALE * 6) / 2),
      4096,
      LABEL_SCALE,
    );
    return width;
  }

  var CHECK_ROWS_TOP = 80,
    CHECK_ROW_PITCH = 34,
    CHECK_NAME_SCALE = 3;

  function checkRow(display, pen, rowIndex, name, label, status) {
    var rowTop = CHECK_ROWS_TOP + rowIndex * CHECK_ROW_PITCH;
    var width = badgeWidth(display);
    display.setPen(pen.ink);
    display.text(
      name,
      MARGIN,
      rowTop + Math.floor((CHECK_ROW_PITCH - CHECK_NAME_SCALE * 6) / 2),
      SCREEN,
      CHECK_NAME_SCALE,
    );
    statusBadge(
      display,
      pen,
      SCREEN - MARGIN - width,
      rowTop + Math.floor((CHECK_ROW_PITCH - BADGE_HEIGHT) / 2),
      label,
      status,
      width,
    );
  }

  /** The verdict levels in order, best first, with the words the card shows. */
  var VERDICTS = [
    { level: "fresh", word: "Fresh", cat: "cat-fresh" },
    { level: "fair", word: "Fair", cat: "cat-fair" },
    { level: "stale", word: "Stale", cat: "cat-stale" },
    { level: "poor", word: "Poor", cat: "cat-poor" },
    { level: "foul", word: "Foul", cat: "cat-foul" },
  ];

  function verdictFor(level) {
    for (var index = 0; index < VERDICTS.length; index++)
      if (VERDICTS[index].level === level) return VERDICTS[index];
    throw new Error("no verdict level " + level);
  }

  /** VerdictScale: five equal steps; the current one is taller and in its colour, with a paw above it. */
  function verdictScale(display, pen, x, y, width, level) {
    var gap = 6,
      steps = VERDICTS.length,
      stepWidth = Math.floor((width - gap * (steps - 1)) / steps);
    VERDICTS.forEach(function (verdict, index) {
      var stepX = x + index * (stepWidth + gap);
      if (verdict.level === level) {
        display.setPen(pen["verdict_" + verdict.level]);
        display.rectangle(stepX, y + 16, stepWidth, 8);
        drawIcon(
          display,
          "paw",
          stepX + Math.floor((stepWidth - 14) / 2),
          y,
          2,
        );
      } else {
        display.setPen(pen.line_strong);
        display.rectangle(stepX, y + 18, stepWidth, 4);
      }
    });
    return 24;
  }

  /**
   * VerdictCard: the verdict at a glance, 432 by 90. The cat and the word in the level's colour, the five-step scale
   * in the top-right corner, and the reason and advice below the word.
   */
  function verdictCard(display, pen, x, y, width, height, props) {
    // With no level, a sleeping cat and Waiting, in ink-muted on surface-tile, because ink-faint never goes on a tile.
    var waiting = !props.level;
    var verdict = waiting ? null : verdictFor(props.level);
    var cat = waiting ? "cat-asleep" : verdict.cat;
    display.setPen(
      waiting ? pen.surface_tile : pen["verdict_" + verdict.level + "_wash"],
    );
    roundedRectangle(display, x, y, width, height, 16);
    var catScale = 3,
      catSize = iconSize(cat, catScale);
    var catX = x + 20,
      catY = y + Math.floor((height - catSize[1]) / 2);
    display.setPen(waiting ? pen.ink_muted : pen["verdict_" + verdict.level]);
    drawIcon(display, cat, catX, catY, catScale);
    var textX = catX + catSize[0] + 20;
    display.text(waiting ? "Waiting" : verdict.word, textX, y + 12, 4096, 5);
    if (!waiting)
      verdictScale(
        display,
        pen,
        x + width - 20 - 160,
        y + 15,
        160,
        verdict.level,
      );
    display.setPen(pen.ink);
    display.text(props.reason, textX, y + 50, 4096, 2);
    if (props.advice) {
      display.setPen(pen.ink_muted);
      display.setFont("bitmap8");
      display.text(props.advice, textX, y + 66, 4096, 2);
      display.setFont("bitmap6");
    }
  }

  /**
   * MetricTile: one quantity at a glance. Touching it opens that quantity's history. props.change, for pressure, is the
   * change over the last 3 hours, drawn before the trend arrow.
   */
  function metricTile(display, pen, x, y, width, height, props) {
    display.setPen(props.pressed ? pen.surface_pressed : pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    display.setPen(pen["series_" + props.quantity]);
    drawIcon(display, props.quantity, x + 12, y + 12, 2);
    display.setPen(pen.ink_muted);
    textCentredOn(display, props.label, x + 12 + 26 + 8, y + 12 + 13, 2);
    if (props.trend) {
      drawIcon(display, "trend-" + props.trend, x + width - 12 - 14, y + 18, 2);
    }
    if (props.change) {
      textCentredOn(
        display,
        props.change,
        x + width - 12 - 14 - 6 - display.measureText(props.change, 2),
        y + 12 + 13,
        2,
      );
    }
    // props.settling, [seconds left, seconds in all], puts a settling meter where the value goes, as the Presto does.
    if (props.settling) {
      settlingMeter(
        display,
        pen,
        x + 12,
        y + height - 12 - 36,
        width - 24,
        props.settling[0],
        props.settling[1],
      );
      return;
    }
    display.setPen(
      props.stale || props.value === "--" ? pen.ink_muted : pen.ink,
    );
    var valueY = y + height - 12 - 36;
    display.text(props.value, x + 12, valueY, 4096, 6);
    var valueWidth = display.measureText(props.value, 6);
    display.setPen(pen.ink_muted);
    display.text(
      props.unit,
      x + 12 + valueWidth + 8,
      valueY + 6 * 6 - 6 * 2,
      4096,
      2,
    );
  }

  /**
   * VerdictTile: one reading's own verdict on the Verdicts screen, 210 by 141: its icon, name and level word, the
   * reading, advice at stale and worse, and a VerdictScale along the bottom. props.level is null with no verdict.
   */
  function verdictTile(display, pen, x, y, width, height, props) {
    display.setPen(props.pressed ? pen.surface_pressed : pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    var centreY = y + 12 + 13;
    display.setPen(pen["series_" + props.quantity]);
    drawIcon(display, props.quantity, x + 12, y + 12, 2);
    display.setPen(pen.ink_muted);
    textCentredOn(display, props.label, x + 12 + 26 + 8, centreY, 2);
    var word = props.level ? verdictFor(props.level).word : "--";
    display.setPen(props.level ? pen.ink : pen.ink_muted);
    textCentredOn(
      display,
      word,
      x + width - 12 - display.measureText(word, 3),
      centreY,
      3,
    );
    display.setPen(pen.ink);
    display.text(props.reading, x + 12, y + 46, 4096, 3);
    if (props.advice) {
      display.setFont("bitmap8");
      display.text(props.advice, x + 12, y + 70, width - 24, 2);
      display.setFont("bitmap6");
    }
    verdictScale(
      display,
      pen,
      x + 12,
      y + height - 12 - 24,
      width - 24,
      props.level,
    );
  }

  /** A verdict tile at a metric tile's height, for a page of six, with no room for the advice. */
  function shortVerdictTile(display, pen, x, y, width, height, props) {
    display.setPen(props.pressed ? pen.surface_pressed : pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    var centreY = y + 8 + 13;
    display.setPen(pen["series_" + props.quantity]);
    drawIcon(display, props.quantity, x + 12, y + 8, 2);
    display.setPen(pen.ink_muted);
    textCentredOn(display, props.label, x + 12 + 26 + 8, centreY, 2);
    var word = props.level ? verdictFor(props.level).word : "--";
    display.setPen(props.level ? pen.ink : pen.ink_muted);
    textCentredOn(
      display,
      word,
      x + width - 12 - display.measureText(word, 2),
      centreY,
      2,
    );
    display.setPen(pen.ink);
    display.text(props.reading, x + 12, y + 36, 4096, 3);
    verdictScale(
      display,
      pen,
      x + 12,
      y + height - 8 - 24,
      width - 24,
      props.level,
    );
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Light, worked out as src/miasma/light.py works it out. The constants come from that module.

  var LIGHT = DATA.light;
  var XYZ_TO_SRGB = [
    [3.2404542, -1.5371385, -0.4985314],
    [-0.969266, 1.8760108, 0.041556],
    [0.0556434, -0.2040259, 1.0572252],
  ];

  /** CIE 1931 (x, y) of a blackbody, by Kim et al.'s cubic fit, from 1667 K to 25000 K. */
  function planckianXy(kelvin) {
    var inverse = 1000 / kelvin,
      x,
      y;
    if (kelvin <= 4000)
      x =
        -0.2661239 * Math.pow(inverse, 3) -
        0.2343589 * inverse * inverse +
        0.8776956 * inverse +
        0.17991;
    else
      x =
        -3.0258469 * Math.pow(inverse, 3) +
        2.1070379 * inverse * inverse +
        0.2226347 * inverse +
        0.24039;
    if (kelvin <= 2222)
      y =
        -1.1063814 * x * x * x -
        1.3481102 * x * x +
        2.18555832 * x -
        0.20219683;
    else if (kelvin <= 4000)
      y =
        -0.9549476 * x * x * x -
        1.37418593 * x * x +
        2.09137015 * x -
        0.16748867;
    else
      y =
        3.081758 * x * x * x - 5.8733867 * x * x + 3.75112997 * x - 0.37001483;
    return [x, y];
  }

  function encodeChannel(linear) {
    var encoded =
      linear <= 0.0031308
        ? 12.92 * linear
        : 1.055 * Math.pow(linear, 1 / 2.4) - 0.055;
    return Math.min(255, Math.max(0, Math.round(encoded * 255)));
  }

  /** The brightest sRGB colour with a chromaticity's hue: negatives clipped, the largest channel full. */
  function xyToRgb(x, y) {
    var xyz = [x, y, 1 - x - y];
    var linear = XYZ_TO_SRGB.map(function (row) {
      return Math.max(0, row[0] * xyz[0] + row[1] * xyz[1] + row[2] * xyz[2]);
    });
    var brightest = Math.max.apply(null, linear);
    return linear.map(function (channel) {
      return encodeChannel(channel / brightest);
    });
  }

  /** The colour of light at a colour temperature, as [r, g, b], clamped to the fit's range. */
  function cctColour(kelvin) {
    return xyToRgb.apply(
      null,
      planckianXy(
        Math.min(LIGHT.highestCct, Math.max(LIGHT.lowestCct, kelvin)),
      ),
    );
  }

  /** "warm", "neutral" or "cool", by EN 12464-1's colour appearance groups. */
  function describeCct(kelvin) {
    return kelvin < LIGHT.warmLimit
      ? "warm"
      : kelvin <= LIGHT.coolLimit
        ? "neutral"
        : "cool";
  }

  function formatCct(kelvin) {
    return String(Math.round(kelvin / 100) * 100);
  }

  function sumBands(irradiance, names) {
    return names.reduce(function (total, name) {
      return total + irradiance[name];
    }, 0);
  }

  function visibleIrradiance(irradiance) {
    return irradiance ? sumBands(irradiance, LIGHT.visibleChannels) : null;
  }

  function isDark(irradiance) {
    var total = visibleIrradiance(irradiance);
    return total !== null && total < LIGHT.darkLimit;
  }

  /** The 450 nm and 475 nm bands' share of the visible bands, or null for a saturated or empty reading. */
  function blueShare(irradiance) {
    var total = visibleIrradiance(irradiance);
    return total === null || total <= 0
      ? null
      : sumBands(irradiance, LIGHT.blueChannels) / total;
  }

  /** The verdict level for a blue share: less blue is better. */
  function lightLevel(share) {
    if (share === null) return null;
    for (var index = 0; index < LIGHT.blueShareLimits.length; index++) {
      if (share <= LIGHT.blueShareLimits[index][1])
        return LIGHT.blueShareLimits[index][0];
    }
    return "foul";
  }

  /** Each band's estimate over its width, in mW/m2 per nm: a coarse spectrum whose bands compare. */
  function spectralDensity(irradiance) {
    var density = {};
    LIGHT.bands.forEach(function (band) {
      density[band[0]] = irradiance[band[0]] / band[2];
    });
    return density;
  }

  var LIGHT_STATE_WORDS = {
    dark: "dark",
    bright: "bright",
    coloured: "coloured",
    missing: "",
    unmeasured: "",
  };

  /**
   * LightTile: the light's colour temperature on Home, on the dark spectrum well in both themes, with the number and
   * the icon in the light's own colour. props.state is "reading", "dark", "bright", "coloured", "missing", or
   * "unmeasured" while Miasma has no matrix from the bands to a colour temperature.
   */
  function lightTile(display, pen, x, y, width, height, props) {
    var state = props.state || "reading";
    display.setPen(props.pressed ? pen.spectrum_pressed : pen.spectrum_well);
    roundedRectangle(display, x, y, width, height, 8);
    var lightPen = pen.spectrum_ink_faint;
    if (state === "reading")
      lightPen = display.createPen.apply(display, cctColour(props.kelvin));
    else if (state === "coloured" && props.colour)
      lightPen = display.createPen.apply(display, props.colour);
    display.setPen(lightPen);
    drawIcon(display, "light", x + 12, y + 12, 2);
    display.setPen(pen.spectrum_ink_muted);
    textCentredOn(
      display,
      props.label || "Light",
      x + 12 + 26 + 8,
      y + 12 + 13,
      2,
    );
    var descriptor =
      state === "reading"
        ? describeCct(props.kelvin)
        : LIGHT_STATE_WORDS[state];
    if (descriptor) {
      textCentredOn(
        display,
        descriptor,
        x + width - 12 - display.measureText(descriptor, 2),
        y + 12 + 13,
        2,
      );
    }
    var value = state === "reading" ? formatCct(props.kelvin) : "--";
    var valueY = y + height - 12 - 36;
    display.setPen(state === "reading" ? lightPen : pen.spectrum_ink_faint);
    display.text(value, x + 12, valueY, 4096, 6);
    display.setPen(pen.spectrum_ink_muted);
    display.text(
      "K",
      x + 12 + display.measureText(value, 6) + 8,
      valueY + 6 * 6 - 6 * 2,
      4096,
      2,
    );
  }

  var BAR_WIDTH = 24,
    BAR_GAP = 8,
    INFRARED_GAP = 18;

  /**
   * SpectrumChart: one bar per AS7343 band on the spectrum well, each in the colour of its light, scaled to the
   * brightest visible band. The infrared band is an outline; past the top it shows an arrow. A bracket marks the blue
   * bands that the light verdict counts. props.irradiance is the wrapper's estimates, or null; props.message replaces
   * the bars.
   */
  function spectrumChart(display, pen, x, y, width, height, props) {
    var bands = LIGHT.bands,
      count = bands.length;
    var chartWidth = count * BAR_WIDTH + (count - 2) * BAR_GAP + INFRARED_GAP;
    var left = x + Math.floor((width - chartWidth) / 2);
    var blueLabelTop = y + height - 12,
      bracketY = blueLabelTop - 10;
    var labelRows = [bracketY - 8 - 12 - 16, bracketY - 8 - 12];
    var baselineY = labelRows[0] - 8,
      barsHeight = baselineY - y;
    function barX(index) {
      return (
        left +
        index * (BAR_WIDTH + BAR_GAP) +
        (index === count - 1 ? INFRARED_GAP - BAR_GAP : 0)
      );
    }

    var density =
      props.irradiance && !props.message
        ? spectralDensity(props.irradiance)
        : null;
    var brightest = 0;
    if (density)
      bands.slice(0, count - 1).forEach(function (band) {
        brightest = Math.max(brightest, density[band[0]]);
      });
    bands.forEach(function (band, index) {
      var bandX = barX(index),
        infrared = index === count - 1;
      if (brightest > 0) {
        var share = density[band[0]] / brightest,
          clipped = share > 1;
        var barHeight = Math.max(
            2,
            Math.round(Math.min(1, share) * barsHeight),
          ),
          top = baselineY - barHeight;
        display.setPen(pen["band_" + band[1]]);
        if (infrared) {
          display.rectangle(bandX, top, 2, barHeight);
          display.rectangle(bandX + BAR_WIDTH - 2, top, 2, barHeight);
          if (clipped) drawIcon(display, "trend-up", bandX + 5, top + 4, 2);
          else display.rectangle(bandX, top, BAR_WIDTH, 2);
        } else {
          display.rectangle(bandX, top, BAR_WIDTH, barHeight);
          display.setPen(pen.spectrum_ink);
          display.rectangle(bandX, top, BAR_WIDTH, 2);
        }
      }
      display.setPen(pen.spectrum_ink_muted);
      var label = String(band[1]);
      display.text(
        label,
        bandX + Math.floor((BAR_WIDTH - display.measureText(label, 2)) / 2),
        labelRows[index % 2],
        4096,
        2,
      );
    });
    display.setPen(pen.spectrum_ink_muted);
    display.rectangle(left, baselineY, chartWidth, 2);
    if (brightest <= 0) {
      var message = props.message || "No light to read";
      display.setFont("bitmap8");
      var messageWidth = display.measureText(message, 2);
      display.text(
        message,
        left + Math.floor((chartWidth - messageWidth) / 2),
        y + Math.floor((barsHeight - 16) / 2),
        4096,
        2,
      );
      display.setFont("bitmap6");
    }
    var blueIndices = [];
    bands.forEach(function (band, index) {
      if (LIGHT.blueChannels.indexOf(band[0]) >= 0) blueIndices.push(index);
    });
    var bracketLeft = barX(blueIndices[0]),
      bracketRight = barX(blueIndices[blueIndices.length - 1]) + BAR_WIDTH;
    display.rectangle(bracketLeft, bracketY, bracketRight - bracketLeft, 2);
    display.rectangle(bracketLeft, bracketY - 6, 2, 6);
    display.rectangle(bracketRight - 2, bracketY - 6, 2, 6);
    var blueWidth = display.measureText("Blue", 2);
    display.text(
      "Blue",
      bracketLeft + Math.floor((bracketRight - bracketLeft - blueWidth) / 2),
      blueLabelTop,
      4096,
      2,
    );
  }

  /** PawDots: which page this is. The current page is a paw in lime-ink; the others are pips in ink-faint. */
  function pawDots(display, pen, rightX, centreY, pages, current) {
    var size = 14,
      gap = 8,
      totalWidth = pages * size + (pages - 1) * gap;
    var startX = rightX - totalWidth;
    for (var page = 0; page < pages; page++) {
      display.setPen(page === current ? pen.lime_ink : pen.ink_faint);
      drawIcon(
        display,
        page === current ? "paw" : "pip",
        startX + page * (size + gap),
        centreY - size / 2,
        2,
      );
    }
    return totalWidth;
  }

  /** ScreenHeader for the new screens: a title row at the top margin, with optional icon, aside and page dots. */
  function screenHeader(display, pen, props) {
    var top = props.top === undefined ? MARGIN : props.top;
    var x = MARGIN,
      centreY = top + 12;
    if (props.icon) {
      display.setPen(pen[props.iconPen || "ink"]);
      drawIcon(display, props.icon, x, centreY - 13, 2);
      x += 26 + 12;
    }
    display.setPen(pen.ink);
    textCentredOn(display, props.title, x, centreY, 3);
    x += display.measureText(props.title, 3) + 12;
    if (props.aside) {
      // Bottoms aligned: the title's capitals end 18 px below its top, the aside's 12 px below its own.
      var titleTop = centreY - Math.round(3.5 * 3);
      display.setPen(pen.ink_muted);
      display.text(props.aside, x, titleTop + 6 * 3 - 6 * 2, 4096, 2);
    }
    if (props.pages)
      pawDots(
        display,
        pen,
        SCREEN - MARGIN,
        centreY,
        props.pages,
        props.page || 0,
      );
  }

  /** SegmentedControl: one choice from two to four. The chosen segment is a lime fill; the track is surface-tile. */
  function segmentedControl(
    display,
    pen,
    x,
    y,
    width,
    height,
    labels,
    selected,
    pressed,
  ) {
    display.setPen(pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    var segmentWidth = Math.floor(width / labels.length);
    labels.forEach(function (label, index) {
      var segmentX = x + index * segmentWidth;
      if (index === selected) {
        display.setPen(pen.lime);
        roundedRectangle(
          display,
          segmentX + 4,
          y + 4,
          segmentWidth - 8,
          height - 8,
          4,
        );
      } else if (index === pressed) {
        display.setPen(pen.surface_pressed);
        roundedRectangle(
          display,
          segmentX + 4,
          y + 4,
          segmentWidth - 8,
          height - 8,
          4,
        );
      }
      display.setPen(index === selected ? pen.on_lime : pen.ink_muted);
      var labelWidth = display.measureText(label, 2);
      textCentredOn(
        display,
        label,
        segmentX + Math.floor((segmentWidth - labelWidth) / 2),
        y + height / 2,
        2,
      );
    });
  }

  /** Button: primary is lime with on-lime text, at most one per screen; secondary sits on surface-tile. */
  function button(display, pen, x, y, label, variant, pressed) {
    var height = 48,
      width = Math.max(display.measureText(label, 2) + 48, 96);
    var primary = variant === "primary";
    display.setPen(
      primary
        ? pressed
          ? pen.lime_wash
          : pen.lime
        : pressed
          ? pen.surface_pressed
          : pen.surface_tile,
    );
    roundedRectangle(display, x, y, width, height, 8);
    display.setPen(primary ? (pressed ? pen.lime_ink : pen.on_lime) : pen.ink);
    textCentredOn(display, label, x + 24, y + height / 2, 2);
    return width;
  }

  /** Notice: a sentence that wants attention, in bitmap8 so it keeps its lowercase. */
  function notice(display, pen, x, y, width, props) {
    var tone = props.tone || "warn";
    var fill = tone === "warn" ? pen.warn_wash : pen.surface_tile;
    var textPen = pen.ink;
    var iconPen = tone === "warn" ? pen.warn_ink : pen[props.iconPen || "ink"];
    var iconName = props.icon || "cat-alert";
    var iconScale = 2,
      iconWidth = iconSize(iconName, iconScale)[0];
    display.setFont("bitmap8");
    var textX = x + 16 + iconWidth + 12,
      textWidth = width - (textX - x) - 16;
    var lineCount = countLines(display, props.text, textWidth, 2);
    var height = Math.max(16 + lineCount * 18 - 2 + 16, props.minHeight || 58);
    display.setPen(fill);
    roundedRectangle(display, x, y, width, height, 8);
    display.setPen(iconPen);
    drawIcon(
      display,
      iconName,
      x + 16,
      y + Math.floor((height - iconSize(iconName, iconScale)[1]) / 2),
      iconScale,
    );
    display.setPen(textPen);
    display.text(
      props.text,
      textX,
      y + Math.floor((height - (lineCount * 18 - 2)) / 2),
      textWidth,
      2,
    );
    display.setFont("bitmap6");
    return height;
  }

  /**
   * TileNotice: Home's notice, the size of a tile, in the light tile's place for the first 5 s of each minute. An icon
   * and a short label along the top, as on a reading's tile, and one short line of prose below.
   */
  function tileNotice(display, pen, x, y, width, height, props) {
    var warn = (props.tone || "warn") === "warn";
    var iconName = props.icon || "cat-alert";
    display.setPen(warn ? pen.warn_wash : pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    var size = iconSize(iconName, 2);
    display.setPen(warn ? pen.warn_ink : pen[props.iconPen || "ink_muted"]);
    drawIcon(
      display,
      iconName,
      x + 12,
      y + 12 + Math.floor((26 - size[1]) / 2),
      2,
    );
    display.setPen(pen.ink);
    display.text(props.label, x + 12 + size[0] + 8, y + 12 + 13 - 7, 4096, 2);
    display.setFont("bitmap8");
    display.text(props.text, x + 12, y + 12 + 26 + 10, width - 24, 2);
    display.setFont("bitmap6");
  }

  function countLines(display, text, wrap, scale) {
    var lines = 1,
      offset = 0,
      words = text.split(" "),
      space = display.measureCharacter(" ", scale) + scale;
    words.forEach(function (word) {
      var wordWidth = display.measureText(word, scale) + scale;
      if (offset !== 0 && offset + wordWidth > wrap) {
        lines++;
        offset = 0;
      }
      offset += wordWidth + space;
    });
    return lines;
  }

  /** SettlingMeter: a countdown for a reading that is not ready yet, such as the PMSA003I's 30 s. */
  function settlingMeter(display, pen, x, y, width, secondsLeft, secondsTotal) {
    // ink-muted, because the meter sits in a tile and ink-faint never goes on surface-tile.
    display.setPen(pen.ink_muted);
    display.text("settling, " + secondsLeft + " s left", x, y, 4096, 2);
    var trackY = y + 22,
      done = Math.round((width - 14) * (1 - secondsLeft / secondsTotal));
    display.setPen(pen.line);
    display.rectangle(x, trackY + 5, width, 4);
    display.setPen(pen.ink_muted);
    display.rectangle(x, trackY + 5, done, 4);
    drawIcon(display, "paw", x + done, trackY, 2);
  }

  /** HistoryChart: one bar per sample, oldest on the left, in the quantity's series colour; the newest in ink. */
  function historyChart(display, pen, x, y, width, height, props) {
    var samples = props.samples,
      minimum = props.minimum,
      maximum = props.maximum;
    var barGap = 1,
      barWidth = Math.floor(
        (width - (samples.length - 1) * barGap) / samples.length,
      );
    var usedWidth = samples.length * barWidth + (samples.length - 1) * barGap;
    var left = x + (width - usedWidth);
    (props.gridlines || []).forEach(function (value) {
      var lineY =
        y +
        height -
        Math.floor(((value - minimum) * height) / (maximum - minimum));
      display.setPen(pen.line);
      display.rectangle(x, lineY, width, 2);
      display.setPen(pen.ink_faint);
      var label = String(value);
      display.text(label, x, lineY - 16, 4096, 2);
    });
    samples.forEach(function (sample, index) {
      if (sample === null) return;
      var clamped = Math.min(Math.max(sample, minimum), maximum);
      var barHeight = Math.max(
        2,
        Math.floor(((clamped - minimum) * height) / (maximum - minimum)),
      );
      display.setPen(
        index === samples.length - 1
          ? pen.ink
          : pen["series_" + props.quantity],
      );
      display.rectangle(
        left + index * (barWidth + barGap),
        y + height - barHeight,
        barWidth,
        barHeight,
      );
    });
    display.setPen(pen.line_strong);
    display.rectangle(x, y + height, width, 2);
    display.setPen(pen.ink_faint);
    display.text(props.startLabel, x, y + height + 10, 4096, 2);
    var endWidth = display.measureText(props.endLabel, 2);
    display.text(
      props.endLabel,
      x + width - endWidth,
      y + height + 10,
      4096,
      2,
    );
  }

  /** QuantityPicker: chips along the bottom of the history screen, one per quantity, the chosen one framed in lime-ink. */
  function quantityPicker(display, pen, x, y, width, quantities, selected) {
    var gap = 7,
      chipWidth = Math.floor(
        (width - gap * (quantities.length - 1)) / quantities.length,
      ),
      chipHeight = 56;
    quantities.forEach(function (quantity, index) {
      var chipX = x + index * (chipWidth + gap);
      if (index === selected)
        roundedFrame(
          display,
          chipX,
          y,
          chipWidth,
          chipHeight,
          8,
          4,
          pen.lime_ink,
          pen.surface_tile,
        );
      else {
        display.setPen(pen.surface_tile);
        roundedRectangle(display, chipX, y, chipWidth, chipHeight, 8);
      }
      display.setPen(pen["series_" + quantity]);
      drawIcon(
        display,
        quantity,
        chipX + Math.floor((chipWidth - 26) / 2),
        y + Math.floor((chipHeight - 26) / 2),
        2,
      );
    });
  }

  /** ReadoutRow, exactly as miasma.live_readout_screen lays it out, in the design system's colours. */
  var READOUT = {
    margin: 12,
    rowsTop: 44,
    linePitch: 16,
    padding: 2,
    gap: 4,
    nameGap: 12,
  };

  function readoutLayout(display, rows) {
    var widest = 0;
    rows.forEach(function (row) {
      widest = Math.max(widest, display.measureText(row.name, 2));
    });
    var top = READOUT.rowsTop,
      tops = [],
      heights = [];
    rows.forEach(function (row) {
      var height = row.lines.length * READOUT.linePitch + 2 * READOUT.padding;
      tops.push(top);
      heights.push(height);
      top += height + READOUT.gap;
    });
    return {
      valueX: READOUT.margin + widest + READOUT.nameGap,
      tops: tops,
      heights: heights,
    };
  }

  function readoutRow(display, pen, layout, index, row) {
    var top = layout.tops[index],
      height = layout.heights[index];
    display.setClip(READOUT.margin / 2, top, SCREEN - READOUT.margin, height);
    display.setPen(pen.surface_well);
    display.rectangle(READOUT.margin / 2, top, SCREEN - READOUT.margin, height);
    var namePen =
      row.status === "live"
        ? pen.ok_ink
        : row.status === "failed"
          ? pen.fail_ink
          : pen.ink_faint;
    var linesPen =
      row.status === "live"
        ? pen.ink
        : row.status === "failed"
          ? pen.fail_ink
          : pen.ink_faint;
    var textOffset = (READOUT.linePitch - 12) / 2;
    display.setPen(namePen);
    display.text(
      row.name,
      READOUT.margin,
      top + READOUT.padding + textOffset,
      4096,
      2,
    );
    display.setPen(linesPen);
    row.lines.forEach(function (line, lineIndex) {
      display.text(
        line,
        layout.valueX,
        top + READOUT.padding + lineIndex * READOUT.linePitch + textOffset,
        4096,
        2,
      );
    });
    display.removeClip();
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Sample data, taken from the formatters in miasma.readout_probes and the tables in docs/The-application.md

  var SAMPLE = {
    checks: [
      ["PCA9548", "OK", "ok"],
      ["ICP-10125", "OK", "ok"],
      ["BME690", "OK", "ok"],
      ["SCD-41", "OK", "ok"],
      ["LSM6DSOX", "OK", "ok"],
      ["LIS3MDL", "OK", "ok"],
      ["PMSA003I", "no response", "fail"],
      ["AS7343", "OK", "ok"],
      ["DS3231", "checking", "pending"],
      ["AS3935", "checking", "pending"],
    ],
    readout: [
      { name: "ICP-10125", status: "live", lines: ["1013.25 hPa  21.4 C"] },
      {
        name: "BME690",
        status: "live",
        lines: ["21.9 C  47.8 %RH", "1013.31 hPa", "gas 84.2 kohm"],
      },
      {
        name: "SCD-41",
        status: "live",
        lines: ["612 ppm CO2", "22.1 C  46.9 %RH"],
      },
      {
        name: "LSM6DSOX",
        status: "live",
        lines: [
          "acc 0.04 -0.11 9.79 m/s2",
          "gyro 0.2 -0.4 0.1 dps",
          "chip 26.3 C",
        ],
      },
      { name: "LIS3MDL", status: "starting", lines: ["starting"] },
      {
        name: "PMSA003I",
        status: "waiting",
        lines: ["PM1 2  PM2.5 3  PM10 4 ug/m3", "settling, 23 s left"],
      },
      {
        name: "AS7343",
        status: "live",
        lines: [
          "mW/m2 at peak nm",
          "405 3.1  425 8.4  450 12.9",
          "475 15.2  515 22.7  550 26.0",
          "555 27.3  600 31.8  640 29.4",
          "690 18.6  745 9.2  855 41.5",
        ],
      },
      {
        name: "DS3231",
        status: "live",
        lines: ["2026-12-16 05:42:17 UTC", "chip 23.25 C"],
      },
      { name: "AS3935", status: "failed", lines: ["not found"] },
    ],
    co2Hour: [
      598, 601, 604, 603, 607, 611, 614, 612, 618, 623, 627, 631, 629, 636, 641,
      648, 652, 655, 661, 668, 672, 670, 677, 684, 689, 694, 701, 706, 712, 709,
      715, 722, 728, 731, 724, 716, 702, 688, 671, 659, 646, 638, 631, 626, 621,
      618, 616, 615, 613, 614, 612, 611, 613, 612, 610, 611, 612, 613, 612, 612,
    ],
    // The readings behind Home's poor sample: the light decides it.
    verdicts: [
      { quantity: "co2", label: "CO2", reading: "702 ppm", level: "fresh" },
      {
        quantity: "particles",
        label: "PM2.5",
        reading: "3 ug/m3",
        level: "fresh",
      },
      { quantity: "gas", label: "Gas", reading: "92.4 kohm", level: "fair" },
      {
        quantity: "light",
        label: "Light",
        reading: "23% blue",
        level: "poor",
        advice: "Use a warmer lamp",
        reason: "Blue light 23%",
      },
    ],
    // The AS7343 wrapper's estimates in mW/m2 for three lamps, worked out from CIE spectra through the datasheet's
    // band peaks and widths: a warm white LED at 150 lux, a cool white LED at 420 lux and a filament bulb at 120 lux.
    light: {
      warmLed: {
        kelvin: 2727,
        irradiance: {
          F1: 1.2,
          F2: 4.9,
          FZ: 37.9,
          F3: 22.5,
          F4: 47.6,
          F5: 70.3,
          FY: 210.1,
          FXL: 223.5,
          F6: 128.6,
          F7: 61.3,
          F8: 17.1,
          NIR: 0,
        },
      },
      coolLed: {
        kelvin: 6589,
        irradiance: {
          F1: 10.9,
          F2: 51.5,
          FZ: 368.4,
          F3: 166.1,
          F4: 211.3,
          F5: 245.5,
          FY: 610.3,
          FXL: 438.4,
          F6: 173.7,
          F7: 71.3,
          F8: 20.6,
          NIR: 0,
        },
      },
      bulb: {
        kelvin: 2848,
        irradiance: {
          F1: 8.5,
          F2: 8.8,
          FZ: 32.4,
          F3: 23.8,
          F4: 48.2,
          F5: 56.5,
          FY: 168.9,
          FXL: 178.9,
          F6: 136.7,
          F7: 182.5,
          F8: 232.5,
          NIR: 251.6,
        },
      },
    },
  };

  // -------------------------------------------------------------------------------------------------------------------
  // Screens

  function sensorCheckScreen(display, pen, options) {
    options = options || {};
    display.setPen(pen.surface);
    display.clear();
    display.setPen(pen.ink);
    display.text("Sensor check", MARGIN, MARGIN, SCREEN, 5);
    var checks = options.checks || SAMPLE.checks,
      finished = true,
      failed = false;
    checks.forEach(function (check, index) {
      checkRow(display, pen, index, check[0], check[1], check[2]);
      if (check[2] === "pending") finished = false;
      if (check[2] === "fail") failed = true;
    });
    var cat = finished ? (failed ? "cat-poor" : "cat-fresh") : "cat-asleep";
    display.setPen(
      finished ? (failed ? pen.fail_ink : pen.ok_ink) : pen.ink_faint,
    );
    drawIcon(display, cat, SCREEN - MARGIN - 38, MARGIN + 2, 2);
    if (finished) {
      display.setPen(pen.ink_muted);
      display.text(
        "Touch the screen to continue",
        MARGIN,
        SCREEN - MARGIN - 12,
        SCREEN,
        2,
      );
    }
  }

  function liveReadoutScreen(display, pen, options) {
    options = options || {};
    var rows = options.rows || SAMPLE.readout;
    display.setPen(pen.surface);
    display.clear();
    display.setPen(pen.ink);
    display.text("Live readout", READOUT.margin, READOUT.margin, 4096, 3);
    var version = "Miasma 0.1.0";
    display.setPen(pen.ink_faint);
    display.text(
      version,
      SCREEN - READOUT.margin - display.measureText(version, 2),
      READOUT.margin + 6,
      4096,
      2,
    );
    var layout = readoutLayout(display, rows);
    rows.forEach(function (row, index) {
      readoutRow(display, pen, layout, index, row);
    });
  }

  // The pages that sit side by side, in order: Home, Verdicts, History and Light. The live readout is not one of them.
  // Three taps on a page's header strip open it, and the next tap leaves it.
  var PAGES = 4;
  var TILE_WIDTH = 210,
    TILE_HEIGHT = 90,
    TILE_GUTTER = 12,
    CARD_TOP = 60,
    CARD_HEIGHT = 90;

  /** Where Home's tiles go: two columns of three under the verdict card, row by row. */
  function homeTileOrigin(column, row) {
    return [
      MARGIN + column * (TILE_WIDTH + TILE_GUTTER),
      CARD_TOP + CARD_HEIGHT + TILE_GUTTER + row * (TILE_HEIGHT + TILE_GUTTER),
    ];
  }

  function homeScreen(display, pen, options) {
    options = options || {};
    var level = options.level || "fresh";
    // At the poor level the sample's worst reading is the light: a cool white LED with 23% of its light blue.
    var light =
      options.light ||
      (level === "poor" ? SAMPLE.light.coolLed : SAMPLE.light.warmLed);
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, {
      title: "14:32",
      aside: "Wed 16 Dec",
      pages: PAGES,
      page: 0,
    });
    var reasons = {
      fresh: ["CO2 612 ppm  PM2.5 3", ""],
      fair: ["CO2 910 ppm  PM2.5 6", "Fine for now"],
      stale: ["CO2 1240 ppm", "Open a window"],
      poor: ["Blue light 23%", "Use a warmer lamp"],
      foul: ["PM2.5 88  gas spiking", "Air the room, go out"],
    }[level];
    verdictCard(
      display,
      pen,
      MARGIN,
      CARD_TOP,
      SCREEN - 2 * MARGIN,
      CARD_HEIGHT,
      { level: level, reason: reasons[0], advice: reasons[1] },
    );
    var co2 = {
      fresh: "612",
      fair: "910",
      stale: "1240",
      poor: "702",
      foul: "1420",
    }[level];
    var tiles = [
      [
        0,
        0,
        {
          quantity: "pressure",
          label: "Pressure",
          value: "1013",
          unit: "hPa",
          change: "+0.4",
          trend: "up",
        },
      ],
      [
        0,
        1,
        {
          quantity: "temperature",
          label: "Temp",
          value: "21.4",
          unit: "°C",
          trend: "up",
        },
      ],
      [
        0,
        2,
        {
          quantity: "humidity",
          label: "Humidity",
          value: "48",
          unit: "%RH",
          trend: "flat",
        },
      ],
      [
        1,
        0,
        {
          quantity: "co2",
          label: "CO2",
          value: co2,
          unit: "ppm",
          trend: level === "fresh" ? "down" : "up",
        },
      ],
      [
        1,
        1,
        {
          quantity: "particles",
          label: "PM2.5",
          value: level === "foul" ? "88" : "3",
          unit: "ug/m3",
          trend: "flat",
        },
      ],
    ];
    tiles.forEach(function (tile) {
      var origin = homeTileOrigin(tile[0], tile[1]);
      metricTile(
        display,
        pen,
        origin[0],
        origin[1],
        TILE_WIDTH,
        TILE_HEIGHT,
        tile[2],
      );
    });
    var lightOrigin = homeTileOrigin(1, 2);
    lightTile(
      display,
      pen,
      lightOrigin[0],
      lightOrigin[1],
      TILE_WIDTH,
      TILE_HEIGHT,
      { state: "reading", kelvin: light.kelvin },
    );
  }

  var VERDICT_TILE_HEIGHT = 141;

  /** The worst of some readings' levels, by the order of VERDICTS; readings with no level are left out. */
  function worstOf(readings) {
    var worst = null,
      worstIndex = -1;
    readings.forEach(function (reading) {
      if (!reading.level) return;
      var index = VERDICTS.indexOf(verdictFor(reading.level));
      if (index > worstIndex) {
        worst = reading;
        worstIndex = index;
      }
    });
    return worst;
  }

  /**
   * The Verdicts screen: the VerdictCard for the worst reading, as on Home, over a tile for each reading that feeds
   * the verdict, two by two. options.tiles is a list of VerdictTile props, each with an optional `reason` for the card.
   */
  function verdictsScreen(display, pen, options) {
    options = options || {};
    var tiles = options.tiles || SAMPLE.verdicts;
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, {
      title: "Verdicts",
      aside: "worst decides",
      pages: PAGES,
      page: 1,
    });
    var worst = worstOf(tiles);
    if (worst) {
      verdictCard(
        display,
        pen,
        MARGIN,
        CARD_TOP,
        SCREEN - 2 * MARGIN,
        CARD_HEIGHT,
        {
          level: worst.level,
          reason: worst.reason || worst.label + " " + worst.reading,
          advice: worst.advice,
        },
      );
    }
    tiles.forEach(function (tile, index) {
      var column = index % 2,
        row = Math.floor(index / 2);
      var top =
        CARD_TOP +
        CARD_HEIGHT +
        TILE_GUTTER +
        row * (VERDICT_TILE_HEIGHT + TILE_GUTTER);
      verdictTile(
        display,
        pen,
        MARGIN + column * (TILE_WIDTH + TILE_GUTTER),
        top,
        TILE_WIDTH,
        VERDICT_TILE_HEIGHT,
        tile,
      );
    });
  }

  var LIGHT_ADVICE = {
    fresh: "Warm light, little blue",
    fair: "Some blue in the light",
    stale: "Use a warmer lamp",
    poor: "Use a warmer lamp",
    foul: "Switch to a warm lamp",
  };

  /**
   * The Light screen: the light verdict, then the spectrum well with the colour temperature in its own colour and a bar
   * for each band. options.reading is { kelvin, irradiance }; options.state "dark" or "bright" replaces the verdict.
   */
  function lightScreen(display, pen, options) {
    options = options || {};
    var reading = options.reading || SAMPLE.light.warmLed;
    var state = options.state || "reading";
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, {
      title: "Light",
      icon: "light",
      iconPen: "series_light",
      pages: PAGES,
      page: 3,
    });
    var width = SCREEN - 2 * MARGIN;
    if (state === "reading") {
      var share = blueShare(reading.irradiance),
        level = lightLevel(share);
      verdictCard(display, pen, MARGIN, CARD_TOP, width, CARD_HEIGHT, {
        level: level,
        reason: "Blue light " + Math.round(share * 100) + "%",
        advice: LIGHT_ADVICE[level],
      });
    } else {
      notice(
        display,
        pen,
        MARGIN,
        CARD_TOP,
        width,
        state === "dark"
          ? {
              tone: "info",
              icon: "cat-asleep",
              iconPen: "ink_muted",
              minHeight: CARD_HEIGHT,
              text: "Too dark to judge the light. The cat approves.",
            }
          : {
              tone: "warn",
              icon: "cat-alert",
              minHeight: CARD_HEIGHT,
              text: "Too bright for the sensor at this gain. It will read again with less.",
            },
      );
    }
    var wellY = CARD_TOP + CARD_HEIGHT + TILE_GUTTER,
      wellHeight = SCREEN - MARGIN - wellY;
    display.setPen(pen.spectrum_well);
    roundedRectangle(display, MARGIN, wellY, width, wellHeight, 8);
    var value = state === "reading" ? formatCct(reading.kelvin) : "--";
    display.setPen(
      state === "reading"
        ? display.createPen.apply(display, cctColour(reading.kelvin))
        : pen.spectrum_ink_faint,
    );
    display.text(value, MARGIN + 16, wellY + 16, 4096, 10);
    display.setPen(pen.spectrum_ink_muted);
    display.text(
      "K",
      MARGIN + 16 + display.measureText(value, 10) + 8,
      wellY + 16 + 60 - 18,
      4096,
      3,
    );
    var descriptor =
      state === "reading"
        ? describeCct(reading.kelvin)
        : LIGHT_STATE_WORDS[state];
    display.setPen(pen.spectrum_ink);
    display.text(
      descriptor,
      MARGIN + width - 16 - display.measureText(descriptor, 3),
      wellY + 16,
      4096,
      3,
    );
    var chartTop = wellY + 16 + 60 + 20;
    spectrumChart(
      display,
      pen,
      MARGIN + 16,
      chartTop,
      width - 32,
      wellY + wellHeight - 16 - chartTop,
      {
        irradiance: state === "bright" ? null : reading.irradiance,
        message:
          state === "dark"
            ? "Too dark to read"
            : state === "bright"
              ? "Too bright to read"
              : undefined,
      },
    );
  }

  function historyScreen(display, pen, options) {
    options = options || {};
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, {
      title: "CO2",
      icon: "co2",
      iconPen: "series_co2",
      pages: PAGES,
      page: 2,
    });
    // The control ends a gutter short of the page dots: 4 dots of 14 px with 8 px gaps take 80 px.
    segmentedControl(
      display,
      pen,
      SCREEN - MARGIN - 80 - 16 - 120,
      MARGIN - 12,
      120,
      48,
      ["1 h", "24 h"],
      options.range === "day" ? 1 : 0,
    );
    display.setPen(pen.ink);
    display.text("612", MARGIN, 76, 4096, 6);
    display.setPen(pen.ink_muted);
    display.text(
      "ppm",
      MARGIN + display.measureText("612", 6) + 8,
      76 + 6 * 6 - 6 * 2,
      4096,
      2,
    );
    display.setPen(pen.ink_faint);
    display.text("min 598  max 731  last hour", MARGIN, 124, 4096, 2);
    historyChart(display, pen, MARGIN, 164, SCREEN - 2 * MARGIN, 186, {
      quantity: "co2",
      samples: SAMPLE.co2Hour,
      minimum: 400,
      maximum: 800,
      gridlines: [600, 700],
      startLabel: "-60 min",
      endLabel: "now",
    });
    quantityPicker(
      display,
      pen,
      MARGIN,
      SCREEN - MARGIN - 56,
      SCREEN - 2 * MARGIN,
      ["pressure", "temperature", "humidity", "co2", "particles", "gas"],
      3,
    );
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Mounting a preview

  /**
   * Draw into a canvas at device resolution and redraw whenever the page switches theme.
   * draw(display, pens) does the drawing; options.width and options.height size the buffer, options.zoom the CSS size.
   */
  function mount(target, draw, options) {
    options = options || {};
    var canvas =
      typeof target === "string" ? document.querySelector(target) : target;
    var width = options.width || SCREEN,
      height = options.height || SCREEN,
      zoom = options.zoom || 1;
    canvas.classList.add("mi-canvas");
    canvas.style.width = width * zoom + "px";
    canvas.style.maxWidth = "100%";
    function render() {
      var display = new Display(canvas, width, height);
      var pen = pens();
      display.setPen(
        options.background ? pen[options.background] : pen.surface,
      );
      display.clear();
      draw(display, pen);
      display.update();
    }
    render();
    new MutationObserver(render).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "class", "style"],
    });
    return render;
  }

  window.Miasma = {
    version: "1.0.0",
    screen: SCREEN,
    margin: MARGIN,
    Display: Display,
    quantise: function (hex) {
      return toHex(quantise(parseHex(hex)));
    },
    pens: pens,
    drawIcon: drawIcon,
    iconSize: iconSize,
    iconNames: Object.keys(DATA.icons),
    roundedRectangle: roundedRectangle,
    roundedFrame: roundedFrame,
    verdicts: VERDICTS,
    badgeLabels: BADGE_LABELS,
    statusBadge: statusBadge,
    badgeWidth: badgeWidth,
    checkRow: checkRow,
    readoutLayout: readoutLayout,
    readoutRow: readoutRow,
    screenHeader: screenHeader,
    pawDots: pawDots,
    verdictScale: verdictScale,
    verdictCard: verdictCard,
    verdictTile: verdictTile,
    shortVerdictTile: shortVerdictTile,
    metricTile: metricTile,
    lightTile: lightTile,
    spectrumChart: spectrumChart,
    light: {
      bands: LIGHT.bands,
      planckianXy: planckianXy,
      xyToRgb: xyToRgb,
      cctColour: cctColour,
      describeCct: describeCct,
      formatCct: formatCct,
      visibleIrradiance: visibleIrradiance,
      isDark: isDark,
      blueShare: blueShare,
      lightLevel: lightLevel,
      spectralDensity: spectralDensity,
    },
    segmentedControl: segmentedControl,
    button: button,
    notice: notice,
    tileNotice: tileNotice,
    settlingMeter: settlingMeter,
    historyChart: historyChart,
    quantityPicker: quantityPicker,
    screens: {
      sensorCheck: sensorCheckScreen,
      liveReadout: liveReadoutScreen,
      home: homeScreen,
      verdicts: verdictsScreen,
      history: historyScreen,
      light: lightScreen,
    },
    sample: SAMPLE,
    mount: mount,
  };
})();
