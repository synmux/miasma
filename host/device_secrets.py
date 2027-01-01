"""Choose the credentials for a Presto. Runs on the computer under CPython, never on the Presto.

Each Presto has its own secrets file, secrets/secrets.<name>.py, and `devices` in remote/config.json gives each one its
name. So the identifier of the Presto that is plugged in, which `presto_port.py` prints, leads to one file, and nobody
has to remember to name it. Both files are syn's and git ignores them, because this repository is public.

A deploy replaces the Presto's secrets.py with that file. The wrong one would make it follow another Presto's releases,
and an empty Wi-Fi password would take it off the network, so this refuses rather than guesses. It reads a secrets file
without running it, and no message says what one holds.

    python host/device_secrets.py 0abb01        prints that Presto's secrets file, from the repository root
"""

import ast
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from commit_and_push import SECRETS_TEMPLATE
from presto_reports import ReportError, device_names

REPOSITORY = Path(__file__).resolve().parent.parent
CONFIG_FILE = "remote/config.json"
CONFIG_TEMPLATE = "remote/config.example.json"
# What Miasma reads from secrets.py. The template's UTC_OFFSET is for Pimoroni's examples.
SETTINGS = ("WIFI_SSID", "WIFI_PASSWORD", "MQTT_USERNAME", "MQTT_PASSWORD", "UPDATE_URL", "UPDATE_KEY")


class SecretsError(Exception):
    """No secrets file is certain to be this Presto's, for a reason that you can act on. Never holds a credential."""


def _plain_values(statement: ast.stmt) -> "Mapping[str, object] | None":
    """Return what a line like NAME = "..." sets, nothing for a note, and None for a line that has to run to tell."""
    if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
        return {}
    # `ast.literal_eval` would take set() for a value, although that is a call.
    if not isinstance(statement, ast.Assign) or any(isinstance(part, ast.Call) for part in ast.walk(statement)):
        return None
    try:
        value = ast.literal_eval(statement.value)
    except (TypeError, ValueError):
        return None
    names = [target.id for target in statement.targets if isinstance(target, ast.Name)]
    return dict.fromkeys(names, value) if len(names) == len(statement.targets) else None


def read_settings(secrets: Path) -> "dict[str, str]":
    """Return every one of the SETTINGS in a secrets file, as the Presto would find them. Raises SecretsError for a file
    that can't be read, that is no Python, that holds anything but notes and lines like NAME = "...", or that gives any
    of the SETTINGS no text."""
    try:
        statements = ast.parse(secrets.read_text(encoding="utf-8")).body
    except SyntaxError as error:
        raise SecretsError(f"{secrets.name} is no Python: line {error.lineno}") from None
    except UnicodeDecodeError:
        # Python's own message quotes a byte of the file.
        raise SecretsError(f"{secrets.name} is not UTF-8 text") from None
    except OSError as error:
        raise SecretsError(f"{secrets.name}: {error.strerror}") from None
    values = {}
    for statement in statements:
        found = _plain_values(statement)
        if found is None:
            raise SecretsError(
                f"{secrets.name}, line {statement.lineno}: only the Presto would know what this does to the settings. "
                'Keep to lines like NAME = "..."'
            )
        values.update({name: value for name, value in found.items() if name in SETTINGS})
    missing = [setting for setting in SETTINGS if not isinstance(values.get(setting), str) or not values[setting]]
    if missing:
        raise SecretsError(f"{secrets.name} has no {', '.join(missing)}")
    return values


def _name_of(identifier: str, repository: Path) -> str:
    """Return the name that the local config file gives this Presto."""
    try:
        name = device_names((repository / CONFIG_FILE).read_bytes()).get(identifier)
    except FileNotFoundError:
        raise SecretsError(
            f"there is no {CONFIG_FILE}, whose `devices` says which Presto is which. Copy {CONFIG_TEMPLATE} to it"
        ) from None
    except (OSError, ReportError) as error:
        raise SecretsError(f"{CONFIG_FILE}: {error}") from None
    if name is None:
        raise SecretsError(
            f'{CONFIG_FILE} gives Presto {identifier} no name. Add "{identifier}" to its `devices`, with the name that '
            "its secrets file has"
        )
    return name


def secrets_file_for(identifier: str, repository: Path = REPOSITORY) -> Path:
    """Return the secrets file of the Presto with this identifier. Raises SecretsError unless the file is there, holds
    every setting, and has the address of that Presto's own updates."""
    name = _name_of(identifier, repository)
    path = f"secrets/secrets.{name}.py"
    secrets = repository / path
    if not secrets.is_file():
        raise SecretsError(f"Presto {identifier} is {name}, and there is no {path}. Copy {SECRETS_TEMPLATE} to it")
    # Each Presto has a folder in the bucket under its name, with its manifest and its config file.
    # `miasma.credentials` takes an address only when it starts with https:// in small letters.
    ending = f"/{name}/manifest.json"
    if not re.fullmatch(
        rf"https://[\w.-]+(:\d+)?(/[^?#\s]+)?{re.escape(ending)}", read_settings(secrets)["UPDATE_URL"]
    ):
        raise SecretsError(
            f"Presto {identifier} is {name}, so in {path}: UPDATE_URL must be an https address that ends in {ending}"
        )
    return secrets


def main(arguments: "Sequence[str]", repository: Path = REPOSITORY) -> int:
    if len(arguments) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        print(secrets_file_for(arguments[0], repository).relative_to(repository))
    except SecretsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
