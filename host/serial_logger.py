"""Copy the Presto's serial console to a log file, with the date and time on each line. Runs on the computer under
CPython, never on the Presto.

Run it with `just logger`, which writes to logs/<start time>.log, such as logs/20261215T002348.log, and echoes each
line to the terminal. It runs until Ctrl-C, or for `--hours` when given, as in `just logger bench --hours 10`. Each run has a
file of its own: when two start in one second, the second writes to logs/20261215T002348-2.log.

It only reads, so Miasma keeps running. It never sends a byte, not even the Ctrl-C that mpremote sends when it
connects. That makes it the way to watch a soak test. A crash in Miasma prints a traceback, which only the console shows
whole, and the boot stage then resets the Presto.

The Presto's USB port disappears while it reboots, so a reboot shows in the log as PORT LOST, then PORT OPEN when the
port returns, then the new boot's own lines, starting with its boot count. A port that is missing when the logger starts
gives one WAITING line, and the logger keeps trying to open it. A port that another program holds when the logger tries
it gives one PORT HELD line, at the start or after PORT LOST, and the logger keeps trying until it gets the port.

The logger locks the port, so a recipe that talks to the Presto fails to connect while the logger runs, instead of
stopping Miasma in the middle of a soak test. Stop the logger before any such recipe. The lock lasts only while the port
is open, so a recipe started while the Presto reboots, when its port is gone, can still get in.

With `auto`, the logger stays with the Presto that it opened first, whichever port that one comes back on. Another one
that is plugged in while the first restarts is left alone. A PRESTO line names it once, by its identifier. When two are
plugged in at the start, or no Presto has the name that the logger was given, it stops and lists the ones that there are,
because waiting would not settle which one is meant.

A Presto that hangs can stop in the middle of a line. MicroPython sends a line's text and its ending separately, and
only while its scheduler runs, so a hang straight after a print can keep the ending back for good. When a read brings
no bytes, the logger therefore writes the text it holds as a line of its own, marked as unfinished.
"""

import argparse
import errno
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, Protocol, TextIO

import serial
from presto_port import (
    AUTO_PORT,
    BAUD_RATE,
    PortNotFoundError,
    UnclearPrestoError,
    choose_port,
    identifier_at,
    list_ports,
    local_names,
)

DEFAULT_LOG_DIRECTORY = "logs"
# How long one read waits for a first byte, which is also how often the logger checks whether its time is up.
READ_TIMEOUT_SECONDS = 1.0
REOPEN_INTERVAL_SECONDS = 1.0
# Added to a line whose text arrived but whose ending had not, one whole read later.
UNFINISHED_LINE_MARK = " [line unfinished: the Presto then sent nothing for a second]"


class SerialPort(Protocol):
    """The part of pyserial's Serial that the logger uses."""

    port: Any

    @property
    def in_waiting(self) -> int: ...

    def read(self, size: int) -> bytes: ...

    def close(self) -> None: ...


class LineAssembler:
    """Turns bytes that arrive in chunks into whole lines, without their line endings."""

    def __init__(self):
        self._pending = b""
        self._ending_already_handled = False

    def feed(self, chunk: bytes) -> "list[str]":
        """Add `chunk` and return every line that it completes."""
        self._pending += chunk
        if self._ending_already_handled and self._pending:
            # `flush()` handed over a line without its ending. If the ending comes now, it is not an empty line.
            self._pending = self._pending.removeprefix(b"\r")
            if not self._pending:
                return []
            self._pending = self._pending.removeprefix(b"\n")
            self._ending_already_handled = False
        lines = []
        while b"\n" in self._pending:
            raw_line, self._pending = self._pending.split(b"\n", 1)
            lines.append(_decode(raw_line))
        return lines

    def flush(self) -> "str | None":
        """Return the unfinished line, if any, and forget it. If its ending arrives later, `feed()` drops it."""
        if not self._pending:
            return None
        line = _decode(self._pending)
        self._pending = b""
        self._ending_already_handled = True
        return line


def _decode(raw_line: bytes) -> str:
    return raw_line.rstrip(b"\r").decode("utf-8", "replace")


def log_file_name(started: datetime) -> str:
    """Name the log after the time the logger started, in the form `just backup` uses."""
    return started.strftime("%Y%m%dT%H%M%S") + ".log"


def create_log(log_directory: str, started: datetime) -> TextIO:
    """Create this run's log and open it for writing. A log that is there already belongs to another run, such as the
    one for a second Presto, so this one's name then gets a number."""
    stem, extension = os.path.splitext(log_file_name(started))
    name = stem + extension
    run = 1
    while True:
        try:
            return open(os.path.join(log_directory, name), "x", encoding="utf-8")
        except FileExistsError:
            run += 1
            name = f"{stem}-{run}{extension}"


def stamp_line(now: datetime, line: str) -> str:
    """Put the local date and time, to the millisecond, in front of `line`."""
    return f"{now:%Y-%m-%d %H:%M:%S}.{now.microsecond // 1000:03d} {line}"


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def port_is_held(error: BaseException) -> bool:
    """Return True when an open failed because another program holds the port's lock. pyserial then raises
    SerialException with the errno of the refused `flock()`, EWOULDBLOCK, which is EAGAIN on macOS and Linux."""
    return isinstance(error, OSError) and error.errno in (errno.EAGAIN, errno.EWOULDBLOCK)


