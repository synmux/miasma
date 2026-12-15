"""Print .pyi stubs for the Presto firmware's C modules to stdout. Runs ON THE PRESTO, read-only.

Do not run this directly: use `just stubs-device`, which runs it with `mpremote run`, splits the
output on STUB_FILE_MARKER lines, and writes the files to stubs/device/.

Introspection only sees names and kinds (class, function, constant, submodule). It never sees
parameter or return types, so every callable is stubbed as `(*args: Any, **kwargs: Any) -> Any`.

The module list is an explicit allow-list. It deliberately excludes:
  - _boot, _boot_fat, boot, main: importing these re-runs filesystem mount/format code or starts
    an application.
  - Modules the PyPI stubs in ./typings already cover (machine, rp2, network, ...).
  - Frozen pure-Python modules (presto, touch, ezwifi, ...): stubs/frozen vendors their source.

TODO: add unit tests for the rendering functions in tests/, which `just test` runs on the MicroPython Unix port.
Until then, `just typecheck` checks the output indirectly, through tests/typecheck_environment.py.
"""

import os
import sys

# Pimoroni C modules compiled into the Presto firmware (pimoroni/presto v2.0.0,
# boards/usermod-common.cmake), plus the firmware's `version` module.
PIMORONI_C_MODULES = [
    "_presto",
    "adcfft",
    "breakout_as7262",
    "breakout_as7343",
    "breakout_bh1745",
    "breakout_bme280",
    "breakout_bme68x",
    "breakout_bme69x",
    "breakout_bmp280",
    "breakout_dotmatrix",
    "breakout_encoder",
    "breakout_encoder_wheel",
    "breakout_icp10125",
    "breakout_ioexpander",
    "breakout_ltr559",
    "breakout_matrix11x7",
    "breakout_mics6814",
    "breakout_msa301",
    "breakout_paa5100",
    "breakout_pmw3901",
    "breakout_potentiometer",
    "breakout_rgbmatrix5x5",
    "breakout_rtc",
    "breakout_scd41",
    "breakout_sgp30",
    "breakout_trackball",
    "breakout_vl53l5cx",
    "cppmem",
    "jpegdec",
    "picographics",
    "picovector",
    "pimoroni_bus",
    "pimoroni_i2c",
    "plasma",
    "pngdec",
    "qrcode",
    "ulab",
    "version",
]

STUB_FILE_MARKER = "### stub-file: "
INDENT = "    "
CONSTANT_TYPE_NAMES = ("int", "float", "str", "bool", "bytes")
CALLABLE_TYPE_NAMES = ("function", "bound_method", "closure")


# Returned by read_attribute when the firmware raises while reading an attribute.
UNREADABLE = object()


def public_names(namespace):
    return sorted(name for name in dir(namespace) if not name.startswith("__"))


def read_attribute(namespace, name):
    """getattr that returns UNREADABLE instead of raising.

    C modules can raise anything from an attribute read (a sensor property, a lazy binding), and
    one bad attribute must not abort the whole stub run. The stub then types that name as Any.
    """
    try:
        return getattr(namespace, name)
    except Exception:  # noqa: BLE001 - any failure just means "type this name as Any"
        return UNREADABLE


def constant_line(name, value, indent):
    return f"{indent}{name}: Final[{type(value).__name__}] = {value!r}"


def function_line(name, indent, in_class):
    self_parameter = "self, " if in_class else ""
    return f"{indent}def {name}({self_parameter}*args: Any, **kwargs: Any) -> Any: ..."


def class_lines(name, class_object, indent):
    member_indent = indent + INDENT
    lines = [
        f"{indent}class {name}:",
        f"{member_indent}def __init__(self, *args: Any, **kwargs: Any) -> None: ...",
    ]
    for member_name in public_names(class_object):
        lines.extend(member_lines(member_name, read_attribute(class_object, member_name), member_indent, True))
    return lines


def member_lines(name, value, indent, in_class):
    if value is UNREADABLE:
        return [f"{indent}{name}: Any  # unreadable on the device"]
    type_name = type(value).__name__
    if isinstance(value, type):
        return class_lines(name, value, indent)
    if type_name in CALLABLE_TYPE_NAMES:
        return [function_line(name, indent, in_class)]
    if type_name in CONSTANT_TYPE_NAMES:
        return [constant_line(name, value, indent)]
    return [f"{indent}{name}: Any  # firmware type: {type_name}"]


def firmware_description():
    return f"{sys.implementation._machine} {os.uname().version}"


def submodule_attributes(module_object):
    found = []
    for name in public_names(module_object):
        value = read_attribute(module_object, name)
        if type(value).__name__ == "module":
            found.append((name, value))
    return found


def stub_path_for(dotted_module_name, module_object):
    """A module with submodule attributes (e.g. ulab, ulab.numpy) becomes a stub package."""
    relative_path = dotted_module_name.replace(".", "/")
    if submodule_attributes(module_object):
        return relative_path + "/__init__.pyi"
    return relative_path + ".pyi"


def module_stub(module_name, module_object, visited_module_ids):
    """Print one stub file, then one more for each submodule attribute, recursively.

    visited_module_ids guards against a submodule attribute that points back up the tree.
    """
    visited_module_ids.add(id(module_object))
    lines = [
        STUB_FILE_MARKER + stub_path_for(module_name, module_object),
        f'"""Generated by `just stubs-device` from {module_name} ({firmware_description()}).',
        "",
        "Names and kinds come from introspecting the firmware, so every signature is a placeholder.",
        "TODO: replace placeholder signatures with real ones, from pimoroni-pico's C++ bindings,",
        "for the modules this project uses.",
        '"""',
        "",
        "from typing import Any, Final",
        "",
    ]
    submodules = submodule_attributes(module_object)
    submodule_names = [name for name, _ in submodules]
    for name in public_names(module_object):
        if name in submodule_names:
            lines.append(f"from . import {name} as {name}")
            continue
        lines.extend(member_lines(name, read_attribute(module_object, name), "", False))
    for line in lines:
        print(line)
    for submodule_name, submodule_object in submodules:
        if id(submodule_object) in visited_module_ids:
            raise ValueError(f"{module_name}.{submodule_name} refers back to a module already stubbed")
        module_stub(module_name + "." + submodule_name, submodule_object, visited_module_ids)


def main():
    for module_name in PIMORONI_C_MODULES:
        module_stub(module_name, __import__(module_name), set())


main()
