"""Tests for miasma.multiplexer: the PCA9548 helper and the routes to boards behind it."""

import errno

from assertions import expect_error
from fake_bus_lines import BoardHoldingClock, BoardStuckSending, BusLines
from fake_i2c import EIO, CollidingReadBackMultiplexer, FakeDevice, FakeI2C, FakeMultiplexer

from miasma.bus import BusGuard, BusStuckError
from miasma.multiplexer import CHANNEL_COUNT, Multiplexer, MultiplexerError, Route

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


def test_a_route_without_a_multiplexer_reaches_a_board_on_the_qwst_port():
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
    assert str(Route(bus)) == "the Presto's Qw/ST port"
    assert str(Route(bus, Multiplexer(bus), 4)) == "multiplexer channel 4"


class FailingMultiplexer(FakeMultiplexer):
    """A PCA9548 whose next `write_failures` writes and `read_failures` reads raise OSError(`error_number`)."""

    def __init__(self, error_number: int = EIO):
        super().__init__()
        self.error_number = error_number
        self.write_failures = 0
        self.read_failures = 0

    def handle_write(self, data: bytes):
        if self.write_failures > 0:
            self.write_failures -= 1
            raise OSError(self.error_number)
        super().handle_write(data)

    def handle_read(self, count: int) -> bytes:
        if self.read_failures > 0:
            self.read_failures -= 1
            raise OSError(self.error_number)
        return super().handle_read(count)


class GuardedBus:
    """A fake bus holding `devices`, with wires that `boards` hold, a guard, and a multiplexer built with it."""

    def __init__(self, devices: "tuple[FakeDevice, ...]", *boards):
        self.lines = BusLines(*boards)
        self.lines.connect()
        self.reports = []
        self.guard = BusGuard(report=self.reports.append)
        self.bus = FakeI2C(*devices, lines=self.lines)
        self.multiplexer = Multiplexer(self.bus, guard=self.guard)


def test_a_failed_mask_names_the_step_that_failed_and_keeps_the_error_number():
    fake_multiplexer = FailingMultiplexer()
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer))
    fake_multiplexer.write_failures = 1
    error = expect_error(MultiplexerError, lambda: multiplexer.select(2))
    assert isinstance(error, OSError)
    assert error.errno == EIO
    assert str(error).startswith("PCA9548 at 0x70 failed while writing mask 0x04: "), str(error)
    fake_multiplexer.read_failures = 1
    error = expect_error(MultiplexerError, lambda: multiplexer.select(2))
    assert str(error).startswith("PCA9548 at 0x70 failed while reading back mask 0x04: "), str(error)


def test_select_clears_a_stuck_bus_and_then_opens_the_channel():
    fake_multiplexer = FakeMultiplexer()
    guarded = GuardedBus((fake_multiplexer,))
    guarded.lines.boards.append(BoardStuckSending([0, 0, 0]))
    guarded.multiplexer.select(2)
    assert fake_multiplexer.channel_mask == 0b0000_0100
    assert guarded.guard.freed_count == 1
    assert guarded.lines.pins_on_i2c


def test_select_raises_and_leaves_the_mask_alone_while_a_wire_stays_low():
    fake_multiplexer = FakeMultiplexer()
    guarded = GuardedBus((fake_multiplexer,))
    guarded.lines.boards.append(BoardHoldingClock())
    expect_error(BusStuckError, lambda: guarded.multiplexer.select(2))
    assert fake_multiplexer.mask_writes == [0]


def test_a_timeout_on_idle_wires_gets_one_bus_clear_and_one_more_try():
    fake_multiplexer = FailingMultiplexer(errno.ETIMEDOUT)
    guarded = GuardedBus((fake_multiplexer,))
    fake_multiplexer.write_failures = 1
    guarded.multiplexer.select(5)
    assert fake_multiplexer.channel_mask == 0b0010_0000
    assert guarded.lines.clock_pulses == 1
    assert len(guarded.reports) == 1
    report = guarded.reports[0]
    assert report.startswith(
        "bus: clear after a failed transfer to the PCA9548 (PCA9548 at 0x70 failed while writing mask 0x20: "
    ), report
    assert "ETIMEDOUT): was SDA high, SCL high; " in report, report


def test_a_timeout_after_the_bus_clear_is_raised():
    fake_multiplexer = FailingMultiplexer(errno.ETIMEDOUT)
    guarded = GuardedBus((fake_multiplexer,))
    fake_multiplexer.read_failures = 2
    error = expect_error(MultiplexerError, lambda: guarded.multiplexer.select(5))
    assert isinstance(error, MultiplexerError)
    assert error.errno == errno.ETIMEDOUT
    assert "reading back mask 0x20" in str(error)
    assert guarded.lines.clock_pulses == 1


