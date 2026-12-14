"""Tests for host/set_clock.py. Run on the computer with `just test-host`, never on the Presto.

The fake transport stands in for mpremote's SerialTransport. It models the DS3231 on a fake host clock. Each command
takes a fixed time to reach the device and as long again to come back, and `set_time()` takes effect when the command
arrives. The model's ticks behave as the real chip's did on 2026-12-14, described in FakeTransport.
"""

import ast
import math
import re
import unittest
from datetime import datetime, timezone

from mpremote.transport import TransportExecError
from set_clock import (
    AUTO_PORT,
    CLEANUP_CODE,
    SETUP_CODE,
    ClockError,
    TimedRead,
    choose_port,
    describe_device_error,
    next_target_second,
    rollover_offset,
    set_clock,
    set_time_command,
)

ONE_WAY_SECONDS = 0.006
# How close to one of the chip's own ticks a write must land for that tick to happen anyway. The real chip did it for a
# write landing on its tick, give or take the few milliseconds the host can measure.
COLLISION_SECONDS = 0.015
START_SECONDS = datetime(2026, 12, 14, 21, 1, 28, 400000, tzinfo=timezone.utc).timestamp()
SET_TIME_PATTERN = re.compile(r"^clock\.set_time\((\(.*\))\)$")


class FakeHostClock:
    """A host clock that moves 50 µs on every look, so a busy wait ends."""

    def __init__(self, seconds: float):
        self.seconds = seconds

    def __call__(self) -> float:
        self.seconds += 0.00005
        return self.seconds

    def advance(self, seconds: float):
        self.seconds += seconds


class FakePort:
    def __init__(self, device: str, vid: "int | None", pid: "int | None"):
        self.device = device
        self.vid = vid
        self.pid = pid


class FakeTransport:
    """The DS3231 behind mpremote, seen from the host.

    The chip ticks once a second, on the schedule set by `tick_origin_seconds`, and from that tick it shows
    `origin_value_seconds`. A write normally restarts the count, so the next tick comes one second after the write.
    A write that lands within COLLISION_SECONDS of one of the chip's own ticks leaves that tick on the old schedule,
    and the chip ends up a second ahead, as the real chip did.

    Before the first write, the chip ticks `phase_seconds` into each of the host's seconds. With `initially_set` it
    shows the host's time; without, it reports its oscillator stop flag. `restart_delay_seconds` makes a write restart
    the count that much late, so the chip ends up behind. `stops_after_set` makes it report the stop flag again.
    """

    def __init__(
        self,
        host_clock: FakeHostClock,
        phase_seconds: float = 0.37,
        initially_set: bool = False,
        restart_delay_seconds: float = 0.0,
        missing_clock: bool = False,
        stops_after_set: bool = False,
    ):
        self.host_clock = host_clock
        self.tick_origin_seconds = math.floor(host_clock.seconds) + phase_seconds
        self.origin_value_seconds = float(math.floor(host_clock.seconds))
        self.is_set = initially_set
        self.restart_delay_seconds = restart_delay_seconds
        self.missing_clock = missing_clock
        self.stops_after_set = stops_after_set
        self.calls: "list[str]" = []
        self.writes: "list[tuple[float, datetime]]" = []

    def _round_trip(self) -> float:
        """Move the host clock to the command's arrival on the device and return that moment."""
        self.host_clock.advance(ONE_WAY_SECONDS)
        arrived = self.host_clock.seconds
        self.host_clock.advance(ONE_WAY_SECONDS)
        return arrived

    def _write(self, value: datetime, arrived_seconds: float):
        nearest_tick = self.tick_origin_seconds + round(arrived_seconds - self.tick_origin_seconds)
        if abs(arrived_seconds - nearest_tick) < COLLISION_SECONDS:
            self.tick_origin_seconds = nearest_tick
            self.origin_value_seconds = value.timestamp() + 1
        else:
            self.tick_origin_seconds = arrived_seconds + self.restart_delay_seconds
            self.origin_value_seconds = value.timestamp()
        self.is_set = True
        self.writes.append((arrived_seconds, value))

    def _clock_reading(self, at_seconds: float) -> "tuple | None":
        if not self.is_set or (self.stops_after_set and self.writes):
            return None
        shown_seconds = self.origin_value_seconds + math.floor(at_seconds - self.tick_origin_seconds)
        reading = datetime.fromtimestamp(shown_seconds, tz=timezone.utc)
        return (*reading.timetuple()[:6], reading.weekday(), reading.timetuple().tm_yday)

    def enter_raw_repl(self, soft_reset: bool = True):
        self.calls.append(f"enter_raw_repl soft_reset={soft_reset}")

    def exit_raw_repl(self):
        self.calls.append("exit_raw_repl")

    def mount_local(self, path: str):
        self.calls.append(f"mount_local {path}")

    def umount_local(self):
        self.calls.append("umount_local")

    def exec(self, command: str) -> bytes:
        self.calls.append(f"exec {command}")
        arrived = self._round_trip()
        if command == SETUP_CODE and self.missing_clock:
            raise TransportExecError(1, "Traceback\nSensorNotFoundError: DS3231 not found on multiplexer channel 6\n")
        match = SET_TIME_PATTERN.match(command)
        if match:
            self._write(datetime(*ast.literal_eval(match.group(1)), tzinfo=timezone.utc), arrived)
        return b""

    def eval(self, expression: str):
        self.calls.append(f"eval {expression}")
        arrived = self._round_trip()
        if expression == "clock.read_time()":
            return self._clock_reading(arrived)
        if expression == "clock.temperature_celsius()":
            return 21.25
        raise AssertionError(f"unexpected expression {expression}")


