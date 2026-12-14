"""Run code as if a driver module were not installed, to test the wrappers' DriverMissingError path."""

import sys


def call_without_module(module_name: str, operation):
    """Call `operation()` with `module_name` unimportable, then put everything back. Returns what `operation` returns.

    The wrappers import their drivers lazily, so emptying `sys.path` and forgetting the cached module makes that import
    fail, while the modules that are already loaded keep working.
    """
    saved_path = list(sys.path)
    saved_module = sys.modules.pop(module_name, None)
    sys.path.clear()
    try:
        return operation()
    finally:
        sys.path.extend(saved_path)
        if saved_module is not None:
            sys.modules[module_name] = saved_module