class JammingMultiplexer(FakeMultiplexer):
    """A PCA9548 whose channel 4 leads to a board that holds a wire, so opening that channel sticks the whole bus."""

    def __init__(self, lines: BusLines, holder):
        super().__init__()
        self.lines = lines
        self.holder = holder

    def handle_write(self, data: bytes):
        super().handle_write(data)
        if data[-1] == 1 << 4 and self.holder not in self.lines.boards:
            self.lines.boards.append(self.holder)


def test_a_board_that_sticks_the_bus_when_its_channel_opens_is_cleared_through_the_open_channel():
    lines = BusLines()
    lines.connect()
    reports = []
    guard = BusGuard(report=reports.append)
    fake_multiplexer = JammingMultiplexer(lines, BoardStuckSending([0, 0, 0, 0]))
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer, lines=lines), guard=guard)
    multiplexer.select(4)
    assert fake_multiplexer.channel_mask == 0b0001_0000
    assert lines.idle()
    report = reports[0]
    # The wires, read between the write and the read-back, show that the board held SDA as soon as its channel opened.
    assert report.startswith(
        "bus: clear after a failed transfer to the PCA9548 (PCA9548 at 0x70 failed while reading back mask 0x10, "
        "with SDA low, SCL high after the write: "
    ), report
    assert "ETIMEDOUT): was SDA low, SCL high; 4 clock pulses; " in report, report


def test_a_board_that_takes_sda_while_its_channel_reads_back_is_cleared_and_the_channel_opens():
    # What the PMSA003I did five times in the soak tests of 2026-12-15 and 2026-12-16. Each time the read-back failed
    # with EIO, SDA stayed low, and two clock pulses freed it, so one more try would have opened the channel.
    lines = BusLines()
    lines.connect()
    reports = []
    guard = BusGuard(report=reports.append)
    fake_multiplexer = CollidingReadBackMultiplexer(lines, lambda: BoardStuckSending([0, 0]), 0b0001_0000)
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer, lines=lines), guard=guard)
    multiplexer.select(4)
    assert fake_multiplexer.channel_mask == 0b0001_0000
    assert lines.idle()
    assert guard.freed_count == 1
    assert len(reports) == 1, reports
    assert reports[0].startswith(
        "bus: clear after a failed transfer to the PCA9548 (PCA9548 at 0x70 failed while reading back mask 0x10, "
        "with SDA high, SCL high after the write: [Errno 5] EIO): was SDA low, SCL high; 2 clock pulses; "
        "now SDA high, SCL high: freed; "
    ), reports[0]


def test_a_board_that_takes_sda_again_after_the_clear_is_raised_and_left_for_the_operations_own_clear():
    lines = BusLines()
    lines.connect()
    guard = BusGuard(report=lambda message: None)
    fake_multiplexer = CollidingReadBackMultiplexer(lines, lambda: BoardStuckSending([0, 0]), 0b0001_0000, collisions=2)
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer, lines=lines), guard=guard)
    error = expect_error(MultiplexerError, lambda: multiplexer.select(4))
    assert isinstance(error, MultiplexerError)
    assert error.errno == EIO
    assert "reading back mask 0x10" in str(error)
    assert guard.freed_count == 1
    # `run_on_route` tells the guard about the failed operation, and the guard clears the second hold then.
    assert not lines.idle()


def test_a_board_that_holds_the_bus_for_good_once_its_channel_opens_raises_bus_stuck():
    lines = BusLines()
    lines.connect()
    guard = BusGuard(report=lambda message: None)
    fake_multiplexer = JammingMultiplexer(lines, BoardHoldingClock())
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer, lines=lines), guard=guard)
    error = expect_error(BusStuckError, lambda: multiplexer.select(4))
    assert "SDA high, SCL low" in str(error)
    # Nothing can close the channel now, because that command needs the bus.
    assert fake_multiplexer.channel_mask == 0b0001_0000
    expect_error(BusStuckError, lambda: multiplexer.select(0))
    assert guard.stuck_count == 2


def test_an_eio_that_leaves_both_wires_high_gets_no_bus_clear():
    fake_multiplexer = FailingMultiplexer(EIO)
    guarded = GuardedBus((fake_multiplexer,))
    fake_multiplexer.write_failures = 1
    expect_error(MultiplexerError, lambda: guarded.multiplexer.select(5))
    fake_multiplexer.read_failures = 1
    error = expect_error(MultiplexerError, lambda: guarded.multiplexer.select(5))
    assert str(error).startswith(
        "PCA9548 at 0x70 failed while reading back mask 0x20, with SDA high, SCL high after the write: "
    ), str(error)
    assert guarded.lines.clock_pulses == 0
    assert guarded.reports == []


