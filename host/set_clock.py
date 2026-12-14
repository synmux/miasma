"""Set the Presto's DS3231 to this computer's clock, in UTC. Runs on the computer under CPython, never on the Presto.

Run it with `just set-clock`. It mounts src/ on the Presto, builds `miasma.sensors.ds3231.Ds3231` once, and measures
how long a command takes to reach the Presto. It then sends `set_time()` early by half that round trip, so the write
reaches the DS3231's seconds register at the start of a second. The DS3231 datasheet says, under "Clock and Calendar",
that writing that register restarts the chip's count to the next second, so the clock lands within a few milliseconds
of this computer's.

The datasheet leaves out one case. On 2026-12-14 a write that landed on one of the chip's own ticks did not cancel
that tick, and the clock ended up a second ahead. An earlier run leaves the chip ticking at the start of each second,
just where the next run's write lands, so every run after the first would hit that case. So the script writes twice. The first write lands half a second into a
second, which moves the chip's tick to the half second, and leaves it there even if it collides with a tick. The
second write, at the start of a second, then lands half a second from any tick.

To check the result, it watches the DS3231 tick over a few times and compares each tick with this computer's clock.
It raises ClockError if the DS3231 ends up more than OFFSET_TOLERANCE_SECONDS away. It writes only to the clock chip,
never to the flash, and it does not use Wi-Fi. At the end it closes the multiplexer's channels, unmounts src/, and
leaves the raw REPL, the prompt that mpremote sends commands through. The application stays stopped, as after
`just run`, so `just set-clock` resets the Presto afterwards.
"""

import argparse
import math
import os
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from typing import Any, Protocol

import serial.tools.list_ports
from mpremote.transport import TransportError, TransportExecError
from mpremote.transport_serial import SerialTransport

AUTO_PORT = "auto"
BAUD_RATE = 115200
LATENCY_SAMPLES = 15
TARGET_MARGIN_SECONDS = 1.0
# How far into a second the first write goes, to move the chip's tick away from where the second write lands. It
# needs no correction for the trip to the Presto, because the two writes only have to land far apart.
FIRST_WRITE_DELAY_SECONDS = 0.5
VERIFY_SECONDS = 4.0
OFFSET_TOLERANCE_SECONDS = 0.1

# Runs on the Presto. The multiplexer comes before the clock, so CLEANUP_CODE can close its channels even when the
# DS3231 does not answer.
SETUP_CODE = """from miasma.bus import open_qwst_bus
from miasma.multiplexer import DS3231_CHANNEL, Multiplexer, Route
from miasma.sensors.ds3231 import Ds3231
i2c = open_qwst_bus()
multiplexer = Multiplexer(i2c)
clock = Ds3231(Route(i2c, multiplexer, DS3231_CHANNEL))"""
CLEANUP_CODE = """if "multiplexer" in globals():
    multiplexer.close_all()"""
READ_TIME_EXPRESSION = "clock.read_time()"
TEMPERATURE_EXPRESSION = "clock.temperature_celsius()"


class ClockError(Exception):
    """Setting the clock failed in a way that you can act on, such as a DS3231 that ended up too far out."""


class Port(Protocol):
    device: str
    vid: "int | None"
    pid: "int | None"


class Transport(Protocol):
    """The part of mpremote's SerialTransport that this script uses."""

    def enter_raw_repl(self, soft_reset: bool = True) -> None: ...
    def exit_raw_repl(self) -> None: ...
    def mount_local(self, path: str) -> None: ...
    def umount_local(self) -> None: ...
    def exec(self, command: str) -> bytes: ...

    # mpremote prints the expression's repr() on the Presto and parses it back as a Python literal.
    def eval(self, expression: str) -> Any: ...


class TimedRead:
    """One DS3231 reading, with this computer's clock just before the request left and just after the reply came."""

    def __init__(self, started_seconds: float, reading: "tuple | None", finished_seconds: float):
        self.started_seconds = started_seconds
        self.reading = reading
        self.finished_seconds = finished_seconds


def choose_port(requested: str, ports: "Sequence[Port]") -> str:
    """Return `requested`, or for `auto` the first USB serial port in `ports`, as `mpremote connect auto` picks."""
    if requested != AUTO_PORT:
        return requested
    for port in ports:
        if port.vid is not None and port.pid is not None:
            return port.device
    raise ClockError("no USB serial device found. Is the Presto plugged in?")


def next_target_second(now_seconds: float, margin_seconds: float) -> datetime:
    """Return the first whole UTC second at least `margin_seconds` after `now_seconds`."""
    return datetime.fromtimestamp(math.ceil(now_seconds + margin_seconds), tz=timezone.utc)


def set_time_command(target: datetime) -> str:
    """Return the Presto command that sets the DS3231 to `target`, which must be a UTC time."""
    if target.utcoffset() != timezone.utc.utcoffset(None):
        raise ValueError(f"the DS3231 keeps UTC, so {target.isoformat()} must be a UTC time")
    return f"clock.set_time({tuple(target.timetuple()[:6])})"


def rollover_offset(previous: TimedRead, current: TimedRead) -> "tuple[float, float] | None":
    """Bound how far the DS3231 runs behind this computer, from two reads either side of one of its ticks.

    The tick to `current`'s second happened after `previous` was sent and before `current` came back. Returns that
    window, as this computer's time minus the DS3231's second, so a positive number means the DS3231 is behind.
    Returns None if both reads show the same second, or if either read found the clock unset.
    """
    if previous.reading is None or current.reading is None or previous.reading[:6] == current.reading[:6]:
        return None
    clock_second = datetime(*current.reading[:6], tzinfo=timezone.utc).timestamp()
    return previous.started_seconds - clock_second, current.finished_seconds - clock_second


