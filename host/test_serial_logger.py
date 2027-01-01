"""Tests for host/serial_logger.py. Run on the computer with `just test-host`, never on the Presto.

FakeSerialPort stands in for pyserial's Serial. It returns scripted chunks from `read()`, then empty reads, as a real
port does when its timeout passes, and it raises any exception in its script, as a real port does when the Presto
disconnects.

LastLineTest and PortLockTest open a pseudo-terminal, a serial device that the operating system makes in software, with
pyserial, and the second with mpremote's own serial transport as well. They check the real reads and the real lock
without the Presto.
"""

import os
import tempfile
import threading
import unittest
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from unittest import mock

import serial
from mpremote.transport import TransportError
from mpremote.transport_serial import SerialTransport
from presto_port import AUTO_PORT, BAUD_RATE, PortNotFoundError, UnclearPrestoError
from serial_logger import (
    UNFINISHED_LINE_MARK,
    LineAssembler,
    PrestoPortOpener,
    create_log,
    log_file_name,
    main,
    open_presto_port,
    run_logger,
    stamp_line,
)
from test_presto_port import BENCH, MOG, NAMES, FakePort


class FakeSerialPort:
    def __init__(self, name: str, script: "list[bytes | BaseException]"):
        self.port = name
        self.script = list(script)
        self.closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.script[0]) if self.script and isinstance(self.script[0], bytes) else 0

    def read(self, size: int) -> bytes:
        if not self.script:
            return b""
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        assert len(step) <= size
        return step

    def close(self) -> None:
        self.closed = True


class ScriptedOpener:
    """Opens the next port in its script, or raises the next exception in it."""

    def __init__(self, script: "list[FakeSerialPort | BaseException]"):
        self.script = list(script)
        self.opened: "list[FakeSerialPort]" = []

    def __call__(self) -> FakeSerialPort:
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        self.opened.append(step)
        return step


def stop_after(call_count: int) -> "Callable[[], bool]":
    """A keep_going() that says yes `call_count` times, then no."""
    remaining = [call_count]

    def keep_going() -> bool:
        remaining[0] -= 1
        return remaining[0] >= 0

    return keep_going


class LineAssemblerTest(unittest.TestCase):
    def test_whole_lines_come_out_without_their_line_endings(self):
        assembler = LineAssembler()
        self.assertEqual(assembler.feed(b"first\r\nsecond\n"), ["first", "second"])

    def test_a_line_split_across_chunks_comes_out_once_it_ends(self):
        assembler = LineAssembler()
        self.assertEqual(assembler.feed(b"Miasma: boot 4 cou"), [])
        self.assertEqual(assembler.feed(b"nted in /RESTARTS.txt\r"), [])
        self.assertEqual(assembler.feed(b"\nnext"), ["Miasma: boot 4 counted in /RESTARTS.txt"])
        self.assertEqual(assembler.flush(), "next")
        self.assertIsNone(assembler.flush())

    def test_an_empty_line_is_kept(self):
        self.assertEqual(LineAssembler().feed(b"\r\n"), [""])

    def test_bytes_that_are_not_utf_8_are_replaced_instead_of_raising(self):
        self.assertEqual(LineAssembler().feed(b"bad \xff byte\n"), ["bad \ufffd byte"])

    def test_the_late_ending_of_a_line_already_flushed_adds_no_empty_line(self):
        assembler = LineAssembler()
        self.assertEqual(assembler.feed(b"bus: no-timeout call: BME690 reading"), [])
        self.assertEqual(assembler.flush(), "bus: no-timeout call: BME690 reading")
        self.assertEqual(assembler.feed(b"\r\nthe next line\r\n"), ["the next line"])

    def test_a_late_ending_that_arrives_in_two_chunks_is_dropped_whole(self):
        assembler = LineAssembler()
        assembler.feed(b"cut short")
        assembler.flush()
        self.assertEqual(assembler.feed(b"\r"), [])
        self.assertEqual(assembler.feed(b"\nthe next line\n"), ["the next line"])

    def test_text_that_follows_a_flushed_line_starts_a_line_of_its_own(self):
        assembler = LineAssembler()
        assembler.feed(b"cut sh")
        assembler.flush()
        self.assertEqual(assembler.feed(b"ort\r\n\r\nafter an empty line\r\n"), ["ort", "", "after an empty line"])

    def test_nothing_is_dropped_without_a_flush(self):
        assembler = LineAssembler()
        self.assertIsNone(assembler.flush())
        self.assertEqual(assembler.feed(b"\r\nfirst\r\n"), ["", "first"])


