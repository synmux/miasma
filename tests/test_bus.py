"""Tests for miasma.bus: opening the Presto's Qw/ST bus, and the guard that frees it when a board holds a wire low.

tests/fake_bus_lines.py models the two wires and the boards that hold them. Each test joins fresh wires to the fake
pins, so no test sees the wires of the one before.
"""

import errno
import time

import machine
from assertions import expect_error
from fake_bus_lines import BoardHoldingClock, BoardHoldingData, BoardStuckSending, BusLines
from fake_clock import advance

from miasma.bus import (
    BUS_CLEAR_PULSES,
    BUS_FREQUENCY_HZ,
    CLOCK_STRETCH_TIMEOUT_US,
    QWST_I2C_ID,
    QWST_SCL_PIN,
    QWST_SDA_PIN,
    BusError,
    BusGuard,
    BusStuckError,
    line_levels_text,
    open_guarded_qwst_bus,
    open_qwst_bus,
)
from miasma.console import CONSOLE_DRAIN_MS

BUS_CONSTRUCTION = (QWST_I2C_ID, QWST_SDA_PIN, QWST_SCL_PIN, BUS_FREQUENCY_HZ)


class GuardedLines:
    """Fresh wires holding `boards`, a guard on them, and every line the guard reported."""

    def __init__(self, *boards):
        self.lines = BusLines(*boards)
        self.lines.connect()
        self.reports = []
        self.guard = BusGuard(report=self.reports.append)

    def times_the_bus_reopened(self) -> int:
        return len(machine.i2c_constructions)  # pyright: ignore[reportAttributeAccessIssue] - the fake machine has this


def test_open_qwst_bus_uses_i2c0_on_gpio_40_and_41_at_100_khz():
    bus = open_qwst_bus()
    assert isinstance(bus, machine.I2C)
    construction = bus.construction  # pyright: ignore[reportAttributeAccessIssue] - the fake I2C records this
    assert construction == BUS_CONSTRUCTION
    assert BUS_CONSTRUCTION == (0, 40, 41, 100_000)


def test_the_guarded_bus_is_cleared_once_at_start_up():
    lines = BusLines(BoardStuckSending([0, 0, 0]))
    lines.connect()
    reports = []
    bus, guard = open_guarded_qwst_bus(reports.append)
    assert isinstance(bus, machine.I2C)
    assert bus.construction == BUS_CONSTRUCTION  # pyright: ignore[reportAttributeAccessIssue] - the fake I2C records this
    assert lines.idle()
    assert lines.pins_on_i2c
    assert guard.lines() == (1, 1)
    assert guard.freed_count == 1
    assert len(reports) == 1
    assert reports[0].startswith("bus: clear at start-up: was SDA low, SCL high; 3 clock pulses; ")


def test_line_levels_read_as_text():
    assert line_levels_text(1, 1) == "SDA high, SCL high"
    assert line_levels_text(0, 1) == "SDA low, SCL high"
    assert line_levels_text(1, 0) == "SDA high, SCL low"


def test_the_guard_reads_both_wires():
    assert GuardedLines().guard.lines() == (1, 1)
    assert GuardedLines(BoardHoldingData()).guard.lines() == (0, 1)
    assert GuardedLines(BoardHoldingClock()).guard.lines() == (1, 0)


def test_an_idle_bus_passes_without_a_clock_pulse():
    guarded = GuardedLines()
    guarded.guard.ensure_idle()
    assert guarded.lines.clock_pulses == 0
    assert guarded.lines.pins_on_i2c
    assert guarded.times_the_bus_reopened() == 0
    assert guarded.reports == []


def test_a_clear_on_an_idle_bus_sends_one_pulse_and_a_stop_then_reopens_the_bus():
    guarded = GuardedLines()
    assert guarded.guard.clear("at start-up")
    assert guarded.lines.clock_pulses == 1
    assert guarded.lines.stops == 1
    assert guarded.lines.starts == 0
    assert guarded.lines.pins_on_i2c
    assert machine.i2c_constructions == [BUS_CONSTRUCTION]  # pyright: ignore[reportAttributeAccessIssue]
    assert len(guarded.reports) == 1
    assert guarded.reports[0] == (
        "bus: clear at start-up: was SDA high, SCL high; 1 clock pulse; now SDA high, SCL high: idle; "
        "no operation before it"
    )
    assert (guarded.guard.freed_count, guarded.guard.stuck_count) == (0, 0)


