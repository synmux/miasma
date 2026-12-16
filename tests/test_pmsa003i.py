"""Tests for miasma.sensors.pmsa003i, against a model of the PMSA003I behind the PCA9548.

The expected values come from the data manual's frame table, read by hand, never from the wrapper. The real frames
and torn frames in tests/fake_pmsa003i.py came from the development Presto's sensor on 2026-12-15.
"""

import errno
import time

from assertions import expect_error
from fake_bus_lines import BoardHoldingData, BoardStuckSending, BusLines
from fake_i2c import CollidingReadBackMultiplexer, FakeI2C, FakeMultiplexer
from fake_pmsa003i import (
    ALL_ZERO_FRAME,
    MEASURED_AT_BUS_FREQUENCY_HZ,
    REAL_FRAME,
    REAL_LATER_FRAME,
    REAL_TORN_FRAMES,
    SYNTHETIC_FRAME,
    SYNTHETIC_FRAME_WITH_ERROR_CODE,
    FakePmsa003i,
    Nack,
)

from miasma.bus import BUS_FREQUENCY_HZ, BusGuard
from miasma.multiplexer import PMSA003I_CHANNEL, Multiplexer, Route
from miasma.readout_probes import RUN_BUDGET_MS
from miasma.sensors.common import SensorNotFoundError, SensorReadError
from miasma.sensors.pmsa003i import (
    ATTEMPT_GAP_MS,
    ATTEMPTS,
    FRAME_LENGTH,
    PMSA003I_ADDRESS,
    SENSOR_NAME,
    WARM_UP_MS,
    Pmsa003i,
    Pmsa003iDiagnostics,
    decode_frame,
    frame_check_code,
    frame_is_whole,
)

# A read must fit in the live readout's run budget, so that the AS3935's next poll comes within its poll interval.
LONGEST_READ_MS = RUN_BUDGET_MS


class SensorOnFakeBus:
    """A PMSA003I model behind the PCA9548, the wrapper's route to it, and a record of what the wrapper logged. Pass
    `multiplexer` for a PCA9548 model other than the plain FakeMultiplexer."""

    def __init__(
        self,
        chip: "FakePmsa003i | None" = None,
        lines: "BusLines | None" = None,
        multiplexer: "FakeMultiplexer | None" = None,
    ):
        self.chip = FakePmsa003i(lines=lines) if chip is None else chip
        self.bus_reports = []
        self.logged = []
        self.guard = None
        if lines is not None:
            lines.connect()
            self.guard = BusGuard(report=self.bus_reports.append)
        self.bus = FakeI2C(FakeMultiplexer() if multiplexer is None else multiplexer, self.chip, lines=lines)
        self.route = Route(self.bus, Multiplexer(self.bus, guard=self.guard), PMSA003I_CHANNEL)
        self.diagnostics = Pmsa003iDiagnostics(report=self.logged.append)

    def build(self) -> Pmsa003i:
        return Pmsa003i(self.route, self.diagnostics)


def elapsed_ms_of(action) -> int:
    started_ms = time.ticks_ms()
    action()
    return time.ticks_diff(time.ticks_ms(), started_ms)


def test_the_constants_match_the_data_manual():
    assert PMSA003I_ADDRESS == 0x12
    assert FRAME_LENGTH == 32
    assert SENSOR_NAME == "PMSA003I"
    # "Stable data should be got at least 30 seconds after the sensor wakeup from the sleep mode".
    assert WARM_UP_MS == 30_000


def test_the_check_code_is_the_sum_of_the_first_30_bytes():
    assert frame_check_code(REAL_FRAME) == 0x0173
    assert frame_check_code(REAL_LATER_FRAME) == 0x017F
    # ESPHome issue 6031's frame, a third sensor's: particles 51, 17, and 4, version 0x97, check code 0x018a.
    esphome_words = ("424d", "001c", "0000", "0000", "0000", "0000", "0000", "0000", "0033", "0011", "0004", "0000")
    esphome_frame = bytes.fromhex("".join(esphome_words + ("0000", "0000", "9700", "018a")))
    assert len(esphome_frame) == FRAME_LENGTH
    assert frame_check_code(esphome_frame) == 0x018A


def test_real_frames_and_synthetic_ones_are_whole():
    for frame in (REAL_FRAME, REAL_LATER_FRAME, SYNTHETIC_FRAME, SYNTHETIC_FRAME_WITH_ERROR_CODE):
        assert frame_is_whole(frame), bytes(frame).hex()


