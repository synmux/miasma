"""Find the Presto's serial port, as `mpremote connect auto` does. Shared by the scripts in host/, which run on the
computer under CPython, never on the Presto."""

from collections.abc import Sequence
from typing import Any, Protocol

import serial.tools.list_ports

AUTO_PORT = "auto"
BAUD_RATE = 115200


class Port(Protocol):
    device: str
    vid: "int | None"
    pid: "int | None"


class PortNotFoundError(Exception):
    """`auto` found no USB serial device."""


def choose_port(requested: str, ports: "Sequence[Port]") -> str:
    """Return `requested`, or for `auto` the first USB serial port in `ports`, as `mpremote connect auto` picks.

    Raises PortNotFoundError when `auto` finds no USB serial port.
    """
    if requested != AUTO_PORT:
        return requested
    for port in ports:
        if port.vid is not None and port.pid is not None:
            return port.device
    raise PortNotFoundError("no USB serial device found. Is the Presto plugged in?")


def list_ports() -> "list[Any]":
    """Return the computer's serial ports in the order `mpremote connect auto` tries them."""
    return sorted(serial.tools.list_ports.comports())
