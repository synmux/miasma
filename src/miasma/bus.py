"""The Presto's Qw/ST I2C bus, which every Miasma board shares, and the guard that frees it when a board holds it.

GPIO 40 and 41 carry the Qw/ST port as I2C0. The bus runs at 50 kHz, half the 100 kHz top of standard mode, which is
the only mode the PMSA003I is specified for. At 100 kHz the PMSA003I tore about 1 frame in 40 to 1 in 90, and some of
its reads failed with EIO and left SDA held low. syn chose 50 kHz on 2026-12-15 to give the sensor twice as long for
each clock edge. The overnight soak test of 2026-12-16 showed no gain, with 1 attempt in 66 torn. The torn bytes show
the sensor counting SCL edges that the Presto never sent, which depends on how each edge looks at the sensor and not on
how many come each second, as docs/sensors/pmsa003i.md explains. Every other board accepts 100 kHz or more, and the
AS3935's datasheet allows 400 kHz only when it is alone on the bus.

Pimoroni's breakout drivers accept this `machine.I2C`, but only a hardware `machine.I2C`, never a `SoftI2C`. They take
its speed too: pimoroni-pico v1.29.0's `pimoroni_i2c.cpp` builds its own `I2C` from the object's `freq`. On 2026-12-15
all ten modules passed the sensor check at 50 kHz, and the PMSA003I's 32-byte reads took 6.3 ms after the C drivers
had started, as they did before.

A stuck bus
-----------

Both wires, SDA and SCL, idle high, and any board can pull one low. A board that stops part-way through a transfer can
keep holding one, and then no transfer to any board can start. Boards behind the PCA9548 share the Presto's wires
while their channel is open, so one stuck board behind an open channel stops all of them, and the multiplexer cannot be
told to close the channel, because that command needs the same wires. The Presto's reset button does not help. It
resets the RP2350, but the boards keep their power, so the stuck board keeps holding the wire and the multiplexer
keeps its channel open. That happened on 2026-12-15, and only unplugging the Presto ended it.

`machine.I2C` gives up on a stuck bus after 50 ms and raises OSError(ETIMEDOUT). Pimoroni's C drivers call the
pico-sdk's `i2c_write_blocking` and `i2c_read_blocking`, which have no timeout, so on a stuck bus they never return,
and Ctrl-C cannot stop them.

`BusGuard` reads the two wires through their pins, which took 19 µs on the development Presto, and `ensure_idle()`
runs each time a route is selected, before every operation, so no driver starts on a stuck bus. When a wire is low
the guard runs the bus clear from section 3.1.16 of the I2C specification (NXP UM10204): it takes the pins from the
I2C controller, sends up to nine clock pulses with a STOP after each one, and gives the pins back. A board cut off
while it sends a byte lets go of SDA within nine pulses. No pulse can be sent while a board holds SCL, and nothing the
Presto can do frees that. The guard then raises BusStuckError, the sensors read as missing, and Miasma keeps running
and tries again at each retry.

The guard reports each clear on the serial console with the level of each wire before and after, the number of
pulses, and the last operation on the bus, which is the one to suspect. A clear that leaves the bus as stuck as the
last report did is counted, not reported again.

One hang remains. The guard checks the wires before a transfer, so a bus that sticks in the middle of a C driver's own
transfer still stops Miasma for good, and a hung Presto reports nothing. The guard therefore announces each call into
such a driver before it starts, and after a hang that announcement is the last line in the log.
"""

import errno
import time

from machine import I2C, Pin
from micropython import const

from miasma.console import drain, log

QWST_I2C_ID = const(0)
QWST_SDA_PIN = const(40)
QWST_SCL_PIN = const(41)
BUS_FREQUENCY_HZ = const(50_000)

# The I2C specification's bus clear: nine clock pulses are enough for a board to finish any byte it was sending.
BUS_CLEAR_PULSES = const(9)
# The wait between two edges of a bus clear. Standard mode asks for 4.7 µs, and MicroPython's own time per call
# makes the real gap longer, so the pulses stay well under 100 kHz.
BUS_CLEAR_STEP_US = const(5)
# How long a bus clear waits for a board to let go of SCL. A board may hold the clock for a while to slow a transfer
# down, and `machine.I2C` waits 50 ms for the same thing before it gives up, so the guard is no less patient.
CLOCK_STRETCH_TIMEOUT_US = const(50_000)

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable, Protocol

    class I2CBus(Protocol):
        """The `machine.I2C` methods that Miasma and the drivers it wraps call. Tests pass a fake that has them too.

        Leading double underscores mark the parameters positional-only for the type checker, matching the stubs,
        without the `/` syntax that MicroPython's compiler rejects.
        """

        def scan(self) -> "list[int]": ...
        def writeto(self, __address: int, __buffer: bytes, __stop: bool = True) -> int: ...
        def readfrom(self, __address: int, __count: int, __stop: bool = True) -> bytes: ...
        def readfrom_into(self, __address: int, __buffer: bytearray, __stop: bool = True) -> None: ...
        def writeto_mem(self, __address: int, __register: int, __buffer: bytes) -> None: ...
        def readfrom_mem(self, __address: int, __register: int, __count: int) -> bytes: ...
        def readfrom_mem_into(self, __address: int, __register: int, __buffer: bytearray) -> None: ...


