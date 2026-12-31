"""Import the display-free modules of src/miasma on the computer, for the tools beside this file."""

import importlib
import sys
import types
from pathlib import Path

SOURCE_DIRECTORY = Path(__file__).resolve().parents[2] / "src"


def import_device_module(module_name):
    """Import a module of src/miasma that needs nothing from the firmware but `micropython.const()`, which gets a
    stand-in."""
    if "micropython" not in sys.modules:
        stand_in = types.ModuleType("micropython")
        stand_in.const = lambda value: value
        sys.modules["micropython"] = stand_in
    if str(SOURCE_DIRECTORY) not in sys.path:
        sys.path.append(str(SOURCE_DIRECTORY))
    return importlib.import_module(module_name)