def test_a_multiplexer_that_a_stuck_bus_hid_at_start_up_is_found_once_the_bus_is_free():
    fake_multiplexer = FakeMultiplexer()
    clock_holder = BoardHoldingClock()
    guarded = GuardedBus((fake_multiplexer,), clock_holder)
    assert not guarded.multiplexer.present
    expect_error(BusStuckError, lambda: guarded.multiplexer.select(3))
    assert isinstance(guarded.multiplexer.probe_error, BusStuckError)
    guarded.lines.boards.remove(clock_holder)
    guarded.multiplexer.select(3)
    assert guarded.multiplexer.present
    assert guarded.multiplexer.probe_error is None
    assert fake_multiplexer.channel_mask == 0b0000_1000


def test_a_multiplexer_plugged_in_later_is_found():
    bus = FakeI2C()
    multiplexer = Multiplexer(bus)
    assert not multiplexer.present
    assert isinstance(multiplexer.probe_error, MultiplexerError)
    assert multiplexer.probe_error.errno == EIO
    multiplexer.select(6)
    assert not multiplexer.present
    fake_multiplexer = FakeMultiplexer()
    bus.devices.append(fake_multiplexer)
    multiplexer.select(6)
    assert multiplexer.present
    assert fake_multiplexer.channel_mask == 0b0100_0000


def test_a_wire_left_low_where_no_multiplexer_answered_before_is_raised_not_taken_for_a_missing_multiplexer():
    # An EIO with both wires high means nothing answered. One that leaves a wire low means a board holds the bus, and
    # returning as if the multiplexer were only missing would let a driver start a transfer on it.
    lines = BusLines()
    lines.connect()
    bus = FakeI2C(lines=lines)
    guard = BusGuard(report=lambda message: None)
    multiplexer = Multiplexer(bus, guard=guard)
    assert not multiplexer.present
    bus.devices.append(
        CollidingReadBackMultiplexer(lines, lambda: BoardStuckSending([0, 0]), 0b0001_0000, collisions=2)
    )
    error = expect_error(MultiplexerError, lambda: multiplexer.select(4))
    assert isinstance(error, MultiplexerError)
    assert error.errno == EIO
    assert multiplexer.probe_error is error
    assert not multiplexer.present
    assert not lines.idle()


def test_a_timeout_where_no_multiplexer_answered_before_is_raised_not_taken_for_a_missing_multiplexer():
    # A timeout means a stuck bus. Returning as if the multiplexer were only missing would let a driver that has no
    # timeout start a transfer on it.
    fake_multiplexer = FailingMultiplexer(errno.ETIMEDOUT)
    fake_multiplexer.write_failures = 100
    multiplexer = Multiplexer(FakeI2C(fake_multiplexer))
    assert not multiplexer.present
    error = expect_error(MultiplexerError, lambda: multiplexer.select(1))
    assert isinstance(error, MultiplexerError)
    assert error.errno == errno.ETIMEDOUT
    assert multiplexer.probe_error is error


def test_a_route_on_the_qwst_port_checks_the_wires_before_its_board_is_used():
    lines = BusLines(BoardHoldingClock())
    lines.connect()
    guard = BusGuard(report=lambda message: None)
    route = Route(FakeI2C(FakeDevice(SENSOR_ADDRESS), lines=lines), guard=guard)
    expect_error(BusStuckError, route.select)
    assert route.guard is guard


def test_a_route_behind_the_multiplexer_uses_the_multiplexers_guard():
    guarded = GuardedBus((FakeMultiplexer(),))
    assert Route(guarded.bus, guarded.multiplexer, 4).guard is guarded.guard
    expect_error(ValueError, lambda: Route(guarded.bus, guarded.multiplexer, 4, guarded.guard))
    assert Route(FakeI2C()).guard is None


def test_a_route_passes_each_operation_to_its_guard():
    guarded = GuardedBus((FakeMultiplexer(),))
    route = Route(guarded.bus, guarded.multiplexer, 4)
    route.note("PMSA003I", "opening", OSError("no answer"))
    guarded.lines.boards.append(BoardStuckSending([0]))
    guarded.guard.ensure_idle()
    assert "PMSA003I opening on multiplexer channel 4: failed: no answer" in guarded.reports[0]
    Route(FakeI2C()).note("SCD-41", "reading")
