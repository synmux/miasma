"""Miasma's entry point for `just run`, which runs this file with src/ mounted at /remote, without the boot stage.

On the Presto's flash, boot/main.py takes its place: the boot stage calls `miasma.start.start()` itself. The
third-party drivers and the credentials are not in src/, so both come from what `just deploy` left on the flash. The
drivers go before /lib on the path, as the boot stage puts a release's, so that an old driver there cannot shadow them.
The flash root goes last, for the Presto's own secrets.py.
"""

import sys

from miasma.start import start

sys.path.insert(1, "/factory/lib")
sys.path.append("/")
start()