class NamingTest(unittest.TestCase):
    def test_the_log_file_is_named_by_its_start_time(self):
        self.assertEqual(log_file_name(datetime(2026, 12, 15, 0, 23, 48)), "20261215T002348.log")

    def test_each_line_starts_with_the_date_and_time(self):
        line = stamp_line(datetime(2026, 12, 15, 0, 23, 48, 512000), "Miasma: sensor check: 9 of 10 modules OK")
        self.assertEqual(line, "2026-12-15 00:23:48.512 Miasma: sensor check: 9 of 10 modules OK")


class RunLoggerTest(unittest.TestCase):
    def setUp(self):
        self.lines: "list[str]" = []
        self.waits: "list[float]" = []

    def run_logger_with(self, opener: ScriptedOpener, keep_going: "Callable[[], bool]"):
        run_logger(opener, self.lines.append, keep_going, self.waits.append)

    def test_it_logs_each_line_from_an_open_port_and_closes_the_port_when_told_to_stop(self):
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"Miasma: live readout: AS3935: reading\r\n"])
        self.run_logger_with(ScriptedOpener([port]), stop_after(3))
        self.assertEqual(self.lines, ["PORT OPEN /dev/cu.usbmodem1101", "Miasma: live readout: AS3935: reading"])
        self.assertTrue(port.closed)

    def test_a_reboot_shows_as_port_lost_then_port_open_then_the_boot(self):
        before = FakeSerialPort(
            "/dev/cu.usbmodem1101", [b"last line before\r\npartial", OSError(6, "Device not configured")]
        )
        after = FakeSerialPort("/dev/cu.usbmodem1101", [b"Miasma: boot 5 counted in /RESTARTS.txt\r\n"])
        missing = OSError(2, "No such file or directory")
        opener = ScriptedOpener([before, missing, missing, after])
        self.run_logger_with(opener, stop_after(8))
        self.assertEqual(
            self.lines,
            [
                "PORT OPEN /dev/cu.usbmodem1101",
                "last line before",
                "partial",
                "PORT LOST: OSError: [Errno 6] Device not configured",
                "PORT OPEN /dev/cu.usbmodem1101",
                "Miasma: boot 5 counted in /RESTARTS.txt",
            ],
        )
        self.assertTrue(before.closed)
        self.assertTrue(after.closed)
        self.assertEqual(len(self.waits), 3)

    def test_a_port_missing_at_the_start_is_reported_once_while_it_waits(self):
        missing = OSError(2, "No such file or directory")
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"hello\n"])
        self.run_logger_with(ScriptedOpener([missing, missing, missing, port]), stop_after(6))
        self.assertEqual(
            self.lines,
            [
                "WAITING for the Presto: FileNotFoundError: [Errno 2] No such file or directory",
                "PORT OPEN /dev/cu.usbmodem1101",
                "hello",
            ],
        )

    def test_a_line_the_presto_stops_in_the_middle_of_is_logged_once_after_a_read_with_no_bytes(self):
        # A Presto that hangs straight after it prints can send a line's text and never its ending. Without this the
        # text would wait, out of the log, until the port went away.
        port = FakeSerialPort(
            "/dev/cu.usbmodem1101", [b"Miasma [  7.134] sensor check: 9 of 10\r\nMiasma [  7.150] bus: no-timeout ca"]
        )
        self.run_logger_with(ScriptedOpener([port]), stop_after(5))
        self.assertEqual(
            self.lines,
            [
                "PORT OPEN /dev/cu.usbmodem1101",
                "Miasma [  7.134] sensor check: 9 of 10",
                "Miasma [  7.150] bus: no-timeout ca" + UNFINISHED_LINE_MARK,
            ],
        )

    def test_a_line_split_across_two_reads_is_logged_whole_and_unmarked(self):
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"half a li", b"ne\r\n"])
        self.run_logger_with(ScriptedOpener([port]), stop_after(4))
        self.assertEqual(self.lines, ["PORT OPEN /dev/cu.usbmodem1101", "half a line"])

    def test_the_ending_of_a_stalled_line_that_arrives_later_adds_no_empty_line(self):
        port = FakeSerialPort(
            "/dev/cu.usbmodem1101", [b"live readout: BME690: reading", b"", b"\r\nlive readout: DS3231: reading\r\n"]
        )
        self.run_logger_with(ScriptedOpener([port]), stop_after(5))
        self.assertEqual(
            self.lines,
            [
                "PORT OPEN /dev/cu.usbmodem1101",
                "live readout: BME690: reading" + UNFINISHED_LINE_MARK,
                "live readout: DS3231: reading",
            ],
        )

    def test_ctrl_c_closes_the_port_and_keeps_the_partial_line(self):
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"half a li", KeyboardInterrupt()])
        with self.assertRaises(KeyboardInterrupt):
            self.run_logger_with(ScriptedOpener([port]), stop_after(5))
        self.assertTrue(port.closed)
        self.assertEqual(self.lines, ["PORT OPEN /dev/cu.usbmodem1101", "half a li"])


