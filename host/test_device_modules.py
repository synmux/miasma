"""Tests for frontend/tools/device_modules.py. Run on the computer with `just test-host`, never on the Presto."""

import subprocess
import sys
import unittest
from pathlib import Path

TOOLS_DIRECTORY = Path(__file__).resolve().parents[1] / "frontend" / "tools"


class ImportDeviceModuleTest(unittest.TestCase):
    def test_every_module_that_the_tools_ask_for_imports_on_the_computer(self):
        # Each import has a Python of its own, because the stand-ins stay in the one that made them.
        for module_name in ("miasma.light", "miasma.light_matrix"):
            with self.subTest(module_name):
                code = f"from device_modules import import_device_module; import_device_module({module_name!r})"
                result = subprocess.run(
                    [sys.executable, "-c", code], cwd=TOOLS_DIRECTORY, capture_output=True, text=True, check=False
                )
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
