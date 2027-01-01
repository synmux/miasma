"""What this Presto is called, so that several of them can share the config file and the MQTT topics.

Every RP2350 has a unique ID of 16 hexadecimal digits, which is also the serial number of its USB port. The last six
are the Presto's identifier. They tell syn's Prestos apart, and they go wherever another Presto could be meant: the
telemetry, the start-up line in the log, the name on the Wi-Fi network, and the keys of the config file's `devices`.

`devices` gives each identifier a name that people can remember. Until the file has loaded, or when it does not name
this Presto, the identifier stands in for the name, so a message always says where it came from. A command may use
either.
"""

import binascii
import json

from micropython import const

from miasma.console import log

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

IDENTIFIER_DIGITS = const(6)
_LOWER_CASE_HEXADECIMAL = "0123456789abcdef"


def read_unique_id() -> str:
    """The RP2350's unique ID, as 16 hexadecimal digits in lower case."""
    import machine

    return binascii.hexlify(machine.unique_id()).decode()


def identifier_from(unique_id: str) -> str:
    """The identifier of the Presto with this unique ID."""
    return unique_id[-IDENTIFIER_DIGITS:]


def is_identifier(text: str) -> bool:
    """Whether `text` has the form of an identifier."""
    return len(text) == IDENTIFIER_DIGITS and all(digit in _LOWER_CASE_HEXADECIMAL for digit in text)


class DeviceIdentity:
    """One Presto's `identifier`, which never changes, and its `name`, which comes from the config file."""

    def __init__(self, unique_id: str, report: "Callable[[str], object]" = log):
        self.unique_id = unique_id
        self.identifier = identifier_from(unique_id)
        self.name = self.identifier
        self.report = report

    def apply_names(self, names: "dict[str, str]"):
        """Take this Presto's name from the config file's `devices`, a name for each identifier."""
        name = names.get(self.identifier, self.identifier)
        changed = name != self.name
        self.name = name
        if name != self.identifier:
            if changed:
                self.report(f"config: this Presto, {self.identifier}, is now called {name!r}")
        elif changed or names:
            self.report(f"config: devices does not name this Presto, so it goes by its identifier, {self.identifier}")

    def answers_to(self, name: str) -> bool:
        """Whether a command for `name` is for this Presto."""
        return name in (self.name, self.identifier)

    def label(self) -> str:
        """The name with the identifier behind it, or the identifier alone while there is no name."""
        return self.identifier if self.name == self.identifier else f"{self.name} ({self.identifier})"

    def tagged_line(self, line: str) -> bytes:
        """A console line as the logs topic carries it, as JSON with this Presto's name."""
        return json.dumps({"device": self.name, "line": line}, separators=(",", ":")).encode()
