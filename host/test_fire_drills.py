"""Fire drills for updates over the air, on a simulated Presto. Run on the computer with `just test-host`.

Each drill deploys a factory release, offers the Presto another one, and lets it start, again and again, until it has
settled. The boot stage, the updater, the installer and the check for updates are the real ones, packed and signed by
host/release.py. tests/one_start.py runs each start in a process of its own, with fakes for the chip, the radio and the
web server, and tests/drill_monitor.py stands in for the application, which needs the Presto's own display.

"Before the Presto leaves" in docs/Over-the-air-updates.md asks for the same drills on a real one. These only show that
the logic holds. They say nothing about the chip, the flash, the radio or the time that anything takes.
"""

import json
import shutil
import signal
import subprocess
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from release import FIRMWARE, Release, ReleaseFile, build_release, manifest_body, pack_release, sign

REPOSITORY = Path(__file__).parent.parent
KEY = "a key that only the fire drills use"
FACTORY = 1_798_761_600
NEW = FACTORY + 1_000
NEWER = FACTORY + 2_000
MINUTES = 60_000
HOURS = 60 * MINUTES
DAYS = 24 * HOURS
# No start takes more than a few seconds here. A release that loops without sleeping would never end by itself.
START_LIMIT_SECONDS = 120
MOST_STARTS = 40

MONITOR = (REPOSITORY / "tests/drill_monitor.py").read_text(encoding="utf-8")
SYNTAX_ERROR = "def run(:\n"
CRASH_AT_IMPORT = "raise MemoryError('no room')\n"
CRASH_LATER = MONITOR.replace("        time.sleep_ms(10_000)\n", "        time.sleep_ms(10_000)\n        late()\n") + (
    "\n\ndef late():\n    if time.ticks_ms() > 60_000:\n        raise OSError('the sensor fell off')\n"
)
TAKES_NO_NOTICE = MONITOR.replace("if boot_link.out_of_time():", "if False:")
HANG = "import time\n\n\ndef run(boot_count=None):\n    while True:\n        time.sleep_ms(1_000)\n"
BROKEN_INSTALLER = "def __getattr__(name):\n    raise OSError('the installer is broken')\n"
HANGING_REHEARSAL = (REPOSITORY / "src/miasma/installer.py").read_text(encoding="utf-8") + (
    "\n\ndef rehearse(*arguments):\n    import time\n\n    while True:\n        time.sleep_ms(1_000)\n"
)
NO_WIFI = "raise OSError('the radio code is broken')\n"


def release_with(sequence: int, app: str = MONITOR, **modules: str) -> Release:
    """A release of this checkout's own code, without the drivers, the data and the images, and with the text of some
    modules changed."""
    changed = {"miasma/app.py": app, **{f"miasma/{name}.py": text for name, text in modules.items()}}
    files = []
    for each in build_release(REPOSITORY, sequence).files:
        if each.path == "release.json" or (each.path.startswith("miasma/") and each.path.endswith(".py")):
            files.append(ReleaseFile(each.path, changed.get(each.path, each.content.decode()).encode()))
    return Release(sequence, "0.2.0", "drill", FIRMWARE, files)


