"""A fake PicoGraphics display that records drawing calls and checks that each lands on the screen, and a fake Presto
around it whose touch panel follows a script.

It is lighter than tests/fake_display.py, which fills a set of pixels: it keeps only a count of calls, and the text
drawn since the last `clear()`, because the Unix port's heap is small. Text
widths follow bitmap6 and bitmap8 roughly, six pixels a character at scale 1, which is enough to catch text that
starts off the screen, not to check a layout to the pixel. Check layouts on the Presto.
"""

SCREEN = 480


class OffScreenError(AssertionError):
    pass


class FakeCanvas:
    """Records every call that the screens make, and raises OffScreenError for a rectangle outside the screen or text
    that starts off it."""

    def __init__(self, width: int = SCREEN, height: int = SCREEN):
        self.width = width
        self.height = height
        self.pens = []
        self.pen = None
        self.font = "bitmap6"
        self.clip = None
        self.call_count = 0
        self.texts = []
        self.clears = 0

    def get_bounds(self) -> "tuple[int, int]":
        return self.width, self.height

    def create_pen(self, red: int, green: int, blue: int) -> int:
        for channel in (red, green, blue):
            if not 0 <= channel <= 255:
                raise ValueError(f"colour channel {channel} is outside 0 to 255")
        self.pens.append((red, green, blue))
        return len(self.pens) - 1

    def set_pen(self, pen: int):
        if not 0 <= pen < len(self.pens):
            raise ValueError(f"no pen {pen}")
        self.pen = pen

    def set_font(self, font: str):
        if font not in ("bitmap6", "bitmap8"):
            raise ValueError(f"no font {font}")
        self.font = font

    def set_clip(self, x: int, y: int, width: int, height: int):
        self.clip = (x, y, width, height)

    def remove_clip(self):
        self.clip = None

    def clear(self):
        self._need_pen()
        self.clears += 1
        self.call_count += 1
        self.texts = []

    def rectangle(self, x: int, y: int, width: int, height: int):
        self._need_pen()
        if width < 0 or height < 0:
            raise OffScreenError(f"rectangle {x}, {y}, {width}, {height} has a negative side")
        if x < 0 or y < 0 or x + width > self.width or y + height > self.height:
            raise OffScreenError(f"rectangle {x}, {y}, {width}, {height} leaves the screen")
        self.call_count += 1

    def circle(self, x: int, y: int, radius: int):
        self._need_pen()
        if x - radius < 0 or y - radius < 0 or x + radius >= self.width or y + radius >= self.height:
            raise OffScreenError(f"circle at {x}, {y} of radius {radius} leaves the screen")
        self.call_count += 1

    def measure_text(self, text: str, scale: int = 2) -> int:
        return len(text) * 6 * scale

    def text(self, text: str, x: int, y: int, wrap: int = 4096, scale: int = 2):
        self._need_pen()
        if not isinstance(text, str):
            raise TypeError(f"text() takes a str, not {type(text).__name__}")
        if x < 0 or y < 0 or x >= self.width or y >= self.height:
            raise OffScreenError(f"text {text!r} starts at {x}, {y}, off the screen")
        self.call_count += 1
        self.texts.append(text)

    def _need_pen(self):
        if self.pen is None:
            raise AssertionError("drawing before any set_pen()")


class FakeTouch:
    def __init__(self):
        self.state = False
        self.state2 = False
        self.x = 0
        self.y = 0
        self.x2 = 0
        self.y2 = 0
        # The firmware's FT6236 driver counts this down while it backs off after a NACK, without reading the panel.
        self._i2c_skip = 0


class FakePresto:
    """The parts of a Presto that the screens use, with a canvas for a display. `finger(x, y)` puts a finger on the
    panel and `lift()` takes it off; the panel reports it at the next poll."""

    def __init__(self):
        self.display = FakeCanvas()
        self.width = SCREEN
        self.height = SCREEN
        self.touch = FakeTouch()
        self.updates = 0
        self.partial_updates = []

    def finger(self, x: int, y: int):
        self.touch.state = True
        self.touch.x = x
        self.touch.y = y

    def lift(self):
        self.touch.state = False

    def drop_sample(self, skipped_polls: int = 20):
        """Act as the driver does when the panel NACKs: report no touch, then skip `skipped_polls` polls unread."""
        self._finger_after_skip = self.touch.state
        self.touch.state = False
        self.touch._i2c_skip = skipped_polls

    def touch_poll(self):
        """Count down a back-off as the driver does. When it ends, the next poll reads the finger again."""
        if self.touch._i2c_skip:
            self.touch._i2c_skip -= 1
            return
        if getattr(self, "_finger_after_skip", False):
            self.touch.state = True
            self._finger_after_skip = False

    def update(self):
        self.updates += 1

    def partial_update(self, x: int, y: int, width: int, height: int):
        if x < 0 or y < 0 or x + width > SCREEN or y + height > SCREEN:
            raise OffScreenError(f"partial update {x}, {y}, {width}, {height} leaves the screen")
        self.partial_updates.append((x, y, width, height))
