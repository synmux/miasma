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

  var DATA = {"fonts":{"Bitmap6":{"height":6,"max_width":6,"widths":[3,1,3,5,5,5,6,1,2,2,3,3,1,3,1,3,5,2,4,4,5,4,5,5,5,5,1,1,3,3,3,4,6,5,5,4,5,4,4,5,4,3,4,4,4,5,5,5,5,5,5,4,5,5,5,5,4,4,4,2,3,2,3,3,2,5,5,4,5,4,4,5,4,3,4,4,4,5,5,5,5,5,5,4,5,5,5,5,4,4,4,3,1,3,3,1,5,5,4,5,5,4,4,4,3],"data":[0,0,0,0,0,0,46,0,0,0,0,0,6,0,6,0,0,0,20,62,20,62,20,0,4,42,62,42,16,0,34,16,8,4,34,0,20,42,42,44,16,40,6,0,0,0,0,0,28,34,0,0,0,0,34,28,0,0,0,0,20,8,20,0,0,0,8,28,8,0,0,0,96,0,0,0,0,0,8,8,8,0,0,0,32,0,0,0,0,0,48,12,2,0,0,0,28,34,34,34,30,0,2,62,0,0,0,0,50,42,42,36,0,0,42,42,42,22,0,0,14,16,16,62,16,0,46,42,42,18,0,0,60,42,42,42,18,0,6,2,34,18,14,0,20,42,42,42,22,0,4,42,42,42,30,0,36,0,0,0,0,0,100,0,0,0,0,0,8,20,34,0,0,0,20,20,20,0,0,0,34,20,8,0,0,0,2,42,10,4,0,0,60,2,26,42,34,30,60,18,18,18,62,0,60,42,42,46,16,0,28,34,34,34,0,0,60,34,34,34,28,0,60,42,42,42,0,0,60,18,18,18,0,0,60,34,34,42,26,0,62,8,8,62,0,0,34,62,34,0,0,0,48,34,34,30,0,0,62,8,12,50,0,0,62,32,32,32,0,0,60,2,60,2,60,0,60,2,2,2,62,0,28,34,34,34,30,0,60,18,18,18,14,0,28,34,34,98,30,0,60,18,18,50,14,0,36,42,42,18,0,0,2,2,62,2,2,0,30,32,32,32,30,0,14,16,32,16,14,0,62,32,30,32,30,0,54,8,8,54,0,0,38,40,40,30,0,0,50,42,42,38,0,0,62,34,0,0,0,0,2,12,48,0,0,0,34,62,0,0,0,0,4,2,4,0,0,0,32,32,32,0,0,0,2,4,0,0,0,0,60,18,18,18,62,0,60,42,42,46,16,0,28,34,34,34,0,0,60,34,34,34,28,0,60,42,42,42,0,0,60,18,18,18,0,0,60,34,34,42,26,0,62,8,8,62,0,0,34,62,34,0,0,0,48,34,34,30,0,0,62,8,12,50,0,0,62,32,32,32,0,0,60,2,60,2,62,0,60,2,2,2,62,0,28,34,34,34,30,0,60,18,18,18,14,0,28,34,34,98,30,0,60,18,18,50,14,0,36,42,42,18,0,0,2,2,62,2,2,0,30,32,32,32,30,0,14,16,32,16,14,0,62,32,30,32,30,0,54,8,8,54,0,0,38,40,40,30,0,0,50,42,42,38,0,0,8,62,34,0,0,0,62,0,0,0,0,0,34,62,8,0,0,0,4,2,2,0,0,0,0,0,0,0,0,0,60,18,60,42,42,0,63,18,18,18,14,0,62,10,42,52,0,0,60,18,60,42,42,0,63,18,18,18,14,0,8,60,42,42,0,0,38,40,40,30,0,0,28,34,34,34,0,0,2,5,2,0,0,0,0,0,1,2,0,0,0,0,2,1,0,0,0,2,1,2,0,0,0,1,2,1,2,0,0,1,0,1,0,0,0,2,5,2,0,0,0,64,32,16,0,0,0,0,40,16,0,0]},"Bitmap8":{"height":8,"max_width":5,"widths":[3,1,3,5,4,4,4,1,3,3,3,3,2,3,2,4,4,3,4,4,4,4,4,4,4,4,1,2,3,3,3,4,4,4,4,4,4,4,4,4,4,3,4,4,4,5,4,4,4,4,4,4,5,4,4,5,4,4,4,2,4,2,3,3,4,4,4,4,4,4,4,4,4,3,4,4,3,5,4,4,4,4,4,4,4,4,4,5,4,4,4,3,1,3,4,1,5,4,4,5,4,4,4,4,3],"data":[0,0,0,0,0,95,0,0,0,0,3,0,3,0,0,40,124,40,124,40,36,122,47,18,0,102,16,8,102,0,54,73,73,124,0,3,0,0,0,0,28,34,65,0,0,65,34,28,0,0,84,56,84,0,0,16,56,16,0,0,128,96,0,0,0,16,16,16,0,0,96,96,0,0,0,96,24,6,1,0,62,65,65,62,0,66,127,64,0,0,98,81,73,70,0,33,73,77,51,0,24,22,17,127,0,79,73,73,49,0,60,74,73,48,0,1,97,25,7,0,54,73,73,54,0,6,73,41,30,0,51,0,0,0,0,128,108,0,0,0,16,40,68,0,0,40,40,40,0,0,68,40,16,0,0,2,81,9,6,0,62,73,85,94,0,126,9,9,126,0,127,73,73,54,0,62,65,65,34,0,127,65,65,62,0,127,73,73,65,0,127,9,9,1,0,62,65,73,121,0,127,8,8,127,0,65,127,65,0,0,48,64,64,63,0,127,8,20,99,0,127,64,64,64,0,127,2,4,2,127,127,2,4,127,0,62,65,65,62,0,127,9,9,6,0,62,65,33,94,0,127,9,25,102,0,70,73,73,49,0,1,1,127,1,1,63,64,64,63,0,127,64,32,31,0,63,64,32,64,63,119,8,8,119,0,71,72,72,63,0,113,73,69,67,0,127,65,0,0,0,1,6,24,96,0,65,127,0,0,0,4,2,4,0,0,64,64,64,0,0,1,1,0,0,0,32,84,84,120,0,127,68,68,56,0,56,68,68,40,0,56,68,68,127,0,56,84,84,88,0,126,9,9,2,0,24,164,164,124,0,127,4,4,120,0,4,125,64,0,0,96,128,128,125,0,127,16,40,68,0,1,127,64,0,0,124,4,120,4,120,124,4,4,120,0,56,68,68,56,0,252,36,36,24,0,24,36,36,252,0,124,8,4,4,0,72,84,84,36,0,62,68,68,32,0,60,64,64,124,0,124,64,32,28,0,60,64,32,64,60,108,16,16,108,0,28,160,160,124,0,100,84,76,0,0,8,62,65,0,0,127,0,0,0,0,65,62,8,0,0,8,4,8,4,0,0,0,0,0,0,126,9,127,73,73,126,36,36,24,0,126,9,73,54,0,32,84,120,84,88,127,36,36,24,0,8,126,73,65,0,71,72,72,63,0,56,68,68,40,0,2,5,2,0,0,0,0,1,2,0,0,0,2,1,0,0,2,1,2,0,0,1,2,1,2,0,1,0,1,0,0,2,5,2,0,0,128,64,0,0,0,0,160,64,0]}},"extraCharacters":["\u00c6","\u00de","\u00df","\u00e6","\u00fe","\u00a3","\u00a5","\u00a9","\u00b0"],"page194":{"\u00a1":"i","\u00a2":" ","\u00a3":"\u0085","\u00a4":" ","\u00a5":"\u0086","\u00a6":" ","\u00a7":"S","\u00a8":" ","\u00a9":"\u0087","\u00aa":"a","\u00ab":"<","\u00ac":" ","\u00ad":" ","\u00ae":"R","\u00af":" ","\u00b0":"\u0088","\u00b1":" ","\u00b2":"2","\u00b3":"3","\u00b4":" ","\u00b5":" ","\u00b6":" ","\u00b7":" ","\u00b8":" ","\u00b9":" ","\u00ba":" ","\u00bb":" ","\u00bc":" ","\u00bd":" ","\u00be":" ","\u00bf":" "},"icons":{"cat-fresh":["...#...........#...","...##.........##...","...###.......###...","...#############...","..###############..","..####.#####.####..","..###.#.###.#.###..","###################","..#######.#######..","#######.#.#.#######","...#####.#.#####...","....###########....","......#######......"],"cat-fair":["...#...........#...","...##.........##...","...###.......###...","...#############...","..###############..","..###..#####..###..","..###..#####..###..","###################","..#######.#######..","########.#.########","...#############...","....###########....","......#######......"],"cat-stale":["...#...........#...","...##.........##...","...###.......###...","...#############...","..###############..","..###############..","..##...#####...##..","###################","..#######.#######..","########...########","...#############...","....###########....","......#######......"],"cat-poor":["...#...........#...","...##.........##...","...###.......###...","...#############...","..##.#########.##..","..###.#######.###..","..###..#####..###..","###################","..#######.#######..","########...########","...####.###.####...","....###########....","......#######......"],"cat-foul":["...................","...................","..##...........##..","...#############...","..##.#########.##..","..###.#######.###..","..##.#########.##..","###################","..#####.#.#.#####..","#######.....#######","...#####...#####...","....###########....","......#######......"],"cat-asleep":["...#...........#...","...##.........##...","...###.......###...","...#############...","..###############..","..###.#.###.#.###..","..####.#####.####..","###################","..#######.#######..","########.#.########","...#############...","....###########....","......#######......"],"cat-alert":["..#.............#..","..##...........##..","...###.......###...","...#############...","..###..#####..###..","..###..#####..###..","..###..#####..###..","###################","..#######.#######..","#########.#########","...#############...","....###########....","......#######......"],"temperature":[".....###.....","....#...#....","....#.#.#....","....#.#.#.##.","....#.#.#....","....#.#.#.##.","....#.#.#....","...#..#..#...","..#..###..#..","..#.#####.#..","..#..###..#..","...#.....#...","....#####...."],"humidity":["......#......","......#......",".....###.....",".....###.....","....#####....","...#######...","..#########..","..#########..",".##.########.",".##.########.","..##.######..","...#######...",".....###....."],"pressure":[".............","....#####....","..##.....##..",".#.........#.",".#.#.....#.#.","#.......#...#","#......#....#","#.....#.....#","#....###....#",".#...###...#.",".#.........#.","..##.....##..","....#####...."],"co2":[".............",".....###.....","....#...#....","..###...###..",".#.........#.","#...........#","#...........#",".###########.",".............",".##..##..###.","#...#..#...#.","#...#..#..#..",".##..##..###."],"particles":[".............","..##.....#...","..##.........","........###..",".#......###..","........###..","....##.......","....##.....#.","..#..........",".........##..",".###.....##..",".###..#......",".###........."],"gas":[".............","...#...#...#.","..#...#...#..","..#...#...#..","...#...#...#.","....#...#...#","....#...#...#","...#...#...#.","..#...#...#..","..#...#...#..","...#...#...#.",".............","#############"],"light":["......#......",".#....#....#.","..#.......#..",".....###.....","....#####....","...#######...","##.#######.##","...#######...","....#####....",".....###.....","..#.......#..",".#....#....#.","......#......"],"lightning":["......#####..",".....#####...",".....####....","....####.....","...####......","..#########..","..########...","......###....",".....###.....","....###......","....##.......","...##........","...#........."],"clock":["....#####....","..##.....##..",".#....#....#.",".#....#....#.","#.....#.....#","#.....#.....#","#.....####..#","#...........#","#...........#",".#.........#.",".#.........#.","..##.....##..","....#####...."],"paw":["..#.#..","..#.#..","#.....#","#.###.#",".#####.",".#####.","..###.."],"pip":[".......",".......","..###..","..###..","..###..",".......","......."],"trend-up":["...#...","..###..",".#.#.#.","#..#..#","...#...","...#...","...#..."],"trend-down":["...#...","...#...","...#...","#..#..#",".#.#.#.","..###..","...#..."],"trend-flat":[".......","....#..",".....#.","#######",".....#.","....#..","......."]},"colourTokens":["surface","surface-well","surface-tile","surface-pressed","line","line-strong","ink","ink-muted","ink-faint","lime","on-lime","lime-ink","lime-wash","ok","on-ok","ok-ink","warn","on-warn","warn-ink","fail","on-fail","fail-ink","warn-wash","pending","on-pending","verdict-fresh","verdict-fresh-wash","verdict-fair","verdict-fair-wash","verdict-stale","verdict-stale-wash","verdict-poor","verdict-poor-wash","verdict-foul","verdict-foul-wash","series-temperature","series-humidity","series-pressure","series-co2","series-particles","series-gas","series-light","series-lightning"]};
  var SCREEN = 480;
  var MARGIN = 24;
  var COLOUR_TOKENS = DATA.colourTokens;

  // -------------------------------------------------------------------------------------------------------------------
  // Colour

  function parseHex(hex) {
    var digits = hex.trim().replace("#", "");
    if (digits.length === 3) digits = digits[0] + digits[0] + digits[1] + digits[1] + digits[2] + digits[2];
    return [parseInt(digits.slice(0, 2), 16), parseInt(digits.slice(2, 4), 16), parseInt(digits.slice(4, 6), 16)];
  }

  function parseCssColour(text) {
    var value = text.trim();
    if (value.charAt(0) === "#") return parseHex(value);
    var match = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/.exec(value);
    if (match) return [Math.round(+match[1]), Math.round(+match[2]), Math.round(+match[3])];
    return [255, 0, 255];
  }

  /** The colour the Presto's RGB565 framebuffer holds, each channel widened back to 8 bits. */
  function quantise(rgb) {
    var red = rgb[0] >> 3, green = rgb[1] >> 2, blue = rgb[2] >> 3;
    return [(red << 3) | (red >> 2), (green << 2) | (green >> 4), (blue << 3) | (blue >> 2)];
  }

  function toHex(rgb) {
    return "#" + rgb.map(function (channel) { return ("0" + channel.toString(16)).slice(-2); }).join("");
  }

  /** One pen per colour token for the theme the page shows now, named with underscores as in miasma_theme.Pens. */
  function pens(element) {
    var style = getComputedStyle(element || document.documentElement);
    var result = {};
    COLOUR_TOKENS.forEach(function (name) {
      var value = style.getPropertyValue("--" + name);
      result[name.replace(/-/g, "_")] = quantise(parseCssColour(value || "#ff00ff"));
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

  Display.prototype.createPen = function (red, green, blue) { return quantise([red, green, blue]); };
  Display.prototype.setPen = function (pen) { this.pen = pen; };
  Display.prototype.setFont = function (name) { this.font = name === "bitmap8" ? DATA.fonts.Bitmap8 : DATA.fonts.Bitmap6; };
  Display.prototype.setClip = function (x, y, width, height) {
    var left = Math.max(0, x), top = Math.max(0, y);
    this.clip = { x: left, y: top, w: Math.min(this.width, x + width) - left, h: Math.min(this.height, y + height) - top };
  };
  Display.prototype.removeClip = function () { this.clip = { x: 0, y: 0, w: this.width, h: this.height }; };

  Display.prototype.pixelSpan = function (x, y, length) {
    var clip = this.clip;
    if (y < clip.y || y >= clip.y + clip.h) return;
    var start = Math.max(x, clip.x), end = Math.min(x + length, clip.x + clip.w);
    for (var column = start; column < end; column++) {
      var offset = (y * this.width + column) * 4;
      this.pixels[offset] = this.pen[0];
      this.pixels[offset + 1] = this.pen[1];
      this.pixels[offset + 2] = this.pen[2];
      this.pixels[offset + 3] = 255;
    }
  };
  Display.prototype.pixel = function (x, y) { this.pixelSpan(x, y, 1); };
  Display.prototype.rectangle = function (x, y, width, height) {
    for (var row = 0; row < height; row++) this.pixelSpan(x, y + row, width);
  };
  Display.prototype.clear = function () { this.rectangle(this.clip.x, this.clip.y, this.clip.w, this.clip.h); };

  // PicoGraphics::circle, line for line, so a corner drawn here is the corner the Presto draws.
  Display.prototype.circle = function (centreX, centreY, radius) {
    var offsetX = radius, offsetY = 0, error = -radius;
    while (offsetX >= offsetY) {
      var lastOffsetY = offsetY;
      error += offsetY; offsetY++; error += offsetY;
      this.pixelSpan(centreX - offsetX, centreY + lastOffsetY, offsetX * 2 + 1);
      if (lastOffsetY !== 0) this.pixelSpan(centreX - offsetX, centreY - lastOffsetY, offsetX * 2 + 1);
      if (error >= 0 && offsetX !== lastOffsetY) {
        this.pixelSpan(centreX - lastOffsetY, centreY + offsetX, lastOffsetY * 2 + 1);
        if (offsetX !== 0) this.pixelSpan(centreX - lastOffsetY, centreY - offsetX, lastOffsetY * 2 + 1);
        error -= offsetX; offsetX--; error -= offsetX;
      }
    }
  };

  // PicoGraphics::line: spans for horizontal lines, then 16.16 fixed-point steps along the longer axis.
  Display.prototype.line = function (x1, y1, x2, y2) {
    if (y1 === y2) { this.pixelSpan(Math.min(x1, x2), y1, Math.abs(x2 - x1) + 1); return; }
    if (x1 === x2) { for (var y = Math.min(y1, y2); y <= Math.max(y1, y2); y++) this.pixel(x1, y); return; }
    var deltaX = x2 - x1, deltaY = y2 - y1, steps, x, yFixed, stepX, stepY;
    if (Math.abs(deltaX) > Math.abs(deltaY)) {
      steps = Math.abs(deltaX); stepX = deltaX < 0 ? -1 : 1; stepY = Math.trunc((deltaY * 65536) / steps);
      x = x1; yFixed = y1 * 65536;
      while (steps--) { this.pixel(x, yFixed >> 16); yFixed += stepY; x += stepX; }
    } else {
      steps = Math.abs(deltaY); stepY = deltaY < 0 ? -1 : 1; stepX = Math.trunc((deltaX * 65536) / steps);
      var xFixed = x1 * 65536; y = y1;
      while (steps--) { this.pixel(xFixed >> 16, y); xFixed += stepX; y += stepY; }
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
    for (var index = 0; index < text.length; index++) width += this.measureCharacter(text[index], scale) + scale;
    return width > 0 ? width - scale : 0;
  };

  Display.prototype.character = function (character, x, y, scale) {
    var index = glyphIndex(character);
    if (index < 0) return;
    var font = this.font, start = index * font.max_width;
    for (var column = 0; column < font.widths[index]; column++) {
      var bits = font.data[start + column];
      for (var row = 0; row < 8; row++) {
        if ((bits >> row) & 1) this.rectangle(x + column * scale, y + row * scale, scale, scale);
      }
    }
  };

  /** display.text(): words wrap at `wrap` pixels, "\n" breaks, and each line is (height + 1) * scale below the last. */
  Display.prototype.text = function (text, x, y, wrap, scale) {
    scale = scale || 2;
    wrap = wrap === undefined ? 4096 : wrap;
    var font = this.font, characterOffset = 0, lineOffset = 0;
    var spaceWidth = this.measureCharacter(" ", scale) + scale;
    var index = 0;
    while (index < text.length) {
      var nextSpace = text.indexOf(" ", index + 1); if (nextSpace < 0) nextSpace = text.length;
      var nextBreak = text.indexOf("\n", index + 1); if (nextBreak < 0) nextBreak = text.length;
      var wordEnd = Math.min(nextSpace, nextBreak), wordWidth = 0;
      for (var probe = index; probe < wordEnd; probe++) wordWidth += this.measureCharacter(text[probe], scale) + scale;
      if (characterOffset !== 0 && characterOffset + wordWidth > wrap) { characterOffset = 0; lineOffset += (font.height + 1) * scale; }
      for (var drawn = index; drawn < Math.min(wordEnd + 1, text.length); drawn++) {
        var character = text[drawn];
        if (character === "\n") { lineOffset += (font.height + 1) * scale; characterOffset = 0; }
        else if (character === " ") characterOffset += spaceWidth;
        else { this.character(character, x + characterOffset, y + lineOffset, scale); characterOffset += this.measureCharacter(character, scale) + scale; }
      }
      index = wordEnd + 1;
    }
  };

  Display.prototype.update = function () { this.context.putImageData(this.image, 0, 0); };

  // -------------------------------------------------------------------------------------------------------------------
  // Shared drawing helpers, the same as frontend/device/miasma_draw.py

  function drawIcon(display, name, x, y, scale) {
    var rows = DATA.icons[name];
    scale = scale || 1;
    rows.forEach(function (row, rowIndex) {
      var column = 0;
      while (column < row.length) {
        if (row[column] !== "#") { column++; continue; }
        var start = column;
        while (column < row.length && row[column] === "#") column++;
        display.rectangle(x + start * scale, y + rowIndex * scale, (column - start) * scale, scale);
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
    if (radius <= 0) { display.rectangle(x, y, width, height); return; }
    display.rectangle(x + radius, y, width - 2 * radius, height);
    display.rectangle(x, y + radius, width, height - 2 * radius);
    [x + radius, x + width - radius - 1].forEach(function (centreX) {
      [y + radius, y + height - radius - 1].forEach(function (centreY) { display.circle(centreX, centreY, radius); });
    });
  }

  /** A frame of `thickness` pixels inside the rectangle, its corners cut to `radius`: an outer fill and an inner one. */
  function roundedFrame(display, x, y, width, height, radius, thickness, framePen, innerPen) {
    display.setPen(framePen);
    roundedRectangle(display, x, y, width, height, radius);
    display.setPen(innerPen);
    roundedRectangle(display, x + thickness, y + thickness, width - 2 * thickness, height - 2 * thickness, Math.max(radius - thickness, 0));
  }

  /** Text whose glyph rows 1 to 5 (bitmap6's capitals) sit centred on `centreY`. */
  function textCentredOn(display, text, x, centreY, scale) {
    display.text(text, x, centreY - Math.round(3.5 * scale), 4096, scale);
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Components

  var STATUS_PENS = { ok: ["ok", "on_ok"], warn: ["warn", "on_warn"], fail: ["fail", "on_fail"], pending: ["pending", "on_pending"] };
  var BADGE_HEIGHT = 26, BADGE_PADDING = 10, LABEL_SCALE = 2;
  var BADGE_LABELS = ["checking", "OK", "not found", "no driver", "no response"];

  function badgeWidth(display) {
    var widest = 0;
    BADGE_LABELS.forEach(function (label) { widest = Math.max(widest, display.measureText(label, LABEL_SCALE)); });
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
    display.text(label, x + Math.floor((width - labelWidth) / 2), y + Math.floor((BADGE_HEIGHT - LABEL_SCALE * 6) / 2), 4096, LABEL_SCALE);
    return width;
  }

  var CHECK_ROWS_TOP = 80, CHECK_ROW_PITCH = 34, CHECK_NAME_SCALE = 3;

  function checkRow(display, pen, rowIndex, name, label, status) {
    var rowTop = CHECK_ROWS_TOP + rowIndex * CHECK_ROW_PITCH;
    var width = badgeWidth(display);
    display.setPen(pen.ink);
    display.text(name, MARGIN, rowTop + Math.floor((CHECK_ROW_PITCH - CHECK_NAME_SCALE * 6) / 2), SCREEN, CHECK_NAME_SCALE);
    statusBadge(display, pen, SCREEN - MARGIN - width, rowTop + Math.floor((CHECK_ROW_PITCH - BADGE_HEIGHT) / 2), label, status, width);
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
    for (var index = 0; index < VERDICTS.length; index++) if (VERDICTS[index].level === level) return VERDICTS[index];
    throw new Error("no verdict level " + level);
  }

  /** VerdictScale: five equal steps; the current one is taller and in its colour, with a paw above it. */
  function verdictScale(display, pen, x, y, width, level) {
    var gap = 6, steps = VERDICTS.length, stepWidth = Math.floor((width - gap * (steps - 1)) / steps);
    VERDICTS.forEach(function (verdict, index) {
      var stepX = x + index * (stepWidth + gap);
      if (verdict.level === level) {
        display.setPen(pen["verdict_" + verdict.level]);
        display.rectangle(stepX, y + 16, stepWidth, 8);
        drawIcon(display, "paw", stepX + Math.floor((stepWidth - 14) / 2), y, 2);
      } else {
        display.setPen(pen.line_strong);
        display.rectangle(stepX, y + 18, stepWidth, 4);
      }
    });
    return 24;
  }

  /** VerdictCard: the Home screen's first job, the verdict at a glance. */
  function verdictCard(display, pen, x, y, width, height, props) {
    var verdict = verdictFor(props.level);
    display.setPen(pen["verdict_" + verdict.level + "_wash"]);
    roundedRectangle(display, x, y, width, height, 16);
    var catScale = 5, catSize = iconSize(verdict.cat, catScale);
    var catX = x + 24, catY = y + 28;
    display.setPen(pen["verdict_" + verdict.level]);
    drawIcon(display, verdict.cat, catX, catY, catScale);
    var textX = catX + catSize[0] + 24;
    display.text(verdict.word, textX, y + 22, 4096, 10);
    display.setPen(pen.ink);
    display.text(props.reason, textX, y + 92, 4096, 2);
    if (props.advice) {
      display.setPen(pen.ink_muted);
      display.text(props.advice, textX, y + 110, 4096, 2);
    }
    verdictScale(display, pen, x + 24, y + height - 24 - 24, width - 48, verdict.level);
  }

  /** MetricTile: one quantity at a glance. Touching it opens that quantity's history. */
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
    display.setPen(props.stale ? pen.ink_faint : pen.ink);
    var valueY = y + height - 12 - 36;
    display.text(props.value, x + 12, valueY, 4096, 6);
    var valueWidth = display.measureText(props.value, 6);
    display.setPen(pen.ink_muted);
    display.text(props.unit, x + 12 + valueWidth + 8, valueY + 6 * 6 - 6 * 2, 4096, 2);
  }

  /** PawDots: which page this is. The current page is a paw in lime-ink; the others are pips in ink-faint. */
  function pawDots(display, pen, rightX, centreY, pages, current) {
    var size = 14, gap = 8, totalWidth = pages * size + (pages - 1) * gap;
    var startX = rightX - totalWidth;
    for (var page = 0; page < pages; page++) {
      display.setPen(page === current ? pen.lime_ink : pen.ink_faint);
      drawIcon(display, page === current ? "paw" : "pip", startX + page * (size + gap), centreY - size / 2, 2);
    }
    return totalWidth;
  }

  /** ScreenHeader for the new screens: a title row at the top margin, with optional icon, aside and page dots. */
  function screenHeader(display, pen, props) {
    var top = props.top === undefined ? MARGIN : props.top;
    var x = MARGIN, centreY = top + 12;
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
    if (props.pages) pawDots(display, pen, SCREEN - MARGIN, centreY, props.pages, props.page || 0);
  }

  /** SegmentedControl: one choice from two to four. The chosen segment is a lime fill; the track is surface-tile. */
  function segmentedControl(display, pen, x, y, width, height, labels, selected, pressed) {
    display.setPen(pen.surface_tile);
    roundedRectangle(display, x, y, width, height, 8);
    var segmentWidth = Math.floor(width / labels.length);
    labels.forEach(function (label, index) {
      var segmentX = x + index * segmentWidth;
      if (index === selected) {
        display.setPen(pen.lime);
        roundedRectangle(display, segmentX + 4, y + 4, segmentWidth - 8, height - 8, 4);
      } else if (index === pressed) {
        display.setPen(pen.surface_pressed);
        roundedRectangle(display, segmentX + 4, y + 4, segmentWidth - 8, height - 8, 4);
      }
      display.setPen(index === selected ? pen.on_lime : pen.ink_muted);
      var labelWidth = display.measureText(label, 2);
      textCentredOn(display, label, segmentX + Math.floor((segmentWidth - labelWidth) / 2), y + height / 2, 2);
    });
  }

  /** Button: primary is lime with on-lime text, at most one per screen; secondary sits on surface-tile. */
  function button(display, pen, x, y, label, variant, pressed) {
    var height = 48, width = Math.max(display.measureText(label, 2) + 48, 96);
    var primary = variant === "primary";
    display.setPen(primary ? (pressed ? pen.lime_wash : pen.lime) : pressed ? pen.surface_pressed : pen.surface_tile);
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
    var iconScale = 2, iconWidth = iconSize(iconName, iconScale)[0];
    display.setFont("bitmap8");
    var textX = x + 16 + iconWidth + 12, textWidth = width - (textX - x) - 16;
    var lineCount = countLines(display, props.text, textWidth, 2);
    var height = Math.max(16 + lineCount * 18 - 2 + 16, 58);
    display.setPen(fill);
    roundedRectangle(display, x, y, width, height, 8);
    display.setPen(iconPen);
    drawIcon(display, iconName, x + 16, y + Math.floor((height - iconSize(iconName, iconScale)[1]) / 2), iconScale);
    display.setPen(textPen);
    display.text(props.text, textX, y + Math.floor((height - (lineCount * 18 - 2)) / 2), textWidth, 2);
    display.setFont("bitmap6");
    return height;
  }

  function countLines(display, text, wrap, scale) {
    var lines = 1, offset = 0, words = text.split(" "), space = display.measureCharacter(" ", scale) + scale;
    words.forEach(function (word) {
      var wordWidth = display.measureText(word, scale) + scale;
      if (offset !== 0 && offset + wordWidth > wrap) { lines++; offset = 0; }
      offset += wordWidth + space;
    });
    return lines;
  }

  /** SettlingMeter: a countdown for a reading that is not ready yet, such as the PMSA003I's 30 s. */
  function settlingMeter(display, pen, x, y, width, secondsLeft, secondsTotal) {
    display.setPen(pen.ink_faint);
    display.text("settling, " + secondsLeft + " s left", x, y, 4096, 2);
    var trackY = y + 22, done = Math.round((width - 14) * (1 - secondsLeft / secondsTotal));
    display.setPen(pen.line);
    display.rectangle(x, trackY + 5, width, 4);
    display.setPen(pen.ink_muted);
    display.rectangle(x, trackY + 5, done, 4);
    drawIcon(display, "paw", x + done, trackY, 2);
  }

  /** HistoryChart: one bar per sample, oldest on the left, in the quantity's series colour; the newest in ink. */
  function historyChart(display, pen, x, y, width, height, props) {
    var samples = props.samples, minimum = props.minimum, maximum = props.maximum;
    var barGap = 1, barWidth = Math.floor((width - (samples.length - 1) * barGap) / samples.length);
    var usedWidth = samples.length * barWidth + (samples.length - 1) * barGap;
    var left = x + (width - usedWidth);
    (props.gridlines || []).forEach(function (value) {
      var lineY = y + height - Math.floor(((value - minimum) * height) / (maximum - minimum));
      display.setPen(pen.line);
      display.rectangle(x, lineY, width, 2);
      display.setPen(pen.ink_faint);
      var label = String(value);
      display.text(label, x, lineY - 16, 4096, 2);
    });
    samples.forEach(function (sample, index) {
      if (sample === null) return;
      var clamped = Math.min(Math.max(sample, minimum), maximum);
      var barHeight = Math.max(2, Math.floor(((clamped - minimum) * height) / (maximum - minimum)));
      display.setPen(index === samples.length - 1 ? pen.ink : pen["series_" + props.quantity]);
      display.rectangle(left + index * (barWidth + barGap), y + height - barHeight, barWidth, barHeight);
    });
    display.setPen(pen.line_strong);
    display.rectangle(x, y + height, width, 2);
    display.setPen(pen.ink_faint);
    display.text(props.startLabel, x, y + height + 10, 4096, 2);
    var endWidth = display.measureText(props.endLabel, 2);
    display.text(props.endLabel, x + width - endWidth, y + height + 10, 4096, 2);
  }

  /** QuantityPicker: chips along the bottom of the history screen, one per quantity, the chosen one framed in lime-ink. */
  function quantityPicker(display, pen, x, y, width, quantities, selected) {
    var gap = 7, chipWidth = Math.floor((width - gap * (quantities.length - 1)) / quantities.length), chipHeight = 56;
    quantities.forEach(function (quantity, index) {
      var chipX = x + index * (chipWidth + gap);
      if (index === selected) roundedFrame(display, chipX, y, chipWidth, chipHeight, 8, 4, pen.lime_ink, pen.surface_tile);
      else { display.setPen(pen.surface_tile); roundedRectangle(display, chipX, y, chipWidth, chipHeight, 8); }
      display.setPen(pen["series_" + quantity]);
      drawIcon(display, quantity, chipX + Math.floor((chipWidth - 26) / 2), y + Math.floor((chipHeight - 26) / 2), 2);
    });
  }

  /** ReadoutRow, exactly as miasma.live_readout_screen lays it out, in the design system's colours. */
  var READOUT = { margin: 12, rowsTop: 44, linePitch: 16, padding: 2, gap: 4, nameGap: 12 };

  function readoutLayout(display, rows) {
    var widest = 0;
    rows.forEach(function (row) { widest = Math.max(widest, display.measureText(row.name, 2)); });
    var top = READOUT.rowsTop, tops = [], heights = [];
    rows.forEach(function (row) {
      var height = row.lines.length * READOUT.linePitch + 2 * READOUT.padding;
      tops.push(top); heights.push(height); top += height + READOUT.gap;
    });
    return { valueX: READOUT.margin + widest + READOUT.nameGap, tops: tops, heights: heights };
  }

  function readoutRow(display, pen, layout, index, row) {
    var top = layout.tops[index], height = layout.heights[index];
    display.setClip(READOUT.margin / 2, top, SCREEN - READOUT.margin, height);
    display.setPen(pen.surface_well);
    display.rectangle(READOUT.margin / 2, top, SCREEN - READOUT.margin, height);
    var namePen = row.status === "live" ? pen.ok_ink : row.status === "failed" ? pen.fail_ink : pen.ink_faint;
    var linesPen = row.status === "live" ? pen.ink : row.status === "failed" ? pen.fail_ink : pen.ink_faint;
    var textOffset = (READOUT.linePitch - 12) / 2;
    display.setPen(namePen);
    display.text(row.name, READOUT.margin, top + READOUT.padding + textOffset, 4096, 2);
    display.setPen(linesPen);
    row.lines.forEach(function (line, lineIndex) {
      display.text(line, layout.valueX, top + READOUT.padding + lineIndex * READOUT.linePitch + textOffset, 4096, 2);
    });
    display.removeClip();
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Sample data, taken from the formatters in miasma.readout_probes and the README's tables

  var SAMPLE = {
    checks: [
      ["PCA9548", "OK", "ok"], ["ICP-10125", "OK", "ok"], ["BME690", "OK", "ok"], ["SCD-41", "OK", "ok"],
      ["LSM6DSOX", "OK", "ok"], ["LIS3MDL", "OK", "ok"], ["PMSA003I", "no response", "fail"], ["AS7343", "OK", "ok"],
      ["DS3231", "checking", "pending"], ["AS3935", "checking", "pending"],
    ],
    readout: [
      { name: "ICP-10125", status: "live", lines: ["1013.25 hPa  21.4 C"] },
      { name: "BME690", status: "live", lines: ["21.9 C  47.8 %RH", "1013.31 hPa", "gas 84.2 kohm"] },
      { name: "SCD-41", status: "live", lines: ["612 ppm CO2", "22.1 C  46.9 %RH"] },
      { name: "LSM6DSOX", status: "live", lines: ["acc 0.04 -0.11 9.79 m/s2", "gyro 0.2 -0.4 0.1 dps", "chip 26.3 C"] },
      { name: "LIS3MDL", status: "starting", lines: ["starting"] },
      { name: "PMSA003I", status: "waiting", lines: ["PM1 2  PM2.5 3  PM10 4 ug/m3", "settling, 23 s left"] },
      { name: "AS7343", status: "live", lines: ["mW/m2 at peak nm", "405 3.1  425 8.4  450 12.9", "475 15.2  515 22.7  550 26.0", "555 27.3  600 31.8  640 29.4", "690 18.6  745 9.2  855 41.5"] },
      { name: "DS3231", status: "live", lines: ["2026-12-16 05:42:17 UTC", "chip 23.25 C"] },
      { name: "AS3935", status: "failed", lines: ["not found"] },
    ],
    co2Hour: [
      598, 601, 604, 603, 607, 611, 614, 612, 618, 623, 627, 631, 629, 636, 641, 648, 652, 655, 661, 668,
      672, 670, 677, 684, 689, 694, 701, 706, 712, 709, 715, 722, 728, 731, 724, 716, 702, 688, 671, 659,
      646, 638, 631, 626, 621, 618, 616, 615, 613, 614, 612, 611, 613, 612, 610, 611, 612, 613, 612, 612,
    ],
  };

  // -------------------------------------------------------------------------------------------------------------------
  // Screens

  function sensorCheckScreen(display, pen, options) {
    options = options || {};
    display.setPen(pen.surface);
    display.clear();
    display.setPen(pen.ink);
    display.text("Sensor check", MARGIN, MARGIN, SCREEN, 5);
    var checks = options.checks || SAMPLE.checks, finished = true, failed = false;
    checks.forEach(function (check, index) {
      checkRow(display, pen, index, check[0], check[1], check[2]);
      if (check[2] === "pending") finished = false;
      if (check[2] === "fail") failed = true;
    });
    var cat = finished ? (failed ? "cat-poor" : "cat-fresh") : "cat-asleep";
    display.setPen(finished ? (failed ? pen.fail_ink : pen.ok_ink) : pen.ink_faint);
    drawIcon(display, cat, SCREEN - MARGIN - 38, MARGIN + 2, 2);
    if (finished) {
      display.setPen(pen.ink_muted);
      display.text("Touch the screen to continue", MARGIN, SCREEN - MARGIN - 12, SCREEN, 2);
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
    display.text(version, SCREEN - READOUT.margin - display.measureText(version, 2), READOUT.margin + 6, 4096, 2);
    var layout = readoutLayout(display, rows);
    rows.forEach(function (row, index) { readoutRow(display, pen, layout, index, row); });
  }

  function homeScreen(display, pen, options) {
    options = options || {};
    var level = options.level || "fresh";
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, { title: "14:32", aside: "Wed 16 Dec", pages: 3, page: 0 });
    var reasons = {
      fresh: ["CO2 612 ppm  PM2.5 3", ""],
      fair: ["CO2 910 ppm  PM2.5 6", "Fine for now"],
      stale: ["CO2 1240 ppm", "Open a window"],
      poor: ["CO2 1680 ppm  PM2.5 31", "Open a window now"],
      foul: ["PM2.5 88  gas spiking", "Air the room, go out"],
    }[level];
    verdictCard(display, pen, MARGIN, 60, SCREEN - 2 * MARGIN, 184, { level: level, reason: reasons[0], advice: reasons[1] });
    var tileWidth = 208, tileHeight = 90, top = 60 + 184 + 16;
    metricTile(display, pen, MARGIN, top, tileWidth, tileHeight, { quantity: "temperature", label: "Temp", value: "21.4", unit: "°C", trend: "up" });
    metricTile(display, pen, MARGIN + tileWidth + 16, top, tileWidth, tileHeight, { quantity: "humidity", label: "Humidity", value: "48", unit: "%RH", trend: "flat" });
    metricTile(display, pen, MARGIN, top + tileHeight + 16, tileWidth, tileHeight, { quantity: "co2", label: "CO2", value: level === "fresh" ? "612" : "1240", unit: "ppm", trend: level === "fresh" ? "down" : "up" });
    metricTile(display, pen, MARGIN + tileWidth + 16, top + tileHeight + 16, tileWidth, tileHeight, { quantity: "pressure", label: "Pressure", value: "1013", unit: "hPa", trend: "flat" });
  }

  function historyScreen(display, pen, options) {
    options = options || {};
    display.setPen(pen.surface);
    display.clear();
    screenHeader(display, pen, { title: "CO2", icon: "co2", iconPen: "series_co2", pages: 3, page: 1 });
    // The control ends a gutter short of the page dots: 3 dots of 14 px with 8 px gaps take 58 px.
    segmentedControl(display, pen, SCREEN - MARGIN - 58 - 16 - 144, MARGIN - 12, 144, 48, ["1 h", "24 h"], options.range === "day" ? 1 : 0);
    display.setPen(pen.ink);
    display.text("612", MARGIN, 76, 4096, 6);
    display.setPen(pen.ink_muted);
    display.text("ppm", MARGIN + display.measureText("612", 6) + 8, 76 + 6 * 6 - 6 * 2, 4096, 2);
    display.setPen(pen.ink_faint);
    display.text("min 598  max 731  last hour", MARGIN, 124, 4096, 2);
    historyChart(display, pen, MARGIN, 164, SCREEN - 2 * MARGIN, 186, {
      quantity: "co2", samples: SAMPLE.co2Hour, minimum: 400, maximum: 800, gridlines: [600, 700],
      startLabel: "-60 min", endLabel: "now",
    });
    quantityPicker(display, pen, MARGIN, SCREEN - MARGIN - 56, SCREEN - 2 * MARGIN, ["temperature", "humidity", "co2", "particles", "gas", "pressure"], 2);
  }

  // -------------------------------------------------------------------------------------------------------------------
  // Mounting a preview

  /**
   * Draw into a canvas at device resolution and redraw whenever the page switches theme.
   * draw(display, pens) does the drawing; options.width and options.height size the buffer, options.zoom the CSS size.
   */
  function mount(target, draw, options) {
    options = options || {};
    var canvas = typeof target === "string" ? document.querySelector(target) : target;
    var width = options.width || SCREEN, height = options.height || SCREEN, zoom = options.zoom || 1;
    canvas.classList.add("mi-canvas");
    canvas.style.width = width * zoom + "px";
    canvas.style.maxWidth = "100%";
    function render() {
      var display = new Display(canvas, width, height);
      var pen = pens();
      display.setPen(options.background ? pen[options.background] : pen.surface);
      display.clear();
      draw(display, pen);
      display.update();
    }
    render();
    new MutationObserver(render).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    return render;
  }

  window.Miasma = {
    version: "1.0.0",
    screen: SCREEN,
    margin: MARGIN,
    Display: Display,
    quantise: function (hex) { return toHex(quantise(parseHex(hex))); },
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
    metricTile: metricTile,
    segmentedControl: segmentedControl,
    button: button,
    notice: notice,
    settlingMeter: settlingMeter,
    historyChart: historyChart,
    quantityPicker: quantityPicker,
    screens: { sensorCheck: sensorCheckScreen, liveReadout: liveReadoutScreen, home: homeScreen, history: historyScreen },
    sample: SAMPLE,
    mount: mount,
  };
})();
