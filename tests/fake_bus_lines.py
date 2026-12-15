"""A model of the Qw/ST bus's two wires, SDA and SCL, for the tests of a stuck bus.

Each wire is open-drain, so it reads high unless something pulls it low. `connect()` joins a BusLines to the pins in
tests/fakes/machine.py, which then pull and read its wires. A FakeI2C given the same BusLines times out while a wire
is low, as rp2's `machine.I2C` does.

Three models hold a wire low:

- A BoardStuckSending was cut off part-way through sending a byte. It holds SDA low for each 0 bit it still has to
  send, and lets go once the byte is out and nobody asks for another, or at a STOP.
- A BoardHoldingData holds SDA low whatever the clock does.
- A BoardHoldingClock holds SCL low, for good or for a while, and no clock pulse can change that.

The wires count what the Presto's pins did to them: clock pulses, STOP conditions, and START conditions. An edge that
a board makes, as when a test adds a board that already holds a wire, is not counted.
"""

import time

import machine

from miasma.bus import QWST_SCL_PIN, QWST_SDA_PIN

BITS_PER_BYTE = 8


class BoardStuckSending:
    """A board cut off while sending a byte. `remaining_bits` holds the bits it has yet to send, the one on the wire
    now first. After the last one it releases SDA for the acknowledge bit. If the Presto acknowledges, the board
    sends another byte, all zeros."""

    def __init__(self, remaining_bits: "list[int]"):
        self._bits = list(remaining_bits)
        self._awaiting_acknowledge = False
        self._acknowledged = False
        self.finished = False

    def holds_data(self) -> bool:
        return not self.finished and not self._awaiting_acknowledge and self._bits[0] == 0

    def holds_clock(self) -> bool:
        return False

    def clock_fell(self):
        if self.finished:
            return
        if self._awaiting_acknowledge:
            self._awaiting_acknowledge = False
            if self._acknowledged:
                self._bits = [0] * BITS_PER_BYTE
            else:
                self.finished = True
            return
        self._bits.pop(0)
        if not self._bits:
            self._awaiting_acknowledge = True

    def clock_rose(self, data_level: int):
        if self._awaiting_acknowledge:
            self._acknowledged = data_level == 0

    def stopped(self):
        self.finished = True


class BoardHoldingData:
    """A board that holds SDA low and ignores the clock, so no bus clear frees it."""

    def holds_data(self) -> bool:
        return True

    def holds_clock(self) -> bool:
        return False

    def clock_fell(self):
        pass

    def clock_rose(self, data_level: int):
        pass

    def stopped(self):
        pass


class BoardHoldingClock:
    """A board that holds SCL low: for good, or for `release_after_us` on the fake clock, as a board that stretches
    the clock does."""

    def __init__(self, release_after_us: "int | None" = None):
        self._release_at_us = None if release_after_us is None else time.ticks_add(time.ticks_us(), release_after_us)

    def holds_data(self) -> bool:
        return False

    def holds_clock(self) -> bool:
        release_at_us = self._release_at_us
        return release_at_us is None or time.ticks_diff(time.ticks_us(), release_at_us) < 0

    def clock_fell(self):
        pass

    def clock_rose(self, data_level: int):
        pass

    def stopped(self):
        pass


class BusLines:
    """The two wires, the boards holding them, and a count of what the Presto's pins did."""

    def __init__(self, *boards):
        self.sda_pin = QWST_SDA_PIN
        self.scl_pin = QWST_SCL_PIN
        self.boards = list(boards)
        self.clock_pulses = 0
        self.stops = 0
        self.starts = 0
        # False while the pins are plain GPIOs, as during a bus clear. A transfer then is a mistake.
        self.pins_on_i2c = True
        self._presto_pulls_low = {QWST_SDA_PIN: False, QWST_SCL_PIN: False}
        self._seen_levels = self._levels_now()

    def connect(self):
        """Join the wires to the pins of the fake `machine` module, in place of any wires joined before."""
        machine.connect_lines(self)  # pyright: ignore[reportAttributeAccessIssue] - the fake machine has this

    def carries(self, pin_number: int) -> bool:
        return pin_number in self._presto_pulls_low

    def level(self, pin_number: int) -> int:
        """What a pin reads on its wire, after the boards have reacted to anything that changed."""
        self._settle()
        sda_level, scl_level = self._seen_levels
        return sda_level if pin_number == self.sda_pin else scl_level

    def idle(self) -> bool:
        self._settle()
        return self._seen_levels == (1, 1)

    def presto_pulls(self, pin_number: int, pulls_low: bool):
        """Called by a fake pin when it pulls its wire low or lets it go."""
        self._settle()
        self._presto_pulls_low[pin_number] = pulls_low
        self._settle(caused_by_presto=True)

    def release_by_presto(self):
        """Let go of both wires, as the I2C controller does when it is reset."""
        self.presto_pulls(self.sda_pin, False)
        self.presto_pulls(self.scl_pin, False)

    def _levels_now(self) -> "tuple[int, int]":
        sda_low = self._presto_pulls_low[self.sda_pin] or any(board.holds_data() for board in self.boards)
        scl_low = self._presto_pulls_low[self.scl_pin] or any(board.holds_clock() for board in self.boards)
        return (0 if sda_low else 1, 0 if scl_low else 1)

    def _settle(self, caused_by_presto: bool = False):
        """Tell the boards about each edge since the last look. A board's reaction can move SDA, so look again until
        nothing changes. Only an edge that a pin of the Presto made counts as a pulse, a STOP, or a START."""
        while True:
            levels = self._levels_now()
            if levels == self._seen_levels:
                return
            sda_before, scl_before = self._seen_levels
            sda_now, scl_now = levels
            self._seen_levels = levels
            if scl_before and not scl_now:
                for board in self.boards:
                    board.clock_fell()
            elif scl_now and not scl_before:
                if caused_by_presto:
                    self.clock_pulses += 1
                for board in self.boards:
                    board.clock_rose(sda_now)
            elif scl_now and sda_now and not sda_before:
                if caused_by_presto:
                    self.stops += 1
                for board in self.boards:
                    board.stopped()
            elif scl_now and sda_before and not sda_now and caused_by_presto:
                self.starts += 1
            # A board's reaction to this edge is its own doing, not the Presto's.
            caused_by_presto = False
