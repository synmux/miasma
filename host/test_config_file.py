"""Tests for host/config_file.py. Run on the computer with `just test-host`, never on the Presto.

The checks run Miasma's own parser on MicroPython's Unix port, against the example in this checkout.
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from config_file import EXAMPLE_PATH, ConfigFileError, difference, read_config_file

EXAMPLE = EXAMPLE_PATH.read_bytes()


class ReadConfigFile(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name, "config.json")

    def read(self, content: bytes) -> bytes:
        self.path.write_bytes(content)
        return read_config_file(self.path)

    def refused(self, document: dict) -> str:
        with self.assertRaises(ConfigFileError) as caught:
            self.read(json.dumps(document).encode())
        return str(caught.exception)

    def test_a_good_file_comes_back_byte_for_byte(self):
        self.assertEqual(self.read(EXAMPLE), EXAMPLE)

    def test_a_file_that_is_not_there_is_an_error_and_never_the_example(self):
        with self.assertRaisesRegex(ConfigFileError, r"config\.json.*is not there.*config\.example\.json"):
            read_config_file(self.path)

    def test_what_a_presto_would_refuse_is_refused_in_its_own_words(self):
        document = json.loads(EXAMPLE)
        document["mqtt"]["telemetry"]["interval_s"] = 5
        self.assertIn("mqtt.telemetry.interval_s must be a whole number from 10", self.refused(document))
        with self.assertRaisesRegex(ConfigFileError, "no Presto would take config.json: .*not JSON"):
            self.read(EXAMPLE[:200])

    def test_a_file_too_long_for_a_presto_to_fetch_is_refused(self):
        with self.assertRaisesRegex(ConfigFileError, "20000 bytes.*16384"):
            self.read(EXAMPLE.ljust(20_000))

    def test_a_key_that_miasma_has_never_heard_of_is_refused_without_its_value(self):
        """The Presto would ignore it, so it is a slip of the keys, or something private in a public file."""
        document = json.loads(EXAMPLE)
        document["mqtt"]["auth"]["password"] = "hunter2"
        document["verdict"] = {}
        message = self.refused(document)
        self.assertIn("mqtt.auth.password, verdict", message)
        self.assertNotIn("hunter2", message)

    def test_a_key_with_dots_in_it_is_not_the_key_inside_a_section(self):
        document = json.loads(EXAMPLE)
        document["mqtt.auth.enabled"] = "hunter2"
        self.assertIn("lacks: mqtt.auth.enabled.", self.refused(document))

    def test_a_key_may_be_left_out_and_any_presto_may_be_named(self):
        document = json.loads(EXAMPLE)
        del document["verdicts"], document["allow_commands"]
        document["devices"] = {"ffee99": "a third one"}
        self.read(json.dumps(document).encode())

    def test_a_computer_without_micropython_checks_nothing_and_says_so(self):
        self.path.write_bytes(EXAMPLE)
        with (
            mock.patch("config_file.subprocess.run", side_effect=FileNotFoundError),
            self.assertRaisesRegex(ConfigFileError, "brew install micropython"),
        ):
            read_config_file(self.path)

    def test_a_parser_that_never_ends_is_an_error_that_says_so(self):
        self.path.write_bytes(EXAMPLE)
        with (
            mock.patch("config_file.subprocess.run", side_effect=subprocess.TimeoutExpired("micropython", 30)),
            self.assertRaisesRegex(ConfigFileError, "did not finish with config.json within 30 s"),
        ):
            read_config_file(self.path)


class Difference(unittest.TestCase):
    def test_only_the_lines_that_change_are_marked(self):
        text = difference("bench/config.json", b'{\n  "a": 1,\n  "b": 2\n}\n', b'{\n  "a": 1,\n  "b": 3\n}\n')
        marked = [line for line in text.splitlines() if line[:1] in "+-" and line[:3] not in ("+++", "---")]
        self.assertEqual(marked, ['-  "b": 2', '+  "b": 3'])
        self.assertIn("bench/config.json", text)

    def test_a_first_file_is_all_new_and_a_lost_last_line_end_keeps_the_lines_apart(self):
        text = difference("bench/config.json", None, b'{\n  "a": 1\n}')
        self.assertEqual(text.splitlines()[-3:], ["+{", '+  "a": 1', "+}"])


if __name__ == "__main__":
    unittest.main()
