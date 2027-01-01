"""Commit and push the code and the wiki together. Runs on the computer under CPython, never on the Presto.

docs/ is the project's GitHub wiki, a git repository of its own that the main repository holds as a submodule. A change
to a wiki page takes two commits: one in docs/, then one in the main repository that records docs/'s new commit as the
submodule's pointer. Pushing goes in the same order, wiki first, because until the wiki's commit is on GitHub the main
repository's pointer names a commit that nobody else can fetch. GitHub serves a wiki only from `master`, so that is the
wiki's branch.

`just commit <message> [wiki message]` runs commit_all(). It stages every change in each repository that has one, as
.gitignore allows, and commits the wiki first, with the wiki message or else the same message. When the main repository
holds a change beyond the pointer, it runs `just check` before it commits anything, so a failed check leaves both
repositories as they were. It refuses a path that must never be committed, such as secrets/secrets.bench.py, even when
.gitignore would let it through.

`just push` runs push_all(). It checks that the wiki commit that the main repository records is on the wiki's master,
pushes master to the wiki's remote, checks that the remote now holds that commit, and only then pushes the main
repository's branch. A rejected wiki push, such as one behind an edit made on github.com, stops before the main
repository.
"""

import argparse
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

WIKI_DIRECTORY = "docs"
WIKI_BRANCH = "master"
REMOTE = "origin"
GATE_COMMAND = ("just", "check")
# The one file in secrets/ that git tracks. It holds no values.
SECRETS_TEMPLATE = "secrets/secrets.devicename.example.py"


class SyncError(Exception):
    """A commit or push that stopped before it could leave the two repositories out of step."""


def run_git(directory: Path, *arguments: str, input_text: "str | None" = None) -> str:
    """Run git in `directory` and return its output, or raise SyncError with git's own message."""
    completed = subprocess.run(
        ["git", "-C", str(directory), *arguments], input=input_text, capture_output=True, text=True, check=False
    )
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise SyncError(f"`git {' '.join(arguments)}` failed in {directory}: {detail}")
    return completed.stdout


def is_ancestor(directory: Path, commit: str, reference: str) -> bool:
    """Whether `commit` is `reference` or comes before it. A reference that does not exist holds nothing."""
    completed = subprocess.run(
        ["git", "-C", str(directory), "merge-base", "--is-ancestor", commit, reference],
        capture_output=True,
        text=True,
        check=False,
    )
    # 0 means it is, 1 means it is not, and anything else means git could not tell, such as for an unknown commit.
    return completed.returncode == 0