@contextmanager
def pseudo_terminal() -> "Iterator[str]":
    """Yield the device name of a new pseudo-terminal, and close both of its ends afterwards."""
    controller, device = os.openpty()
    try:
        yield os.ttyname(device)
    finally:
        os.close(device)
        os.close(controller)


@unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal, which only POSIX systems have")
class LastLineTest(unittest.TestCase):
    def test_a_line_just_before_the_port_goes_is_kept(self):
        """pyserial drops what a read has gathered when the port goes in the middle of it. The port goes as soon as the
        line is in the log here, and a read that waits for more would take three times as long as this is ready to."""
        controller, device = os.openpty()
        port = serial.Serial(os.ttyname(device), BAUD_RATE, timeout=30)
        os.close(device)
        logged = threading.Event()
        lines: "list[str]" = []

        def write_line(line: str):
            lines.append(line)
            if "restarting" in line:
                logged.set()

        def restart_the_presto():
            os.write(controller, b"Miasma [  55.193] update: restarting to install release 7\r\n")
            logged.wait(10)
            os.close(controller)

        presto = threading.Thread(target=restart_the_presto)
        presto.start()
        run_logger(
            lambda: port, write_line, lambda: not any("PORT LOST" in line for line in lines), lambda seconds: None
        )
        presto.join()
        self.assertEqual(lines[1], "Miasma [  55.193] update: restarting to install release 7")
        self.assertIn("PORT LOST", lines[2])


@unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal, which only POSIX systems have")
class PortLockTest(unittest.TestCase):
    def test_mpremote_cannot_open_the_port_while_the_logger_holds_it(self):
        with pseudo_terminal() as device_name:
            port = open_presto_port(device_name, NAMES)
            try:
                with self.assertRaisesRegex(TransportError, "failed to access"):
                    SerialTransport(device_name, baudrate=BAUD_RATE)
            finally:
                port.close()

    def test_the_port_is_free_again_once_the_logger_closes_it(self):
        with pseudo_terminal() as device_name:
            open_presto_port(device_name, NAMES).close()
            serial.Serial(device_name, BAUD_RATE, exclusive=True).close()

    def test_the_logger_cannot_open_a_port_that_mpremote_holds_and_raises_oserror_so_it_waits(self):
        with pseudo_terminal() as device_name:
            held_as_mpremote_holds_it = serial.Serial(device_name, BAUD_RATE, exclusive=True)
            try:
                with self.assertRaisesRegex(OSError, "Could not exclusively lock port"):
                    open_presto_port(device_name, NAMES)
            finally:
                held_as_mpremote_holds_it.close()