def test_a_clear_frees_a_board_cut_off_at_any_bit_of_a_byte():
    for bits_left in range(1, 9):
        guarded = GuardedLines(BoardStuckSending([0] * bits_left))
        assert guarded.guard.lines() == (0, 1)
        assert guarded.guard.clear("before a transfer"), f"{bits_left} bits left"
        # One pulse for each bit still to send, the last of which reaches the acknowledge bit, where the STOP lands.
        assert guarded.lines.clock_pulses == bits_left, f"{bits_left} bits left: {guarded.lines.clock_pulses} pulses"
        assert guarded.lines.clock_pulses <= BUS_CLEAR_PULSES
        assert guarded.lines.idle()
        assert guarded.lines.starts == 0
        assert guarded.lines.pins_on_i2c
        assert guarded.guard.freed_count == 1


def test_a_clear_frees_a_board_whose_next_bits_include_ones():
    # The wire reads high during a 1 bit, but only a STOP there ends the byte. Without it the next 0 bit would hold
    # the wire again.
    guarded = GuardedLines(BoardStuckSending([0, 1, 0, 0]))
    assert guarded.guard.clear("before a transfer")
    assert guarded.lines.idle()
    board = guarded.lines.boards[0]
    assert board.finished


def test_a_clear_gives_up_after_nine_pulses_when_a_board_never_lets_go_of_sda():
    guarded = GuardedLines(BoardHoldingData())
    assert not guarded.guard.clear("before a transfer")
    assert guarded.lines.clock_pulses == BUS_CLEAR_PULSES == 9
    assert guarded.lines.pins_on_i2c
    assert guarded.times_the_bus_reopened() == 1
    assert guarded.guard.lines() == (0, 1)
    assert len(guarded.reports) == 1
    assert guarded.reports[0] == (
        "bus: clear before a transfer: was SDA low, SCL high; 9 clock pulses; now SDA low, SCL high: still stuck; "
        "no operation before it"
    )
    assert (guarded.guard.freed_count, guarded.guard.stuck_count) == (0, 1)


def test_a_clear_sends_no_pulse_while_a_board_holds_the_clock_low():
    guarded = GuardedLines(BoardHoldingClock())
    assert not guarded.guard.clear("before a transfer")
    assert guarded.lines.clock_pulses == 0
    assert guarded.lines.pins_on_i2c
    assert guarded.times_the_bus_reopened() == 1
    assert len(guarded.reports) == 1
    assert guarded.reports[0] == (
        "bus: clear before a transfer: was SDA high, SCL low; no clock pulse, because SCL is held low; "
        "now SDA high, SCL low: still stuck; no operation before it"
    )


