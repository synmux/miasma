"""The Plantower PMSA003I particle sensor at 0x12, ported from Adafruit's CircuitPython PM25 driver.

The sensor counts particles with a laser and a fan, and the board has an I2C interface. It needs no commands: it
measures all the time, and a plain 32-byte read returns its latest frame, the "continuous read" of section 3.1 in
Plantower's data manual (V2.6). Every read starts at the frame's first byte, which the development Presto confirmed
on 2026-12-15, so the wrapper never writes to the sensor.

This module ports `adafruit_pm25` from Adafruit_CircuitPython_PM25 at commit c9050a6fc9c94913af2db2ccc12331f065bc5be9.
The frame checks and the order of the words are Adafruit's. The rest changed:

- Adafruit's constructor tries five times, a second apart, to find the sensor. Those tries take seconds, and the live
  readout polls the AS3935 every 250 ms, so the wrapper makes ATTEMPTS attempts, ATTEMPT_GAP_MS apart.
- Adafruit's `read()` raises on the first bad frame. The development Presto's sensor tore 1 read in 40 when read every
  250 ms, so the wrapper reads again, as the paragraph after the next list says.
- Adafruit's dictionary keys "pm10 standard" and "pm10 env" mean PM1.0. The reading here names each field in full.
- Adafruit ignores the last data word, the sensor's version and error code. The wrapper decodes them and logs them.
- Adafruit can pulse a reset pin. The board's RESET and SET pins are not wired, so the wrapper cannot reset the sensor
  or put it to sleep.

On 2026-12-15 the development Presto read the sensor 600 times, 30 ms apart, through `machine.I2C` at 100 kHz:

- 7 reads came back torn. Partway through, the rest of the frame read 0xff. The frame's check code catches every one
  of them, and the next read was whole each time.
- 4 reads were NACKed, which `machine.I2C` reports as OSError(EIO). After each one the sensor held SDA low, until the
  bus guard's first clock pulse freed it. The PMSA003I's EIO was also the first thing to go wrong on the night of
  2026-12-15, when the bus stuck before Miasma had a guard. Nothing has proved that it caused that night.
- The 76 whole reads that were timed took 3.2 ms each, so the sensor stretched the clock in none of them, and
  `machine.I2C`'s 50 ms timeout has room.

So a read tries again after a torn frame or a NACK, up to ATTEMPTS attempts with ATTEMPT_GAP_MS between them. Each
attempt runs on its own `run_on_route`, so the bus guard checks the wires after a failed one, and clears any wire that
the sensor holds, before the next attempt starts. A timeout, a stuck bus, or a failed multiplexer is never retried:
the guard deals with those, and another attempt only adds traffic to a bus in trouble. `Multiplexer.select()` does
try its own read-back once more after a clear, when the sensor takes SDA during it. At 50 kHz, the bus speed since
later that day, a whole read takes 6.3 ms, and three failed attempts take about 80 ms, inside the 350 ms that the live
readout's RUN_BUDGET_MS allows a run.

The overnight soak test of 2026-12-16 read the sensor every 10 s for 11 hours at 50 kHz. It tore 1 attempt in 66 and
NACKed 1 in 117, so the slower clock gave no gain, and 19 of the 35 NACKs left SDA held. All but one of the reads
that met a failure got a good frame on a second or third attempt. The 4 reads that failed, that one included, did so in
the multiplexer's read-back, which now tries again.

The torn bytes show why the clock speed does not matter. The sensor sends a byte's later bits early, as if it had
counted SCL edges that the Presto never sent. It then reaches its acknowledge bit early, sees none, and lets go of
SDA. docs/sensors/pmsa003i.md has the bytes. Every byte after the tear reads 0xff, and 0xffff is more than the
first 30 bytes can sum to, so the check code catches every frame torn before it.

`Pmsa003iDiagnostics` counts what went wrong on the way to each good frame, for the live readout's heartbeat, and logs
each failed attempt, a torn frame with its bytes in hex and a NACK with its error. A failure that repeats the last one
logged, with no good frame between them, is not logged again, so a sensor that has gone stays quiet.

The sensor needs WARM_UP_MS after it wakes before its readings are stable, because its fan must spin up (data manual,
section 2). It wakes when it powers up, since the wrapper never sends it to sleep.

Adafruit's licence, which covers the ported parts:

    The MIT License (MIT)

    Copyright (c) 2020 ladyada for Adafruit Industries

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.
"""

import errno
import time

from micropython import const

from miasma.console import log
from miasma.sensors.common import SensorError, SensorNotFoundError, SensorReadError, open_on_route, run_on_route

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Callable

    from miasma.multiplexer import Route

SENSOR_NAME = "PMSA003I"
PMSA003I_ADDRESS = const(0x12)

# The frame (data manual, section 3.3): start characters, frame length, 13 data words, and the check code, which is
# the sum of every byte before it. Each 16-bit field is sent high byte first.
FRAME_LENGTH = const(32)
START_CHARACTERS = b"BM"
FRAME_LENGTH_OFFSET = const(2)
# The frame length counts the bytes after itself: 13 data words and the check code.
FRAME_DATA_LENGTH = const(28)
DATA_OFFSET = const(4)
DATA_WORD_COUNT = const(13)
CHECK_CODE_OFFSET = const(30)

