"""A fake PicoGraphics display for the design system's drawing helpers, `miasma.draw` and `miasma.theme`.

It records every pixel that the helpers fill, using PicoGraphics' own circle algorithm, and every pen that they create,
so a test checks what the Presto would draw. It fills pixels but keeps no colours, because the helpers draw with
whichever pen is current and the tests ask where, not in what colour.
"""

TYPE_CHECKING = False
if TYPE_CHECKING:
    from picographics import PicoGraphics as DisplayBase
else:
    # The Presto's PicoGraphics is a C class that the Unix port lacks. Only the type checker sees it as the base, so
    # that a FakeDisplay passes where the helpers ask for a PicoGraphics.
    DisplayBase = object


class FakeDisplay(DisplayBase):
    """Records filled pixels and created pens, the way PicoGraphics fills them."""

    def __init__(self):
        self.filled = set()
        self.rectangle_calls = 0
        self.pens = []

    def create_pen(self, red, green, blue):
        """Record the colour and return its index, as the pen that `Pens` stores."""
        self.pens.append((red, green, blue))
        return len(self.pens) - 1

    def rectangle(self, left, top, width, height):
        self.rectangle_calls += 1
        for row in range(top, top + height):
            for column in range(left, left + width):
                self.filled.add((column, row))

    def pixel_span(self, left, row, length):
        for column in range(left, left + length):
            self.filled.add((column, row))

    def circle(self, centre_x, centre_y, radius):
        """PicoGraphics::circle from pimoroni-pico v1.29.0."""
        offset_x, offset_y, error = radius, 0, -radius
        while offset_x >= offset_y:
            last_offset_y = offset_y
            error += offset_y
            offset_y += 1
            error += offset_y
            self.pixel_span(centre_x - offset_x, centre_y + last_offset_y, offset_x * 2 + 1)
            if last_offset_y != 0:
                self.pixel_span(centre_x - offset_x, centre_y - last_offset_y, offset_x * 2 + 1)
            if error >= 0 and offset_x != last_offset_y:
                self.pixel_span(centre_x - last_offset_y, centre_y + offset_x, last_offset_y * 2 + 1)
                if offset_x != 0:
                    self.pixel_span(centre_x - last_offset_y, centre_y - offset_x, last_offset_y * 2 + 1)
                error -= offset_x
                offset_x -= 1
                error -= offset_x
