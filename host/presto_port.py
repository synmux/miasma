"""Find one Presto's serial port, and run mpremote on it. Shared by the scripts in host/ and by the justfile's recipes,
which run on the computer under CPython, never on the Presto.

There are two Prestos, each with its own secrets, so nothing here guesses between them. PRESTO_PORT says which one a
recipe is for:

- `auto`, the default, is the only Presto that is plugged in. With two, every recipe stops and lists them.
- An identifier, such as 0abb01, is that Presto on whichever port it has. It is the end of the RP2350's unique ID, which
  is also the USB serial number, and the config file's `devices` and the telemetry use the same six digits.
- Anything else is a port, used as it is given.

`mpremote connect auto` would take the first port that it can open. That is the wrong Presto as soon as the right one is
held by the serial logger, or is restarting.

    python host/presto_port.py PRESTO_PORT identify             prints the Presto's identifier
    python host/presto_port.py PRESTO_PORT mpremote reset       runs `mpremote connect <its port> reset`
"""

import os
import re
import sys
from collections.abc import Sequence
from typing import Any, Protocol

import serial.tools.list_ports

AUTO_PORT = "auto"
BAUD_RATE = 115200
# What MicroPython calls itself over USB on the RP2350, as `ports/rp2/mpconfigport.h` has it at v1.29.0.
MICROPYTHON_USB_ID = (0x2E8A, 0x0005)
# The same digits as `miasma.device_identity` takes.
IDENTIFIER_DIGITS = 6


class Port(Protocol):
    device: str
    vid: "int | None"
    pid: "int | None"
    serial_number: "str | None"


class PortNotFoundError(Exception):
    """The Presto that was asked for is not plugged in."""


class SeveralPrestosError(PortNotFoundError):
    """`auto` found more than one."""


def _identifier(port: Port) -> "str | None":
    return port.serial_number[-IDENTIFIER_DIGITS:].lower() if port.serial_number else None


def identifier_at(device: str, ports: "Sequence[Port]") -> "str | None":
    """Return the identifier of the Presto on the port named `device`, or None if its serial number is unknown."""
    return next((_identifier(port) for port in ports if port.device == device), None)


def choose_port(requested: str, ports: "Sequence[Port]") -> str:
    """Return the name of the port that `requested` means, as the module's docstring describes. It does not try the
    port, so another program may hold it.

    Raises PortNotFoundError when that Presto is not in `ports`, and SeveralPrestosError when `auto` could mean more
    than one.
    """
    if re.fullmatch(rf"[0-9a-fA-F]{{{IDENTIFIER_DIGITS}}}", requested):
        for port in ports:
            if _identifier(port) == requested.lower():
                return port.device
        raise PortNotFoundError(f"no Presto {requested.lower()} found. Is it plugged in?")
    if requested != AUTO_PORT:
        return requested
    usb_ports = [port for port in ports if port.vid is not None and port.pid is not None]
    # Another kind of board beside the Presto is no reason to ask.
    candidates = [port for port in usb_ports if (port.vid, port.pid) == MICROPYTHON_USB_ID] or usb_ports
    if not candidates:
        raise PortNotFoundError("no USB serial device found. Is the Presto plugged in?")
    if len(candidates) > 1:
        found = ", ".join(f"{_identifier(port)} on {port.device}" for port in candidates)
        raise SeveralPrestosError(
            f"more than one Presto is plugged in: {found}. Say which one you mean, as in "
            f"PRESTO_PORT={_identifier(candidates[0])}"
        )
    return candidates[0].device


def list_ports() -> "list[Any]":
    """Return the computer's serial ports in the order of their names."""
    return sorted(serial.tools.list_ports.comports())


def main(arguments: "Sequence[str]") -> int:
    if len(arguments) < 2 or arguments[1] not in ("identify", "mpremote"):
        print(__doc__, file=sys.stderr)
        return 2
    requested, job, *mpremote_arguments = arguments
    ports = list_ports()
    try:
        device = choose_port(requested, ports)
    except PortNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if job == "mpremote":
        # mpremote takes this process's place, so that its REPL has the terminal and its status is the recipe's.
        os.execv(sys.executable, [sys.executable, "-m", "mpremote", "connect", device, *mpremote_arguments])
        return 0
    identifier = identifier_at(device, ports)
    if identifier is None:
        print(f"error: {device} gives no serial number, so nothing says which Presto it is", file=sys.stderr)
        return 1
    print(identifier)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
