"""A model of the Plantower PMSA003I particle sensor's I2C interface, from its data manual (V2.6) and the Presto.

The manual offers two reads, and Miasma uses the first, its section 3.1 "continuous read": a plain read from the
sensor at 0x12 returns the frame from its first byte. Every read starts there afresh. The development Presto showed
that on 2026-12-15: a 32-byte read straight after a 1-, 2-, 5-, 16-, or 31-byte read still began 0x42 0x4d. So this
model serves each read from the frame's first byte, and fails the test on a read of more than one frame. Miasma never
writes to the sensor, so a write fails the test too.

A frame is 32 bytes (section 3.3): the start characters 0x42 0x4d, a 16-bit frame length of 28, thirteen 16-bit data
words, high byte first, and a 16-bit check code, the sum of the 30 bytes before it.

| Data word | Meaning                                                          |
| --------- | ---------------------------------------------------------------- |
| 1 to 3    | PM1.0, PM2.5, and PM10 in ug/m3, CF=1 "standard particle"        |
| 4 to 6    | PM1.0, PM2.5, and PM10 in ug/m3, "under atmospheric environment" |
| 7 to 12   | particles of over 0.3, 0.5, 1.0, 2.5, 5.0, and 10 um in 0.1 L    |
| 13        | the version in its high byte and an error code in its low one    |

The REAL_ frames come from the development Presto's sensor on 2026-12-15, through `machine.I2C` at 100 kHz, in clean
indoor air: every PM word was 0, so they cannot show that a decoder takes the words in the right order.
SYNTHETIC_FRAME has thirteen different words for that, with values above 255 to show the byte order.

The REAL_TORN_FRAMES are reads that came back torn, on the same day at 100 kHz and in the overnight soak test of
2026-12-16 at 50 kHz. Partway through, the sensor sent a byte's later bits early, as if it had counted SCL edges that
the Presto never sent, reached its acknowledge bit early, saw none, and let go of SDA. So one byte reads as its true
leading bits, then its later bits shifted, then ones, and every byte after it reads 0xff. A tear in the check code's
last byte leaves no 0xff tail at all. One read in 40 tore with 250 ms between reads at 100 kHz, 7 in 600 with 30 ms
between them, and 1 attempt in 66 in the soak test. The read straight after each one was whole. In the 30 ms
run, 4 reads in 600 were NACKed (OSError(EIO)), and after each of those the sensor held SDA low until the bus guard's
first clock pulse. `Nack(BoardStuckSending([0]))` models that.

Each read moves the fake clock on by the time it takes on the Presto at MEASURED_AT_BUS_FREQUENCY_HZ, 50 kHz: about
440 µs for 1 byte and 6.31 ms for 32. At 100 kHz the 76 reads that were timed took 3.205 to 3.219 ms for 32 bytes, and
at 50 kHz 6.311 to 6.337 ms, so the sensor stretched the clock in none of them.
"""

import time

from fake_i2c import EIO, FakeDevice

from miasma.multiplexer import PMSA003I_CHANNEL

PMSA003I_ADDRESS = 0x12
FRAME_LENGTH = 32
# The bus speed of the read times below. test_pmsa003i fails when miasma.bus.BUS_FREQUENCY_HZ moves away from it.
MEASURED_AT_BUS_FREQUENCY_HZ = 50_000
# A straight line through the Presto's 32-byte read at 50 kHz, 6.31 ms, that passes within 15 µs of its 1-byte read,
# about 440 µs. At 100 kHz the line was 134 µs and 96 µs a byte.
READ_OVERHEAD_US = 262
READ_US_PER_BYTE = 189

# Particles over 0.3 um: 29, over 0.5 um: 20, everything else 0. Version 0x97, error code 0.
REAL_FRAME = bytes.fromhex("424d001c000000000000000000000000001d0014000000000000000097000173")
# A later frame from the same run: 34 and 27 particles.
REAL_LATER_FRAME = bytes.fromhex("424d001c0000000000000000000000000022001b00000000000000009700017f")