def test_a_frame_torn_anywhere_before_its_check_code_can_never_pass_it():
    # A tear leaves every byte after it reading 0xff, the check code included, and 0xffff is more than 30 bytes can
    # sum to. So whatever the bytes before the tear hold, the frame fails.
    assert frame_check_code(bytes([0xFF] * FRAME_LENGTH)) == 30 * 0xFF < 0xFFFF
    for tear_at in range(FRAME_LENGTH - 2):
        torn_frame = REAL_FRAME[:tear_at] + bytes([0xFF] * (FRAME_LENGTH - tear_at))
        assert not frame_is_whole(torn_frame), tear_at


def test_every_real_torn_frame_and_an_all_zero_frame_are_caught():
    for frame in REAL_TORN_FRAMES + (ALL_ZERO_FRAME, b"\xff" * FRAME_LENGTH):
        assert not frame_is_whole(frame), bytes(frame).hex()


def test_a_frame_with_the_wrong_start_characters_or_length_is_caught_even_with_a_matching_check_code():
    for offset in (0, 1, 2, 3):
        changed = bytearray(REAL_FRAME)
        changed[offset] ^= 0x01
        # Move the check code with the change, so that only the field itself can show it.
        check_code = sum(changed[:30]) & 0xFFFF
        changed[30] = check_code >> 8
        changed[31] = check_code & 0xFF
        assert not frame_is_whole(changed), offset


def test_a_frame_of_the_wrong_size_is_not_whole():
    assert not frame_is_whole(REAL_FRAME[:31])
    assert not frame_is_whole(REAL_FRAME + b"\x00")


def test_decoding_takes_each_word_from_its_place_in_the_data_manuals_table():
    reading = decode_frame(SYNTHETIC_FRAME)
    assert reading.pm1_0_cf1_ug_per_m3 == 12
    assert reading.pm2_5_cf1_ug_per_m3 == 275
    assert reading.pm10_cf1_ug_per_m3 == 330
    assert reading.pm1_0_ug_per_m3 == 10
    assert reading.pm2_5_ug_per_m3 == 260
    assert reading.pm10_ug_per_m3 == 310
    assert reading.particles_over_0_3um_per_100ml == 4321
    assert reading.particles_over_0_5um_per_100ml == 1234
    assert reading.particles_over_1_0um_per_100ml == 345
    assert reading.particles_over_2_5um_per_100ml == 67
    assert reading.particles_over_5_0um_per_100ml == 8
    assert reading.particles_over_10um_per_100ml == 1
    assert reading.version == 0x97
    assert reading.error_code == 0


def test_decoding_a_real_frame():
    reading = decode_frame(REAL_FRAME)
    assert reading.pm2_5_ug_per_m3 == 0
    assert reading.particles_over_0_3um_per_100ml == 29
    assert reading.particles_over_0_5um_per_100ml == 20
    assert reading.particles_over_1_0um_per_100ml == 0
    assert reading.version == 0x97
    assert reading.error_code == 0


def test_decoding_the_error_code():
    assert decode_frame(SYNTHETIC_FRAME_WITH_ERROR_CODE).error_code == 0x2A


def test_decoding_refuses_a_torn_frame():
    expect_error(ValueError, lambda: decode_frame(REAL_TORN_FRAMES[0]))


def test_building_the_wrapper_reads_one_whole_frame_and_never_writes():
    setup = SensorOnFakeBus()
    setup.build()
    # The model fails the test on any write.
    assert setup.chip.read_lengths == [FRAME_LENGTH]


def test_read_returns_the_latest_frame():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    setup.chip.frame = SYNTHETIC_FRAME
    assert sensor.read().pm2_5_ug_per_m3 == 260
    setup.chip.frame = REAL_LATER_FRAME
    assert sensor.read().particles_over_0_3um_per_100ml == 34
    assert setup.chip.read_lengths == [FRAME_LENGTH] * 3


def test_the_first_good_frame_logs_the_version_and_error_code_and_only_a_change_logs_them_again():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    sensor.read()
    sensor.read()
    assert setup.logged == ["PMSA003I on multiplexer channel 4: version 0x97, error code 0x00"]
    setup.chip.frame = SYNTHETIC_FRAME_WITH_ERROR_CODE
    sensor.read()
    sensor.read()
    assert setup.logged[1:] == ["PMSA003I on multiplexer channel 4: version 0x97, error code 0x2a"]


