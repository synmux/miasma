"""The firmware's own `sdcard` driver, run from its source in stubs/frozen against the card in the fake slot.

The driver is frozen into the firmware as Python, so the tests need no stand-in for it. tests/fakes/machine.py holds
the slot, and tests/fake_sd_card.py the card. This file only gives the source a place on the tests' path, because
stubs/frozen also holds modules that the tests must not find.
"""

DRIVER_SOURCE_PATH = "stubs/frozen/sdcard.py"

with open(DRIVER_SOURCE_PATH) as driver_source:
    exec(driver_source.read(), globals())  # noqa: S102 - the driver's own source, from this repository