REAL_TORN_FRAMES = (
    # 100 kHz, 2026-12-15.
    bytes.fromhex("424d001c000000000000000000000000001e0019000000000000000097ffffff"),
    bytes.fromhex("424d001c000000000000000000000000002503ffffffffffffffffffffffffff"),
    bytes.fromhex("424d001c000000000000000000000000002e002200000000000000009703ffff"),
    # Torn inside the frame length, which reads 0x0019 instead of 0x001c.
    bytes.fromhex("424d0019ffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    bytes.fromhex("424d001c0000000003ffffffffffffffffffffffffffffffffffffffffffffff"),
    bytes.fromhex("424d001c00000000000000000000000000310029000000000000000097ffffff"),
    # Torn inside the version byte, which reads 0x5f instead of 0x97.
    bytes.fromhex("424d001c0000000000000000000000000029002700000000000000005fffffff"),
    bytes.fromhex("424d001c0000000000000000000000000022001a00000003ffffffffffffffff"),
    # 50 kHz, the soak test of 2026-12-16. The frame length's 0x1c reads 0x73: 2 bits skipped, then 11.
    bytes.fromhex("424d0073ffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
    # The check code's high byte, 0x02, reads 0x0b: 2 bits skipped, then 11.
    bytes.fromhex("424d001c00000000000000000000000000830061000000000000000097000bff"),
    # Torn in the check code's last byte, so no 0xff tail: 0xd7 reads 0xaf, and 0x1d reads 0x1b.
    bytes.fromhex("424d001c000000000000000000000000004f00460000000000000000970001af"),
    bytes.fromhex("424d001c0000000000000000000000000077006300010000000000009700021b"),
    # Torn cleanly between two bytes, after the start characters.
    bytes.fromhex("424dffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"),
)


def frame_from_words(data_words: "tuple[int, ...]") -> bytes:
    """A whole frame holding the thirteen `data_words`, with its check code worked out as section 3.3 says."""
    if len(data_words) != 13:
        raise ValueError("a frame holds 13 data words")
    body = bytearray(b"\x42\x4d\x00\x1c")
    for word in data_words:
        body.append(word >> 8)
        body.append(word & 0xFF)
    check_code = sum(body) & 0xFFFF
    body.append(check_code >> 8)
    body.append(check_code & 0xFF)
    return bytes(body)


# PM CF=1 12, 275, 330; PM atmospheric 10, 260, 310; particles 4321, 1234, 345, 67, 8, 1; version 0x97, error code 0.
SYNTHETIC_FRAME = frame_from_words((12, 275, 330, 10, 260, 310, 4321, 1234, 345, 67, 8, 1, 0x9700))
# The same, with error code 0x2a.
SYNTHETIC_FRAME_WITH_ERROR_CODE = frame_from_words((12, 275, 330, 10, 260, 310, 4321, 1234, 345, 67, 8, 1, 0x972A))
# Every word zero, as from a board that holds SDA low throughout the read.
ALL_ZERO_FRAME = bytes(FRAME_LENGTH)


class Nack:
    """One read that the sensor NACKs, which rp2's `machine.I2C` reports as OSError(EIO). Give `holder`, a model from
    tests/fake_bus_lines.py, to have the sensor hold a wire afterwards, as the real one held SDA. The model then needs
    the `lines` that it puts `holder` on."""

    def __init__(self, holder=None):
        self.holder = holder


class FakePmsa003i(FakeDevice):
    """The sensor, serving `frame` to every read unless `queue_reads()` says otherwise. `lines`, a BusLines, is where a
    `Nack` puts its holder. `read_lengths` holds the length of every read the sensor saw, NACKed ones included."""

    def __init__(self, channel: "int | None" = PMSA003I_CHANNEL, frame: bytes = REAL_FRAME, lines=None):
        super().__init__(PMSA003I_ADDRESS, channel)
        self.frame = frame
        self.lines = lines
        self.read_lengths = []
        self._queued = []

    @property
    def reads(self) -> int:
        return len(self.read_lengths)

    def queue_reads(self, *outcomes):
        """Make the next reads give `outcomes` in order. Each is a 32-byte frame to serve, a `Nack`, or an exception
        to raise as `machine.I2C` would, such as OSError(ETIMEDOUT). Later reads serve `frame` again."""
        self._queued.extend(outcomes)

    def handle_write(self, data: bytes):
        raise AssertionError(f"Miasma never writes to the PMSA003I, but it wrote {bytes(data).hex()}")

    def handle_read(self, count: int) -> bytes:
        if not 1 <= count <= FRAME_LENGTH:
            raise AssertionError(f"a read of {count} bytes from the PMSA003I, whose frame is {FRAME_LENGTH}")
        self.read_lengths.append(count)
        time.sleep_us(READ_OVERHEAD_US + READ_US_PER_BYTE * count)
        if self._queued:
            outcome = self._queued.pop(0)
            if isinstance(outcome, Nack):
                if outcome.holder is not None:
                    if self.lines is None:
                        raise AssertionError("a Nack with a holder needs the model built with lines")
                    self.lines.boards.append(outcome.holder)
                raise OSError(EIO)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome[:count]
        return self.frame[:count]
