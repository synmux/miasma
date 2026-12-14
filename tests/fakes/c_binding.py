"""The argument conversions that MicroPython's C API makes, for the fake firmware drivers in this directory.

A real binding converts its arguments before the chip sees them, so a fake must too, or a wrapper that passes the
wrong type would pass its tests and fail on the device.
"""


def as_c_int(value) -> int:
    """Convert `value` as `mp_obj_get_int` does, which accepts integers and booleans and refuses floats."""
    if not isinstance(value, int):
        raise TypeError(f"can't convert {type(value).__name__} to int")
    return value
