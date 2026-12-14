"""Run code as if a driver module were not installed, to test the wrappers' DriverMissingError path."""

import sys


def call_without_module(module_name: str, operation):
    """Call `operation()` with `module_name`, and every submodule of a package, unimportable, then put everything back.
    Returns what `operation` returns.

    The wrappers import their drivers lazily, so emptying `sys.path` and forgetting the cached modules makes that import
    fail. A package's submodules are forgotten too, so that `from package.module import name` cannot reach the cached
    module through the cached package.

    Emptying `sys.path` hides more than `module_name`. With it empty, MicroPython 1.29 imports nothing but built-in
    modules, and it skips `sys.modules` too, so every other driver fails to import as well, cached or not. Objects
    that are already bound, such as a driver built before the call, keep working. Inside `operation`, build only the
    sensor whose driver is hidden.
    """
    saved_path = list(sys.path)
    saved_modules = {}
    for cached_name in list(sys.modules):
        if cached_name == module_name or cached_name.startswith(module_name + "."):
            saved_modules[cached_name] = sys.modules.pop(cached_name)
    sys.path.clear()
    try:
        return operation()
    finally:
        sys.path.extend(saved_path)
        sys.modules.update(saved_modules)
