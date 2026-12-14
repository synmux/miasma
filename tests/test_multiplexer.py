"""Tests for miasma.multiplexer: the PCA9548 helper and the routes to boards behind it."""

from fake_i2c import FakeDevice, FakeI2C, FakeMultiplexer

from miasma.multiplexer import CHANNEL_COUNT, Multiplexer, Route

SENSOR_ADDRESS = 0x62


class StuckMultiplexer(FakeMultiplexer):
    """A PCA9548 that acknowledges writes but never changes its mask, as a failing part might."""

    def handle_write(self, data: bytes):
        self.mask_writes.append(data[-1])


def test_construction_closes_channels_left_open_before_a_soft_reset():
    fake_multiplexer = FakeMultiplexer()
    fake_multiplexer.channel_mask = 0xFF
    Multiplexer(FakeI2C(fake_multiplexer))
    assert fake_multiplexer.channel_mask == 0


def test_select_opens_only_the_requested_channel():
    fake_multiplexer = FakeMultiplexer()
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer))
    multiplexer.select(5)
    assert fake_multiplexer.channel_mask == 0b0010_0000


def test_select_makes_the_board_on_that_channel_answer_and_hides_the_others():
    board_on_channel_two = FakeDevice(SENSOR_ADDRESS, channel=2)
    board_on_channel_three = FakeDevice(SENSOR_ADDRESS + 1, channel=3)
    bus = FakeI2C(FakeMultiplexer(), board_on_channel_two, board_on_channel_three)
    multiplexer = Multiplexer(bus)
    multiplexer.select(2)
    assert bus.scan() == [SENSOR_ADDRESS, 0x70]


def test_close_all_shuts_every_channel():
    fake_multiplexer = FakeMultiplexer()
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer))
    multiplexer.select(1)
    multiplexer.close_all()
    assert fake_multiplexer.channel_mask == 0


def test_a_missing_multiplexer_is_reported_absent_and_select_does_nothing():
    multiplexer = Multiplexer(FakeI2C())
    assert not multiplexer.present
    multiplexer.select(3)


def test_select_rejects_a_channel_the_pca9548_does_not_have():
    multiplexer = Multiplexer(FakeI2C(FakeMultiplexer()))
    for bad_channel in (-1, CHANNEL_COUNT):
        try:
            multiplexer.select(bad_channel)
        except ValueError:
            continue
        raise AssertionError(f"channel {bad_channel} was accepted")


def test_select_raises_when_the_mask_does_not_read_back():
    multiplexer = Multiplexer(FakeI2C(StuckMultiplexer()))
    try:
        multiplexer.select(4)
    except OSError:
        return
    raise AssertionError("a mask that did not stick went unreported")


def test_a_route_without_a_multiplexer_reaches_a_board_on_the_hub():
    bus = FakeI2C(FakeDevice(SENSOR_ADDRESS))
    route = Route(bus)
    route.select()
    assert route.i2c is bus
    assert bus.scan() == [SENSOR_ADDRESS]


def test_a_route_selects_its_channel_every_time():
    fake_multiplexer = FakeMultiplexer()
    bus = FakeI2C(fake_multiplexer, FakeDevice(SENSOR_ADDRESS, channel=6))
    route = Route(bus, Multiplexer(bus), 6)
    route.select()
    route.select()
    assert fake_multiplexer.mask_writes == [0, 0b0100_0000, 0b0100_0000]


def test_a_route_needs_both_a_multiplexer_and_a_channel_or_neither():
    bus = FakeI2C(FakeMultiplexer())
    try:
        Route(bus, Multiplexer(bus))
    except ValueError:
        pass
    else:
        raise AssertionError("a route with a multiplexer and no channel was accepted")
    try:
        Route(bus, channel=2)
    except ValueError:
        return
    raise AssertionError("a route with a channel and no multiplexer was accepted")


def test_a_route_describes_where_its_board_sits():
    bus = FakeI2C(FakeMultiplexer())
    assert str(Route(bus)) == "the hub"
    assert str(Route(bus, Multiplexer(bus), 4)) == "multiplexer channel 4"
