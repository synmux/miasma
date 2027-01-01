"""Run Miasma's logic tests on the MicroPython 1.29 Unix port. `just test` runs this file from the repository root.

Each tests/test_*.py module defines functions whose names start with `test_`. The runner imports every such module,
calls each test function with no arguments, and counts any exception as a failure. It exits with status 1 when a test
fails, so `just check` stops.

Five folders go on sys.path, in this order:

1. tests/fakes holds stand-ins for firmware modules (breakout_scd41, machine, ...). The Unix port lets a file on
   sys.path shadow a built-in module, so these replace the real ones.
2. src holds the miasma package under test.
3. boot holds the boot stage, the `boot_stage` package that `just deploy` puts at the flash root.
4. stubs/drivers holds the real source of the drivers that `just mip` installs on the Presto, so the tests exercise
   those drivers against the fake bus.
5. tests holds the test modules themselves, and the chip models and helpers that they import, such as fake_i2c and
   assertions.
"""

import gc
import os
import sys

TESTS_DIRECTORY = "tests"
SEARCH_PATHS = ("tests/fakes", "src", "boot", "stubs/drivers", TESTS_DIRECTORY)


def discover_test_modules() -> "list[str]":
    """Return the module names of tests/test_*.py, sorted so runs are repeatable."""
    module_names = []
    for file_name in os.listdir(TESTS_DIRECTORY):
        if file_name.startswith("test_") and file_name.endswith(".py"):
            module_names.append(file_name[:-3])
    module_names.sort()
    return module_names


def run_test_module(module_name: str) -> "tuple[int, list[str]]":
    """Run every test_* function in one module. Returns the pass count and a description of each failure.

    A module that fails to import counts as one failure, so the other modules still run.
    """
    try:
        module = __import__(module_name)
    except Exception as error:  # noqa: BLE001 - an import failure is a test failure
        sys.print_exception(error)
        return 0, [f"{module_name}: failed to import: {type(error).__name__}: {error}"]
    passed_count = 0
    failures = []
    for attribute_name in sorted(dir(module)):
        if not attribute_name.startswith("test_"):
            continue
        test_function = getattr(module, attribute_name)
        try:
            test_function()
        except Exception as error:  # noqa: BLE001 - every exception is a test failure
            failures.append(f"{module_name}.{attribute_name}: {type(error).__name__}: {error}")
            sys.print_exception(error)
        else:
            passed_count += 1
    return passed_count, failures


def main():
    for search_path in reversed(SEARCH_PATHS):
        sys.path.insert(0, search_path)

    total_passed = 0
    all_failures = []
    for module_name in discover_test_modules():
        passed_count, failures = run_test_module(module_name)
        # Let go of the module and everything its tests built, so that each module starts with as much heap as the
        # first. `just test` gives the Unix port a heap of 4 MB, and the TLS contexts that some tests build take tens of KB.
        sys.modules.pop(module_name, None)
        gc.collect()
        total_passed += passed_count
        all_failures.extend(failures)
        print(f"{module_name}: {passed_count} passed, {len(failures)} failed")

    for failure in all_failures:
        print(f"FAIL {failure}")
    print(f"{total_passed} passed, {len(all_failures)} failed")
    if all_failures:
        sys.exit(1)


main()