def open_qwst_bus() -> I2C:
    """Open I2C0 on the Qw/ST port. Open it once and share it, because every board hangs off the same two wires.

    Each call returns the same object and starts the I2C controller again, which also gives GPIO 40 and 41 back to
    it after a bus clear.
    """
    return I2C(QWST_I2C_ID, sda=Pin(QWST_SDA_PIN), scl=Pin(QWST_SCL_PIN), freq=BUS_FREQUENCY_HZ)


def open_guarded_qwst_bus(report: "Callable[[str], object]" = log) -> "tuple[I2C, BusGuard]":
    """Open the Qw/ST bus, put a guard on it, and clear the bus once. Returns the bus and the guard.

    The application starts this way. A reset can cut the Presto off part-way through a transfer and leave a board
    waiting to finish a byte, and the clear ends that. On an idle bus it costs one clock pulse and a STOP, and its
    report puts the level of each wire at start-up on the serial console. `report` defaults to `miasma.console.log`.
    """
    i2c = open_qwst_bus()
    guard = BusGuard(report=report)
    guard.clear("at start-up")
    return i2c, guard


def line_levels_text(sda_level: int, scl_level: int) -> str:
    """Describe the level of each wire, as in "SDA low, SCL high"."""
    return f"SDA {'high' if sda_level else 'low'}, SCL {'high' if scl_level else 'low'}"


class BusError(OSError):
    """An OSError that carries both an error number, in `errno`, and a message that reads as a sentence.

    MicroPython prints a plain `OSError(110, "text")` as `(110, 'text')`, which would end up in the middle of a
    sensor's error message. `str()` of this class gives the message alone.
    """

    def __init__(self, error_number: int, message: str):
        super().__init__(error_number, message)

    def __str__(self) -> str:
        return self.args[1]


class BusStuckError(BusError):
    """A board holds SDA or SCL low, and a bus clear did not free it. The message names the levels, and `errno` is
    ETIMEDOUT, which is what `machine.I2C` raises on such a bus."""


