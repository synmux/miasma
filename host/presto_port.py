"""Find one Presto's serial port, and run mpremote on it. Shared by the scripts in host/ and by the justfile's recipes,
which run on the computer under CPython, never on the Presto.

There are two Prestos, each with its own secrets, so nothing here guesses between them. PRESTO_PORT says which one a
recipe is for:

- `auto`, the default, is the only Presto that is plugged in, by MicroPython's USB ID. With two, every recipe stops and
  lists them.
- An identifier, such as 0abb01, is that Presto on whichever port it has. It is the end of the RP2350's unique ID, which
  is also the USB serial number, and the config file's `devices` and the telemetry use the same six digits.
- Anything else is a port, used as it is given, whatever is on it.

`mpremote connect auto` would take the first port that it can open. That is the wrong Presto as soon as the right one is
held by the serial logger, or is restarting.

    python host/presto_port.py list                             prints every Presto's identifier and port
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


def is_identifier(text: str) -> bool:
    """Whether `text` has the form of an identifier, as `miasma.device_identity` has it."""
    return re.fullmatch(rf"[0-9a-f]{{{IDENTIFIER_DIGITS}}}", text) is not None


def _identifier(port: Port) -> "str | None":
    """Return the identifier in the port's serial number, or None for a serial number that holds none."""
    ending = (port.serial_number or "")[-IDENTIFIER_DIGITS:].lower()
    return ending if is_identifier(ending) else None


def describe(port: Port) -> str:
    """Return the port's identifier and name, as in `0abb01 on /dev/cu.usbmodem1101`. A board whose serial number gives
    no identifier can still be named by its port."""
    return f"{_identifier(port) or 'an unknown one'} on {port.device}"


def find_prestos(ports: "Sequence[Port]") -> "list[Port]":
    """Return the ports in `ports` that have a Presto, by MicroPython's USB ID. Raises PortNotFoundError for none."""
    prestos = [port for port in ports if (port.vid, port.pid) == MICROPYTHON_USB_ID]
    if not prestos:
        raise PortNotFoundError("no Presto found. Is it plugged in?")
    return prestos


def identifier_at(device: str, ports: "Sequence[Port]") -> "str | None":
    """Return the identifier of the Presto on the port named `device`, or None if its serial number is unknown."""
    # Linux has links to its ports, and lists each port by one name alone.
    real_device = os.path.realpath(device)
    return next((_identifier(port) for port in ports if os.path.realpath(port.device) == real_device), None)


def choose_port(requested: str, ports: "Sequence[Port]") -> str:
    """Return the name of the port that `requested` means, as the module's docstring describes. It does not try the
    port, so another program may hold it.

    Raises PortNotFoundError when that Presto is not in `ports`, and SeveralPrestosError when `auto` could mean more
    than one.
    """
    if is_identifier(requested.lower()):
        for port in ports:
            if _identifier(port) == requested.lower():
                return port.device
        raise PortNotFoundError(f"no Presto {requested.lower()} found. Is it plugged in?")
    if requested != AUTO_PORT:
        return requested
    prestos = find_prestos(ports)
    if len(prestos) > 1:
        found = ", ".join(describe(port) for port in prestos)
        raise SeveralPrestosError(
            f"more than one Presto is plugged in: {found}. Say which one you mean, as in "
            f"PRESTO_PORT={_identifier(prestos[0]) or prestos[0].device}"
        )
    return prestos[0].device


def require_identifier(requested: str, ports: "Sequence[Port]") -> str:
    """Return the identifier of the Presto that `requested` means. Raises PortNotFoundError as `choose_port()` does, and
    for a port whose serial number says nothing."""
    device = choose_port(requested, ports)
    identifier = identifier_at(device, ports)
    if identifier is None:
        raise PortNotFoundError(f"{device} gives no unique ID, so nothing says which Presto it is")
    return identifier


def list_ports() -> "list[Any]":
    """Return the computer's serial ports in the order of their names."""
    return sorted(serial.tools.list_ports.comports())


def main(arguments: "Sequence[str]") -> int:
    wants_list = list(arguments) == ["list"]
    if not wants_list and (len(arguments) < 2 or arguments[1] not in ("identify", "mpremote")):
        print(__doc__, file=sys.stderr)
        return 2
    ports = list_ports()
    try:
        if wants_list:
            print("\n".join(describe(port) for port in find_prestos(ports)))
            return 0
        requested, job, *mpremote_arguments = arguments
        if job == "identify":
            print(require_identifier(requested, ports))
            return 0
        device = choose_port(requested, ports)
    except PortNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    # mpremote takes this process's place, so that its REPL has the terminal and its status is the recipe's.
    os.execv(sys.executable, [sys.executable, "-m", "mpremote", "connect", device, *mpremote_arguments])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