def open_presto_port(requested: str, names: "Mapping[str, str]") -> SerialPort:
    """Open the port that `requested` means, as `presto_port.choose_port()` describes, with an exclusive lock.

    mpremote locks the port in the same way, so while the logger holds it every recipe that talks to the Presto fails
    to connect, and none can stop Miasma in the middle of a soak test. A port that another program has locked raises
    OSError, so `run_logger()` waits for it. The lock is advisory, `flock()` on macOS and Linux, so a program that
    opens the port without one, such as `screen`, still gets in. Windows locks every serial port anyway.
    """
    device = choose_port(requested, list_ports(), names)
    return serial.Serial(device, BAUD_RATE, timeout=READ_TIMEOUT_SECONDS, exclusive=True)


class PrestoPortOpener:
    """Opens the port that `requested` means, again and again. After `auto` has found a Presto, it opens that one alone,
    and `write_line` gets its identifier once."""

    def __init__(self, requested: str, names: "Mapping[str, str]", write_line: "Callable[[str], None]"):
        self.requested = requested
        self.names = names
        self.write_line = write_line
        self._named = False

    def __call__(self) -> SerialPort:
        port = open_presto_port(self.requested, self.names)
        identifier = identifier_at(port.port, list_ports())
        if identifier is not None:
            if self.requested == AUTO_PORT:
                self.requested = identifier
            if not self._named:
                self._named = True
                self.write_line(f"PRESTO {identifier}")
        return port


def run_logger(
    open_port: "Callable[[], SerialPort]",
    write_line: "Callable[[str], None]",
    keep_going: "Callable[[], bool]",
    wait: "Callable[[float], None]",
) -> None:
    """Copy each line from the port to `write_line` while `keep_going()` returns True.

    `open_port()` raises OSError, which includes pyserial's SerialException, or PortNotFoundError while the Presto is
    away or another program holds its port, and `wait(seconds)` passes the time between tries. A missing port gives one
    WAITING line at the start and none after PORT LOST, because every reboot removes the port for a moment. A held port
    gives one PORT HELD line each time a try finds it newly held, after PORT LOST too. The logger tries once a second,
    so a program that takes the port and lets it go between two tries leaves no line. A KeyboardInterrupt closes the
    port and goes to the caller, after the unfinished line. An UnclearPrestoError goes to the caller at once.

    A read that brings no bytes means the Presto sent nothing for the port's whole timeout. Text still waiting for its
    line ending then goes to `write_line` with UNFINISHED_LINE_MARK, so a Presto that hangs in the middle of a line
    still gets that line into the log.
    """
    port_lost = False
    waiting_reported = False
    held_reported = False
    while keep_going():
        try:
            port = open_port()
        except UnclearPrestoError:
            raise
        except (OSError, PortNotFoundError) as error:
            if port_is_held(error):
                if not held_reported:
                    write_line(f"PORT HELD by another program: {_describe(error)}")
                    held_reported = True
            else:
                held_reported = False
                if not port_lost and not waiting_reported:
                    write_line(f"WAITING for the Presto: {_describe(error)}")
                    waiting_reported = True
            wait(REOPEN_INTERVAL_SECONDS)
            continue
        write_line(f"PORT OPEN {port.port}")
        port_lost = False
        waiting_reported = False
        held_reported = False
        assembler = LineAssembler()
        try:
            while keep_going():
                # Only what is there already, or else the next byte. pyserial would wait for any more until the timeout,
                # and a port that goes meanwhile, as at every reset, takes along all that the read had gathered.
                chunk = port.read(port.in_waiting or 1)
                for line in assembler.feed(chunk):
                    write_line(line)
                if not chunk:
                    stalled_line = assembler.flush()
                    if stalled_line is not None:
                        write_line(stalled_line + UNFINISHED_LINE_MARK)
        except OSError as error:
            _write_unfinished_line(assembler, write_line)
            write_line(f"PORT LOST: {_describe(error)}")
            port_lost = True
        finally:
            _write_unfinished_line(assembler, write_line)
            port.close()
        if port_lost:
            wait(REOPEN_INTERVAL_SECONDS)


def _write_unfinished_line(assembler: LineAssembler, write_line: "Callable[[str], None]"):
    unfinished_line = assembler.flush()
    if unfinished_line is not None:
        write_line(unfinished_line)


def main(arguments: "Sequence[str]", echo: "Callable[[str], None]" = lambda line: print(line, flush=True)) -> int:
    parser = argparse.ArgumentParser(description="Copy the Presto's serial console to a timestamped log file.")
    parser.add_argument(
        "--port", default=AUTO_PORT, help="the Presto's name, its identifier, its port, or `auto` for the only one"
    )
    parser.add_argument("--log-directory", default=DEFAULT_LOG_DIRECTORY, help="folder for the log, created if missing")
    parser.add_argument(
        "--hours", type=float, default=None, help="stop after this many hours; omit to run until Ctrl-C"
    )
    options = parser.parse_args(arguments)

    os.makedirs(options.log_directory, exist_ok=True)
    deadline = None if options.hours is None else time.monotonic() + options.hours * 3600

    def keep_going() -> bool:
        return deadline is None or time.monotonic() < deadline

    with create_log(options.log_directory, datetime.now()) as log_file:

        def write_line(line: str):
            stamped = stamp_line(datetime.now(), line)
            log_file.write(stamped + "\n")
            log_file.flush()
            echo(stamped)

        duration = "until Ctrl-C" if options.hours is None else f"for {options.hours:g} h"
        write_line(f"logger started on {options.port}, writing {log_file.name} {duration}")
        try:
            run_logger(PrestoPortOpener(options.port, local_names(), write_line), write_line, keep_going, time.sleep)
        except UnclearPrestoError as error:
            write_line(f"logger stopped: {error}")
            return 1
        except KeyboardInterrupt:
            write_line("logger stopped by Ctrl-C")
            return 0
        write_line(f"logger stopped after {options.hours:g} h")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