def test_a_clear_waits_for_a_board_that_stretches_the_clock():
    guarded = GuardedLines(BoardHoldingClock(release_after_us=CLOCK_STRETCH_TIMEOUT_US // 2))
    assert guarded.guard.clear("before a transfer")
    assert guarded.lines.idle()
    assert guarded.lines.stops == 1


def test_ensure_idle_clears_a_stuck_bus_and_then_passes():
    guarded = GuardedLines(BoardStuckSending([0, 0, 0]))
    guarded.guard.ensure_idle()
    assert guarded.lines.idle()
    assert guarded.guard.freed_count == 1
    assert len(guarded.reports) == 1
    assert guarded.reports[0].startswith("bus: clear before a transfer: was SDA low, SCL high; 3 clock pulses; ")
    assert "now SDA high, SCL high: freed" in guarded.reports[0]


def test_ensure_idle_raises_an_error_that_names_the_wire_a_clear_could_not_free():
    for board, levels in ((BoardHoldingData(), "SDA low, SCL high"), (BoardHoldingClock(), "SDA high, SCL low")):
        guarded = GuardedLines(board)
        error = expect_error(BusStuckError, guarded.guard.ensure_idle)
        assert isinstance(error, OSError)
        # What `machine.I2C` raises on a stuck bus, so code that looks for a timeout finds one.
        assert error.errno == errno.ETIMEDOUT
        assert str(error) == f"the Qw/ST bus is stuck with {levels}, and a bus clear did not free it"


def test_a_bus_error_keeps_its_error_number_and_reads_as_its_message():
    error = BusError(errno.EIO, "the PCA9548 did not answer")
    assert isinstance(error, OSError)
    assert error.errno == errno.EIO
    assert str(error) == "the PCA9548 did not answer"
    assert f"SCD-41 not found: {error}" == "SCD-41 not found: the PCA9548 did not answer"


def test_a_bus_that_stays_stuck_is_reported_once_and_counted_every_time():
    guarded = GuardedLines(BoardHoldingClock())
    for _ in range(5):
        expect_error(BusStuckError, guarded.guard.ensure_idle)
    assert len(guarded.reports) == 1, guarded.reports
    assert guarded.guard.stuck_count == 5


def test_a_stuck_bus_is_reported_again_when_a_different_wire_is_held():
    clock_holder = BoardHoldingClock()
    guarded = GuardedLines(clock_holder)
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    guarded.lines.boards.remove(clock_holder)
    guarded.lines.boards.append(BoardHoldingData())
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    assert len(guarded.reports) == 2, guarded.reports
    assert "now SDA low, SCL high: still stuck" in guarded.reports[1]


def test_a_bus_that_frees_itself_is_reported_and_so_is_the_next_time_it_sticks():
    clock_holder = BoardHoldingClock()
    guarded = GuardedLines(clock_holder)
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    guarded.lines.boards.remove(clock_holder)
    guarded.guard.ensure_idle()
    guarded.guard.ensure_idle()
    assert guarded.reports[1:] == ["bus: idle again without a clear, after 2 clears that did not free it"]
    assert guarded.guard.status_text() == "bus SDA high, SCL high, freed 0, stuck 2"
    guarded.lines.boards.append(clock_holder)
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    assert len(guarded.reports) == 3, guarded.reports
    assert "still stuck" in guarded.reports[2]


def last_operation_parts(report: str) -> "tuple[int, str]":
    """Split the end of a report into how long ago the last operation ran, in ms, and what the report says of it."""
    marker = "; last operation "
    assert marker in report, report
    elapsed_text, description = report[report.index(marker) + len(marker) :].split(" ms earlier: ")
    return int(elapsed_text), description


def test_a_report_names_the_last_operation_and_how_long_ago_it_ran():
    guarded = GuardedLines()
    guarded.guard.note_operation("PMSA003I", "opening", "multiplexer channel 4", OSError("no answer"))
    advance(212)
    guarded.lines.boards.append(BoardStuckSending([0, 0]))
    guarded.guard.ensure_idle()
    elapsed_ms, description = last_operation_parts(guarded.reports[0])
    # The clear itself takes a fraction of a millisecond, which can carry the count over a tick.
    assert elapsed_ms in (212, 213), elapsed_ms
    assert description == "PMSA003I opening on multiplexer channel 4: failed: no answer"


def test_a_report_names_a_last_operation_that_succeeded():
    guarded = GuardedLines()
    guarded.guard.note_operation("AS3935", "polling", "multiplexer channel 7")
    advance(40)
    guarded.lines.boards.append(BoardHoldingData())
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    elapsed_ms, description = last_operation_parts(guarded.reports[0])
    assert elapsed_ms in (40, 41), elapsed_ms
    assert description == "AS3935 polling on multiplexer channel 7: completed"


def test_a_failed_operation_that_leaves_a_wire_low_is_cleared_at_once():
    guarded = GuardedLines()
    guarded.lines.boards.append(BoardStuckSending([0, 0, 0, 0]))
    guarded.guard.note_operation("PMSA003I", "opening", "multiplexer channel 4", OSError("no answer"))
    assert guarded.lines.idle()
    assert guarded.guard.freed_count == 1
    assert guarded.reports[0].startswith("bus: clear after a failed operation: was SDA low, SCL high; 4 clock pulses; ")
    elapsed_ms, description = last_operation_parts(guarded.reports[0])
    assert elapsed_ms in (0, 1), elapsed_ms
    assert description == "PMSA003I opening on multiplexer channel 4: failed: no answer"


def test_a_timeout_on_idle_wires_is_cleared_and_reported_with_the_levels():
    # A wire may have been held and let go again, or the I2C controller may be stuck. Either way the levels straight
    # after the timeout are evidence, and the clear starts the controller again.
    guarded = GuardedLines()
    guarded.guard.note_operation("ICP-10125", "measuring", "multiplexer channel 0", OSError(errno.ETIMEDOUT))
    assert guarded.lines.clock_pulses == 1
    assert guarded.times_the_bus_reopened() == 1
    assert len(guarded.reports) == 1
    assert guarded.reports[0].startswith(
        "bus: clear after a timeout: was SDA high, SCL high; 1 clock pulse; now SDA high, SCL high: idle; "
    )
    _, description = last_operation_parts(guarded.reports[0])
    assert description.startswith("ICP-10125 measuring on multiplexer channel 0: failed: ")
    assert "ETIMEDOUT" in description


def test_a_call_into_a_driver_without_a_timeout_is_announced():
    guarded = GuardedLines()
    guarded.guard.announce_untimed("BME690", "reading", "multiplexer channel 1")
    assert guarded.reports == ["bus: no-timeout call: BME690 reading on multiplexer channel 1"]
    assert guarded.lines.clock_pulses == 0


def test_the_announcement_has_time_to_leave_the_presto_before_the_call_starts():
    # A driver that never returns also stops the USB serial port, so the guard waits for the line to go first.
    guarded = GuardedLines()
    before_ms = time.ticks_ms()
    guarded.guard.announce_untimed("BME690", "reading", "multiplexer channel 1")
    assert time.ticks_diff(time.ticks_ms(), before_ms) == CONSOLE_DRAIN_MS


def test_a_failed_operation_on_an_idle_bus_sends_no_pulse():
    guarded = GuardedLines()
    guarded.guard.note_operation("BME690", "reading", "multiplexer channel 1", RuntimeError("failed read_forced"))
    assert guarded.lines.clock_pulses == 0
    assert guarded.reports == []


def test_an_operation_that_the_guard_refused_is_neither_cleared_again_nor_recorded():
    guarded = GuardedLines()
    guarded.guard.note_operation("PMSA003I", "opening", "multiplexer channel 4", OSError("no answer"))
    clock_holder = BoardHoldingClock()
    guarded.lines.boards.append(clock_holder)
    error = expect_error(BusStuckError, guarded.guard.ensure_idle)
    guarded.guard.note_operation("ICP-10125", "measuring", "multiplexer channel 0", error)
    assert guarded.guard.stuck_count == 1
    # The refused operation never reached the bus, so the next report still names the one that ran before it stuck.
    guarded.lines.boards.remove(clock_holder)
    guarded.lines.boards.append(BoardHoldingData())
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    _, description = last_operation_parts(guarded.reports[-1])
    assert description == "PMSA003I opening on multiplexer channel 4: failed: no answer"


def test_a_clear_gives_up_on_a_held_clock_after_the_stretch_timeout():
    guarded = GuardedLines(BoardHoldingClock())
    started_us = time.ticks_us()
    assert not guarded.guard.clear("before a transfer")
    waited_us = time.ticks_diff(time.ticks_us(), started_us)
    assert CLOCK_STRETCH_TIMEOUT_US <= waited_us < CLOCK_STRETCH_TIMEOUT_US + 1000, waited_us
    # `machine.I2C` waits 50 ms for a held clock before it raises ETIMEDOUT, and the guard waits as long.
    assert CLOCK_STRETCH_TIMEOUT_US == 50_000


def test_the_guard_sums_itself_up_for_the_heartbeat():
    guarded = GuardedLines(BoardStuckSending([0]))
    guarded.guard.ensure_idle()
    assert guarded.guard.status_text() == "bus SDA high, SCL high, freed 1, stuck 0"
    guarded.lines.boards.append(BoardHoldingClock())
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    expect_error(BusStuckError, guarded.guard.ensure_idle)
    assert guarded.guard.status_text() == "bus SDA high, SCL low, freed 1, stuck 2"