def describe_device_error(error: TransportExecError) -> str:
    """Return the last line of the Presto's traceback, which names the exception and its message."""
    lines = error.error_output.strip().splitlines()
    return lines[-1] if lines else "the Presto raised an exception with no message"


def describe_reading(reading: "tuple | None") -> str:
    if reading is None:
        return "not set (the oscillator stop flag is up)"
    return datetime(*reading[:6], tzinfo=timezone.utc).isoformat()


def wait_until(now: "Callable[[], float]", moment_seconds: float):
    """Spin until `now()` reaches `moment_seconds`. A sleep can wake a few milliseconds late."""
    while now() < moment_seconds:
        pass


def timed_read(transport: Transport, now: "Callable[[], float]") -> TimedRead:
    started_seconds = now()
    reading = transport.eval(READ_TIME_EXPRESSION)
    return TimedRead(started_seconds, reading, now())


def measure_offset(transport: Transport, now: "Callable[[], float]", report: "Callable[[str], None]"):
    """Watch the DS3231 for VERIFY_SECONDS and return the tightest bounds on its offset across the ticks it saw."""
    earliest_bounds: "list[float]" = []
    latest_bounds: "list[float]" = []
    previous = timed_read(transport, now)
    stop_seconds = now() + VERIFY_SECONDS
    while now() < stop_seconds:
        current = timed_read(transport, now)
        if current.reading is None:
            raise ClockError("the DS3231 raised its oscillator stop flag again straight after being set")
        bounds = rollover_offset(previous, current)
        if bounds is not None:
            earliest_bounds.append(bounds[0])
            latest_bounds.append(bounds[1])
            report(
                f"DS3231 ticked to {describe_reading(current.reading)} between "
                f"{bounds[0] * 1000:+.1f} ms and {bounds[1] * 1000:+.1f} ms of this computer's second"
            )
        previous = current
    if not earliest_bounds:
        raise ClockError(f"the DS3231 did not tick once in {VERIFY_SECONDS:.0f} s of watching")
    return max(earliest_bounds), min(latest_bounds)


def set_clock(
    transport: Transport,
    source_directory: str,
    now: "Callable[[], float]" = time.time,
    report: "Callable[[str], None]" = print,
) -> "tuple[float, float]":
    """Set the DS3231 behind `transport` to `now()`, in UTC, check it, and return the bounds on its offset."""
    transport.enter_raw_repl(soft_reset=True)
    try:
        transport.mount_local(source_directory)
        try:
            transport.exec(SETUP_CODE)
            report(f"DS3231 before: {describe_reading(transport.eval(READ_TIME_EXPRESSION))}")

            round_trips = []
            for _ in range(LATENCY_SAMPLES):
                read = timed_read(transport, now)
                round_trips.append(read.finished_seconds - read.started_seconds)
            lead_seconds = statistics.median(round_trips) / 2

            first_target = next_target_second(now(), TARGET_MARGIN_SECONDS)
            wait_until(now, first_target.timestamp() + FIRST_WRITE_DELAY_SECONDS)
            transport.exec(set_time_command(first_target))
            report(
                f"DS3231 set to {first_target.isoformat()} about {FIRST_WRITE_DELAY_SECONDS * 1000:.0f} ms into that "
                "second, to move its tick away from the next write"
            )

            target = next_target_second(now(), TARGET_MARGIN_SECONDS)
            wait_until(now, target.timestamp() - lead_seconds)
            transport.exec(set_time_command(target))
            report(
                f"DS3231 set to {target.isoformat()}, sent {lead_seconds * 1000:.1f} ms early "
                f"(half the {statistics.median(round_trips) * 1000:.1f} ms round trip)"
            )

            earliest, latest = measure_offset(transport, now, report)
            if earliest > OFFSET_TOLERANCE_SECONDS or latest < -OFFSET_TOLERANCE_SECONDS:
                raise ClockError(
                    f"the DS3231 ended up {earliest * 1000:+.0f} ms to {latest * 1000:+.0f} ms from this computer's "
                    f"clock, beyond the {OFFSET_TOLERANCE_SECONDS * 1000:.0f} ms tolerance"
                )
            report(
                f"DS3231 offset: between {earliest * 1000:+.1f} ms and {latest * 1000:+.1f} ms "
                "(positive means it is behind this computer)"
            )
            report(f"DS3231 temperature: {transport.eval(TEMPERATURE_EXPRESSION)} °C")
            return earliest, latest
        finally:
            transport.exec(CLEANUP_CODE)
            transport.umount_local()
    finally:
        transport.exit_raw_repl()


def main(arguments: "Sequence[str]") -> int:
    parser = argparse.ArgumentParser(description="Set the Presto's DS3231 to this computer's clock, in UTC.")
    parser.add_argument("--port", default=AUTO_PORT, help="serial port of the Presto, or `auto` for the first USB one")
    parser.add_argument("--source", default="src", help="directory to mount on the Presto, holding miasma/")
    options = parser.parse_args(arguments)
    try:
        port = choose_port(options.port, sorted(serial.tools.list_ports.comports()))
        transport = SerialTransport(port, baudrate=BAUD_RATE)
        try:
            set_clock(transport, os.path.abspath(options.source), report=lambda message: print(message, flush=True))
        finally:
            transport.close()
    except TransportExecError as error:
        print(f"set-clock: the Presto raised {describe_device_error(error)}", file=sys.stderr)
        return 1
    except (ClockError, TransportError) as error:
        print(f"set-clock: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
