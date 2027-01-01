"""Look a Presto up by its name. Runs on the computer under CPython, never on the Presto.

`devices` in config/config.json gives each Presto's identifier a name, such as `bench` or `mog`. Nothing here or in the
justfile knows the names, so another Presto takes one line in that file and no code.

The scripts in host/ use this for every name that they take, which is how `just cycle mog` finds its Presto. An
identifier is the last six digits of the RP2350's unique ID, as `miasma.device_identity` has it.
"""

import json
import re
from collections.abc import Mapping
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
CONFIG_FILE = "config/config.json"
CONFIG_TEMPLATE = "config/config.example.json"
# The same digits as `miasma.device_identity` takes.
IDENTIFIER_DIGITS = 6
# What a recipe takes in place of a name or an identifier: the only Presto that is plugged in, or a port, by the folder
# where macOS and Linux keep them.
AUTO_PORT = "auto"
PORT_FOLDER = "/dev/"


class NamesError(Exception):
    """The config file does not say which Presto is which, or names none as it was asked to."""


class SharedNameError(NamesError):
    """The config file gives two Prestos one name, so the name says nothing about which of them is meant."""


def is_identifier(text: str) -> bool:
    """Whether `text` has the form of an identifier, as `miasma.device_identity` has it."""
    return re.fullmatch(rf"[0-9a-f]{{{IDENTIFIER_DIGITS}}}", text) is not None


def parse_names(config_text: "str | bytes") -> "dict[str, str]":
    """Return the name that the Prestos' config file gives each identifier. Raises NamesError for a file that cannot
    say, or that has a name which a recipe would take for something else, and SharedNameError, which is one, for a file
    that gives two of them the same name. The Prestos refuse a shared name, and one with the form of an identifier, too."""
    try:
        names = json.loads(config_text).get("devices", {})
    except (AttributeError, ValueError) as error:
        raise NamesError(f"the config file gives no devices: {type(error).__name__}: {error}") from None
    if not isinstance(names, dict) or not all(
        is_identifier(identifier) and isinstance(name, str) for identifier, name in names.items()
    ):
        raise NamesError("the config file's devices must give each Presto's identifier a name")
    for identifier, name in names.items():
        if not name or name == AUTO_PORT or name.startswith(PORT_FOLDER) or is_identifier(name.lower()):
            raise NamesError(
                f"the config file's devices calls {identifier} {name!r}, which is not a name. Anything will do that is "
                f"not empty, {AUTO_PORT}, a port or an identifier"
            )
        sharing = [other for other, other_name in names.items() if other_name == name]
        if len(sharing) > 1:
            raise SharedNameError(f"the config file's devices calls {' and '.join(sharing)} by one name, {name}")
    return names


def read_names(repository: Path = REPOSITORY) -> "dict[str, str]":
    """Return the name that this checkout's config file gives each identifier. Raises NamesError as `parse_names()`
    does, and for a file that is missing or can't be read."""
    try:
        return parse_names((repository / CONFIG_FILE).read_bytes())
    except FileNotFoundError:
        raise NamesError(
            f"there is no {CONFIG_FILE}, whose `devices` says which Presto is which. Copy {CONFIG_TEMPLATE} to it"
        ) from None
    except (OSError, NamesError) as error:
        raise NamesError(f"{CONFIG_FILE}: {error}") from None


def identifier_of(name: str, names: "Mapping[str, str]") -> str:
    """Return the identifier of the Presto that `names` calls `name`. Raises NamesError, with the names that there are,
    if it has none."""
    for identifier, found in names.items():
        if found == name:
            return identifier
    others = f". The ones that it names: {', '.join(sorted(names.values()))}" if names else ", or any other"
    raise NamesError(f"the config file's devices names no Presto {name}{others}")


def label(identifier: str, names: "Mapping[str, str]") -> str:
    """Return what to call a Presto in a message: `bench (0abb01)`, as on its engineering screen, or its identifier
    alone when it has no name."""
    return f"{names[identifier]} ({identifier})" if identifier in names else identifier
