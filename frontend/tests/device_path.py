"""Puts frontend/device on the import path, and gives CPython a stand-in for MicroPython's `micropython` module.

The tests import this first, so that `import miasma_draw` and `import miasma_theme` work from the repository root
under CPython as well as the MicroPython Unix port.
"""

import sys

sys.path.insert(0, "frontend/device")


class FakeMicropython:
    """Stands in for MicroPython's `micropython` module under CPython, which has no const()."""

    @staticmethod
    def const(value):
        return value


try:
    import micropython  # noqa: F401
except ImportError:
    sys.modules["micropython"] = FakeMicropython()
