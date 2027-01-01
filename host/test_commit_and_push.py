"""Tests for host/commit_and_push.py. Run on the computer with `just test-host`, never on the Presto.

Each test builds real repositories in a temporary folder: a bare wiki remote on `master`, a bare main remote on `main`,
and a clone of the main repository that holds the wiki as the `docs` submodule. Git runs with no global or system
configuration, so the tests ignore this computer's settings.
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from commit_and_push import WIKI_DIRECTORY, SyncError, commit_all, push_all

REPOSITORY = Path(__file__).resolve().parent.parent
ISOLATED_GIT_ENVIRONMENT = {
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    # git refuses local paths as submodule sources unless the file protocol is allowed.
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "protocol.file.allow",
    "GIT_CONFIG_VALUE_0": "always",
}


def git(directory: Path, *arguments: str) -> str:
    completed = subprocess.run(["git", "-C", str(directory), *arguments], capture_output=True, text=True, check=True)
    return completed.stdout.strip()


class FakeGate:
    """Stands in for `just check`, recording each run and passing unless told to fail."""

    def __init__(self, passes: bool = True):
        self.passes = passes
        self.runs = 0

    def __call__(self, repository: Path) -> bool:
        self.runs += 1
        return self.passes


class Repositories(unittest.TestCase):
    """Builds the remotes and the checkout that every test works on."""

    def setUp(self):
        environment = mock.patch.dict(os.environ, ISOLATED_GIT_ENVIRONMENT)
        environment.start()
        self.addCleanup(environment.stop)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)

        self.wiki_remote = root / "project.wiki.git"
        self.main_remote = root / "project.git"
        git(root, "init", "--quiet", "--bare", "--initial-branch=master", str(self.wiki_remote))
        git(root, "init", "--quiet", "--bare", "--initial-branch=main", str(self.main_remote))

        seed = root / "seed-wiki"
        git(root, "clone", "--quiet", str(self.wiki_remote), str(seed))
        (seed / "Home.md").write_text("Welcome.\n")
        git(seed, "add", "Home.md")
        git(seed, "commit", "--quiet", "--message", "Initial Home page")
        git(seed, "push", "--quiet", "origin", "master")

        self.checkout = root / "project"
        git(root, "clone", "--quiet", str(self.main_remote), str(self.checkout))
        git(self.checkout, "switch", "--quiet", "--create", "main")
        (self.checkout / "README.md").write_text("# Project\n")
        (self.checkout / ".gitignore").write_text("/ignored/\n")
        git(self.checkout, "add", "README.md", ".gitignore")
        git(self.checkout, "submodule", "--quiet", "add", str(self.wiki_remote), WIKI_DIRECTORY)
        git(self.checkout, "commit", "--quiet", "--message", "Add the wiki")
        git(self.checkout, "push", "--quiet", "origin", "main")
        # `git submodule update` leaves the wiki on no branch, as a fresh checkout does.
        git(self.wiki, "switch", "--quiet", "--detach", "master")

        self.reports: list[str] = []

    @property
    def wiki(self) -> Path:
        return self.checkout / WIKI_DIRECTORY

    def report(self, message: str) -> None:
        self.reports.append(message)

    def commit(self, message: str = "Change the code", wiki_message: str = "", gate: "FakeGate | None" = None):
        return commit_all(self.checkout, message, wiki_message, run_gate=gate or FakeGate(), report=self.report)

    def head_message(self, directory: Path) -> str:
        return git(directory, "log", "-1", "--format=%B")

    def commit_count(self, directory: Path, reference: str = "HEAD") -> int:
        return int(git(directory, "rev-list", "--count", reference))

    def recorded_wiki_commit(self) -> str:
        return git(self.checkout, "rev-parse", "HEAD:" + WIKI_DIRECTORY)


class CommitTest(Repositories):
    def test_commits_a_wiki_change_then_the_pointer_without_the_gate(self):
        (self.wiki / "Hardware.md").write_text("The bill of materials.\n")
        gate = FakeGate()

        self.commit("📝 docs: add Hardware", "📝 docs: add the Hardware page", gate)

        self.assertEqual(git(self.wiki, "branch", "--show-current"), "master")
        self.assertEqual(self.head_message(self.wiki), "📝 docs: add the Hardware page")
        self.assertEqual(self.head_message(self.checkout), "📝 docs: add Hardware")
        self.assertEqual(self.recorded_wiki_commit(), git(self.wiki, "rev-parse", "HEAD"))
        self.assertEqual(gate.runs, 0)
        self.assertEqual(git(self.checkout, "status", "--porcelain"), "")
        self.assertEqual(git(self.wiki, "status", "--porcelain"), "")

    def test_commits_code_alone_after_the_gate(self):
        (self.checkout / "main.py").write_text("print('hello')\n")
        wiki_commits = self.commit_count(self.wiki)
        gate = FakeGate()

        self.commit("✨ feat: say hello", gate=gate)

        self.assertEqual(gate.runs, 1)
        self.assertEqual(self.head_message(self.checkout), "✨ feat: say hello")
        self.assertIn("main.py", git(self.checkout, "show", "--name-only", "--format=", "HEAD").split())
        self.assertEqual(self.commit_count(self.wiki), wiki_commits)

    def test_commits_both_and_uses_the_message_for_the_wiki_when_no_wiki_message_is_given(self):
        (self.checkout / "main.py").write_text("print('hello')\n")
        (self.wiki / "Home.md").write_text("Welcome back.\n")

        self.commit("✨ feat: say hello\n\nA longer body, with 'quotes' and \"double quotes\".")

        expected = "✨ feat: say hello\n\nA longer body, with 'quotes' and \"double quotes\"."
        self.assertEqual(self.head_message(self.wiki), expected)
        self.assertEqual(self.head_message(self.checkout), expected)
        changed = git(self.checkout, "show", "--name-only", "--format=", "HEAD").split()
        self.assertEqual(sorted(changed), [WIKI_DIRECTORY, "main.py"])

    def test_does_nothing_when_neither_repository_changed(self):
        main_commits = self.commit_count(self.checkout)
        wiki_commits = self.commit_count(self.wiki)
        gate = FakeGate()

        self.commit(gate=gate)

        self.assertEqual(self.commit_count(self.checkout), main_commits)
        self.assertEqual(self.commit_count(self.wiki), wiki_commits)
        self.assertEqual(gate.runs, 0)
        self.assertIn("nothing to commit", " ".join(self.reports))

    def test_a_failed_gate_commits_nothing_in_either_repository(self):
        (self.checkout / "main.py").write_text("print('hello')\n")
        (self.wiki / "Home.md").write_text("Welcome back.\n")
        main_commits = self.commit_count(self.checkout)
        wiki_commits = self.commit_count(self.wiki)

        with self.assertRaisesRegex(SyncError, "just check failed"):
            self.commit(gate=FakeGate(passes=False))

        self.assertEqual(self.commit_count(self.checkout), main_commits)
        self.assertEqual(self.commit_count(self.wiki), wiki_commits)

    def test_refuses_a_wiki_that_sits_on_another_commit(self):
        (self.wiki / "Home.md").write_text("Welcome back.\n")
        git(self.wiki, "commit", "--quiet", "--all", "--message", "Detached work")
        (self.wiki / "Home.md").write_text("Welcome again.\n")

        with self.assertRaisesRegex(SyncError, "not on master"):
            self.commit()

    def test_refuses_a_wiki_on_another_branch(self):
        git(self.wiki, "switch", "--quiet", "--create", "draft")
        (self.wiki / "Home.md").write_text("Welcome back.\n")

        with self.assertRaisesRegex(SyncError, "on branch draft"):
            self.commit()

    def test_refuses_to_commit_a_secrets_file_that_git_does_not_ignore(self):
        """The last two are what an editor leaves beside a file. src/ is where the files used to be."""
        main_commits = self.commit_count(self.checkout)
        for path in (
            "secrets/secrets.bench.py",
            "secrets/mog.py",
            "src/secrets.py",
            "src/secrets.bench.py",
            "secrets/secrets.mog.py.bak",
            "secrets/.secrets.mog.py.swp",
        ):
            with self.subTest(path):
                secrets_file = self.checkout / path
                secrets_file.parent.mkdir(exist_ok=True)
                secrets_file.write_text("WIFI_PASSWORD = 'x'\n")

                with self.assertRaisesRegex(SyncError, re.escape(path)):
                    self.commit()

                self.assertEqual(self.commit_count(self.checkout), main_commits)
                self.assertEqual(git(self.checkout, "diff", "--cached", "--name-only"), "")
                secrets_file.unlink()

    def test_commits_the_template_for_secrets(self):
        (self.checkout / "secrets").mkdir()
        (self.checkout / "secrets" / "secrets.devicename.example.py").write_text("WIFI_PASSWORD = ''\n")

        self.commit()

        committed = git(self.checkout, "show", "--name-only", "--format=", "HEAD").split()
        self.assertIn("secrets/secrets.devicename.example.py", committed)

    def test_git_ignores_every_secrets_file_and_takes_what_holds_none(self):
        """This asks the repository's own .gitignore, which has to hold before `just commit` is ever run."""
        paths = {
            "secrets/secrets.mog.py": True,
            "secrets/mog.py": True,
            "secrets/secrets.mog.py.bak": True,
            "src/secrets.py": True,
            "src/secrets.bench.py": True,
            "secrets/secrets.devicename.example.py": False,
            "config/config.json": False,
            "config/config.example.json": False,
        }
        shutil.copy(REPOSITORY / ".gitignore", self.checkout / ".gitignore")
        for path, is_ignored in paths.items():
            with self.subTest(path):
                finished = subprocess.run(
                    ["git", "check-ignore", "--quiet", "--no-index", path], cwd=self.checkout, check=False
                )
                self.assertEqual(finished.returncode == 0, is_ignored)

    def test_refuses_an_env_file_that_git_does_not_ignore(self):
        (self.checkout / ".env.local").write_text("TOKEN=x\n")

        with self.assertRaisesRegex(SyncError, r"\.env\.local"):
            self.commit()

    def test_commits_the_env_example_that_the_repository_tracks(self):
        (self.checkout / ".env.example").write_text("# Environment example\n")

        self.commit("🔧 chore(env): add .env.example")

        self.assertIn(".env.example", git(self.checkout, "show", "--name-only", "--format=", "HEAD").split())

    def test_leaves_ignored_files_alone(self):
        (self.checkout / "ignored").mkdir()
        (self.checkout / "ignored" / "notes.txt").write_text("private\n")
        (self.checkout / "main.py").write_text("print('hello')\n")

        self.commit()

        self.assertNotIn("ignored/notes.txt", git(self.checkout, "show", "--name-only", "--format=", "HEAD").split())

    def test_refuses_an_empty_message(self):
        (self.checkout / "main.py").write_text("print('hello')\n")

        with self.assertRaisesRegex(SyncError, "commit message"):
            self.commit("  \n")

    def test_refuses_a_checkout_without_the_wiki(self):
        git(self.checkout, "submodule", "--quiet", "deinit", "--force", WIKI_DIRECTORY)

        with self.assertRaisesRegex(SyncError, "git submodule update --init"):
            self.commit()


