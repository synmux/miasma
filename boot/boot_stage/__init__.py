"""Miasma's boot stage: the code at the flash root that chooses a release, starts it, and recovers when it fails.

`just deploy` copies this package and boot/main.py to the Presto's flash root, and no update ever replaces them, so a
fault here can only be fixed over USB. Keep it small, test every path, and import nothing from `miasma`, which belongs
to the releases. docs/Over-the-air-updates.md describes the design.
"""