# "Stable data should be got at least 30 seconds after the sensor wakeup from the sleep mode because of the fan's
# performance." Power-up counts as waking.
WARM_UP_MS = const(30_000)

# How many reads may go to one reading, and the wait between them: the only gap after a NACK that has been measured
# on the Presto, where the next read was whole every time.
ATTEMPTS = const(3)
ATTEMPT_GAP_MS = const(30)

# What `run_on_route` calls a read, for the bus guard's reports.
READING_ACTION = "reading a frame"
# The two failures that another attempt can cure.
TORN_FRAME = "torn frame"
NO_ANSWER = "no answer"


def frame_check_code(frame: "bytes | bytearray") -> int:
    """The check code that `frame` should end with: the 16-bit sum of its first 30 bytes."""
    return sum(frame[:CHECK_CODE_OFFSET]) & 0xFFFF


def _word(frame: "bytes | bytearray", offset: int) -> int:
    return (frame[offset] << 8) | frame[offset + 1]


def frame_is_whole(frame: "bytes | bytearray") -> bool:
    """Whether `frame` is one whole frame: 32 bytes, the start characters, a frame length of 28, and a check code that
    matches. A torn read fails at least one of these."""
    return (
        len(frame) == FRAME_LENGTH
        and bytes(frame[:FRAME_LENGTH_OFFSET]) == START_CHARACTERS
        and _word(frame, FRAME_LENGTH_OFFSET) == FRAME_DATA_LENGTH
        and _word(frame, CHECK_CODE_OFFSET) == frame_check_code(frame)
    )


class Pmsa003iReading:
    """One frame, decoded. Built from the frame's 13 data words in the order of the data manual's table.

    The `_ug_per_m3` fields are mass concentrations in ug/m3 "under atmospheric environment", the ones for ambient
    air. The `_cf1_ug_per_m3` fields use the "standard particle" calibration, CF=1, which the data manual keeps for
    factory use. The `particles_over_` fields count the particles larger than each size in 0.1 L of air. `version`
    and `error_code` are what the sensor sends in its last word, which the data manual does not explain further.
    """

    def __init__(self, data_words: "tuple[int, ...]"):
        (
            self.pm1_0_cf1_ug_per_m3,
            self.pm2_5_cf1_ug_per_m3,
            self.pm10_cf1_ug_per_m3,
            self.pm1_0_ug_per_m3,
            self.pm2_5_ug_per_m3,
            self.pm10_ug_per_m3,
            self.particles_over_0_3um_per_100ml,
            self.particles_over_0_5um_per_100ml,
            self.particles_over_1_0um_per_100ml,
            self.particles_over_2_5um_per_100ml,
            self.particles_over_5_0um_per_100ml,
            self.particles_over_10um_per_100ml,
            version_and_error_code,
        ) = data_words
        self.version = version_and_error_code >> 8
        self.error_code = version_and_error_code & 0xFF


def decode_frame(frame: "bytes | bytearray") -> Pmsa003iReading:
    """Decode a whole frame. Raises ValueError for a frame that `frame_is_whole()` rejects, so that a torn frame can
    never be read as data."""
    if not frame_is_whole(frame):
        raise ValueError(f"not a whole PMSA003I frame: {bytes(frame).hex()}")
    return Pmsa003iReading(tuple(_word(frame, DATA_OFFSET + 2 * index) for index in range(DATA_WORD_COUNT)))