class Presto:
    """A Presto with a factory release on its flash, and a web server that offers it nothing yet."""

    def __init__(self, directory: Path, factory: Release):
        self.root = directory / "flash"
        self.served = directory / "served"
        self.served.joinpath("bench").mkdir(parents=True)
        for each in factory.files:
            path = self.root / "factory" / each.path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(each.content)
        self.root.joinpath("secrets.py").write_text(
            'WIFI_SSID = "a network"\nWIFI_PASSWORD = "a password"\n'
            f'UPDATE_URL = "https://updates.example/bench/manifest.json"\nUPDATE_KEY = "{KEY}"\n'
        )
        self.online = True
        self.registers: "list[int] | None" = None
        self.starts: "list[tuple[int, str, str]]" = []
        self.output = ""

    def offer(self, release: Release, key: str = KEY, damage_pack: bool = False):
        pack = pack_release(release)
        pack_path = self.served / f"packs/{release.sequence}.gz"
        pack_path.parent.mkdir(exist_ok=True)
        pack_path.write_bytes(pack[:-100] if damage_pack else pack)
        self.served.joinpath("bench/manifest.json").write_bytes(sign(manifest_body(release, pack), key))

    def start(self, run_for_ms: int = HOURS, power_cut_feeds: int = 0) -> str:
        """Let the Presto run from one start to its end, and return how that came. `starts` keeps the release, its
        standing and the end."""
        settings = {
            "root": str(self.root),
            "served": str(self.served),
            "registers": self.registers,
            "firmware": FIRMWARE,
            "online": self.online,
            "power_cut_ms": run_for_ms,
            "power_cut_feeds": power_cut_feeds,
        }
        completed = subprocess.run(
            ["micropython", "-X", "heapsize=32M", "tests/one_start.py"],
            input=json.dumps(settings),
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            check=False,
            timeout=START_LIMIT_SECONDS,
        )
        self.output += completed.stdout + completed.stderr
        if completed.returncode not in (0, -signal.SIGKILL):
            raise AssertionError(completed.stdout + completed.stderr)
        result = json.loads(completed.stdout.splitlines()[-1])
        if (result["end"] in ("reset", "watchdog", "power cut")) != (completed.returncode != 0):
            raise AssertionError(f"ended with {completed.returncode} after {result['end']!r}")
        self.registers = None if result["end"] == "power cut" else result["registers"]
        starting = next(line for line in completed.stdout.splitlines() if line.startswith("boot: starting release "))
        sequence, standing = starting.removeprefix("boot: starting release ").split(")")[0].split(" (")
        self.starts.append((int(sequence), standing, result["end"]))
        return result["end"]

    def run_until(self, reached: "Callable[[], bool]", run_for_ms: int = HOURS):
        """Start again after every end, until `reached()` says to stop."""
        for _ in range(MOST_STARTS):
            self.start(run_for_ms)
            if reached():
                return
        raise AssertionError(f"not there yet after {MOST_STARTS} starts:\n{self.output[-3000:]}")

    def run_until_settled(self, run_for_ms: int = HOURS):
        """Start again after every reset, until a run ends only because its time is up."""
        self.run_until(lambda: self.starts[-1][2] == "power cut", run_for_ms)

    def state(self) -> dict:
        return json.loads(self.root.joinpath("state.json").read_text())

    @property
    def releases(self) -> "list[str]":
        directory = self.root / "releases"
        return sorted(path.name for path in directory.iterdir()) if directory.exists() else []


