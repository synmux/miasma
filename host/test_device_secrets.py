"""Tests for host/device_secrets.py. Run on the computer with `just test-host`, never on the Presto."""

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from device_secrets import SETTINGS, SecretsError, main, read_settings, secrets_file_for

REPOSITORY = Path(__file__).resolve().parent.parent
TEMPLATE = REPOSITORY / "secrets/secrets.devicename.example.py"
CONFIG = '{"devices": {"0abb01": "bench", "0abb02": "mog"}}'


def filled_in(name: str, **changes: str) -> str:
    """Return the text of a complete secrets file for the Presto called `name`."""
    values = {setting: f"{setting} of {name}" for setting in SETTINGS}
    values["UPDATE_URL"] = f"https://updates.example/{name}/manifest.json"
    return "".join(f'{setting} = "{value}"\n' for setting, value in {**values, **changes}.items())


class SecretsFileFor(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repository = Path(temporary.name)
        self.write("remote/config.json", CONFIG)
        for name in ("bench", "mog"):
            self.write(f"secrets/secrets.{name}.py", filled_in(name))

    def write(self, path: str, text: str) -> None:
        (self.repository / path).parent.mkdir(exist_ok=True)
        (self.repository / path).write_text(text, encoding="utf-8")

    def refusal(self, identifier: str = "0abb01") -> str:
        """Return why there is no file for this Presto. No refusal may give away what a secrets file holds."""
        with self.assertRaises(SecretsError) as caught:
            secrets_file_for(identifier, self.repository)
        self.assertNotRegex(str(caught.exception), " of (bench|mog)|updates.example")
        return str(caught.exception)

    def test_each_presto_gets_its_own_file(self):
        for identifier, name in (("0abb01", "bench"), ("0abb02", "mog")):
            with self.subTest(name):
                found = secrets_file_for(identifier, self.repository)
                self.assertEqual(found, self.repository / f"secrets/secrets.{name}.py")

    def test_a_third_presto_takes_one_line_and_one_file(self):
        self.write("remote/config.json", '{"devices": {"0abb01": "bench", "0abb03": "attic"}}')
        self.write("secrets/secrets.attic.py", filled_in("attic"))
        self.assertEqual(secrets_file_for("0abb03", self.repository).name, "secrets.attic.py")

    def test_a_presto_without_a_name_gets_nothing(self):
        for config in (CONFIG, '{"mqtt": {}}'):
            self.write("remote/config.json", config)
            with self.subTest(config):
                self.assertRegex(self.refusal("ffee99"), r'remote/config\.json gives Presto ffee99 no name.*"ffee99"')

    def test_a_config_file_that_cannot_say_stops_it(self):
        for config, reason in (
            ('{"devices": {"0abb01": "bench"', "no devices"),
            ('{"devices": ["bench"]}', "must give each Presto's identifier a name"),
            ('{"devices": {"0abb01": "bench", "0abb02": "bench"}}', "0abb01 and 0abb02 by one name"),
        ):
            self.write("remote/config.json", config)
            with self.subTest(config):
                self.assertRegex(self.refusal(), rf"remote/config\.json: .*{reason}")

    def test_a_missing_config_file_stops_it(self):
        (self.repository / "remote/config.json").unlink()
        self.assertRegex(self.refusal(), r"no remote/config\.json.*remote/config\.example\.json")

    def test_a_missing_secrets_file_stops_it(self):
        (self.repository / "secrets/secrets.bench.py").unlink()
        self.assertRegex(
            self.refusal(), r"0abb01 is bench.*no secrets/secrets\.bench\.py.*secrets\.devicename\.example\.py"
        )

    def test_the_address_of_another_presto_stops_it(self):
        """With it the bench Presto would follow Mog's releases, and take Mog's config file."""
        for address in (
            "https://updates.example/mog/manifest.json",
            "https://updates.example/bench",
            "https://updates.example/workbench/manifest.json",
            "http://updates.example/bench/manifest.json",  # DevSkim: ignore DS137138
            # Miasma looks for https:// as it stands here, and needs a host to ask.
            "HTTPS://updates.example/bench/manifest.json",
            "https:///bench/manifest.json",
            "https://[updates.example/bench/manifest.json",
        ):
            self.write("secrets/secrets.bench.py", filled_in("bench", UPDATE_URL=address))
            with self.subTest(address):
                self.assertRegex(self.refusal(), r"secrets\.bench\.py: UPDATE_URL.*https.*/bench/manifest\.json")

    def test_a_file_that_is_not_filled_in_stops_it_and_names_every_gap(self):
        """The deploy replaces the Presto's own copy, so an empty Wi-Fi password here would take it off the network."""
        self.write("secrets/secrets.bench.py", TEMPLATE.read_text(encoding="utf-8"))
        self.assertIn(", ".join(SETTINGS), self.refusal())
        for setting in SETTINGS:
            self.write("secrets/secrets.bench.py", filled_in("bench", **{setting: ""}))
            with self.subTest(setting):
                self.assertRegex(self.refusal(), f"secrets.bench.py has no {setting}$")

    def test_a_file_that_is_no_python_stops_it_without_quoting_it(self):
        self.write("secrets/secrets.bench.py", filled_in("bench") + 'WIFI_PASSWORD = "half of bench\n')
        self.assertRegex(self.refusal(), r"secrets\.bench\.py is no Python: line 7$")

    def test_a_file_that_cannot_be_read_stops_it_without_quoting_it(self):
        secrets = self.repository / "secrets/secrets.bench.py"
        secrets.write_bytes(b'WIFI_PASSWORD = "caf\xe9"\n')
        self.assertRegex(self.refusal(), r"secrets\.bench\.py is not UTF-8 text$")
        with unittest.mock.patch.object(Path, "read_text", side_effect=PermissionError(13, "Permission denied")):
            self.assertRegex(self.refusal(), r"secrets\.bench\.py: .*Permission denied")

    def test_the_command_prints_the_file_or_the_reason(self):
        for identifier, status in (("0abb01", 0), ("ffee99", 1)):
            output, errors = io.StringIO(), io.StringIO()
            with (
                self.subTest(identifier),
                contextlib.redirect_stdout(output),
                contextlib.redirect_stderr(errors),
            ):
                self.assertEqual(main([identifier], self.repository), status)
                if status:
                    self.assertEqual(output.getvalue(), "")
                    self.assertTrue(errors.getvalue().startswith("error: "))
                else:
                    self.assertEqual(output.getvalue(), "secrets/secrets.bench.py\n")


class ReadSettings(unittest.TestCase):
    def read(self, text: str) -> "dict[str, str]":
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "secrets.bench.py")
            path.write_text(text, encoding="utf-8")
            return read_settings(path)

    def test_it_reads_as_the_presto_will(self):
        """The Presto runs the file, so the last of two assignments wins there."""
        self.assertEqual(self.read(filled_in("bench") + 'UPDATE_KEY = "last"\n')["UPDATE_KEY"], "last")
        with self.assertRaisesRegex(SecretsError, "has no UPDATE_KEY$"):
            self.read(filled_in("bench") + 'UPDATE_KEY = ""\n')

    def test_it_never_runs_the_file(self):
        with self.assertRaisesRegex(SecretsError, "line 1: "):
            self.read("raise SystemExit\n" + filled_in("bench"))

    def test_notes_and_settings_of_other_programs_are_fine(self):
        settings = self.read('"""A note."""\n# Another.\n' + filled_in("bench") + "UTC_OFFSET = -1\n")
        self.assertEqual(tuple(settings), SETTINGS)

    def test_only_text_counts(self):
        with self.assertRaisesRegex(SecretsError, "has no WIFI_SSID, WIFI_PASSWORD, UPDATE_KEY$"):
            self.read(filled_in("bench") + "WIFI_SSID = 5\nWIFI_PASSWORD = None\nUPDATE_KEY = b'a key'\n")

    def test_what_only_running_the_file_could_tell_stops_it(self):
        """The Presto runs the file, so what it finds would not be what was checked here."""
        for line in (
            'UPDATE_URL = UPDATE_URL.replace("bench", "mog")',
            'UPDATE_URL: str = "https://updates.example/mog/manifest.json"',
            "if True: UPDATE_URL = ''",
            "UPDATE_URL *= 0",
            "del UPDATE_URL",
            "UTC_OFFSET, UPDATE_URL = 0, ''",
            "from shared import UPDATE_URL",
            "from shared import *",
            "def UPDATE_URL(): pass",
            "globals().update(UPDATE_URL='')",
            # ast.literal_eval takes set() for a value, and the Presto would call whatever `set` is by then.
            "UTC_OFFSET = [set()]",
        ):
            with (
                self.subTest(line),
                self.assertRaisesRegex(SecretsError, r'^secrets\.bench\.py, line 7: .*NAME = "'),
            ):
                self.read(f"{filled_in('bench')}{line}\n")


class TheSecretsFolder(unittest.TestCase):
    def test_it_does_not_hide_pythons_own_secrets_module(self):
        """Python looks in the folder that a script or `-m` starts in first, and the recipes start in the repository."""
        finished = subprocess.run(
            [sys.executable, "-c", "import secrets; print(len(secrets.token_bytes(4)))"],
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(finished.stdout, "4\n", finished.stderr)

    def test_the_template_has_every_setting_and_no_value(self):
        text = TEMPLATE.read_text(encoding="utf-8")
        for setting in SETTINGS:
            with self.subTest(setting):
                self.assertEqual(text.count(f'\n{setting} = ""\n'), 1)
        with self.assertRaisesRegex(SecretsError, f"has no {', '.join(SETTINGS)}$"):
            read_settings(TEMPLATE)


if __name__ == "__main__":
    unittest.main()
