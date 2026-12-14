"""A model of the ICP-10125's command interface, from TDK InvenSense datasheet DS-000329.

The chip takes 16-bit commands and answers each read command with 16-bit words, each followed by its CRC-8. Every
reply here is raw bytes with its CRC written out, so the fake shares no code with the wrapper under test.

The default replies were captured from the development Presto's sensor on 2026-12-14. Its four calibration words are
positive and its P_LLSB byte was 0x00 in every frame. The SYNTHETIC_ replies have negative calibration words and a
non-zero P_LLSB, the cases that real sensor never showed. Their CRCs come from the datasheet's CRC definition, which
the tests check against the datasheet's own examples.

As on the real chip, the model NACKs every transfer, raising OSError(EIO), while it measures and for 170 µs after a
soft reset. A command or read that the real chip would never see from a correct driver fails the test outright.
"""

import math
import time

from fake_i2c import EIO, FakeDevice

ICP10125_ADDRESS = 0x63

SOFT_RESET = 0x805D
READ_ID = 0xEFC8
SET_CALIBRATION_POINTER = 0xC595
READ_CALIBRATION = 0xC7F7
# The address of the first calibration word and its CRC, the only parameters that the datasheet gives this command.
CALIBRATION_POINTER_PARAMETERS = b"\x00\x66\x9c"

LOW_POWER = 0x609C
NORMAL = 0x6825
LOW_NOISE = 0x70DF
ULTRA_LOW_NOISE = 0x7866
# The datasheet's maximum conversion times, in ms, for the commands that send temperature first.
MAXIMUM_CONVERSION_MS = {LOW_POWER: 1.8, NORMAL: 6.3, LOW_NOISE: 23.8, ULTRA_LOW_NOISE: 94.5}
SOFT_RESET_MS = 0.17

# Captured from the development Presto's sensor. Calibration words 191, 314, 448, and 3825.
REAL_ID_REPLY = b"\x01\x48\xf1"
REAL_CALIBRATION_REPLIES = (b"\x00\xbf\x10", b"\x01\x3a\x6b", b"\x01\xc0\x32", b"\x0e\xf1\x5f")
# Temperature 0x6b5b, then pressure 0xa9c7f8 with P_LLSB 0x00.
REAL_MEASUREMENT_REPLY = b"\x6b\x5b\x5a\xa9\xc7\x6d\xf8\x00\xae"

# Calibration words -1234, 2345, -3456, and 4567.
SYNTHETIC_CALIBRATION_REPLIES = (b"\xfb\x2e\x1a", b"\x09\x29\x4c", b"\xf2\x80\x3a", b"\x11\xd7\x88")
# Temperature 0x6666, then pressure 0xa8c37b with P_LLSB 0x5a.
SYNTHETIC_MEASUREMENT_REPLY = b"\x66\x66\x93\xa8\xc3\x5d\x7b\x5a\x05"
# Product code 0x08 under different unspecified upper bits, and product code 0x09.
OTHER_SENSOR_ID_REPLY = b"\xab\xc8\x9a"
WRONG_PRODUCT_ID_REPLY = b"\x01\x49\xc0"


def flip_bit(reply: bytes, byte_index: int) -> bytes:
    """Return `reply` with the lowest bit of one byte flipped, as a corrupted transfer would deliver it."""
    corrupted = bytearray(reply)
    corrupted[byte_index] ^= 0x01
    return bytes(corrupted)


class FakeIcp10125(FakeDevice):
    def __init__(
        self,
        channel: "int | None" = None,
        id_reply: bytes = REAL_ID_REPLY,
        calibration_replies: "tuple[bytes, ...]" = REAL_CALIBRATION_REPLIES,
        measurement_reply: bytes = REAL_MEASUREMENT_REPLY,
    ):
        super().__init__(ICP10125_ADDRESS, channel)
        self.id_reply = id_reply
        self.calibration_replies = calibration_replies
        self.measurement_reply = measurement_reply
        self.commands = []
        self.busy_until_ms = time.ticks_ms()
        self.pending_reply = b""
        self.calibration_index = None

    def keep_busy_for(self, duration_ms: float):
        """Act as if a measurement started earlier is still running, so the chip NACKs for `duration_ms`.

        The fake clock counts whole milliseconds, so the chip answers from the first one at or after the deadline.
        """
        self.busy_until_ms = time.ticks_add(time.ticks_ms(), math.ceil(duration_ms))

    def _nack_while_busy(self):
        if time.ticks_diff(self.busy_until_ms, time.ticks_ms()) > 0:
            raise OSError(EIO)

    def handle_write(self, data: bytes):
        self._nack_while_busy()
        if len(data) < 2:
            raise AssertionError(f"the ICP-10125 takes 16-bit commands, not {bytes(data)!r}")
        command = data[0] << 8 | data[1]
        parameters = bytes(data[2:])
        self.commands.append(command)
        if command != SET_CALIBRATION_POINTER and parameters:
            raise AssertionError(f"command 0x{command:04x} takes no parameters, not {parameters!r}")
        self.pending_reply = b""
        if command == SOFT_RESET:
            self.calibration_index = None
            self.keep_busy_for(SOFT_RESET_MS)
        elif command == READ_ID:
            self.pending_reply = self.id_reply
        elif command == SET_CALIBRATION_POINTER:
            if parameters != CALIBRATION_POINTER_PARAMETERS:
                raise AssertionError(
                    f"the calibration pointer takes {CALIBRATION_POINTER_PARAMETERS!r}, not {parameters!r}"
                )
            self.calibration_index = 0
        elif command == READ_CALIBRATION:
            if self.calibration_index is None or self.calibration_index >= len(self.calibration_replies):
                raise AssertionError("calibration read without the pointer set, or past the fourth word")
            self.pending_reply = self.calibration_replies[self.calibration_index]
            self.calibration_index += 1
        elif command in MAXIMUM_CONVERSION_MS:
            self.pending_reply = self.measurement_reply
            self.keep_busy_for(MAXIMUM_CONVERSION_MS[command])
        else:
            raise AssertionError(f"0x{command:04x} is not an ICP-10125 command that Miasma should send")

    def handle_read(self, count: int) -> bytes:
        self._nack_while_busy()
        if not self.pending_reply:
            raise AssertionError("read from the ICP-10125 with no reply pending")
        if count > len(self.pending_reply):
            raise AssertionError(f"read {count} bytes from a {len(self.pending_reply)}-byte reply")
        reply = self.pending_reply[:count]
        self.pending_reply = b""
        return reply