def real_lock_error() -> OSError:
    """Return the error that open_presto_port() raises for a port that another program holds, from a real
    pseudo-terminal locked as mpremote locks it."""
    with pseudo_terminal() as device_name:
        holder = serial.Serial(device_name, BAUD_RATE, exclusive=True)
        try:
            open_presto_port(device_name, NAMES)
        except OSError as error:
            return error
        finally:
            holder.close()
    raise AssertionError("the held pseudo-terminal opened")


@unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal, which only POSIX systems have")
class HeldPortTest(unittest.TestCase):
    def setUp(self):
        self.lines: "list[str]" = []
        self.held = real_lock_error()
        self.held_line = f"PORT HELD by another program: {type(self.held).__name__}: {self.held}"

    def run_logger_with(self, opener: ScriptedOpener, keep_going: "Callable[[], bool]"):
        run_logger(opener, self.lines.append, keep_going, lambda seconds: None)

    def test_a_port_that_another_program_holds_after_a_reboot_is_reported_once(self):
        before = FakeSerialPort("/dev/cu.usbmodem1101", [OSError(6, "Device not configured")])
        after = FakeSerialPort("/dev/cu.usbmodem1101", [b"boot\n"])
        missing = OSError(2, "No such file or directory")
        self.run_logger_with(ScriptedOpener([before, missing, self.held, self.held, after]), stop_after(7))
        self.assertEqual(
            self.lines,
            [
                "PORT OPEN /dev/cu.usbmodem1101",
                "PORT LOST: OSError: [Errno 6] Device not configured",
                self.held_line,
                "PORT OPEN /dev/cu.usbmodem1101",
                "boot",
            ],
        )

    def test_a_port_held_at_the_start_is_reported_as_held_not_as_missing(self):
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"hello\n"])
        self.run_logger_with(ScriptedOpener([self.held, self.held, port]), stop_after(5))
        self.assertEqual(self.lines, [self.held_line, "PORT OPEN /dev/cu.usbmodem1101", "hello"])

    def test_a_port_held_again_after_it_went_away_is_reported_again(self):
        missing = OSError(2, "No such file or directory")
        port = FakeSerialPort("/dev/cu.usbmodem1101", [b"hello\n"])
        self.run_logger_with(ScriptedOpener([self.held, missing, self.held, port]), stop_after(6))
        self.assertEqual(
            self.lines,
            [
                self.held_line,
                "WAITING for the Presto: FileNotFoundError: [Errno 2] No such file or directory",
                self.held_line,
                "PORT OPEN /dev/cu.usbmodem1101",
                "hello",
            ],
        )