class PushTest(Repositories):
    def remote_head(self, remote: Path, branch: str) -> str:
        return git(remote, "rev-parse", branch)

    def test_pushes_the_wiki_then_the_code(self):
        (self.checkout / "main.py").write_text("print('hello')\n")
        (self.wiki / "Home.md").write_text("Welcome back.\n")
        self.commit()

        push_all(self.checkout, report=self.report)

        self.assertEqual(self.remote_head(self.wiki_remote, "master"), git(self.wiki, "rev-parse", "master"))
        self.assertEqual(self.remote_head(self.main_remote, "main"), git(self.checkout, "rev-parse", "HEAD"))
        wiki_report = next(index for index, line in enumerate(self.reports) if "wiki" in line and "push" in line)
        main_report = next(index for index, line in enumerate(self.reports) if "main" in line and "push" in line)
        self.assertLess(wiki_report, main_report)

    def test_refuses_when_the_recorded_wiki_commit_is_not_on_master(self):
        git(self.wiki, "switch", "--quiet", "--create", "draft")
        (self.wiki / "Home.md").write_text("Draft.\n")
        git(self.wiki, "commit", "--quiet", "--all", "--message", "Draft")
        git(self.checkout, "commit", "--quiet", "--all", "--message", "Point at the draft")
        main_before = self.remote_head(self.main_remote, "main")
        wiki_before = self.remote_head(self.wiki_remote, "master")

        with self.assertRaisesRegex(SyncError, "not on the wiki's master"):
            push_all(self.checkout, report=self.report)

        self.assertEqual(self.remote_head(self.main_remote, "main"), main_before)
        self.assertEqual(self.remote_head(self.wiki_remote, "master"), wiki_before)

    def test_a_rejected_wiki_push_stops_the_code_push(self):
        other = self.checkout.parent / "other-wiki"
        git(self.checkout.parent, "clone", "--quiet", str(self.wiki_remote), str(other))
        (other / "Home.md").write_text("Edited on the web.\n")
        git(other, "commit", "--quiet", "--all", "--message", "Web edit")
        git(other, "push", "--quiet", "origin", "master")
        (self.wiki / "Home.md").write_text("Edited here.\n")
        self.commit()
        main_before = self.remote_head(self.main_remote, "main")

        with self.assertRaisesRegex(SyncError, "pull"):
            push_all(self.checkout, report=self.report)

        self.assertEqual(self.remote_head(self.main_remote, "main"), main_before)

    def test_refuses_a_detached_main_checkout(self):
        git(self.checkout, "switch", "--quiet", "--detach")

        with self.assertRaisesRegex(SyncError, "no branch"):
            push_all(self.checkout, report=self.report)

    def test_reports_uncommitted_changes_that_stay_behind(self):
        (self.checkout / "main.py").write_text("print('hello')\n")

        push_all(self.checkout, report=self.report)

        self.assertTrue(any("uncommitted" in line for line in self.reports), self.reports)


if __name__ == "__main__":
    unittest.main()
