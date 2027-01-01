"""Find one Presto's serial port, and run mpremote on it. Shared by the scripts in host/ and by the justfile's recipes,
which run on the computer under CPython, never on the Presto.

There are two Prestos, each with its own secrets, so nothing here guesses between them. Every recipe that talks to one
takes which it is as its first argument, as in `just cycle mog`:

- A name, such as `mog`, is the Presto that `devices` in config/config.json calls by it, on whichever port it has.
  scripts/presto_names.py looks it up.
- An identifier, such as 0abb01, is that Presto, named or not. It is the end of the RP2350's unique ID, which is also the
  USB serial number, and the config file's `devices` and the telemetry use the same six digits.
- `auto`, which a recipe takes when it is given nothing, is the only Presto that is plugged in, by MicroPython's USB ID.
  With two, every recipe stops and lists them.
- A port, such as /dev/cu.usbmodem1101, is used as it is given, whatever is on it.

Anything else is a slip, and stops the recipe, even with one Presto plugged in.

`mpremote connect auto` would take the first port that it can open. That is the wrong Presto as soon as the right one is
held by the serial logger, or is restarting.

    python host/presto_port.py list                       prints every Presto's name, identifier and port
    python host/presto_port.py mog identify               prints the Presto's identifier
    python host/presto_port.py mog mpremote reset         runs `mpremote connect <its port> reset`
"""

import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

import serial.tools.list_ports

sys.path.append(str(Path(__file__).resolve().parent.parent / "scripts"))

from presto_names import IDENTIFIER_DIGITS, NamesError, identifier_of, is_identifier, label, read_names

AUTO_PORT = "auto"
# Where macOS and Linux keep their ports. A name can't be taken for one.
PORT_FOLDER = "/dev/"
BAUD_RATE = 115200
# What MicroPython calls itself over USB on the RP2350, as `ports/rp2/mpconfigport.h` has it at v1.29.0.
MICROPYTHON_USB_ID = (0x2E8A, 0x0005)


class Port(Protocol):
    device: str
    vid: "int | None"
    pid: "int | None"
    serial_number: "str | None"


class PortNotFoundError(Exception):
    """The Presto that was asked for is not plugged in."""


class UnclearPrestoError(PortNotFoundError):
    """What was asked for is no one Presto: `auto` found several, or no Presto has that name. Waiting for one to be
    plugged in would not settle it."""


def _identifier(port: Port) -> "str | None":
    """Return the identifier in the port's serial number, or None for a serial number that holds none."""
    ending = (port.serial_number or "")[-IDENTIFIER_DIGITS:].lower()
    return ending if is_identifier(ending) else None


def describe(port: Port, names: "Mapping[str, str]") -> str:
    """Return what the Presto on a port is called, and the port, as in `bench (0abb01) on /dev/cu.usbmodem1101`. A board
    whose serial number gives no identifier can still be named by its port."""
    identifier = _identifier(port)
    return f"{'an unknown one' if identifier is None else label(identifier, names)} on {port.device}"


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


def _only_presto(ports: "Sequence[Port]", names: "Mapping[str, str]") -> Port:
    prestos = find_prestos(ports)
    if len(prestos) == 1:
        return prestos[0]
    first = _identifier(prestos[0])
    example = prestos[0].device if first is None else names.get(first, first)
    raise UnclearPrestoError(
        f"more than one Presto is plugged in: {', '.join(describe(port, names) for port in prestos)}. Say which one you "
        f"mean after the recipe's name, as in `just repl {example}`"
    )


def _requested_identifier(requested: str, names: "Mapping[str, str]") -> str:
    try:
        return identifier_of(requested, names)
    except NamesError as error:
        if is_identifier(requested.lower()):
            return requested.lower()
        raise UnclearPrestoError(
            f"{error}. What comes first after the recipe's name is a Presto's name, its identifier or its port, or "
            f"{AUTO_PORT} for the only one plugged in"
        ) from None


def choose_port(requested: str, ports: "Sequence[Port]", names: "Mapping[str, str]") -> str:
    """Return the name of the port that `requested` means, as the module's docstring describes. `names` holds each
    identifier's name. It does not try the port, so another program may hold it.

    Raises PortNotFoundError when that Presto is not in `ports`, and UnclearPrestoError, which is one, when `requested`
    could mean more than one Presto or means none that is known.
    """
    if requested.startswith(PORT_FOLDER):
        return requested
    if requested == AUTO_PORT:
        return _only_presto(ports, names).device
    identifier = _requested_identifier(requested, names)
    for port in ports:
        if _identifier(port) == identifier:
            return port.device
    raise PortNotFoundError(f"no Presto {label(identifier, names)} found. Is it plugged in?")


def require_identifier(requested: str, ports: "Sequence[Port]", names: "Mapping[str, str]") -> str:
    """Return the identifier of the Presto that `requested` means. Raises PortNotFoundError as `choose_port()` does, and
    for a port whose serial number says nothing."""
    device = choose_port(requested, ports, names)
    identifier = identifier_at(device, ports)
    if identifier is None:
        raise PortNotFoundError(f"{device} gives no unique ID, so nothing says which Presto it is")
    return identifier


def local_names() -> "dict[str, str]":
    """Return the name that this checkout's config file gives each identifier. A file that can't say gives none, and a
    note of why, because an identifier, a port and `auto` mean the same without it."""
    try:
        return read_names()
    except NamesError as error:
        print(f"note: no Presto has a name here. {error}", file=sys.stderr)
        return {}


def list_ports() -> "list[Any]":
    """Return the computer's serial ports in the order of their names."""
    return sorted(serial.tools.list_ports.comports())


def main(arguments: "Sequence[str]") -> int:
    wants_list = list(arguments) == ["list"]
    if not wants_list and (len(arguments) < 2 or arguments[1] not in ("identify", "mpremote")):
        print(__doc__, file=sys.stderr)
        return 2
    ports, names = list_ports(), local_names()
    try:
        if wants_list:
            print("\n".join(describe(port, names) for port in find_prestos(ports)))
            return 0
        requested, job, *mpremote_arguments = arguments
        if job == "identify":
            print(require_identifier(requested, ports, names))
            return 0
        device = choose_port(requested, ports, names)
    except PortNotFoundError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    # mpremote takes this process's place, so that its REPL has the terminal and its status is the recipe's.
    os.execv(sys.executable, [sys.executable, "-m", "mpremote", "connect", device, *mpremote_arguments])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