def changed_paths(directory: Path) -> "list[str]":
    """Every path with a change, staged or not, untracked files included and ignored files left out."""
    output = run_git(directory, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries = output.split("\0")
    paths = []
    position = 0
    while position < len(entries):
        entry = entries[position]
        position += 1
        if not entry:
            continue
        status, path = entry[:2], entry[3:]
        paths.append(path)
        if status[0] in "RC":
            # A rename or copy names its original path in the next entry.
            position += 1
    return paths


def forbidden_reason(path: str) -> "str | None":
    """Why `path` must never be committed, or None when it may be."""
    parts = PurePosixPath(path).parts
    name = parts[-1] if parts else ""
    # Each Presto's own file, such as secrets/secrets.bench.py, and whatever an editor leaves beside it. They used to be
    # in src/, so one that turns up there again is refused too.
    in_secrets = parts[:1] == ("secrets",) and path != SECRETS_TEMPLATE
    if in_secrets or (parts[:1] == ("src",) and name.startswith("secrets")):
        return "it holds a Presto's credentials"
    if parts[:1] == ("backups",) and not name.endswith(".tar.zst.age"):
        return "only encrypted backups, *.tar.zst.age, may be committed"
    if parts[:1] == ("screenshots",):
        return "a screenshot can show the network's name"
    # .gitignore ignores .env and .env.* but keeps .env.example, a template with no values in it.
    if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
        return "it holds environment settings, which can include secrets"
    return None


def require_wiki(repository: Path) -> Path:
    wiki = repository / WIKI_DIRECTORY
    if not (wiki / ".git").exists():
        raise SyncError(f"{WIKI_DIRECTORY}/ holds no wiki checkout. Run `git submodule update --init`, then try again.")
    return wiki


def switch_wiki_to_master(wiki: Path) -> None:
    """Put the wiki on master, carrying its changes, or refuse when that would move it to another commit."""
    branch = run_git(wiki, "branch", "--show-current").strip()
    if branch == WIKI_BRANCH:
        return
    if branch:
        raise SyncError(
            f"{WIKI_DIRECTORY}/ is on branch {branch}, and GitHub serves the wiki only from {WIKI_BRANCH}. "
            f"Bring the change onto {WIKI_BRANCH} first."
        )
    head = run_git(wiki, "rev-parse", "HEAD").strip()
    master = subprocess.run(
        ["git", "-C", str(wiki), "rev-parse", "--verify", "--quiet", f"refs/heads/{WIKI_BRANCH}"],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    if head != master:
        raise SyncError(
            f"{WIKI_DIRECTORY}/ is not on {WIKI_BRANCH}: it sits on {head[:7]}, and {WIKI_BRANCH} is at "
            f"{master[:7] or 'nothing'}. Move the change onto {WIKI_BRANCH} first."
        )
    run_git(wiki, "switch", "--quiet", WIKI_BRANCH)


def commit_everything(directory: Path, message: str, label: str, report: "Callable[[str], None]") -> None:
    run_git(directory, "add", "--all")
    run_git(directory, "commit", "--quiet", "--file=-", input_text=message)
    report(f"{label}: committed {run_git(directory, 'log', '-1', '--format=%h %s').strip()}")


def default_gate(repository: Path) -> bool:
    """Run `just check` in the main repository, showing its output, and say whether it passed."""
    return subprocess.run(GATE_COMMAND, cwd=repository, check=False).returncode == 0


def commit_all(
    repository: Path,
    message: str,
    wiki_message: str,
    *,
    run_gate: "Callable[[Path], bool]",
    report: "Callable[[str], None]",
) -> None:
    """Commit every change in the wiki, then every change in the main repository, the new wiki pointer included."""
    if not message.strip():
        raise SyncError("give a commit message")
    wiki_message = wiki_message if wiki_message.strip() else message
    wiki = require_wiki(repository)

    wiki_paths = changed_paths(wiki)
    code_paths = [path for path in changed_paths(repository) if path != WIKI_DIRECTORY]
    refused = [
        f"{label}{path} ({reason})"
        for label, paths in (("", code_paths), (f"{WIKI_DIRECTORY}/", wiki_paths))
        for path in paths
        if (reason := forbidden_reason(path)) is not None
    ]
    if refused:
        raise SyncError("refusing to commit " + "; ".join(refused))

    if not wiki_paths and not changed_paths(repository):
        report("nothing to commit in the wiki or the code")
        return
    if wiki_paths:
        switch_wiki_to_master(wiki)
    if code_paths and not run_gate(repository):
        raise SyncError("just check failed, so nothing was committed")

    if wiki_paths:
        commit_everything(wiki, wiki_message, "wiki", report)
    if changed_paths(repository):
        commit_everything(repository, message, "main", report)


def push_all(repository: Path, *, report: "Callable[[str], None]", remote: str = REMOTE) -> None:
    """Push the wiki's master, then the main repository's branch, once the wiki holds the commit that it records."""
    wiki = require_wiki(repository)
    branch = run_git(repository, "branch", "--show-current").strip()
    if not branch:
        raise SyncError("the main repository is on no branch, so there is no branch to push")
    recorded = run_git(repository, "rev-parse", f"HEAD:{WIKI_DIRECTORY}").strip()
    if not is_ancestor(wiki, recorded, f"refs/heads/{WIKI_BRANCH}"):
        raise SyncError(
            f"the main repository records wiki commit {recorded[:7]}, which is not on the wiki's {WIKI_BRANCH}, "
            "so GitHub would never show it. Nothing was pushed."
        )

    report(f"wiki: pushing {WIKI_BRANCH} to {remote}")
    try:
        run_git(wiki, "push", "--quiet", remote, WIKI_BRANCH)
    except SyncError as error:
        raise SyncError(
            f"the wiki's push failed, so the main repository was not pushed. If the wiki holds edits made on "
            f"github.com, run `git -C {WIKI_DIRECTORY} pull --rebase {remote} {WIKI_BRANCH}`, then `just commit` "
            f"and `just push` again. {error}"
        ) from None
    if not is_ancestor(wiki, recorded, f"refs/remotes/{remote}/{WIKI_BRANCH}"):
        raise SyncError(f"the wiki's remote still lacks commit {recorded[:7]}, so the main repository was not pushed")

    report(f"main: pushing {branch} to {remote}")
    run_git(repository, "push", "--quiet", remote, branch)

    left_behind = [label for label, directory in (("main", repository), ("wiki", wiki)) if changed_paths(directory)]
    if left_behind:
        report(f"uncommitted changes stay behind in: {', '.join(left_behind)}")
    report("pushed")


def main(arguments: "Sequence[str]") -> int:
    parser = argparse.ArgumentParser(description="Commit or push the code and the docs/ wiki together.")
    actions = parser.add_subparsers(dest="action", required=True)
    commit_parser = actions.add_parser("commit", help="commit every change in the wiki, then in the main repository")
    commit_parser.add_argument("--message", required=True, help="the commit message, for both unless --wiki-message")
    commit_parser.add_argument("--wiki-message", default="", help="the wiki's own commit message")
    actions.add_parser("push", help="push the wiki's master, then the main repository's branch")
    options = parser.parse_args(arguments)

    def report(message: str) -> None:
        print(message, flush=True)

    try:
        repository = Path(run_git(Path.cwd(), "rev-parse", "--show-toplevel").strip())
        if options.action == "commit":
            commit_all(repository, options.message, options.wiki_message, run_gate=default_gate, report=report)
        else:
            push_all(repository, report=report)
    except SyncError as error:
        print(f"{options.action}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
