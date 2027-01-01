"""Tests for host/presto_port.py. Run on the computer with `just test-host`, never on the Presto."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from presto_port import (
    AUTO_PORT,
    BAUD_RATE,
    NamesError,
    PortNotFoundError,
    UnclearPrestoError,
    choose_port,
    identifier_at,
    main,
)

MICROPYTHON = (0x2E8A, 0x0005)
NAMES = {"0abb01": "bench", "0abb02": "mog"}


class FakePort:
    def __init__(
        self, device: str, usb_id: "tuple[int, int] | tuple[None, None]" = MICROPYTHON, serial_number: "str | None" = ""
    ):
        self.device = device
        self.vid, self.pid = usb_id
        self.serial_number = serial_number


BLUETOOTH = FakePort("/dev/cu.Bluetooth", (None, None), None)
BENCH = FakePort("/dev/cu.usbmodem1101", serial_number="4f1c2a7be90abb01")
MOG = FakePort("/dev/cu.usbmodem2201", serial_number="4F1C2A7BE90ABB02")
OTHER_BOARD = FakePort("/dev/cu.usbmodem0001", (0x303A, 0x1001), "AA:BB:CC")


class ChoosePortTest(unittest.TestCase):
    def test_a_name_finds_its_presto_whichever_port_it_is_on(self):
        self.assertEqual(choose_port("mog", [BLUETOOTH, BENCH, MOG], NAMES), MOG.device)
        self.assertEqual(choose_port("bench", [MOG, BENCH], NAMES), BENCH.device)

    def test_a_name_that_no_presto_has_is_refused_even_with_one_plugged_in(self):
        """A slip of the finger must not send a deploy to the Presto that happens to be there."""
        for requested in ("mgo", "Mog", "", "/sd", "--hours"):
            with self.subTest(requested), self.assertRaises(UnclearPrestoError) as caught:
                choose_port(requested, [BENCH], NAMES)
            self.assertRegex(str(caught.exception), f"no Presto {requested}[.] .*: bench, mog[.]")

    def test_a_named_presto_that_is_not_plugged_in_raises_and_never_takes_another(self):
        with self.assertRaisesRegex(PortNotFoundError, r"no Presto mog \(0abb02\) found") as caught:
            choose_port("mog", [BLUETOOTH, BENCH], NAMES)
        # The logger waits for this one to come back, and not for one that nothing can name.
        self.assertNotIsInstance(caught.exception, UnclearPrestoError)

    def test_auto_takes_the_only_presto(self):
        self.assertEqual(choose_port(AUTO_PORT, [BLUETOOTH, BENCH], NAMES), BENCH.device)

    def test_auto_refuses_to_guess_between_two_prestos_and_says_how_to_choose(self):
        with self.assertRaises(UnclearPrestoError) as caught:
            choose_port(AUTO_PORT, [BLUETOOTH, BENCH, MOG], NAMES)
        message = str(caught.exception)
        for words in (
            "bench (0abb01) on /dev/cu.usbmodem1101",
            "mog (0abb02) on /dev/cu.usbmodem2201",
            "`just repl bench`",
        ):
            self.assertIn(words, message)

    def test_a_presto_without_a_name_is_chosen_by_its_identifier(self):
        with self.assertRaises(UnclearPrestoError) as caught:
            choose_port(AUTO_PORT, [BENCH, MOG], {"0abb02": "mog"})
        message = str(caught.exception)
        self.assertIn("0abb01 on /dev/cu.usbmodem1101, mog (0abb02) on", message)
        self.assertIn("`just repl 0abb01`", message)

    def test_a_name_with_spaces_is_quoted_in_the_example(self):
        with self.assertRaises(UnclearPrestoError) as caught:
            choose_port(AUTO_PORT, [BENCH, MOG], {"0abb01": "a third one"})
        self.assertIn("`just repl 'a third one'`", str(caught.exception))

    def test_a_presto_without_a_unique_id_is_chosen_by_its_port(self):
        nameless = FakePort("/dev/cu.usbmodem0001", serial_number=None)
        with self.assertRaises(UnclearPrestoError) as caught:
            choose_port(AUTO_PORT, [nameless, BENCH], NAMES)
        message = str(caught.exception)
        self.assertIn(f"`just repl {nameless.device}`", message)
        self.assertIn("bench (0abb01) on /dev/cu.usbmodem1101", message)
        self.assertNotIn("None", message)

    def test_auto_passes_over_another_kind_of_board_beside_a_presto(self):
        self.assertEqual(choose_port(AUTO_PORT, [OTHER_BOARD, BENCH], NAMES), BENCH.device)

    def test_an_identifier_finds_its_presto_named_or_not(self):
        for requested in ("0abb02", "0ABB02"):
            for names in (NAMES, {}):
                with self.subTest(requested, names=names):
                    self.assertEqual(choose_port(requested, [BLUETOOTH, BENCH, MOG], names), MOG.device)

    def test_an_identifier_that_is_not_plugged_in_raises_and_never_takes_another_presto(self):
        with self.assertRaisesRegex(PortNotFoundError, "no Presto ffee99"):
            choose_port("ffee99", [BLUETOOTH, BENCH], NAMES)

    def test_a_named_port_is_used_as_given(self):
        self.assertEqual(choose_port("/dev/cu.usbmodem2201", [], NAMES), "/dev/cu.usbmodem2201")

    def test_auto_without_a_presto_raises_and_never_takes_another_kind_of_board(self):
        for ports in ([], [BLUETOOTH], [BLUETOOTH, OTHER_BOARD]):
            with self.subTest(ports), self.assertRaisesRegex(PortNotFoundError, "no Presto found"):
                choose_port(AUTO_PORT, ports, NAMES)


class IdentifierAtTest(unittest.TestCase):
    def test_the_serial_number_gives_the_identifier(self):
        self.assertEqual(identifier_at(BENCH.device, [BLUETOOTH, BENCH, MOG]), "0abb01")
        self.assertEqual(identifier_at(MOG.device, [BLUETOOTH, BENCH, MOG]), "0abb02")

    def test_a_port_without_a_serial_number_or_out_of_the_list_gives_none(self):
        self.assertIsNone(identifier_at(BLUETOOTH.device, [BLUETOOTH, BENCH]))
        self.assertIsNone(identifier_at("/dev/cu.usbmodem9999", [BLUETOOTH, BENCH]))

    def test_a_serial_number_that_is_no_unique_id_gives_none(self):
        for serial_number in ("AA:BB:CC", "1101", "a board 0abb0g"):
            with self.subTest(serial_number):
                board = FakePort("/dev/cu.usbmodem0001", serial_number=serial_number)
                self.assertIsNone(identifier_at(board.device, [board]))

    def test_another_name_for_the_port_gives_the_same_identifier(self):
        """Linux has one in /dev/serial/by-id/ for each port."""
        with tempfile.TemporaryDirectory() as folder:
            port, link = Path(folder, "ttyACM0"), Path(folder, "usb-MicroPython")
            port.touch()
            link.symlink_to(port)
            presto = FakePort(str(port), serial_number=BENCH.serial_number)
            self.assertEqual(identifier_at(str(link), [BLUETOOTH, presto]), "0abb01")


class MainTest(unittest.TestCase):
    """What the justfile runs."""

    def run_main(
        self, *arguments: str, ports: "list[FakePort]", names: "dict[str, str] | NamesError" = NAMES
    ) -> "tuple[int, str, str]":
        """Run it with these ports on the computer, and these names in the config file, or this trouble with it."""
        output, errors = io.StringIO(), io.StringIO()
        with (
            mock.patch("presto_port.list_ports", return_value=ports),
            mock.patch("presto_port.read_names", side_effect=[names]),
            mock.patch("presto_port.os.execv") as self.execv,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            status = main(arguments)
        return status, output.getvalue(), errors.getvalue()

    def test_mpremote_runs_on_the_presto_that_was_found(self):
        self.run_main("mog", "mpremote", "fs", "ls", ":/", ports=[BENCH, MOG])
        self.execv.assert_called_once_with(
            sys.executable, [sys.executable, "-m", "mpremote", "connect", MOG.device, "fs", "ls", ":/"]
        )

    def test_mpremote_never_runs_while_two_prestos_could_be_meant(self):
        status, _, errors = self.run_main(AUTO_PORT, "mpremote", "reset", ports=[BENCH, MOG])
        self.assertEqual(status, 1)
        self.assertIn("more than one Presto", errors)
        self.execv.assert_not_called()

    def test_mpremote_never_runs_for_a_name_that_no_presto_has(self):
        status, _, errors = self.run_main("mgo", "mpremote", "reset", ports=[BENCH])
        self.assertEqual(status, 1)
        self.assertIn("bench, mog", errors)
        self.execv.assert_not_called()

    def test_without_a_config_file_only_the_names_are_lost(self):
        trouble = NamesError("there is no config/config.json")
        for requested, expected in (("0abb02", (0, "0abb02\n")), ("mog", (1, ""))):
            with self.subTest(requested):
                status, output, errors = self.run_main(requested, "identify", ports=[BENCH, MOG], names=trouble)
                self.assertEqual((status, output), expected)
                self.assertIn("there is no config/config.json", errors)

    def test_identify_prints_the_identifier(self):
        for requested in (AUTO_PORT, "bench"):
            with self.subTest(requested):
                self.assertEqual(self.run_main(requested, "identify", ports=[BLUETOOTH, BENCH]), (0, "0abb01\n", ""))

    def test_list_prints_the_name_identifier_and_port_of_every_presto(self):
        """It asks nobody to choose, unlike the jobs that talk to one Presto."""
        cases = (
            ([BLUETOOTH, BENCH], "bench (0abb01) on /dev/cu.usbmodem1101\n"),
            (
                [OTHER_BOARD, BENCH, MOG],
                "bench (0abb01) on /dev/cu.usbmodem1101\nmog (0abb02) on /dev/cu.usbmodem2201\n",
            ),
        )
        for ports, expected in cases:
            with self.subTest(expected):
                self.assertEqual(self.run_main("list", ports=ports), (0, expected, ""))
        self.execv.assert_not_called()

    def test_list_fails_without_a_presto(self):
        status, output, errors = self.run_main("list", ports=[BLUETOOTH, OTHER_BOARD])
        self.assertEqual((status, output), (1, ""))
        self.assertIn("no Presto found", errors)

    def test_identify_fails_for_a_port_without_a_serial_number(self):
        status, output, errors = self.run_main("/dev/cu.usbmodem9999", "identify", ports=[BENCH])
        self.assertEqual((status, output), (1, ""))
        self.assertIn("/dev/cu.usbmodem9999", errors)


class SettingsTest(unittest.TestCase):
    def test_auto_and_the_baud_rate_match_mpremote(self):
        self.assertEqual(AUTO_PORT, "auto")
        self.assertEqual(BAUD_RATE, 115200)


if __name__ == "__main__":
    unittest.main()
