"""Tests for host/release.py. Run on the computer with `just test-host`, never on the Presto.

A release is built from this checkout, as `just release` builds it, and MicroPython's Unix port reads its manifest and
installs its pack with Miasma's own code. Publishing runs against a web server on this computer, which stands in for
both the bucket and the address that the Prestos read. host/test_config_file.py tests what a config file must pass.
"""

import gzip
import hashlib
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from bucket import Bucket
from config_file import ConfigFileError
from fake_web_server import FakeWebServer
from network_clock import ClockCheckError
from presto_reports import ReportError
from release import (
    CONFIG_FILE_NAME,
    FIRMWARE,
    Release,
    ReleaseError,
    ReleaseFile,
    Updates,
    build_release,
    confirmation_from,
    main,
    manifest_body,
    pack_release,
    promote,
    publish,
    publish_config,
    read_signed,
    sign,
    stage,
)
from test_commit_and_push import ISOLATED_GIT_ENVIRONMENT, git
from test_presto_port import BENCH
from test_presto_reports import ACCEPTED, EXAMPLE_CONFIG, SUBSCRIBED, TOPIC, FakeBroker, telemetry

REPOSITORY = Path(__file__).parent.parent
SEQUENCE = 1_798_761_600
BENCH_KEY = "a key that only the tests use, for no Presto at all"
MOG_KEY = "another key that only the tests use, for no Presto either"
BROKER_ENVIRONMENT = {
    "MIASMA_UPDATES_URL": "https://cats.example",
    "MIASMA_MQTT_USERNAME": "a user",
    "MIASMA_MQTT_PASSWORD": "a password",
}

# Runs on the Unix port, from the repository root: reads a manifest and installs its pack in a directory.
INSTALL_SCRIPT = """
import sys
manifest_path, pack_path, key, directory = sys.argv[1:]
sys.path[:] = ["tests/fakes", "src"]
from miasma.installer import install, is_whole
from miasma.manifest import manifest_steps
def read(steps):
    return (yield from steps)
def finish(steps):
    while True:
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value
manifest = finish(manifest_steps(open(manifest_path, "rb").read(), key))
for _ in install(open(pack_path, "rb").read(), manifest.pack, directory, manifest.sequence):
    pass
print(manifest.sequence, manifest.version, manifest.commit, manifest.firmware, len(manifest.pack.files))
"""


def small_release(sequence: int = SEQUENCE) -> Release:
    files = [ReleaseFile("LICENSE", b"Do as you like.\n"), ReleaseFile("miasma/app.py", b"print('a cat')\n")]
    return Release(sequence, "0.2.0", "ebdfd4f", FIRMWARE, files)


class BuildRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = build_release(REPOSITORY, SEQUENCE)
        cls.contents = {each.path: each.content for each in cls.release.files}

    def test_it_holds_the_application_its_pictures_its_drivers_and_every_licence(self):
        for path, source in (
            ("miasma/app.py", "src/miasma/app.py"),
            ("images/splash.png", "src/images/splash.png"),
            ("miasma/data/esphome/LICENSE", "src/miasma/data/esphome/LICENSE"),
            ("lib/ds3231_gen.py", "stubs/drivers/ds3231_gen.py"),
            ("lib/micropython_lis3mdl/lis3mdl.py", "stubs/drivers/micropython_lis3mdl/lis3mdl.py"),
            ("LICENSE", "LICENSE"),
            ("lib/LICENSE.dfrobot-as3935", "stubs/drivers/LICENSE.dfrobot-as3935"),
            ("lib/LICENSE.micropython-lib", "stubs/drivers/LICENSE.micropython-lib"),
            ("lib/LICENSE.micropython-lis3mdl", "stubs/drivers/LICENSE.micropython-lis3mdl"),
            ("lib/LICENSE.micropython-samples", "stubs/drivers/LICENSE.micropython-samples"),
        ):
            with self.subTest(path):
                self.assertEqual(self.contents[path], (REPOSITORY / source).read_bytes())

    def test_it_holds_no_entry_point_no_boot_stage_and_no_secrets(self):
        for path in self.contents:
            with self.subTest(path):
                self.assertFalse(path.startswith("boot"))
                self.assertNotEqual(path, "main.py")
                self.assertNotIn("secrets", path)
                self.assertNotIn("__pycache__", path)

    def test_its_first_file_says_what_it_is(self):
        self.assertEqual(self.release.files[0].path, "release.json")
        fields = json.loads(self.release.files[0].content)
        self.assertEqual(fields["sequence"], SEQUENCE)
        self.assertEqual(fields["firmware"], FIRMWARE)
        self.assertEqual(fields["version"], self.release.version)
        self.assertRegex(fields["commit"], r"^[0-9a-f]{7,}(-dirty)?$")

    def test_the_presto_can_read_the_manifest_and_install_the_pack(self):
        pack = pack_release(self.release)
        with tempfile.TemporaryDirectory() as directory:
            manifest_path, pack_path = Path(directory, "manifest.json"), Path(directory, "pack.gz")
            manifest_path.write_bytes(sign(manifest_body(self.release, pack), BENCH_KEY))
            pack_path.write_bytes(pack)
            installed = Path(directory, "releases")
            installed.mkdir()
            completed = subprocess.run(
                ["micropython", "-c", INSTALL_SCRIPT, manifest_path, pack_path, BENCH_KEY, installed],
                cwd=REPOSITORY,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            found = installed / str(SEQUENCE)
            paths = {
                path.relative_to(found).as_posix(): path.read_bytes() for path in found.rglob("*") if path.is_file()
            }
        self.assertEqual(paths, self.contents)
        self.assertEqual(
            completed.stdout.split(),
            [str(SEQUENCE), self.release.version, self.release.commit, FIRMWARE, str(len(self.contents))],
        )


class Checkout(unittest.TestCase):
    """A small repository of its own, with files that git tracks, that it does not, and that it ignores."""

    def setUp(self):
        environment = mock.patch.dict("os.environ", ISOLATED_GIT_ENVIRONMENT)
        environment.start()
        self.addCleanup(environment.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repository = Path(temporary.name, "checkout")
        for path, content in {
            ".gitignore": "/src/secrets.py\n/remote/config.json\n__pycache__/\n",
            "LICENSE": "MIT\n",
            "boot/main.py": "boot()\n",
            "boot/boot_stage/__init__.py": "",
            "src/main.py": "start()\n",
            "src/miasma/__init__.py": 'VERSION = "0.2.0"\n',
            "src/secrets.example.py": 'WIFI_SSID = ""\n',
            "stubs/drivers/ds3231_gen.py": "class DS3231: pass\n",
        }.items():
            self.write(path, content)
        git(self.repository.parent, "init", "-q", "checkout")
        git(self.repository, "add", ".")
        git(self.repository, "commit", "-q", "-m", "start")
        self.write("src/secrets.py", "WIFI_PASSWORD = 'hunter2'\n")
        self.write("src/__pycache__/main.pyc", "")
        self.write("remote/config.json", EXAMPLE_CONFIG.read_text())
        self.server = FakeWebServer()
        self.addCleanup(self.server.close)
        # The bucket's address holds its name, and a Presto's does not.
        self.bucket = Bucket(self.server.url, "miasma", "an ID", "a secret")
        self.updates = Updates(f"{self.server.url}/miasma", self.bucket, {"bench": BENCH_KEY, "mog": MOG_KEY})
        self.messages = []
        self.clock_checks = 0

    def write(self, path: str, content: str):
        (self.repository / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repository / path).write_text(content)

    def good_clock(self):
        self.clock_checks += 1

    def puts(self) -> "list[str]":
        """Return the path of each file that went to the bucket, in order."""
        return [each.path.removeprefix("/miasma/") for each in self.server.requests if each.method == "PUT"]

    def change_config(self, interval_s: int) -> bytes:
        """Write the config file again with one setting changed, and return it."""
        document = json.loads(EXAMPLE_CONFIG.read_bytes())
        document["mqtt"]["telemetry"]["interval_s"] = interval_s
        self.write("remote/config.json", json.dumps(document, indent=2))
        return (self.repository / "remote/config.json").read_bytes()

    def published(self, device: str, key: str) -> dict:
        return read_signed(self.server.files[f"/miasma/{device}/manifest.json"], key)


class Publish(Checkout):
    def publish(self, sequence: int = SEQUENCE, **settings):
        settings.setdefault("check_clock", self.good_clock)
        publish(self.repository, self.updates, now=lambda: sequence, report=self.messages.append, **settings)

    def test_the_pack_and_the_config_file_go_up_before_the_manifest(self):
        self.publish()
        self.assertEqual(self.puts(), [f"packs/{SEQUENCE}.gz", "bench/config.json", "bench/manifest.json"])
        self.assertEqual(self.server.files["/miasma/bench/config.json"], EXAMPLE_CONFIG.read_bytes())
        manifest = self.published("bench", BENCH_KEY)
        pack = self.server.files[f"/miasma/packs/{SEQUENCE}.gz"]
        self.assertEqual(manifest["packs"][0]["sha256"], hashlib.sha256(pack).hexdigest())
        self.assertEqual(manifest["packs"][0]["size"], len(pack))
        self.assertEqual(manifest["packs"][0]["path"], f"packs/{SEQUENCE}.gz")
        self.assertNotIn(b"hunter2", gzip.decompress(pack))
        self.assertEqual(self.clock_checks, 1)

    def test_only_the_pack_may_be_kept_by_a_cache(self):
        self.publish()
        cache_rules = [each.headers["Cache-Control"] for each in self.server.requests if each.method == "PUT"]
        self.assertEqual(cache_rules, ["public, max-age=31536000, immutable", "no-cache", "no-cache"])

    def test_a_config_file_that_no_presto_could_use_stops_it_before_anything_goes_up(self):
        self.write("remote/config.json", "{}")
        with self.assertRaisesRegex(ConfigFileError, "mqtt"):
            self.publish()
        (self.repository / "remote/config.json").unlink()
        with self.assertRaisesRegex(ConfigFileError, "is not there"):
            self.publish()
        self.assertEqual(self.puts(), [])

    def test_uncommitted_changes_stop_it(self):
        self.write("src/miasma/__init__.py", 'VERSION = "0.3.0"\n')
        with self.assertRaisesRegex(ReleaseError, r"uncommitted changes.*src/miasma/__init__\.py"):
            self.publish()
        self.assertEqual(self.server.requests, [])

    def test_a_bad_clock_stops_it(self):
        def bad_clock():
            raise ClockCheckError("an hour ahead")

        with self.assertRaisesRegex(ClockCheckError, "an hour ahead"):
            self.publish(check_clock=bad_clock)
        self.assertEqual(self.server.requests, [])

    def test_it_must_be_newer_than_the_release_before_it(self):
        self.publish()
        for sequence in (SEQUENCE, SEQUENCE - 1):
            with self.subTest(sequence), self.assertRaisesRegex(ReleaseError, f"{SEQUENCE} is already published"):
                self.publish(sequence)
        self.publish(SEQUENCE + 1)
        self.assertEqual(self.published("bench", BENCH_KEY)["sequence"], SEQUENCE + 1)

    def test_a_manifest_under_another_key_stops_it(self):
        self.publish()
        self.updates.keys["bench"] = MOG_KEY
        with self.assertRaisesRegex(ReleaseError, "bench/manifest.json.*not signed with the key"):
            self.publish(SEQUENCE + 1)

    def test_no_presto_hears_of_a_pack_that_it_could_not_fetch(self):
        self.updates.address = f"{self.server.url}/elsewhere"
        with self.assertRaisesRegex(ReleaseError, "elsewhere/packs/"):
            self.publish(wait=lambda seconds: None)
        self.assertNotIn("/miasma/bench/manifest.json", self.server.files)

    def test_an_address_that_sends_the_prestos_elsewhere_stops_it(self):
        """Miasma follows no redirect, so a release behind one would reach this computer and no Presto."""
        pack_path = f"/miasma/packs/{SEQUENCE}.gz"
        self.updates.address = f"{self.server.url}/moved"
        self.server.redirects[f"/moved/packs/{SEQUENCE}.gz"] = f"{self.server.url}{pack_path}"
        with self.assertRaisesRegex(ReleaseError, "HTTP 302"):
            self.publish()
        self.assertIn(pack_path, self.server.files)
        self.assertNotIn("/miasma/bench/manifest.json", self.server.files)


class Promote(Checkout):
    def setUp(self):
        super().setUp()
        self.asked_for = []
        publish(self.repository, self.updates, lambda: SEQUENCE, self.good_clock, self.messages.append)

    def promote(self, **settings):
        settings.setdefault("wait_for_confirmation", self.asked_for.append)
        promote(self.repository, self.updates, report=self.messages.append, **settings)

    def test_mog_gets_the_same_release_under_another_key(self):
        self.promote()
        self.assertEqual(self.asked_for, [SEQUENCE])
        self.assertEqual(self.published("mog", MOG_KEY), self.published("bench", BENCH_KEY))

    def test_mog_gets_the_config_file_before_the_release(self):
        self.promote()
        self.assertEqual(self.puts()[-2:], ["mog/config.json", "mog/manifest.json"])
        self.assertEqual(self.server.files["/miasma/mog/config.json"], EXAMPLE_CONFIG.read_bytes())

    def test_a_config_file_that_the_bench_has_not_had_stops_it_before_it_waits(self):
        self.change_config(interval_s=60)
        with self.assertRaisesRegex(ReleaseError, "bench has not had this config.json.*just config bench"):
            self.promote()
        self.assertEqual(self.asked_for, [])
        self.assertEqual([path for path in self.puts() if path.startswith("mog/")], [])

    def test_a_config_file_that_changes_during_the_wait_is_not_put_back(self):
        """The wait takes minutes, and `just config` may run meanwhile."""
        newer = []

        def meanwhile(sequence: int):
            newer.append(self.change_config(interval_s=60))
            for device in ("bench", "mog"):
                publish_config(self.repository, self.updates, device, report=self.messages.append)

        self.promote(wait_for_confirmation=meanwhile)
        self.assertEqual(self.server.files["/miasma/mog/config.json"], newer[0])
        self.assertEqual(self.published("mog", MOG_KEY)["sequence"], SEQUENCE)

    def test_a_release_that_nobody_has_confirmed_stays_on_the_bench(self):
        def nobody(sequence: int):
            raise ReleaseError("no Presto has reported it")

        with self.assertRaisesRegex(ReleaseError, "no Presto has reported it"):
            self.promote(wait_for_confirmation=nobody)
        self.assertEqual([path for path in self.puts() if path.startswith("mog/")], [])

    def test_a_release_goes_to_mog_once(self):
        self.promote()
        with self.assertRaisesRegex(ReleaseError, f"{SEQUENCE} is already published for mog"):
            self.promote()

    def test_a_damaged_pack_stays_on_the_bench(self):
        self.server.files[f"/miasma/packs/{SEQUENCE}.gz"] = b"half a pack"
        with self.assertRaisesRegex(ReleaseError, "is not the pack that the manifest names"):
            self.promote()
        self.assertEqual(self.asked_for, [])

    def test_nothing_on_the_bench_is_nothing_to_promote(self):
        del self.server.files["/miasma/bench/manifest.json"]
        with self.assertRaisesRegex(ReleaseError, "nothing is published for bench"):
            self.promote()


class PublishConfig(Checkout):
    def publish_config(self, device: str) -> None:
        publish_config(self.repository, self.updates, device, report=self.messages.append)

    def test_the_file_goes_to_one_presto_and_no_release_goes_with_it(self):
        self.publish_config("bench")
        self.assertEqual(self.puts(), ["bench/config.json"])
        self.assertEqual(self.server.requests[-2].headers["Content-Type"], "application/json")
        self.publish_config("mog")
        self.assertEqual(self.puts(), ["bench/config.json", "mog/config.json"])

    def test_what_changes_is_said_before_it_goes_up(self):
        self.publish_config("bench")
        self.change_config(interval_s=60)
        self.messages.clear()
        self.publish_config("bench")
        self.assertIn('-      "interval_s": 30\n+      "interval_s": 60', self.messages[0])

    def test_a_file_that_is_there_already_stays_as_it_is(self):
        """A new copy would get no new ETag, and a Presto would not look at it."""
        self.publish_config("bench")
        self.publish_config("bench")
        self.assertEqual(self.puts(), ["bench/config.json"])
        self.assertIn("already", self.messages[-1])

    def test_mog_gets_only_what_the_bench_has(self):
        with self.assertRaisesRegex(ReleaseError, "bench has not had this config.json.*just config bench"):
            self.publish_config("mog")
        self.publish_config("bench")
        self.change_config(interval_s=60)
        with self.assertRaisesRegex(ReleaseError, "bench has not had this config.json"):
            self.publish_config("mog")
        self.assertEqual(self.puts(), ["bench/config.json"])

    def test_both_prestos_keep_their_names(self):
        """Without them no release gets to Mog's Presto, because nothing says whose word to wait for."""
        for names in ({}, {"0abb01": "bench"}, {"0abb02": "mog"}):
            document = json.loads(EXAMPLE_CONFIG.read_bytes())
            document["devices"] = names
            self.write("remote/config.json", json.dumps(document))
            with self.subTest(names), self.assertRaisesRegex(ReportError, "names no Presto"):
                self.publish_config("bench")
        self.assertEqual(self.puts(), [])

    def test_no_presto_sees_the_file_is_an_error(self):
        self.updates.address = f"{self.server.url}/elsewhere"
        with self.assertRaisesRegex(ReleaseError, "elsewhere/bench/config.json does not serve"):
            publish_config(self.repository, self.updates, "bench", self.messages.append, wait=lambda seconds: None)

    def test_a_second_try_still_looks_at_it_from_outside(self):
        """The first try put the file in the bucket, so the second has nothing to change there."""
        self.updates.address = f"{self.server.url}/elsewhere"
        for attempt in ("first", "second"):
            with self.subTest(attempt), self.assertRaisesRegex(ReleaseError, "elsewhere/bench/config.json"):
                publish_config(self.repository, self.updates, "bench", self.messages.append, wait=lambda seconds: None)
        self.assertEqual(self.puts(), ["bench/config.json"])


class CommandLine(unittest.TestCase):
    """Which job each name does, with the jobs replaced."""

    def run_main(self, *arguments: str) -> "tuple[int, list[str]]":
        jobs = ("publish", "promote", "publish_config")
        with mock.patch.multiple(
            "release", updates_from=mock.DEFAULT, confirmation_from=mock.DEFAULT, **dict.fromkeys(jobs, mock.DEFAULT)
        ) as replaced:
            status = main(arguments)
            return status, [name for name in jobs if replaced[name].called]

    def test_each_presto_has_its_own_way_to_a_release(self):
        self.assertEqual(self.run_main("release", "bench"), (0, ["publish"]))
        self.assertEqual(self.run_main("release", "mog"), (0, ["promote"]))

    def test_the_config_file_goes_to_one_presto_or_to_both_with_the_bench_first(self):
        for arguments, devices in (
            ((), ["bench", "mog"]),
            (("all",), ["bench", "mog"]),
            (("bench",), ["bench"]),
            (("mog",), ["mog"]),
        ):
            with (
                self.subTest(arguments),
                mock.patch("release.updates_from"),
                mock.patch("release.publish_config") as publish_config_mock,
            ):
                self.assertEqual(main(("config", *arguments)), 0)
                self.assertEqual([call.args[2] for call in publish_config_mock.call_args_list], devices)

    def test_mog_keeps_its_config_file_when_the_bench_cannot_have_the_new_one(self):
        with (
            mock.patch("sys.stderr"),
            mock.patch("release.updates_from"),
            mock.patch("release.publish_config", side_effect=ReleaseError("no")) as publish_config_mock,
        ):
            self.assertEqual(main(("config",)), 1)
        self.assertEqual([call.args[2] for call in publish_config_mock.call_args_list], ["bench"])

    def test_a_name_that_no_presto_has_is_refused(self):
        for command in ("release", "config"):
            with (
                self.subTest(command),
                mock.patch("sys.stderr"),
                self.assertRaises(SystemExit),
            ):
                self.run_main(command, "testbed")


class ConfirmationFrom(unittest.TestCase):
    """From the addresses and the login in the environment to a Presto's word, with the sockets replaced."""

    def wait_for(self, messages: "list[bytes]", config: "bytes | None" = None):
        broker = FakeBroker([ACCEPTED, SUBSCRIBED] if messages else [], messages, hang_up=True)
        self.addCleanup(broker.close)
        ca_url = json.loads(EXAMPLE_CONFIG.read_bytes())["mqtt"]["ca"]
        served = {"https://cats.example/bench/config.json": config or EXAMPLE_CONFIG.read_bytes(), ca_url: b"a root"}
        with (
            mock.patch("release.fetch_public", served.get),
            mock.patch("release.connect", return_value=broker.client) as connect,
        ):
            try:
                confirmation_from(BROKER_ENVIRONMENT)(SEQUENCE)
            finally:
                self.connections = connect.call_args_list
        return broker

    def test_a_presto_on_the_config_files_broker_confirms_a_release(self):
        broker = self.wait_for([telemetry(SEQUENCE, "confirmed")])
        connect, subscribe = broker.received
        self.assertIn(b"\x00\x06a user\x00\x0aa password", connect)
        self.assertIn(TOPIC.encode(), subscribe)
        broker_settings, ca_pem = self.connections[0].args
        self.assertEqual((broker_settings.port, ca_pem), (8883, "a root"))

    def test_a_release_on_trial_is_no_confirmation(self):
        with self.assertRaises(ReportError):
            self.wait_for([telemetry(SEQUENCE, "trial")])

    def test_another_prestos_word_is_no_confirmation(self):
        # It goes on waiting for the bench one, until the broker hangs up.
        with self.assertRaisesRegex(ReportError, "closed the connection"):
            self.wait_for([telemetry(SEQUENCE, "confirmed", device="0abb02")])

    def test_a_config_file_that_names_no_bench_presto_stops_it_before_it_listens(self):
        config = json.loads(EXAMPLE_CONFIG.read_bytes())
        for names in ({}, {"0abb02": "mog"}):
            config["devices"] = names
            with self.subTest(names), self.assertRaisesRegex(ReportError, "devices names no Presto bench"):
                self.wait_for([], json.dumps(config).encode())
            self.assertEqual(self.connections, [])

    def test_a_broker_without_a_login_never_gets_ours(self):
        config = json.loads(EXAMPLE_CONFIG.read_bytes())
        config["mqtt"]["auth"]["enabled"] = False
        with self.assertRaisesRegex(ReportError, "asks for no login"):
            self.wait_for([], json.dumps(config).encode())
        self.assertEqual(self.connections, [])


class Stage(Checkout):
    def stage(self, **settings) -> "dict[str, str]":
        settings.setdefault("check_clock", self.good_clock)
        with tempfile.TemporaryDirectory() as directory:
            stage(self.repository, Path(directory), now=lambda: SEQUENCE, report=self.messages.append, **settings)
            return {
                path.relative_to(directory).as_posix(): path.read_text()
                for path in Path(directory).rglob("*")
                if path.is_file()
            }

    def secrets(self, text: str) -> Path:
        path = self.repository / "src/secrets.py"
        path.write_text(text)
        return path

    def test_it_lays_out_the_boot_stage_and_the_factory_release(self):
        found = self.stage()
        self.assertEqual(
            sorted(found),
            [
                "boot_stage/__init__.py",
                "factory/LICENSE",
                "factory/lib/ds3231_gen.py",
                "factory/miasma/__init__.py",
                "factory/release.json",
                "main.py",
            ],
        )
        self.assertEqual(found["main.py"], "boot()\n")
        self.assertEqual(json.loads(found["factory/release.json"])["sequence"], SEQUENCE)
        self.assertEqual(self.clock_checks, 1)

    def test_it_takes_work_in_progress_and_says_so(self):
        self.write("src/miasma/new.py", "pass\n")
        (self.repository / "LICENSE").unlink()
        self.write("LICENSE", "MIT, still\n")
        found = self.stage()
        self.assertIn("factory/miasma/new.py", found)
        self.assertEqual(found["factory/LICENSE"], "MIT, still\n")
        self.assertTrue(json.loads(found["factory/release.json"])["commit"].endswith("-dirty"))

    def test_a_deleted_file_is_left_out(self):
        (self.repository / "stubs/drivers/ds3231_gen.py").unlink()
        self.assertNotIn("factory/lib/ds3231_gen.py", self.stage())

    def test_a_secrets_file_by_any_name_stays_out(self):
        for path in (
            "src/secrets.mog.py",
            "src/secrets/__init__.py",
            "src/Secrets.py",
            "src/SECRETS/__init__.py",
            "stubs/drivers/secrets.mpy",
        ):
            with self.subTest(path):
                self.write(path, "WIFI_PASSWORD = 'hunter2'\n")
                with self.assertRaisesRegex(ReleaseError, path):
                    self.stage()
                (self.repository / path).unlink()

    def test_a_bad_clock_stops_it(self):
        def bad_clock():
            raise ClockCheckError("an hour ahead")

        with self.assertRaisesRegex(ClockCheckError, "an hour ahead"):
            self.stage(check_clock=bad_clock)

    def test_it_must_be_newer_than_what_that_presto_is_offered(self):
        address = f"{self.server.url}/miasma/bench/manifest.json"
        secrets = self.secrets(f'UPDATE_URL = "{address}"\nUPDATE_KEY = "{BENCH_KEY}"\n')
        self.stage(secrets=secrets)
        for published, refused in ((SEQUENCE - 1, False), (SEQUENCE, True), (SEQUENCE + 9, True)):
            body = manifest_body(small_release(published), b"pack")
            self.server.files["/miasma/bench/manifest.json"] = sign(body, BENCH_KEY)
            with self.subTest(published):
                if refused:
                    with self.assertRaisesRegex(ReleaseError, f"{published} is already published"):
                        self.stage(secrets=secrets)
                else:
                    self.stage(secrets=secrets)

    def test_a_key_that_does_not_fit_the_address_stops_it_and_stays_unsaid(self):
        address = f"{self.server.url}/miasma/bench/manifest.json"
        self.server.files["/miasma/bench/manifest.json"] = sign(manifest_body(small_release(), b"pack"), BENCH_KEY)
        secrets = self.secrets(f'UPDATE_URL = "{address}"\nUPDATE_KEY = "{MOG_KEY}"\n')
        with self.assertRaisesRegex(ReleaseError, "not signed with the key") as caught:
            self.stage(secrets=secrets)
        self.assertNotIn(MOG_KEY, str(caught.exception))

    def test_secrets_without_updates_stop_it(self):
        """The config file is beside the updates, so that Presto would go to the default broker, which is public."""
        for text in ('WIFI_SSID = "a network"\n', 'WIFI_SSID = "a network"\nUPDATE_URL = ""\nUPDATE_KEY = ""\n'):
            with (
                self.subTest(text),
                self.assertRaisesRegex(ReleaseError, "secrets.py has no UPDATE_URL.*config file") as caught,
            ):
                self.stage(secrets=self.secrets(text))
            self.assertNotIn("a network", str(caught.exception))

    def test_an_address_without_a_key_stops_it(self):
        for text in ('UPDATE_URL = "https://a.example/m"\n', 'UPDATE_KEY = "a key"\nUPDATE_URL = ""\n'):
            with self.subTest(text), self.assertRaisesRegex(ReleaseError, "one of UPDATE_URL and UPDATE_KEY"):
                self.stage(secrets=self.secrets(text))

    def stage_for(self, presto: str, config: "bytes | None") -> None:
        """Stage the bench Presto's secrets for the Presto that is plugged in, with this config file published."""
        address = f"{self.server.url}/miasma/bench/manifest.json"
        secrets = self.secrets(f'UPDATE_URL = "{address}"\nUPDATE_KEY = "{BENCH_KEY}"\n')
        if config is not None:
            self.server.files["/miasma/bench/config.json"] = config
        self.stage(secrets=secrets, presto=presto)

    def test_the_secrets_of_another_presto_stop_it(self):
        with self.assertRaisesRegex(ReleaseError, "secrets.py is for bench, and Presto 0abb02 is mog.*PRESTO_SECRETS"):
            self.stage_for("0abb02", EXAMPLE_CONFIG.read_bytes())

    def test_a_prestos_own_secrets_go_to_it(self):
        self.stage_for("0abb01", EXAMPLE_CONFIG.read_bytes())
        self.assertIn("secrets.py is for bench, and so is Presto 0abb01", self.messages)

    def test_a_presto_that_nothing_names_gets_a_warning_and_its_release(self):
        """A deploy is also the way to mend a Presto, so it goes on when the config file cannot say whose it is."""
        for config in (EXAMPLE_CONFIG.read_bytes(), b"half a file", None):
            self.messages.clear()
            self.server.files.pop("/miasma/bench/config.json", None)
            with self.subTest(config):
                self.stage_for("ffee99", config)
                self.assertRegex("\n".join(self.messages), "warning: .*Presto ffee99")
                self.assertIn("factory release", "\n".join(self.messages))

    def test_a_presto_without_a_config_file_gets_a_warning_that_says_how_to_put_one_there(self):
        self.stage_for("0abb01", None)
        self.assertRegex("\n".join(self.messages), "warning: .*there is nothing at .*/bench/config.json.*just config")

    def test_two_prestos_with_one_name_stop_it(self):
        """A warning would do if the file said nothing, but this one says two things, and either could be the wrong one."""
        for plugged_in in ("0abb01", "0abb02", "ffee99"):
            with self.subTest(plugged_in), self.assertRaisesRegex(ReleaseError, "0abb01 and 0abb02"):
                self.stage_for(plugged_in, b'{"devices": {"0abb01": "bench", "0abb02": "bench"}}')

    def test_the_config_file_goes_where_the_prestos_look(self):
        """`miasma.credentials` works the address out of UPDATE_URL, and no test on the Presto's side sees this one."""
        source = (REPOSITORY / "src/miasma/credentials.py").read_text(encoding="utf-8")
        self.assertIn(f'CONFIG_FILE_NAME = "{CONFIG_FILE_NAME}"', source)

    def test_a_port_that_does_not_say_which_presto_it_has_stops_it(self):
        """Nothing could then check whose secrets file this is."""
        with mock.patch("release.list_ports", return_value=[BENCH]), mock.patch("release.stage") as staged:
            self.assertEqual(main(["stage", "a folder", "--port", "/dev/cu.usbmodem9999"]), 1)
            staged.assert_not_called()
            self.assertEqual(main(["stage", "a folder", "--port", BENCH.device]), 0)
            self.assertEqual(staged.call_args.args[-1], "0abb01")


if __name__ == "__main__":
    unittest.main()
