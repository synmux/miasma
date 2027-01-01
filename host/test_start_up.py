"""Tests for how long a release's start keeps the watchdog waiting. Run on the computer with `just test-host`.

The Presto compiles every module from its source, and nothing can feed the watchdog inside one import. So
`miasma.start` loads the application in parts and feeds the watchdog after each. These tests follow the imports through
the source, as MicroPython would, and weigh what each part loads.
"""

import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).parent.parent / "src"
# The Presto took 10.3 s over 654,000 bytes, so this is about 4 s of the watchdog's 16.
MOST_BYTES_BETWEEN_FEEDS = 250_000


def module_path(name: str) -> "Path | None":
    """Return the file of one of Miasma's own modules, or None for the firmware's."""
    path = SOURCE / name.replace(".", "/")
    for candidate in (path.with_suffix(".py"), path / "__init__.py"):
        if candidate.exists():
            return candidate
    return None


def imported_modules(path: Path) -> "list[str]":
    """Return the names that a module imports as it loads, and so not those that it imports inside a function."""
    names = []
    for statement in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(statement, ast.Import):
            names += [alias.name for alias in statement.names]
        elif isinstance(statement, ast.ImportFrom) and statement.module is not None:
            names += [statement.module, *(f"{statement.module}.{alias.name}" for alias in statement.names)]
    return names


def bytes_loaded(name: str, loaded: "set[str]") -> int:
    """Return how much source importing a module compiles, and add what it loads to `loaded`."""
    total = 0
    parts = name.split(".")
    for length in range(1, len(parts) + 1):
        package_or_module = ".".join(parts[:length])
        path = module_path(package_or_module)
        if path is None or package_or_module in loaded:
            continue
        loaded.add(package_or_module)
        total += path.stat().st_size + sum(bytes_loaded(each, loaded) for each in imported_modules(path))
    return total


def application_parts() -> "list[str]":
    for statement in ast.parse((SOURCE / "miasma/start.py").read_text(encoding="utf-8")).body:
        if isinstance(statement, ast.Assign) and ast.unparse(statement.targets[0]) == "APPLICATION_PARTS":
            return list(ast.literal_eval(statement.value))
    return []


class StartUp(unittest.TestCase):
    def test_no_part_of_the_start_compiles_enough_to_worry_the_watchdog(self):
        loaded: "set[str]" = set()
        for step in ["miasma.start", "miasma.updater", *application_parts(), "miasma.app"]:
            with self.subTest(step):
                self.assertIsNotNone(module_path(step))
                self.assertLess(bytes_loaded(step, loaded), MOST_BYTES_BETWEEN_FEEDS)


if __name__ == "__main__":
    unittest.main()
