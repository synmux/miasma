"""Import the display-free modules of src/miasma on the computer, for the tools beside this file."""

import importlib
import sys
import time
import types
from pathlib import Path

SOURCE_DIRECTORY = Path(__file__).resolve().parents[2] / "src"


def import_device_module(module_name):
    """Import a module of src/miasma that needs nothing from the firmware but `micropython.const()` and, for the
    console's clock, `time.ticks_ms()`. Both get stand-ins."""
    if "micropython" not in sys.modules:
        stand_in = types.ModuleType("micropython")
        stand_in.const = lambda value: value
        sys.modules["micropython"] = stand_in
    if not hasattr(time, "ticks_ms"):
        time.ticks_ms = lambda: time.monotonic_ns() // 1_000_000
    if str(SOURCE_DIRECTORY) not in sys.path:
        sys.path.append(str(SOURCE_DIRECTORY))
    return importlib.import_module(module_name)
