"""Miasma entry point.

`just run` runs this file with src/ mounted at /remote. `just deploy` copies it to the Presto's
flash, where MicroPython runs it at every boot.
"""

from miasma.app import run

run()