class BusGuard:
    """Watches the two wires of the Qw/ST bus, and clears the bus when a board holds one low.

    `reopen_bus` starts the I2C controller again after a clear and defaults to `open_qwst_bus`. `report` takes each
    message for the serial console and defaults to `miasma.console.log`.

    `freed_count` counts the clears that freed a stuck bus, and `stuck_count` those that left it stuck.
    """

    def __init__(
        self,
        sda_pin: int = QWST_SDA_PIN,
        scl_pin: int = QWST_SCL_PIN,
        reopen_bus: "Callable[[], object]" = open_qwst_bus,
        report: "Callable[[str], object]" = log,
    ):
        # A Pin built without a mode leaves the pin with the I2C controller, and still reads the wire.
        self._sda = Pin(sda_pin)
        self._scl = Pin(scl_pin)
        self._reopen_bus = reopen_bus
        self._report = report
        self.freed_count = 0
        self.stuck_count = 0
        self._failed_clears_in_a_row = 0
        self._reported_stuck_levels: "tuple[int, int] | None" = None
        self._last_sensor_name: "str | None" = None
        self._last_action = ""
        self._last_route: object = None
        self._last_error: "Exception | None" = None
        self._last_operation_ms = 0

    def lines(self) -> "tuple[int, int]":
        """Return the levels of SDA and SCL, 1 for high and 0 for low."""
        return self._sda(), self._scl()

    def idle(self) -> bool:
        """Return True if both wires read high, as they do between transfers."""
        return bool(self._sda() and self._scl())

    def ensure_idle(self):
        """Return if both wires are high, as they are between transfers. If one is low, clear the bus, and raise
        BusStuckError if that does not free it. `Route.select()` calls this, through the multiplexer for a board behind
        one, before every operation."""
        if self.idle():
            if self._reported_stuck_levels is not None:
                failed_clears = self._failed_clears_in_a_row
                self._report(
                    f"bus: idle again without a clear, after {failed_clears} "
                    f"clear{'' if failed_clears == 1 else 's'} that did not free it"
                )
                self._reported_stuck_levels = None
                self._failed_clears_in_a_row = 0
            return
        self.recover("before a transfer")

    def recover(self, reason: str):
        """Clear the bus, and raise BusStuckError if a wire is still low afterwards. `reason` says when, as for
        `clear()`. Call this after a transfer times out, which means the bus stuck part-way through it."""
        if not self.clear(reason):
            sda_level, scl_level = self.lines()
            raise BusStuckError(
                errno.ETIMEDOUT,
                f"the Qw/ST bus is stuck with {line_levels_text(sda_level, scl_level)}, and a bus clear did not free it",
            )

    def note_operation(self, sensor_name: str, action: str, route: object, error: "Exception | None" = None):
        """Record the operation that just ran on the bus, so that the next report can name it. `error` is what it
        raised, or None if it completed.

        A failure that leaves a wire low is cleared at once, while the operation that caused it is still the last one,
        and so is any timeout. An operation that the guard itself refused with BusStuckError never reached the bus, so
        it is not recorded, and the last operation stays the one that ran before the bus stuck.
        """
        if isinstance(error, BusStuckError):
            return
        self._last_sensor_name = sensor_name
        self._last_action = action
        self._last_route = route
        self._last_error = error
        self._last_operation_ms = time.ticks_ms()
        if error is None:
            return
        if isinstance(error, OSError) and error.errno == errno.ETIMEDOUT:
            # The wires may read high again by now. The report still records their levels, and the clear starts the
            # I2C controller again in case the timeout left it stuck.
            self.clear("after a timeout")
        elif not self.idle():
            self.clear("after a failed operation")

    def announce_untimed(self, sensor_name: str, action: str, route: object):
        """Report an operation that is about to start in a driver with no timeout, such as one of Pimoroni's C
        drivers. If the bus sticks during it, the driver never returns, and nothing can report that afterwards. This
        line is then the last one in the log, and it names the operation that hung.

        A driver that never returns also stops the USB serial port, so this waits `CONSOLE_DRAIN_MS` for the line to
        leave the Presto before it returns."""
        self._report(f"bus: no-timeout call: {sensor_name} {action} on {route}")
        drain()

    def clear(self, reason: str) -> bool:
        """Run a bus clear, report it, and return True if both wires are high afterwards. `reason` says when it ran,
        as in "at start-up".

        On an idle bus this sends one clock pulse and a STOP, which ends a transfer that a reset cut short. A clear
        that leaves the bus as stuck as the last one did is counted but not reported again.
        """
        sda_before, scl_before = self.lines()
        pulses = 0
        clock_held = False
        sda = self._sda
        scl = self._scl
        try:
            # An open-drain pin given a value of 1 lets its wire go, so taking the pins never pulls a wire low.
            scl.init(Pin.OPEN_DRAIN, Pin.PULL_UP, value=1)
            sda.init(Pin.OPEN_DRAIN, Pin.PULL_UP, value=1)
            clock_held = not self._clock_rises()
            while not clock_held and pulses < BUS_CLEAR_PULSES:
                scl(0)
                time.sleep_us(BUS_CLEAR_STEP_US)
                # SDA goes low while SCL is low, so that letting it go once SCL is high makes a STOP.
                sda(0)
                time.sleep_us(BUS_CLEAR_STEP_US)
                scl(1)
                if not self._clock_rises():
                    clock_held = True
                    sda(1)
                    break
                pulses += 1
                time.sleep_us(BUS_CLEAR_STEP_US)
                sda(1)
                time.sleep_us(BUS_CLEAR_STEP_US)
                if sda():
                    break
        finally:
            self._reopen_bus()
        sda_after, scl_after = self.lines()
        was_stuck = not (sda_before and scl_before)
        idle = bool(sda_after and scl_after)

        if idle:
            if was_stuck:
                self.freed_count += 1
            self._reported_stuck_levels = None
            self._failed_clears_in_a_row = 0
        else:
            self.stuck_count += 1
            self._failed_clears_in_a_row += 1
            if self._reported_stuck_levels == (sda_after, scl_after):
                return False
            self._reported_stuck_levels = (sda_after, scl_after)

        if clock_held and pulses == 0:
            pulses_text = "no clock pulse, because SCL is held low"
        elif clock_held:
            pulses_text = f"{pulses} clock pulse{'' if pulses == 1 else 's'}, then SCL was held low"
        else:
            pulses_text = f"{pulses} clock pulse{'' if pulses == 1 else 's'}"
        outcome = ("freed" if was_stuck else "idle") if idle else "still stuck"
        self._report(
            f"bus: clear {reason}: was {line_levels_text(sda_before, scl_before)}; {pulses_text}; "
            f"now {line_levels_text(sda_after, scl_after)}: {outcome}; {self._last_operation_text()}"
        )
        return idle

    def status_text(self) -> str:
        """Sum up the wires and the clears so far, for the heartbeat."""
        sda_level, scl_level = self.lines()
        return f"bus {line_levels_text(sda_level, scl_level)}, freed {self.freed_count}, stuck {self.stuck_count}"

    def _clock_rises(self) -> bool:
        """Wait for SCL to read high, and return False if a board still holds it after CLOCK_STRETCH_TIMEOUT_US."""
        scl = self._scl
        if scl():
            return True
        deadline_us = time.ticks_add(time.ticks_us(), CLOCK_STRETCH_TIMEOUT_US)
        while not scl():
            if time.ticks_diff(time.ticks_us(), deadline_us) >= 0:
                return False
            time.sleep_us(BUS_CLEAR_STEP_US)
        return True

    def _last_operation_text(self) -> str:
        if self._last_sensor_name is None:
            return "no operation before it"
        elapsed_ms = time.ticks_diff(time.ticks_ms(), self._last_operation_ms)
        result = "completed" if self._last_error is None else f"failed: {self._last_error}"
        return (
            f"last operation {elapsed_ms} ms earlier: "
            f"{self._last_sensor_name} {self._last_action} on {self._last_route}: {result}"
        )