def test_every_real_torn_frame_is_logged_and_read_again():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    del setup.logged[:]
    for torn_frame in REAL_TORN_FRAMES:
        setup.chip.queue_reads(torn_frame)
        reads_before = setup.chip.reads
        assert sensor.read().particles_over_0_3um_per_100ml == 29
        assert setup.chip.reads == reads_before + 2
        assert setup.logged[-2:] == [
            f"PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: torn frame {bytes(torn_frame).hex()}",
            "PMSA003I on multiplexer channel 4: good frame on attempt 2 of 3",
        ]
    count = len(REAL_TORN_FRAMES)
    assert setup.diagnostics.torn_frames == count
    assert setup.diagnostics.recovered_reads == count


def test_a_torn_frame_never_sets_the_logged_version_or_error_code():
    # Byte 29, the error code, read 0x03 and 0xff in real torn frames, and byte 28, the version, read 0x5f.
    setup = SensorOnFakeBus()
    sensor = setup.build()
    setup.chip.queue_reads(*REAL_TORN_FRAMES[:2])
    sensor.read()
    assert [line for line in setup.logged if "version" in line] == [
        "PMSA003I on multiplexer channel 4: version 0x97, error code 0x00"
    ]


def test_three_torn_frames_in_a_row_fail_the_read_with_the_same_message_whichever_frames_they_were():
    messages = []
    for first_torn_index in (0, 3):
        setup = SensorOnFakeBus()
        sensor = setup.build()
        setup.chip.queue_reads(*REAL_TORN_FRAMES[first_torn_index : first_torn_index + ATTEMPTS])
        error = expect_error(SensorReadError, sensor.read)
        messages.append(str(error))
        assert setup.diagnostics.torn_frames == ATTEMPTS
        assert setup.diagnostics.recovered_reads == 0
    assert messages[0] == messages[1]
    assert messages[0] == (
        "PMSA003I failed while reading a frame on multiplexer channel 4: no good frame in 3 attempts; "
        "the last: torn frame"
    )


def test_a_nack_is_read_again_after_a_gap():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    setup.chip.queue_reads(Nack())
    elapsed_ms = elapsed_ms_of(sensor.read)
    assert elapsed_ms >= ATTEMPT_GAP_MS
    assert setup.chip.reads == 3
    assert setup.diagnostics.no_answers == 1
    assert setup.diagnostics.recovered_reads == 1
    assert "PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: no answer ([Errno 5] EIO)" in setup.logged


def test_a_sensor_that_never_answers_is_not_found_after_three_attempts_well_inside_the_time_a_read_may_take():
    setup = SensorOnFakeBus()
    setup.bus.devices.remove(setup.chip)
    elapsed_ms = elapsed_ms_of(lambda: expect_error(SensorNotFoundError, setup.build))
    assert (ATTEMPTS - 1) * ATTEMPT_GAP_MS <= elapsed_ms < LONGEST_READ_MS
    error = expect_error(SensorNotFoundError, setup.build)
    assert str(error) == (
        "PMSA003I not found on multiplexer channel 4: no good frame in 3 attempts; the last: no answer ([Errno 5] EIO)"
    )


def test_three_failed_attempts_and_their_gaps_stay_inside_the_time_a_read_may_take():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    setup.chip.queue_reads(Nack(), REAL_TORN_FRAMES[0], Nack())
    elapsed_ms = elapsed_ms_of(lambda: expect_error(SensorReadError, sensor.read))
    assert elapsed_ms < LONGEST_READ_MS
    assert setup.diagnostics.no_answers == 2
    assert setup.diagnostics.torn_frames == 1


def test_a_repeated_failure_is_logged_once_until_a_good_frame_comes():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    del setup.logged[:]
    setup.chip.queue_reads(Nack(), Nack(), Nack(), Nack(), Nack(), Nack())
    expect_error(SensorReadError, sensor.read)
    expect_error(SensorReadError, sensor.read)
    assert setup.logged == ["PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: no answer ([Errno 5] EIO)"]
    sensor.read()
    setup.chip.queue_reads(Nack())
    sensor.read()
    assert setup.logged[-2] == "PMSA003I on multiplexer channel 4: attempt 1 of 3 failed: no answer ([Errno 5] EIO)"
    assert setup.diagnostics.no_answers == 7


