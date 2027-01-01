"""Stand-in for the firmware's frozen `sdcard` driver, which talks to the microSD card in the slot over SPI.

`inserted_card` is the card: a fake_flash.RamBlockDevice, or None for an empty slot. The constructor then raises the
OSError that the driver in stubs/frozen/sdcard.py raises when nothing answers.
"""

inserted_card = None


class SDCard:
    def __init__(self, spi, cs, baudrate: int = 1320000):
        if inserted_card is None:
            raise OSError("no SD card")
        self._card = inserted_card

    def readblocks(self, block_num: int, buf):
        self._card.readblocks(block_num, buf)

    def writeblocks(self, block_num: int, buf):
        self._card.writeblocks(block_num, buf)

    def ioctl(self, op: int, arg: int):
        return self._card.ioctl(op, arg)
