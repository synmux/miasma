"""Tests for scripts/presto_names.py. Run on the computer with `just test-host`, never on the Presto."""

import json
import tempfile
import unittest
from pathlib import Path

from presto_names import NamesError, SharedNameError, identifier_of, label, parse_names, read_names

EXAMPLE_CONFIG = Path(__file__).resolve().parent.parent / "config/config.example.json"
NAMES = {"0abb01": "bench", "0abb02": "mog"}


class ParseNamesTest(unittest.TestCase):
    def test_it_finds_the_name_of_each_presto(self):
        self.assertEqual(parse_names(EXAMPLE_CONFIG.read_bytes()), NAMES)

    def test_a_file_without_names_names_nobody(self):
        self.assertEqual(parse_names('{"mqtt": {}}'), {})

    def test_a_file_that_holds_something_else_there_raises(self):
        for text in (
            "nope",
            "[]",
            '{"devices": ["0abb01"]}',
            '{"devices": {"0abb01": 7}}',
            # The Prestos refuse a key that no identifier can be, and a promotion would wait in vain for its report.
            '{"devices": {"0ABB01": "bench"}}',
        ):
            with self.subTest(text), self.assertRaisesRegex(NamesError, "devices"):
                parse_names(text)

    def test_a_name_that_means_something_else_to_a_recipe_raises(self):
        """A recipe looks a name up first, so Mog's Presto, called by the bench one's identifier, would get its files."""
        for name in ("0abb01", "0ABB01", "auto", "/dev/ttyACM0", ""):
            with self.subTest(name), self.assertRaisesRegex(NamesError, f"devices calls 0abb02 '{name}'"):
                parse_names(json.dumps({"devices": {"0abb01": "bench", "0abb02": name}}))

    def test_two_prestos_with_one_name_raise(self):
        """The Prestos refuse such a file, and keep the names that they had."""
        with self.assertRaisesRegex(SharedNameError, "0abb01 and 0abb02.*bench"):
            parse_names('{"devices": {"0abb01": "bench", "0abb02": "bench"}}')


class ReadNamesTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repository = Path(temporary.name)
        (self.repository / "config").mkdir()
        self.config = self.repository / "config/config.json"

    def test_a_presto_that_is_added_to_the_file_needs_no_code(self):
        self.config.write_text('{"devices": {"0abb01": "bench", "0abb03": "attic"}}', encoding="utf-8")
        self.assertEqual(identifier_of("attic", read_names(self.repository)), "0abb03")

    def test_a_missing_file_says_what_to_copy(self):
        with self.assertRaisesRegex(NamesError, r"no config/config\.json.*config/config\.example\.json"):
            read_names(self.repository)

    def test_a_file_that_cannot_say_is_named(self):
        self.config.write_text('{"devices": {"0abb01": "bench"', encoding="utf-8")
        with self.assertRaisesRegex(NamesError, r"^config/config\.json: "):
            read_names(self.repository)


class IdentifierOfTest(unittest.TestCase):
    def test_a_name_leads_to_its_presto(self):
        self.assertEqual(identifier_of("mog", NAMES), "0abb02")

    def test_an_unknown_name_raises_and_lists_the_ones_there_are(self):
        with self.assertRaisesRegex(NamesError, "names no Presto mgo.*: bench, mog$"):
            identifier_of("mgo", NAMES)

    def test_without_any_names_it_says_so(self):
        with self.assertRaisesRegex(NamesError, "names no Presto mog, or any other"):
            identifier_of("mog", {})


class LabelTest(unittest.TestCase):
    def test_a_presto_is_called_by_its_name_when_it_has_one(self):
        self.assertEqual(label("0abb02", NAMES), "mog (0abb02)")
        self.assertEqual(label("ffee99", NAMES), "ffee99")


if __name__ == "__main__":
    unittest.main()
