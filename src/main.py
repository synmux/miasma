"""Miasma's entry point for `just run`, which runs this file with src/ mounted at /remote, without the boot stage.

On the Presto's flash, boot/main.py takes its place: the boot stage calls `miasma.start.start()` itself. The
third-party drivers are not in src/, so they come from the release that `just deploy` left on the flash. They go before
/lib on the path, as the boot stage puts a release's, so that an old driver there cannot shadow them.
"""

import sys

from miasma.start import start

sys.path.insert(1, "/factory/lib")
start()
