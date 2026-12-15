"""Copy the Presto's serial console to a log file, with the date and time on each line. Runs on the computer under
CPython, never on the Presto.

Run it with `just logger`, which writes to logs/<start time>.log, such as logs/20261215T002348.log, and echoes each
line to the terminal. It runs until Ctrl-C, or for `--hours` when given, as in `just logger --hours 10`.

It only reads, so Miasma keeps running. It never sends a byte, not even the Ctrl-C that mpremote sends when it
connects. That makes it the way to watch a soak test. A crash in Miasma does not reboot the Presto. It prints a
traceback and leaves the screen frozen, and only the console shows why.

The Presto's USB port disappears while it reboots, so a reboot shows in the log as PORT LOST, then PORT OPEN when the
port returns, then the new boot's own lines, starting with its boot count. A port that is missing when the logger
starts gives one WAITING line, and the logger keeps trying to open it. While the logger holds the port, mpremote
cannot use it, so stop the logger before any recipe that talks to the Presto.
"""

import argparse
import os
import sys
import time
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any, Protocol

import serial
from presto_port import AUTO_PORT, BAUD_RATE, PortNotFoundError, choose_port, list_ports

DEFAULT_LOG_DIRECTORY = "logs"
READ_SIZE = 4096
# How long one read waits for data, which is also how often the logger checks whether its time is up.
READ_TIMEOUT_SECONDS = 1.0
REOPEN_INTERVAL_SECONDS = 1.0


class SerialPort(Protocol):
    """The part of pyserial's Serial that the logger uses."""

    port: Any

    def read(self, size: int) -> bytes: ...

    def close(self) -> None: ...


class LineAssembler:
    """Turns bytes that arrive in chunks into whole lines, without their line endings."""

    def __init__(self):
        self._pending = b""

    def feed(self, chunk: bytes) -> "list[str]":
        """Add `chunk` and return every line that it completes."""
        self._pending += chunk
        lines = []
        while b"\n" in self._pending:
            raw_line, self._pending = self._pending.split(b"\n", 1)
            lines.append(_decode(raw_line))
        return lines

    def flush(self) -> "str | None":
        """Return the unfinished line, if any, and forget it."""
        if not self._pending:
            return None
        line = _decode(self._pending)
        self._pending = b""
        return line


def _decode(raw_line: bytes) -> str:
    return raw_line.rstrip(b"\r").decode("utf-8", "replace")


def log_file_name(started: datetime) -> str:
    """Name the log after the time the logger started, in the form `just backup` uses."""
    return started.strftime("%Y%m%dT%H%M%S") + ".log"


def stamp_line(now: datetime, line: str) -> str:
    """Put the local date and time, to the millisecond, in front of `line`."""
    return f"{now:%Y-%m-%d %H:%M:%S}.{now.microsecond // 1000:03d} {line}"


def _describe(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}"


def run_logger(
    open_port: "Callable[[], SerialPort]",
    write_line: "Callable[[str], None]",
    keep_going: "Callable[[], bool]",
    wait: "Callable[[float], None]",
) -> None:
    """Copy each line from the port to `write_line` while `keep_going()` returns True.

    `open_port()` raises OSError, which includes pyserial's SerialException, or PortNotFoundError while the Presto is
    away, and `wait(seconds)` passes the time between tries. A KeyboardInterrupt closes the port and goes to the
    caller, after the unfinished line.
    """
    port_lost = False
    waiting_reported = False
    while keep_going():
        try:
            port = open_port()
        except (OSError, PortNotFoundError) as error:
            if not port_lost and not waiting_reported:
                write_line(f"WAITING for the Presto: {_describe(error)}")
                waiting_reported = True
            wait(REOPEN_INTERVAL_SECONDS)
            continue
        write_line(f"PORT OPEN {port.port}")
        port_lost = False
        waiting_reported = False
        assembler = LineAssembler()
        try:
            while keep_going():
                for line in assembler.feed(port.read(READ_SIZE)):
                    write_line(line)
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
    parser.add_argument("--port", default=AUTO_PORT, help="serial port of the Presto, or `auto` for the first USB one")
    parser.add_argument("--log-directory", default=DEFAULT_LOG_DIRECTORY, help="folder for the log, created if missing")
    parser.add_argument(
        "--hours", type=float, default=None, help="stop after this many hours; omit to run until Ctrl-C"
    )
    options = parser.parse_args(arguments)

    os.makedirs(options.log_directory, exist_ok=True)
    log_path = os.path.join(options.log_directory, log_file_name(datetime.now()))
    deadline = None if options.hours is None else time.monotonic() + options.hours * 3600

    def keep_going() -> bool:
        return deadline is None or time.monotonic() < deadline

    def open_port() -> SerialPort:
        return serial.Serial(choose_port(options.port, list_ports()), BAUD_RATE, timeout=READ_TIMEOUT_SECONDS)

    with open(log_path, "a", encoding="utf-8") as log_file:

        def write_line(line: str):
            stamped = stamp_line(datetime.now(), line)
            log_file.write(stamped + "\n")
            log_file.flush()
            echo(stamped)

        duration = "until Ctrl-C" if options.hours is None else f"for {options.hours:g} h"
        write_line(f"logger started on {options.port}, writing {log_path} {duration}")
        try:
            run_logger(open_port, write_line, keep_going, time.sleep)
        except KeyboardInterrupt:
            write_line("logger stopped by Ctrl-C")
            return 0
        write_line(f"logger stopped after {options.hours:g} h")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