class ChoosePortTest(unittest.TestCase):
    def test_auto_takes_the_first_usb_port(self):
        ports = [FakePort("/dev/cu.Bluetooth", None, None), FakePort("/dev/cu.usbmodem1101", 0x2E8A, 0x0005)]
        self.assertEqual(choose_port(AUTO_PORT, ports), "/dev/cu.usbmodem1101")

    def test_a_named_port_is_used_as_given(self):
        self.assertEqual(choose_port("/dev/cu.usbmodem2201", []), "/dev/cu.usbmodem2201")

    def test_auto_without_a_usb_port_raises(self):
        with self.assertRaisesRegex(ClockError, "no USB serial device"):
            choose_port(AUTO_PORT, [FakePort("/dev/cu.Bluetooth", None, None)])


class TargetSecondTest(unittest.TestCase):
    def test_the_target_is_a_whole_second_at_least_the_margin_away(self):
        target = next_target_second(START_SECONDS, 1.0)
        self.assertEqual(target, datetime(2026, 12, 14, 21, 1, 30, tzinfo=timezone.utc))

    def test_a_whole_second_inside_the_margin_is_skipped(self):
        target = next_target_second(START_SECONDS + 0.7, 1.0)
        self.assertEqual(target, datetime(2026, 12, 14, 21, 1, 31, tzinfo=timezone.utc))


class SetTimeCommandTest(unittest.TestCase):
    def test_the_command_passes_the_six_fields_set_time_takes(self):
        target = datetime(2026, 12, 14, 21, 1, 32, tzinfo=timezone.utc)
        self.assertEqual(set_time_command(target), "clock.set_time((2026, 12, 14, 21, 1, 32))")

    def test_a_time_that_is_not_utc_is_refused(self):
        with self.assertRaises(ValueError):
            set_time_command(datetime(2026, 12, 14, 21, 1, 32))


class RolloverOffsetTest(unittest.TestCase):
    def test_no_rollover_between_two_reads_gives_none(self):
        previous = TimedRead(10.0, (2026, 12, 14, 21, 1, 32, 0, 348), 10.013)
        current = TimedRead(10.013, (2026, 12, 14, 21, 1, 32, 0, 348), 10.026)
        self.assertIsNone(rollover_offset(previous, current))

    def test_a_rollover_bounds_the_offset_by_the_two_reads(self):
        second = datetime(2026, 12, 14, 21, 1, 33, tzinfo=timezone.utc).timestamp()
        previous = TimedRead(second - 0.010, (2026, 12, 14, 21, 1, 32, 0, 348), second + 0.003)
        current = TimedRead(second + 0.003, (2026, 12, 14, 21, 1, 33, 0, 348), second + 0.016)
        bounds = rollover_offset(previous, current)
        assert bounds is not None
        earliest, latest = bounds
        self.assertAlmostEqual(earliest, -0.010, places=6)
        self.assertAlmostEqual(latest, 0.016, places=6)

    def test_a_clock_that_stopped_gives_none(self):
        previous = TimedRead(10.0, None, 10.013)
        current = TimedRead(10.013, (2026, 12, 14, 21, 1, 33, 0, 348), 10.026)
        self.assertIsNone(rollover_offset(previous, current))


