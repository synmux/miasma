"""What MicroPython runs at every start of the Presto: the boot stage, which chooses a release of Miasma and starts it.

`just deploy` copies this file to /main.py and the `boot_stage` package beside it. No update replaces either.
docs/Over-the-air-updates.md describes the design.
"""

from boot_stage.start import boot

boot()
