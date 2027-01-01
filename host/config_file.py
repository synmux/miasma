"""Read the Prestos' config file on this computer, and check it before it goes to where they read it. Runs on the
computer under CPython, never on the Presto.

The live file is config/config.json, and config/config.example.json beside it shows every key that it may hold. Both are
in git, and this repository is public, so neither may hold a secret. A Presto that gets a file it cannot use keeps its
old settings and says so in its log, where nobody may look, so `just release` and `just config` run the file through
Miasma's own parser first.
"""

import difflib
import json
import subprocess
from collections.abc import Iterator
from pathlib import Path

CHECKOUT = Path(__file__).resolve().parent.parent
EXAMPLE_PATH = CHECKOUT / "config/config.example.json"
# The identifiers in `devices` are the one set of keys that the example cannot list.
FREE_KEYS = (("devices",),)
TIMEOUT_SECONDS = 30

# Runs on the Unix port, from the top of the checkout: reads the file as a Presto does.
PARSE_SCRIPT = """
import sys
sys.path[:] = ["src"]
from miasma.remote_config import MAX_CONFIG_BYTES, ConfigError, parse_config
content = sys.stdin.buffer.read()
try:
    if len(content) > MAX_CONFIG_BYTES:
        raise ConfigError("it has %d bytes, and a Presto takes at most %d" % (len(content), MAX_CONFIG_BYTES))
    parse_config(content)
except ConfigError as error:
    print(error)
    sys.exit(3)
"""
REFUSED = 3


class ConfigFileError(Exception):
    """A config file that must not go out, for a reason that you can act on. Never holds a value from the file that
    Miasma's own parser would not name."""


def _key_paths(section: dict, above: "tuple[str, ...]" = ()) -> "Iterator[tuple[str, ...]]":
    """Yield the path of every key, such as ("mqtt", "auth", "enabled"). A key may hold a dot itself, so a path stays in
    its parts."""
    for key, value in section.items():
        path = (*above, key)
        yield path
        if isinstance(value, dict) and path not in FREE_KEYS:
            yield from _key_paths(value, path)


def _check_as_a_presto(name: str, content: bytes) -> None:
    try:
        finished = subprocess.run(
            ["micropython", "-c", PARSE_SCRIPT],
            cwd=CHECKOUT,
            input=content,
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except FileNotFoundError:
        raise ConfigFileError(
            f"{name} needs Miasma's own parser to check it, on the MicroPython 1.29 Unix port. Install that with: brew "
            "install micropython"
        ) from None
    except subprocess.TimeoutExpired:
        raise ConfigFileError(f"Miasma's parser did not finish with {name} within {TIMEOUT_SECONDS} s") from None
    if finished.returncode == REFUSED:
        raise ConfigFileError(f"no Presto would take {name}: {finished.stdout.decode().strip()}")
    if finished.returncode:
        raise ConfigFileError(f"Miasma's parser failed on {name}: {finished.stderr.decode().strip()}")


def read_config_file(path: Path) -> bytes:
    """Return the config file's bytes. Raises ConfigFileError if it is not there, if a Presto would refuse it, or if it
    holds a key that config/config.example.json lacks. A Presto ignores such a key, so it is misspelt, or it is something
    that does not belong in a public file."""
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        raise ConfigFileError(
            f"{path} is not there. It is the live config file, so nothing goes out in its place. Copy "
            f"{EXAMPLE_PATH.name} beside it to start one"
        ) from None
    _check_as_a_presto(path.name, content)
    known = set(_key_paths(json.loads(EXAMPLE_PATH.read_bytes())))
    unknown = sorted(set(_key_paths(json.loads(content))) - known)
    if unknown:
        raise ConfigFileError(
            f"{path.name} has keys that {EXAMPLE_PATH.name} lacks: {', '.join(map('.'.join, unknown))}. Anyone can read this file, and a "
            "Presto ignores keys that it does not know"
        )
    return content


def difference(name: str, live: "bytes | None", new: bytes) -> str:
    """Return what would change in the file `name`, line by line. `live` is None if there is none yet."""
    before, after = (
        [] if content is None else content.decode(errors="replace").splitlines() for content in (live, new)
    )
    return "\n".join(difflib.unified_diff(before, after, f"{name}, live", f"{name}, new", lineterm=""))