class DescribeDeviceErrorTest(unittest.TestCase):
    def test_the_last_line_of_the_device_traceback_is_kept(self):
        error = TransportExecError(1, "Traceback (most recent call last):\n  File ...\nOSError: [Errno 5] EIO\n")
        self.assertEqual(describe_device_error(error), "OSError: [Errno 5] EIO")


class SetClockTest(unittest.TestCase):
    def setUp(self):
        self.host_clock = FakeHostClock(START_SECONDS)
        self.messages: "list[str]" = []

    def run_set_clock(self, transport: FakeTransport):
        return set_clock(transport, "/repository/src", now=self.host_clock, report=self.messages.append)

    def assert_on_time(self, bounds: "tuple[float, float]"):
        earliest, latest = bounds
        self.assertLessEqual(earliest, 0.002)
        self.assertGreaterEqual(latest, -0.002)
        self.assertLess(latest - earliest, 0.05)

    def test_the_new_time_reaches_the_chip_at_the_start_of_its_second(self):
        transport = FakeTransport(self.host_clock)
        self.run_set_clock(transport)
        arrived_seconds, value = transport.writes[-1]
        self.assertEqual(value.microsecond, 0)
        self.assertLess(abs(arrived_seconds - value.timestamp()), 0.002)

    def test_the_first_write_lands_half_a_second_into_its_second(self):
        transport = FakeTransport(self.host_clock)
        self.run_set_clock(transport)
        self.assertEqual(len(transport.writes), 2)
        arrived_seconds, value = transport.writes[0]
        self.assertLess(abs(arrived_seconds - value.timestamp() - 0.5), 0.01)

    def test_the_measured_offset_brackets_zero_for_a_clock_set_on_time(self):
        self.assert_on_time(self.run_set_clock(FakeTransport(self.host_clock)))

    def test_a_clock_already_in_step_with_this_computer_lands_on_the_right_second(self):
        # The chip's own tick falls where the final write lands, so without the first write it would end up a second
        # ahead, as the real chip did on 2026-12-14.
        transport = FakeTransport(self.host_clock, phase_seconds=0.0, initially_set=True)
        self.assert_on_time(self.run_set_clock(transport))

    def test_a_clock_ticking_on_the_half_second_lands_on_the_right_second(self):
        # Here the first write collides with the chip's tick instead, which leaves the tick on the half second.
        transport = FakeTransport(self.host_clock, phase_seconds=0.5 + ONE_WAY_SECONDS, initially_set=True)
        self.assert_on_time(self.run_set_clock(transport))

    def test_each_tick_narrows_the_bounds(self):
        # One read either side of a tick spans two round trips. The reads fall at a different point in each second,
        # so the bounds from several ticks overlap in a narrower window than any one of them.
        earliest, latest = self.run_set_clock(FakeTransport(self.host_clock))
        self.assertLess(latest - earliest, 4 * ONE_WAY_SECONDS)

    def test_a_clock_whose_oscillator_stops_again_raises(self):
        with self.assertRaisesRegex(ClockError, "oscillator stop flag"):
            self.run_set_clock(FakeTransport(self.host_clock, stops_after_set=True))

    def test_a_clock_that_ends_up_far_off_raises(self):
        with self.assertRaisesRegex(ClockError, "ms from this computer"):
            self.run_set_clock(FakeTransport(self.host_clock, restart_delay_seconds=0.4))

    def test_the_session_runs_in_order_and_cleans_up(self):
        transport = FakeTransport(self.host_clock)
        self.run_set_clock(transport)
        self.assertEqual(
            transport.calls[:3], ["enter_raw_repl soft_reset=True", "mount_local /repository/src", f"exec {SETUP_CODE}"]
        )
        self.assertEqual(transport.calls[-3:], [f"exec {CLEANUP_CODE}", "umount_local", "exit_raw_repl"])

    def test_a_missing_clock_still_closes_the_channels_and_unmounts(self):
        transport = FakeTransport(self.host_clock, missing_clock=True)
        with self.assertRaises(TransportExecError):
            self.run_set_clock(transport)
        self.assertEqual(transport.calls[-3:], [f"exec {CLEANUP_CODE}", "umount_local", "exit_raw_repl"])
        self.assertEqual(transport.writes, [])

    def test_the_report_names_the_old_and_new_times(self):
        transport = FakeTransport(self.host_clock)
        self.run_set_clock(transport)
        self.assertIn("DS3231 before: not set", self.messages[0])
        final_value = transport.writes[-1][1].isoformat()
        self.assertTrue(any(f"set to {final_value}" in message for message in self.messages))


if __name__ == "__main__":
    unittest.main()