def test_a_timeout_is_not_read_again():
    setup = SensorOnFakeBus()
    sensor = setup.build()
    setup.chip.queue_reads(OSError(errno.ETIMEDOUT))
    reads_before = setup.chip.reads
    expect_error(SensorReadError, sensor.read)
    assert setup.chip.reads == reads_before + 1
    assert setup.diagnostics.no_answers == 0


def test_a_nack_that_leaves_sda_held_is_cleared_by_the_guard_and_the_next_attempt_reads_a_good_frame():
    # What the development Presto saw 4 times in 600 reads on 2026-12-15.
    lines = BusLines()
    setup = SensorOnFakeBus(lines=lines)
    sensor = setup.build()
    setup.chip.queue_reads(Nack(BoardStuckSending([0])))
    assert sensor.read().particles_over_0_3um_per_100ml == 29
    assert len(setup.bus_reports) == 1, setup.bus_reports
    report = setup.bus_reports[0]
    assert report.startswith("bus: clear after a failed operation: was SDA low, SCL high; 1 clock pulse; ")
    assert "now SDA high, SCL high: freed" in report
    assert report.endswith("PMSA003I reading a frame on multiplexer channel 4: failed: [Errno 5] EIO")
    assert lines.idle()


def test_a_sensor_that_takes_sda_as_its_channel_opens_still_gives_its_reading():
    # The soak tests of 2026-12-15 and 2026-12-16 lost five readings this way. The read-back of the mask that opened
    # channel 4 failed with EIO and left SDA held, so the row failed, rebuilt the wrapper 10 s later, and waited 30 s
    # for a sensor that had never stopped.
    lines = BusLines()
    fake_multiplexer = CollidingReadBackMultiplexer(
        lines, lambda: BoardStuckSending([0, 0]), 1 << PMSA003I_CHANNEL, collisions=0
    )
    setup = SensorOnFakeBus(lines=lines, multiplexer=fake_multiplexer)
    sensor = setup.build()
    fake_multiplexer.collisions = 1
    reads_before = setup.chip.reads
    assert sensor.read().particles_over_0_3um_per_100ml == 29
    assert setup.chip.reads == reads_before + 1
    # The sensor's frame was never in question, so the wrapper's own counts stay at 0.
    assert (setup.diagnostics.torn_frames, setup.diagnostics.no_answers) == (0, 0)
    assert len(setup.bus_reports) == 1, setup.bus_reports
    assert "was SDA low, SCL high; 2 clock pulses; now SDA high, SCL high: freed" in setup.bus_reports[0]
    assert lines.idle()


def test_a_bus_that_stays_stuck_is_not_read_again():
    lines = BusLines()
    setup = SensorOnFakeBus(lines=lines)
    sensor = setup.build()
    setup.chip.queue_reads(Nack(BoardHoldingData()))
    reads_before = setup.chip.reads
    error = expect_error(SensorReadError, sensor.read)
    # The NACKed read reached the sensor. The guard refused the next attempt before it touched the bus.
    assert setup.chip.reads == reads_before + 1
    assert "SDA low, SCL high" in str(error)


def test_the_summary_gives_the_latest_pm2_5_the_error_code_the_counts_and_the_slowest_read_since_the_last():
    setup = SensorOnFakeBus(FakePmsa003i(frame=SYNTHETIC_FRAME))
    diagnostics = setup.diagnostics
    assert diagnostics.take_summary() == (
        "no good frame yet, torn 0, no answer 0, recovered 0, no read since the last summary"
    )
    sensor = setup.build()
    setup.chip.queue_reads(REAL_TORN_FRAMES[0], Nack())
    sensor.read()
    # The fake takes the Presto's 6.31 ms for a 32-byte read at 50 kHz.
    assert diagnostics.take_summary() == (
        "PM2.5 260 ug/m3, error code 0x00, torn 1, no answer 1, recovered 1, slowest read 6310 us"
    )
    assert diagnostics.take_summary().endswith(", no read since the last summary")


def test_the_fake_read_times_were_measured_at_the_bus_speed_in_use():
    # The fake's read times come from the Presto at one bus speed. Change the speed, and measure them again.
    assert MEASURED_AT_BUS_FREQUENCY_HZ == BUS_FREQUENCY_HZ