class Pmsa003iDiagnostics:
    """What went wrong on the way to each good frame, kept across every wrapper that shares it.

    `torn_frames` and `no_answers` count failed attempts, and `recovered_reads` counts the reads that got a good frame
    after one or more of them. `latest` is the last good reading, or None. Each failed attempt goes to `report`, a
    torn frame with its bytes in hex and a NACK with its error, unless it repeats the last one logged with no good frame
    between them. So do a good frame on a second or third attempt, and the version and error code whenever they change.
    """

    def __init__(self, report: "Callable[[str], object]" = log):
        self.report = report
        self.torn_frames = 0
        self.no_answers = 0
        self.recovered_reads = 0
        self.latest: "Pmsa003iReading | None" = None
        self._slowest_read_us: "int | None" = None
        self._last_logged_failure: "str | None" = None
        self._logged_status: "tuple[int, int] | None" = None

    def note_transfer(self, duration_us: int):
        """Record how long one read that reached the end of its 32 bytes took."""
        slowest_read_us = self._slowest_read_us
        if slowest_read_us is None or duration_us > slowest_read_us:
            self._slowest_read_us = duration_us

    def note_failed_attempt(self, route: "Route", failure: str, details: str, attempt_number: int):
        """Count a failed attempt, TORN_FRAME or NO_ANSWER, and log `details` unless it repeats the last failure
        logged."""
        if failure == TORN_FRAME:
            self.torn_frames += 1
        else:
            self.no_answers += 1
        if details == self._last_logged_failure:
            return
        self._last_logged_failure = details
        self.report(f"{SENSOR_NAME} on {route}: attempt {attempt_number} of {ATTEMPTS} failed: {details}")

    def note_good_frame(self, route: "Route", reading: Pmsa003iReading, attempt_number: int):
        """Record a good frame, which attempt `attempt_number` read."""
        self.latest = reading
        self._last_logged_failure = None
        if attempt_number > 1:
            self.recovered_reads += 1
            self.report(f"{SENSOR_NAME} on {route}: good frame on attempt {attempt_number} of {ATTEMPTS}")
        status = (reading.version, reading.error_code)
        if status != self._logged_status:
            self._logged_status = status
            self.report(
                f"{SENSOR_NAME} on {route}: version 0x{reading.version:02x}, error code 0x{reading.error_code:02x}"
            )

    def take_summary(self) -> str:
        """Return one line for the heartbeat: the latest PM2.5 and error code, the counts, and the slowest read since
        the last call, then start looking for the slowest read afresh."""
        latest = self.latest
        if latest is None:
            parts = ["no good frame yet"]
        else:
            parts = [f"PM2.5 {latest.pm2_5_ug_per_m3} ug/m3", f"error code 0x{latest.error_code:02x}"]
        parts.append(f"torn {self.torn_frames}")
        parts.append(f"no answer {self.no_answers}")
        parts.append(f"recovered {self.recovered_reads}")
        slowest_read_us = self._slowest_read_us
        if slowest_read_us is None:
            parts.append("no read since the last summary")
        else:
            parts.append(f"slowest read {slowest_read_us} us")
        self._slowest_read_us = None
        return ", ".join(parts)


class Pmsa003i:
    """The sensor on `route`. Construction reads one good frame, or raises SensorNotFoundError. Pass `diagnostics` to
    keep the counts across wrappers, as the live readout does; each wrapper otherwise keeps its own, logging to the
    serial console."""

    def __init__(self, route: "Route", diagnostics: "Pmsa003iDiagnostics | None" = None):
        self.route = route
        self.diagnostics = Pmsa003iDiagnostics() if diagnostics is None else diagnostics
        self._frame = bytearray(FRAME_LENGTH)
        self._attempt_failure: "str | None" = None
        self._attempt_details = ""
        self._read_good_frame(opening=True)

    def read(self) -> Pmsa003iReading:
        """Read the sensor's latest frame, trying again after a torn frame or a NACK. Raises SensorReadError when
        every attempt fails, or at once on any other failure. Takes 6.3 ms at 50 kHz, and about 80 ms when every attempt
        fails.
        """
        return self._read_good_frame(opening=False)

    def _transfer(self):
        """One read of a frame, inside `open_on_route` or `run_on_route`. Records a failure that another attempt can
        cure, because those helpers turn every failure into SensorError."""
        frame = self._frame
        started_us = time.ticks_us()
        try:
            self.route.i2c.readfrom_into(PMSA003I_ADDRESS, frame)
        except OSError as error:
            if error.errno == errno.EIO:
                self._attempt_failure = NO_ANSWER
                self._attempt_details = f"{NO_ANSWER} ({error})"
            raise
        self.diagnostics.note_transfer(time.ticks_diff(time.ticks_us(), started_us))
        if not frame_is_whole(frame):
            self._attempt_failure = TORN_FRAME
            self._attempt_details = f"{TORN_FRAME} {bytes(frame).hex()}"
            # A RuntimeError, so that the helper tells the route about a failed operation and the guard checks the
            # wires.
            raise RuntimeError(TORN_FRAME)

    def _attempt(self, opening: bool):
        if opening:
            open_on_route(self.route, SENSOR_NAME, self._transfer)
        else:
            run_on_route(self.route, SENSOR_NAME, READING_ACTION, self._transfer)

    def _read_good_frame(self, opening: bool) -> Pmsa003iReading:
        last_failure = ""
        for attempt_number in range(1, ATTEMPTS + 1):
            if attempt_number > 1:
                time.sleep_ms(ATTEMPT_GAP_MS)
            self._attempt_failure = None
            try:
                self._attempt(opening)
            except SensorError:
                failure = self._attempt_failure
                if failure is None:
                    raise
                self.diagnostics.note_failed_attempt(self.route, failure, self._attempt_details, attempt_number)
                last_failure = TORN_FRAME if failure == TORN_FRAME else self._attempt_details
                continue
            reading = decode_frame(self._frame)
            self.diagnostics.note_good_frame(self.route, reading, attempt_number)
            return reading
        outcome = f"no good frame in {ATTEMPTS} attempts; the last: {last_failure}"
        if opening:
            raise SensorNotFoundError(f"{SENSOR_NAME} not found on {self.route}: {outcome}")
        raise SensorReadError(f"{SENSOR_NAME} failed while {READING_ACTION} on {self.route}: {outcome}")
