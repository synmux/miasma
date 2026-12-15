"""Miasma entry point.

`just run` runs this file with src/ mounted at /remote. `just deploy` copies it to the Presto's
flash, where MicroPython runs it at every boot. Each boot from flash first adds one to the count in
RESTARTS.txt, as `miasma.restarts` explains, so a brownout leaves a trace.
"""

from miasma.app import run
from miasma.restarts import count_boot

count_boot()
run()
