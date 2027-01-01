"""Where everything sits on the four pages, in Presto pixels: one source for the drawing code and for hit testing.

Every rectangle is (x, y, width, height). The figures are the design system's: `frontend/design-system/README.md` under
"Space and layout", and the HomeScreen, VerdictsScreen, HistoryScreen and LightScreen components.
"""

from micropython import const

SCREEN = const(480)
MARGIN = const(24)
# The header strip: the time, or a page's title, and the page dots. Three taps here open the engineering screen.
HEADER_HEIGHT = const(60)
HEADER_CENTRE_Y = const(36)
CONTENT_WIDTH = const(432)

CARD_TOP = const(60)
CARD_HEIGHT = const(90)
CARD = (MARGIN, CARD_TOP, CONTENT_WIDTH, CARD_HEIGHT)

TILE_WIDTH = const(210)
TILE_HEIGHT = const(90)
TILE_GUTTER = const(12)
TILES_TOP = const(162)

# Home's tiles by column and row. The left column is the weather, pressure first; the right is the room, ending with
# the light's own tile.
HOME_TILES = (
    ("pressure", 0, 0),
    ("temperature", 0, 1),
    ("humidity", 0, 2),
    ("co2", 1, 0),
    ("particles", 1, 1),
)
HOME_LIGHT_TILE = (1, 2)
# A notice takes the light tile's place on Home, for a few seconds a minute, as `miasma.views.home_notice()` says.
NOTICE = (
    MARGIN + HOME_LIGHT_TILE[0] * (TILE_WIDTH + TILE_GUTTER),
    TILES_TOP + HOME_LIGHT_TILE[1] * (TILE_HEIGHT + TILE_GUTTER),
    TILE_WIDTH,
    TILE_HEIGHT,
)

# The notice on the page before a restart for an update, on a screen with nothing else, a little above the middle.
UPDATE_NOTICE = (MARGIN, 140, SCREEN - 2 * MARGIN, 160)

VERDICT_TILE_HEIGHT = const(141)
# The readings that feed the verdict, in the order of the Verdicts page's tiles, two by two.
VERDICT_QUANTITIES = ("co2", "particles", "gas", "light")
# With the two that join them, on a third row, once the config file gives either its boundaries.
ALL_VERDICT_QUANTITIES = VERDICT_QUANTITIES + ("humidity", "pressure")

# The page dots: a 14 px mark per page with 8 px between, right-aligned to the margin.
DOT_SIZE = const(14)
DOT_GAP = const(8)
PAGE_COUNT = const(4)
DOTS_WIDTH = const(PAGE_COUNT * DOT_SIZE + (PAGE_COUNT - 1) * DOT_GAP)

# History's range control sits in the header, a 16 px gutter short of the page dots.
RANGE_CONTROL_WIDTH = const(120)
RANGE_CONTROL_GAP = const(16)
TOUCH_MIN = const(48)
HISTORY_RANGE_CONTROL = (
    SCREEN - MARGIN - DOTS_WIDTH - RANGE_CONTROL_GAP - RANGE_CONTROL_WIDTH,
    MARGIN - 12,
    RANGE_CONTROL_WIDTH,
    TOUCH_MIN,
)
HISTORY_QUANTITIES = ("pressure", "temperature", "humidity", "co2", "particles", "gas")
CHIP_GAP = const(7)
CHIP_HEIGHT = const(56)
CHIP_WIDTH = const((CONTENT_WIDTH - CHIP_GAP * 5) // 6)
CHIPS_TOP = const(SCREEN - MARGIN - CHIP_HEIGHT)

# A tap on blank space left of this x turns back a page, and right of SCREEN - SIDE_THIRD_WIDTH turns forward.
SIDE_THIRD_WIDTH = const(SCREEN // 3)

# The engineering screen's Wi-Fi tab: the button with the signal to its right, two rows for the link's state and the
# network's name, up to six rows for the access points heard, and the test's log.
WIFI_TEST_BUTTON = (12, 46, 200, TOUCH_MIN)
WIFI_TEST_SIGNAL = (224, 46, 250, TOUCH_MIN)
WIFI_TEST_STATE = (6, 102, 468, 32)
WIFI_TEST_HEARD = (6, 138, 468, 96)
WIFI_TEST_LOG = (6, 238, 468, 236)


def contains(rect: "tuple[int, int, int, int]", x: int, y: int) -> bool:
    """Whether the point (x, y) lies inside `rect`."""
    left, top, width, height = rect
    return left <= x < left + width and top <= y < top + height


def home_tile_rect(column: int, row: int) -> "tuple[int, int, int, int]":
    """One of Home's six tiles, by column (0 or 1) and row (0 to 2)."""
    return (
        MARGIN + column * (TILE_WIDTH + TILE_GUTTER),
        TILES_TOP + row * (TILE_HEIGHT + TILE_GUTTER),
        TILE_WIDTH,
        TILE_HEIGHT,
    )


def home_light_tile_rect() -> "tuple[int, int, int, int]":
    return home_tile_rect(HOME_LIGHT_TILE[0], HOME_LIGHT_TILE[1])


def verdict_tile_rect(index: int, tile_count: int = len(VERDICT_QUANTITIES)) -> "tuple[int, int, int, int]":
    """One of the Verdicts page's `tile_count` tiles, two to a row, in the order of ALL_VERDICT_QUANTITIES. Four tiles
    fill the page at VERDICT_TILE_HEIGHT, and six at Home's TILE_HEIGHT."""
    column = index % 2
    row = index // 2
    height = VERDICT_TILE_HEIGHT if tile_count <= len(VERDICT_QUANTITIES) else TILE_HEIGHT
    return (
        MARGIN + column * (TILE_WIDTH + TILE_GUTTER),
        TILES_TOP + row * (height + TILE_GUTTER),
        TILE_WIDTH,
        height,
    )


def history_chip_rect(index: int) -> "tuple[int, int, int, int]":
    """One of the History page's quantity chips, in the order of HISTORY_QUANTITIES."""
    return (MARGIN + index * (CHIP_WIDTH + CHIP_GAP), CHIPS_TOP, CHIP_WIDTH, CHIP_HEIGHT)


def range_segment_rect(index: int) -> "tuple[int, int, int, int]":
    """One of the two segments of History's range control: 0 for the last hour, 1 for the last 24 hours."""
    x, y, width, height = HISTORY_RANGE_CONTROL
    segment_width = width // 2
    return x + index * segment_width, y, segment_width, height
