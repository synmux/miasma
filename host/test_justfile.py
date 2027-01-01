"""Tests for the justfile's recipes that write to a Presto or to the bucket, and the one that says which Presto it is. Run
on the computer with `just test-host`.

They run the real recipes in an empty folder, with stand-ins on the PATH for the programs that would reach a Presto, or
that this computer may lack. The stand-in for `uv` writes down what each recipe runs, and answers for a Presto with the
identifier 0abb01.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parent.parent
JUST = shutil.which("just") or "just"
IDENTIFIER = "0abb01"
SECRETS_FILE = "secrets/secrets.bench.py"
UV = f"""#!/usr/bin/env bash
# The first three arguments are `run --frozen python`.
shift 3
echo "$*" >> calls.txt
case "$*" in
    *" identify") echo {IDENTIFIER} ;;
    "host/device_secrets.py {IDENTIFIER}")
        [ "$SECRETS_STATUS" -eq 0 ] && echo {SECRETS_FILE}
        exit "$SECRETS_STATUS"
        ;;
    "host/release.py stage "*) exit "$STAGE_STATUS" ;;
esac
"""
# Called as `zstd -9vv FILE` and `age --encrypt -r RECIPIENT -o OUTPUT FILE`.
ZSTD = '#!/usr/bin/env bash\ntouch "$2.zst"\n'
AGE = '#!/usr/bin/env bash\ntouch "$5"\n'
SLEEP = "#!/usr/bin/env bash\n"
# Called as `op run --env-file=.env -- uv ...`.
OP = '#!/usr/bin/env bash\necho "$1 $2" >> calls.txt\nshift 3\nexec "$@"\n'
MICROPYTHON = "#!/usr/bin/env bash\necho micropython >> calls.txt\n"
TRUNK = '#!/usr/bin/env bash\necho "trunk $*" >> calls.txt\n'


class DeviceRecipes(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        programs = self.folder / "programs"
        programs.mkdir()
        for name, text in (
            ("uv", UV),
            ("zstd", ZSTD),
            ("age", AGE),
            ("sleep", SLEEP),
            ("op", OP),
            ("micropython", MICROPYTHON),
            ("trunk", TRUNK),
        ):
            (programs / name).write_text(text, encoding="utf-8")
            (programs / name).chmod(0o755)
        self.environment = {**os.environ, "PATH": f"{programs}{os.pathsep}{os.environ['PATH']}"}
        self.environment.pop("PRESTO_PORT", None)

    def run_recipe(self, *recipe: str, secrets_status: int = 0, stage_status: int = 0) -> "tuple[int, list[str]]":
        """Run a recipe. Return its status, and what it ran, without the folder that the release was staged in."""
        finished = subprocess.run(
            [JUST, "--justfile", str(REPOSITORY / "justfile"), "--working-directory", str(self.folder), *recipe],
            env={**self.environment, "SECRETS_STATUS": str(secrets_status), "STAGE_STATUS": str(stage_status)},
            capture_output=True,
            text=True,
            check=False,
        )
        calls = (self.folder / "calls.txt").read_text(encoding="utf-8").splitlines()
        return finished.returncode, calls

    def assert_every_step_names_the_presto(self, calls: "list[str]") -> None:
        """Each call but the first, which asks which Presto is plugged in, must name that one. `auto` would take
        another one that was plugged in since. Staging reaches no Presto, and takes the file that was chosen for it."""
        self.assertEqual(calls[0], "host/presto_port.py auto identify")
        for call in calls[1:]:
            with self.subTest(call):
                self.assertRegex(
                    call,
                    f"^host/(presto_port|device_secrets).py {IDENTIFIER}( |$)|--port {IDENTIFIER}( |$)"
                    f"|^host/release.py stage .* --secrets {SECRETS_FILE}$",
                )

    def test_identify_lists_every_presto_whichever_one_the_recipes_are_for(self):
        self.environment["PRESTO_PORT"] = "0abb02"
        self.assertEqual(self.run_recipe("identify"), (0, ["host/presto_port.py list"]))

    def test_a_release_for_the_bench_is_checked_first(self):
        for arguments in (("release",), ("release", "bench")):
            (self.folder / "calls.txt").unlink(missing_ok=True)
            with self.subTest(arguments):
                status, calls = self.run_recipe(*arguments)
                self.assertEqual(status, 0)
                # One step each from the lint, the logic tests and the tests for host/.
                for step in ("trunk check -a", "micropython", "-m unittest discover --start-directory host"):
                    self.assertTrue([call for call in calls if call.startswith(step)], step)
                self.assertEqual(calls[-2:], ["run --env-file=.env", "host/release.py release bench"])

    def test_what_builds_nothing_checks_nothing(self):
        for arguments, job in (
            (("release", "mog"), "release mog"),
            (("config",), "config all"),
            (("config", "bench"), "config bench"),
            (("config", "mog"), "config mog"),
        ):
            (self.folder / "calls.txt").unlink(missing_ok=True)
            with self.subTest(arguments):
                self.assertEqual(self.run_recipe(*arguments), (0, ["run --env-file=.env", f"host/release.py {job}"]))

    def test_a_deploy_gives_the_presto_that_is_plugged_in_its_own_secrets(self):
        status, calls = self.run_recipe("deploy")
        self.assertEqual(status, 0)
        self.assert_every_step_names_the_presto(calls)
        steps = [call.split(" mpremote ")[-1] for call in calls[1:]]
        self.assertEqual(steps[0], f"host/device_secrets.py {IDENTIFIER}")
        self.assertRegex(steps[1], "^host/release.py stage ")
        self.assertEqual(steps[2], f"fs cp {SECRETS_FILE} :secrets.py")
        self.assertRegex(steps[3], "^fs cp -r .*/factory .*/boot_stage .*/main.py :$")
        self.assertEqual(steps[4:], ["reset"])

    def test_nothing_in_the_environment_changes_whose_secrets_go(self):
        self.environment["PRESTO_SECRETS"] = "secrets/secrets.mog.py"
        _, calls = self.run_recipe("deploy")
        self.assertEqual([call for call in calls if "secrets.mog.py" in call], [])

    def test_a_cycle_backs_up_and_deploys_to_one_presto(self):
        status, calls = self.run_recipe("cycle")
        self.assertEqual(status, 0)
        self.assert_every_step_names_the_presto(calls)
        backup = next(number for number, call in enumerate(calls) if "mpremote fs cp -r :/ " in call)
        first_write = next(number for number, call in enumerate(calls) if call.endswith(" :secrets.py"))
        self.assertLess(backup, first_write)
        self.assertEqual(len(list((self.folder / "backups").glob(f"miasma-{IDENTIFIER}-*.tar.zst.age"))), 1)

    def test_a_soak_stays_with_one_presto_to_the_end(self):
        status, calls = self.run_recipe("soak")
        self.assertEqual(status, 0)
        self.assert_every_step_names_the_presto(calls)
        self.assertIn(f"host/presto_port.py {IDENTIFIER} mpremote fs cp {SECRETS_FILE} :secrets.py", calls)
        self.assertIn("request_count_reset()", calls[-3])
        self.assertEqual(calls[-1], f"host/serial_logger.py --port {IDENTIFIER}")

    def test_a_refused_deploy_leaves_miasma_running(self):
        """mpremote stops Miasma to do anything, a backup included, and only a reset would start it again."""
        for recipe in ("deploy", "cycle", "soak"):
            for refusal, last_call in (
                ({"secrets_status": 1}, "host/device_secrets.py"),
                ({"stage_status": 1}, "host/release.py stage"),
            ):
                (self.folder / "calls.txt").unlink(missing_ok=True)
                with self.subTest(recipe, refusal=refusal):
                    status, calls = self.run_recipe(recipe, **refusal)
                    self.assertNotEqual(status, 0)
                    self.assertTrue(calls[-1].startswith(last_call), calls)
                    self.assertEqual([call for call in calls if "mpremote" in call], [])


if __name__ == "__main__":
    unittest.main()