class PrestoPortOpenerTest(unittest.TestCase):
    """Two Prestos can come and go on this computer's ports while the logger runs."""

    def setUp(self):
        self.lines: "list[str]" = []
        self.ports: "list[FakePort]" = []
        for target, stand_in in (
            ("serial_logger.list_ports", lambda: self.ports),
            ("serial_logger.local_names", lambda: NAMES),
            ("serial_logger.serial.Serial", lambda device, *settings, **more: FakeSerialPort(device, [])),
        ):
            patch = mock.patch(target, stand_in)
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_log_stays_with_the_presto_that_it_began_with(self):
        """The Presto's port goes at every restart, and another Presto may be the only one there then."""
        opener = PrestoPortOpener(AUTO_PORT, NAMES, self.lines.append)
        self.ports = [BENCH]
        self.assertEqual(opener().port, BENCH.device)
        self.ports = [MOG]
        with self.assertRaisesRegex(PortNotFoundError, "no Presto bench"):
            opener()
        self.ports = [MOG, FakePort("/dev/cu.usbmodem3301", serial_number=BENCH.serial_number)]
        self.assertEqual(opener().port, "/dev/cu.usbmodem3301")

    def test_the_log_says_once_whose_it_is(self):
        opener = PrestoPortOpener(AUTO_PORT, NAMES, self.lines.append)
        self.ports = [BENCH]
        opener()
        opener()
        self.assertEqual(self.lines, ["PRESTO 0abb01"])

    def test_a_named_port_is_opened_again_by_its_name(self):
        opener = PrestoPortOpener("/dev/cu.usbmodem9999", NAMES, self.lines.append)
        self.assertEqual(opener().port, "/dev/cu.usbmodem9999")
        self.assertEqual(opener().port, "/dev/cu.usbmodem9999")
        self.assertEqual(self.lines, [])

    def test_a_presto_is_logged_by_its_name(self):
        self.ports = [BENCH, MOG]
        self.assertEqual(PrestoPortOpener("mog", NAMES, self.lines.append)().port, MOG.device)
        self.assertEqual(self.lines, ["PRESTO 0abb02"])

    def test_what_waiting_would_never_settle_stops_the_logger(self):
        for requested, ports in ((AUTO_PORT, [BENCH, MOG]), ("mgo", [BENCH, MOG]), ("mgo", [])):
            self.ports = ports
            opener = PrestoPortOpener(requested, NAMES, self.lines.append)
            with self.subTest(requested, ports=ports), self.assertRaises(UnclearPrestoError):
                run_logger(opener, self.lines.append, lambda: True, self.fail_to_stop)

    def fail_to_stop(self, seconds: float) -> None:
        self.fail("the logger went on waiting")

    def test_main_says_why_it_stopped(self):
        self.ports = [BENCH, MOG]
        with tempfile.TemporaryDirectory() as log_directory:
            self.assertEqual(main(["--log-directory", log_directory], echo=self.lines.append), 1)
        self.assertIn("`just repl bench`", self.lines[-1])


class MainTest(unittest.TestCase):
    def test_main_writes_a_timestamped_log_named_by_its_start_time(self):
        echoed: "list[str]" = []
        with tempfile.TemporaryDirectory() as log_directory:
            arguments = ["--port", "/dev/no-such-presto", "--log-directory", log_directory, "--hours", "0"]
            status = main(arguments, echo=echoed.append)
            self.assertEqual(status, 0)
            log_names = os.listdir(log_directory)
            self.assertEqual(len(log_names), 1)
            self.assertRegex(log_names[0], r"^\d{8}T\d{6}\.log$")
            with open(os.path.join(log_directory, log_names[0]), encoding="utf-8") as log_file:
                logged = log_file.read().splitlines()
        self.assertEqual(len(logged), 2)
        self.assertRegex(logged[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} logger started on /dev/no-such-presto")
        self.assertRegex(logged[1], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} logger stopped after 0 h$")
        self.assertEqual(echoed, logged)

    def test_two_loggers_that_start_in_one_second_write_a_file_each(self):
        """One for each of two Prestos, for example: after the first line, nothing in a log says whose it is."""
        started = datetime(2027, 1, 1, 12, 30, 5)
        with tempfile.TemporaryDirectory() as log_directory:
            logs = [create_log(log_directory, started) for _ in range(3)]
            for number, log_file in enumerate(logs):
                with log_file:
                    log_file.write(f"logger {number}")
            self.assertEqual(
                {name: Path(log_directory, name).read_text(encoding="utf-8") for name in os.listdir(log_directory)},
                {
                    "20270101T123005.log": "logger 0",
                    "20270101T123005-2.log": "logger 1",
                    "20270101T123005-3.log": "logger 2",
                },
            )

    def test_a_log_directory_that_does_not_exist_yet_is_created(self):
        with tempfile.TemporaryDirectory() as parent_directory:
            log_directory = os.path.join(parent_directory, "logs")
            main(
                ["--port", "/dev/no-such-presto", "--log-directory", log_directory, "--hours", "0"],
                echo=lambda line: None,
            )
            self.assertEqual(len(os.listdir(log_directory)), 1)


if __name__ == "__main__":
    unittest.main()
