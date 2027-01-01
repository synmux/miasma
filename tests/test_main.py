"""Tests for src/main.py, which `just run` starts without the boot stage."""

import sys

import miasma  # noqa: F401 - the script finds the package here, with the path emptied


class StartModule:
    """Stands in for miasma.start, and keeps the import path that the application would get."""

    def __init__(self):
        self.import_path: "list[str]" = []

    def start(self):
        self.import_path = list(sys.path)


def test_the_application_gets_the_paths_that_the_boot_stage_would_add():
    """`just mip` and the deploys before the boot stage left drivers in /lib, and they must not shadow newer ones. The
    Presto's own secrets.py is at the flash root, which comes last, so that nothing else there shadows anything."""
    start_module = StartModule()
    saved_path = list(sys.path)
    saved_module = sys.modules.get("miasma.start")
    sys.path[:] = ["", ".frozen", "/lib"]
    sys.modules["miasma.start"] = start_module  # pyright: ignore[reportArgumentType] - MicroPython takes any object
    try:
        with open("src/main.py") as source_file:
            exec(source_file.read(), {"__name__": "__main__"})  # noqa: S102 - the file under test
    finally:
        sys.path[:] = saved_path
        del sys.modules["miasma.start"]
        if saved_module is not None:
            sys.modules["miasma.start"] = saved_module
    # Miasma itself still comes first, from the computer.
    assert start_module.import_path == ["", "/factory/lib", ".frozen", "/lib", "/"], start_module.import_path
