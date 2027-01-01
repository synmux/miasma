"""The loop of the microSD card's checksum, compiled to machine code. `miasma.sd_card` holds the same loop in bytecode.

Importing this raises SyntaxError where MicroPython cannot compile to machine code, as on a Mac with an Apple processor,
where the logic tests run too. Hence the module of its own.
"""

import micropython


@micropython.viper
def checksum_in_machine_code(block: ptr8, length: int, steps: ptr16) -> int:
    """What `miasma.sd_card.checksum_in_bytecode()` returns. Viper takes the address of any object with a buffer."""
    checksum = 0
    for index in range(length):
        checksum = (checksum & 0xFF) << 8 ^ steps[checksum >> 8 ^ block[index]]
    return checksum
