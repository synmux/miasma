"""The note that a run leaves for the next start, in registers that keep their contents through a reset.

Nothing may write to the flash while the display runs, so a run that ends leaves a few numbers in the RP2350's power
manager scratch registers, through `machine.mem_backup()`. They survive `machine.reset()` and the watchdog, and the
power cut that loses them is an answer in itself.

The boot stage writes RUNNING before it starts a release. If that is still there at the next start, nothing ended the
run: the watchdog did, or somebody pressed the reset button, and the chip's reset cause says which. `machine.reset()`
goes through the watchdog on rp2, so the reset cause alone could not tell a hang from a restart.

The note is five words and their CRC-32. Each word goes in by itself, so a reset half-way leaves a wrong CRC, and a
note with a wrong CRC counts as none.
"""

import binascii
import struct

import machine
from micropython import const

from boot_stage.state import CRASHED, HUNG, INTERRUPTED, POWER_LOST, RESTARTED, RunEnd

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Optional

# The eight scratch registers of the RP2350's power manager. Regions 0 and 1 are the watchdog's own.
NOTE_REGION = const(2)
# "MIAS", so that registers full of something else are not taken for a note.
_MAGIC = const(0x4D49_4153)
_WORDS = "<5I"

RUNNING = "running"
_KINDS = (RUNNING, CRASHED, RESTARTED, INTERRUPTED)


def note_registers() -> memoryview:
    """Return the eight registers, as 32-bit words that can be written."""
    return machine.mem_backup(NOTE_REGION)  # pyright: ignore[reportReturnType] - the stub says tuple, for region -1 alone


def write_note(kind: str, sequence: int, seconds: int = 0, proofs: int = 0, reason: int = 0, argument: int = 0) -> None:
    """Leave a note of `kind`, RUNNING, CRASHED, RESTARTED or INTERRUPTED, about the release `sequence`. The other
    fields are RunEnd's."""
    words = struct.pack(_WORDS, _MAGIC, _KINDS.index(kind) | reason << 8 | proofs << 16, sequence, argument, seconds)
    registers = note_registers()
    for index, word in enumerate(struct.unpack(_WORDS, words)):
        registers[index] = word
    registers[5] = binascii.crc32(words)


def read_note() -> "Optional[tuple[str, int, int, int, int, int]]":
    """Return the note as the arguments of `write_note()`, or None if there is none."""
    registers = note_registers()
    words = [registers[index] for index in range(5)]
    if words[0] != _MAGIC or binascii.crc32(struct.pack(_WORDS, *words)) != registers[5]:
        return None
    kind = words[1] & 0xFF
    if kind >= len(_KINDS):
        return None
    return _KINDS[kind], words[2], words[4], words[1] >> 16 & 0xFF, words[1] >> 8 & 0xFF, words[3]


def last_run_end() -> RunEnd:
    """Return how the last run ended, from its note and the chip's reset cause."""
    note = read_note()
    if note is None:
        return RunEnd(POWER_LOST)
    kind = note[0]
    if kind == RUNNING:
        kind = HUNG if machine.reset_cause() == machine.WDT_RESET else POWER_LOST
    return RunEnd(kind, *note[1:])