class FireDrills(unittest.TestCase):
    factory: Release

    @classmethod
    def setUpClass(cls):
        cls.factory = release_with(FACTORY)

    def setUp(self):
        directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, directory)
        self.presto = Presto(directory, self.factory)

    def expect_back_on_the_factory_release(self, reason: str):
        """Check where a bad release NEW has left the Presto: on the factory release, and never on NEW again."""
        presto = self.presto
        self.assertEqual(presto.starts[-1][:2], (FACTORY, "factory"))
        self.assertEqual(presto.state()["rejected"]["sequence"], NEW)
        self.assertIn(reason, presto.state()["rejected"]["reason"])
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (FACTORY, "factory"))

    def expect_an_update_still_arrives(self):
        """Check that the release that mends it gets through."""
        presto = self.presto
        presto.offer(release_with(NEWER))
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (NEWER, "confirmed"), presto.output[-3000:])

    def test_a_good_release_is_installed_tried_and_kept(self):
        presto = self.presto
        presto.offer(release_with(NEW))
        presto.run_until_settled()
        self.assertEqual(
            presto.starts,
            [
                (FACTORY, "factory", "reset"),  # finds the release, and restarts for it
                (FACTORY, "factory", "reset"),  # installs it before the display
                (NEW, "trial", "reset"),  # installs itself again, runs for ten minutes, and restarts to be confirmed
                (NEW, "confirmed", "power cut"),
            ],
        )
        presto.offer(release_with(NEWER))
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (NEWER, "confirmed"))
        self.assertEqual((presto.state()["confirmed"], presto.state()["previous"]), (NEWER, NEW))
        presto.offer(release_with(NEWER + 1))
        presto.run_until_settled()
        # This one keeps the two before it, and the next install clears away the oldest.
        self.assertEqual(presto.releases, [str(NEW), str(NEWER), str(NEWER + 1)])

    def test_a_presto_that_is_switched_off_every_night_keeps_a_good_release(self):
        presto = self.presto
        presto.offer(release_with(NEW))
        for _ in range(30):
            presto.start(run_for_ms=12 * HOURS)
        self.assertEqual(presto.starts[-1][:2], (NEW, "confirmed"))
        self.assertIsNone(presto.state()["rejected"])

    def test_a_syntax_error_sends_it_back(self):
        self.presto.offer(release_with(NEW, app=SYNTAX_ERROR))
        self.presto.run_until_settled()
        self.expect_back_on_the_factory_release("crashed")
        self.expect_an_update_still_arrives()

    def test_a_crash_at_import_sends_it_back(self):
        self.presto.offer(release_with(NEW, app=CRASH_AT_IMPORT))
        self.presto.run_until_settled()
        self.expect_back_on_the_factory_release("crashed")

    def test_a_crash_a_minute_later_sends_it_back(self):
        self.presto.offer(release_with(NEW, app=CRASH_LATER))
        self.presto.run_until_settled()
        self.expect_back_on_the_factory_release("crashed")

    def test_a_hang_sends_it_back(self):
        self.presto.offer(release_with(NEW, app=HANG))
        self.presto.run_until_settled()
        self.expect_back_on_the_factory_release("hung")
        self.expect_an_update_still_arrives()

    def test_a_release_that_crashes_at_once_still_fetches_its_own_fix(self):
        presto = self.presto
        presto.offer(release_with(NEW, app=CRASH_AT_IMPORT))
        presto.run_until(lambda: presto.starts[-1] == (NEW, "trial", "reset"))
        presto.offer(release_with(NEWER))
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (NEWER, "confirmed"))
        self.assertIsNone(presto.state()["rejected"])

    def test_a_release_whose_installer_is_broken_is_never_kept(self):
        self.presto.offer(release_with(NEW, installer=BROKEN_INSTALLER))
        self.presto.run_until_settled(run_for_ms=3 * DAYS)
        self.expect_back_on_the_factory_release("unproven after 3 tries of a day each")
        self.expect_an_update_still_arrives()

    def test_a_hang_in_the_updater_leaves_the_monitor_a_start_of_its_own(self):
        """The hang leaves the updater's marker file on the flash, as a real one does, and the next start then skips the
        updater."""
        presto = self.presto
        presto.offer(release_with(NEW, installer=HANGING_REHEARSAL))
        presto.run_until_settled(run_for_ms=3 * DAYS)
        on_trial = [end for sequence, _, end in presto.starts if sequence == NEW]
        self.assertEqual(on_trial[:2], ["watchdog", "reset"], presto.starts)
        self.assertIn("skipped, because the last run ended in the middle of an update", presto.output)
        self.expect_back_on_the_factory_release("hung")
        self.expect_an_update_still_arrives()

    def test_a_release_that_cannot_join_wifi_is_never_kept(self):
        self.presto.offer(release_with(NEW, wifi=NO_WIFI))
        self.presto.run_until_settled(run_for_ms=3 * DAYS)
        self.expect_back_on_the_factory_release("crashed")

    def test_a_release_that_nobody_should_take_changes_nothing(self):
        presto = self.presto
        other_firmware = release_with(NEW)
        other_firmware = Release(NEW, "0.2.0", "drill", "0" * 40, other_firmware.files)
        for name, offer in {
            "a wrong signature": lambda: presto.offer(release_with(NEW), key="another key"),
            "an older sequence": lambda: presto.offer(release_with(FACTORY - 1)),
            "the same sequence": lambda: presto.offer(release_with(FACTORY)),
            "a sequence in the future": lambda: presto.offer(release_with(2_000_000_000)),
            "another firmware": lambda: presto.offer(other_firmware),
        }.items():
            with self.subTest(name):
                offer()
                self.assertEqual(presto.start(), "power cut")
                self.assertEqual(presto.starts[-1][:2], (FACTORY, "factory"))
                self.assertEqual(presto.releases, [])

    def test_a_damaged_pack_is_tried_again_and_never_started(self):
        presto = self.presto
        presto.offer(release_with(NEW), damage_pack=True)
        self.assertEqual([presto.start(20 * MINUTES), presto.start(20 * MINUTES)], ["reset", "power cut"])
        self.assertEqual(presto.releases, [])
        presto.offer(release_with(NEW))
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (NEW, "confirmed"))

    def test_a_trial_outlives_a_day_without_the_internet(self):
        presto = self.presto
        presto.offer(release_with(NEW))
        presto.run_until(lambda: presto.releases == [str(NEW)])
        presto.online = False
        presto.run_until(lambda: [start[0] for start in presto.starts[-2:]] == [NEW, FACTORY], run_for_ms=10 * DAYS)
        self.assertEqual(presto.starts[-2], (NEW, "trial", "reset"))
        self.assertIn(f"update: release {NEW} has used up its time on trial, so it goes; unproven: ", presto.output)
        self.assertEqual(presto.state()["waiting"], {"sequence": NEW, "tries": 1})
        self.assertIsNone(presto.state()["rejected"])
        presto.online = True
        presto.run_until_settled()
        self.assertEqual(presto.starts[-1][:2], (NEW, "confirmed"))

    def test_a_release_that_ignores_the_end_of_its_trial_goes_all_the_same(self):
        """The watchdog ends it then. That counts as the end of a trial, and not as a hang, which would count towards a
        rejection."""
        presto = self.presto
        self.assertNotEqual(TAKES_NO_NOTICE, MONITOR)
        presto.offer(release_with(NEW, app=TAKES_NO_NOTICE))
        presto.run_until(lambda: presto.releases == [str(NEW)])
        presto.online = False
        presto.run_until(lambda: [start[0] for start in presto.starts[-2:]] == [NEW, FACTORY], run_for_ms=10 * DAYS)
        self.assertEqual(presto.starts[-2], (NEW, "trial", "watchdog"))
        # The output of every start is in there, and an earlier one followed a restart too.
        last_start = [line for line in presto.output.splitlines() if line.startswith("boot: starting release")][-1]
        self.assertEqual(last_start, f"boot: starting release {FACTORY} (factory); the last run: restarted")
        self.assertEqual(presto.state()["waiting"], {"sequence": NEW, "tries": 1})
        self.assertIsNone(presto.state()["rejected"])

    def test_a_power_cut_anywhere_in_an_install_loses_nothing(self):
        presto = self.presto
        presto.offer(release_with(NEW))
        self.assertEqual(presto.start(), "reset")
        flash = presto.root.with_name("before")
        shutil.copytree(presto.root, flash)
        registers = presto.registers
        for feeds in (20, 60, 90, 140, 200, 300, 400, 500):
            with self.subTest(feeds):
                shutil.rmtree(presto.root)
                shutil.copytree(flash, presto.root)
                presto.registers = registers
                end = presto.start(power_cut_feeds=feeds)
                presto.run_until_settled()
                self.assertEqual(presto.starts[-1][:2], (NEW, "confirmed"), (end, presto.output[-3000:]))


if __name__ == "__main__":
    unittest.main()
