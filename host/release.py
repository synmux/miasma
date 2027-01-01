"""Build a release of Miasma, and put it where a Presto finds it. Runs on the computer under CPython, never on the
Presto.

A release is every file that the application needs: the package and the pictures in src/, the third-party drivers and
their licences in stubs/drivers/, and Miasma's own licence. Its sequence is the time at which it was built, and a Presto
takes only a higher one than it has tried. docs/Over-the-air-updates.md describes the design, and `miasma.manifest` and
`miasma.installer` read what this writes.

It does four jobs:

- `just deploy` runs `stage`, which lays out the boot stage and the factory release in a folder, for mpremote to copy.
- `just release bench` runs `publish`, which puts a pack in the bucket, and a manifest for the bench Presto.
- `just release mog` runs `promote`, which offers Mog's Presto the release that the bench one has confirmed.
- `just config` runs `publish_config`, which puts the config file there without a release: for both Prestos, or for the
  one that it names.

Each Presto reads its config file beside its manifest, and both copies come from remote/config.json, which
`host/config_file.py` checks. `publish` and `promote` take it along, and Mog's Presto gets only what the bench one has.

`stage` and `publish` both stop unless this computer's clock agrees with the network's, because a release from the
future would stand in the way of every later one. The update keys, and what opens the bucket and the broker, come from
the environment. `op run` fills them in from 1Password, as .env.example describes.

Each Presto has a name, `bench` or `mog`, which is its folder in the bucket and its name in the config file's `devices`.
`stage` refuses the secrets of one Presto for the other, and `promote` waits for the bench one's own word.
"""

import argparse
import ast
import gzip
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from bucket import USER_AGENT, Bucket, BucketError
from commit_and_push import WIKI_DIRECTORY, SyncError, changed_paths, run_git
from config_file import ConfigFileError, difference, read_config_file
from network_clock import ClockCheckError, require_good_clock
from presto_port import PortNotFoundError, list_ports, require_identifier
from presto_reports import (
    ReportError,
    SharedNameError,
    connect,
    device_names,
    identifier_of,
    read_broker,
    wait_for_confirmation,
)

# The value of `version.PIMORONI_PICO_SHA` on a Presto that runs firmware v2.0.0. Change it with the firmware, as "Update
# the firmware" in docs/The-Presto.md describes. A Presto refuses a release for any other.
FIRMWARE = "b96a8cbe3ff0b22213141e3d3810e8217a288b89"  # DevSkim: ignore DS173237
# The pack in a manifest that is for the Presto itself.
TARGET = "presto"
# Each Presto has a folder in the bucket with its own manifest, signed with its own key. The config file's `devices`
# gives the Prestos the same names.
BENCH = "bench"
MOG = "mog"
# What `just config` is for when it gets no name.
EVERY_PRESTO = "all"
# The live config file in the checkout, which git ignores, and its name in each Presto's folder, as `miasma.credentials`
# has it.
CONFIG_PATH = "remote/config.json"
CONFIG_FILE_NAME = "config.json"

PACK_CACHE_RULE = "public, max-age=31536000, immutable"
# For the files that a new one replaces: a cache must ask whether it has the newest.
REPLACED_CACHE_RULE = "no-cache"
TIMEOUT_SECONDS = 60
# How often, and after how many seconds each time, to look for a file that was just published.
PUBLIC_TRIES = 5
PUBLIC_WAIT_SECONDS = 3.0

Report = Callable[[str], object]


class ReleaseError(Exception):
    """A release that must not go out, for a reason that you can act on. Never holds a key."""


@dataclass(frozen=True)
class ReleaseFile:
    """One file, at its path inside the release."""

    path: str
    content: bytes


@dataclass(frozen=True)
class Release:
    """Every file of a release, and what the manifest says about them all."""

    sequence: int
    version: str
    commit: str
    firmware: str
    files: "list[ReleaseFile]"


@dataclass
class Updates:
    """Where releases go. `address` is what the Prestos see of the bucket, and `keys` holds each one's update key."""

    address: str
    bucket: Bucket
    keys: "dict[str, str]"


# ─── Building ────────────────────────────────────────────────────────────────


def tracked_files(repository: Path, folder: str) -> "list[str]":
    """Return every file in `folder` that git has or would take, new ones included, in order. .gitignore keeps
    src/secrets.py out, and this refuses a file that looks like another copy of it, and a package or a module that would
    come before the Presto's own."""
    listing = run_git(repository, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", folder)
    paths = sorted({path for path in listing.split("\0") if path and (repository / path).is_file()})
    for path in paths:
        if path != "src/secrets.example.py" and any(
            part.lower().startswith("secrets") for part in PurePosixPath(path).parts
        ):
            raise ReleaseError(f"{path} may hold credentials, and git does not ignore it. Move it out of {folder}/.")
    return paths


def _without_wiki(paths: "list[str]") -> "list[str]":
    return [path for path in paths if path != WIKI_DIRECTORY]


def _version(repository: Path) -> str:
    text = (repository / "src/miasma/__init__.py").read_text(encoding="utf-8")
    found = re.search(r'^VERSION = "([^"]+)"$', text, re.MULTILINE)
    if found is None:
        raise ReleaseError("src/miasma/__init__.py has no VERSION")
    return found.group(1)


def build_release(repository: Path, sequence: int) -> Release:
    """Build a release from the files in the checkout, uncommitted ones included."""
    version = _version(repository)
    commit = run_git(repository, "rev-parse", "--short", "HEAD").strip()
    if _without_wiki(changed_paths(repository)):
        commit += "-dirty"
    about = {"sequence": sequence, "version": version, "commit": commit, "firmware": FIRMWARE}
    # The boot stage reads the factory release's sequence here.
    files = [ReleaseFile("release.json", json.dumps(about, indent=2).encode() + b"\n")]
    sources = {"LICENSE": "LICENSE"}
    for path in tracked_files(repository, "src"):
        # The boot stage takes main.py's place, and the template is for people.
        if path not in ("src/main.py", "src/secrets.example.py"):
            sources[path.removeprefix("src/")] = path
    for path in tracked_files(repository, "stubs/drivers"):
        sources["lib/" + path.removeprefix("stubs/drivers/")] = path
    files += [ReleaseFile(path, (repository / source).read_bytes()) for path, source in sources.items()]
    return Release(sequence, version, commit, FIRMWARE, files)


def pack_release(release: Release) -> bytes:
    """Return every file joined end to end and compressed. The same release always gives the same bytes."""
    return gzip.compress(b"".join(each.content for each in release.files), compresslevel=9, mtime=0)


def manifest_body(release: Release, pack: bytes) -> bytes:
    """Return the manifest for `release` and its pack, still unsigned."""
    fields = {
        "sequence": release.sequence,
        "version": release.version,
        "commit": release.commit,
        "firmware": release.firmware,
        "packs": [
            {
                "target": TARGET,
                "path": f"packs/{release.sequence}.gz",
                "size": len(pack),
                "sha256": hashlib.sha256(pack).hexdigest(),
                "files": [
                    {"path": each.path, "size": len(each.content), "sha256": hashlib.sha256(each.content).hexdigest()}
                    for each in release.files
                ],
            }
        ],
    }
    return json.dumps(fields, separators=(",", ":")).encode()


def _signature(body: bytes, key: str) -> bytes:
    return hmac.new(key.encode(), body, hashlib.sha256).hexdigest().encode()


def sign(body: bytes, key: str) -> bytes:
    """Return the manifest as a Presto reads it: the signature, a line end, and the body."""
    return _signature(body, key) + b"\n" + body


def read_signed(content: bytes, key: str) -> dict:
    """Return the fields of a signed manifest. Raises ReleaseError if `key` did not sign it."""
    signature, _, body = content.partition(b"\n")
    if not hmac.compare_digest(signature, _signature(body, key)):
        raise ReleaseError("the manifest is not signed with the key that this computer has for it")
    return json.loads(body)


# ─── Publishing ──────────────────────────────────────────────────────────────


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Miasma's own HTTP client follows no redirect, so nothing behind one reaches a Presto."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_open_url = urllib.request.build_opener(_NoRedirects).open


def fetch_public(url: str) -> "bytes | None":
    """Return what a Presto would get from `url`, or None if there is nothing. Raises ReleaseError for a redirect."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with _open_url(request, timeout=TIMEOUT_SECONDS) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        with error:
            if error.code == 404:
                return None
            raise ReleaseError(f"{url}: HTTP {error.code}") from None
    except (OSError, ValueError) as error:
        raise ReleaseError(f"{url}: {error}") from None


def _require_public(updates: Updates, path: str, content: bytes, wait: "Callable[[float], object]") -> None:
    """Raise ReleaseError unless the Prestos see `content` at `path`."""
    url = f"{updates.address}/{path}"
    for attempt in range(PUBLIC_TRIES):
        if attempt:
            wait(PUBLIC_WAIT_SECONDS)
        if fetch_public(url) == content:
            return
    raise ReleaseError(f"{url} does not serve what was just put in the bucket")


def _published(updates: Updates, device: str) -> "tuple[dict, bytes] | None":
    """Return what `device` is offered now, as the manifest's fields and its bytes, or None if that is nothing."""
    path = f"{device}/manifest.json"
    content = updates.bucket.get(path)
    if content is None:
        return None
    try:
        return read_signed(content, updates.keys[device]), content
    except ReleaseError as error:
        raise ReleaseError(f"{path}: {error}") from None


def _put_manifest(updates: Updates, device: str, body: bytes, wait: "Callable[[float], object]") -> None:
    path = f"{device}/manifest.json"
    content = sign(body, updates.keys[device])
    updates.bucket.put(path, content, "text/plain; charset=utf-8", REPLACED_CACHE_RULE)
    _require_public(updates, path, content, wait)


def _read_config(repository: Path, updates: Updates, device: str) -> bytes:
    """Return the config file for `device`, once nothing speaks against it. Raises ConfigFileError for a file that no
    Presto could use, ReportError for one that doesn't name both Prestos, and ReleaseError for one that would reach Mog's
    Presto before the bench one."""
    content = read_config_file(repository / CONFIG_PATH)
    for name in (BENCH, MOG):
        identifier_of(name, content)
    if device == MOG and updates.bucket.get(f"{BENCH}/{CONFIG_FILE_NAME}") != content:
        raise ReleaseError(
            f"{BENCH} has not had this {CONFIG_FILE_NAME}. Run `just config {BENCH}`, and see that it works there first"
        )
    return content


def _put_config(
    updates: Updates, device: str, content: bytes, report: Report, wait: "Callable[[float], object]"
) -> None:
    """Put the config file where `device` reads it, and say first what that changes."""
    path = f"{device}/{CONFIG_FILE_NAME}"
    live = updates.bucket.get(path)
    if live == content:
        # An earlier try may have put it there and then found that no Presto sees it.
        _require_public(updates, path, content, wait)
        report(f"{path} is already the same as {CONFIG_PATH}")
        return
    report(difference(path, live, content))
    updates.bucket.put(path, content, "application/json", REPLACED_CACHE_RULE)
    _require_public(updates, path, content, wait)
    report(f"{device} has a new config file. It checks every ten minutes, or when it gets `check_config`.")


def publish_config(
    repository: Path,
    updates: Updates,
    device: str,
    report: Report = print,
    wait: "Callable[[float], object]" = time.sleep,
) -> None:
    """Put remote/config.json where `device` reads it, without a release."""
    _put_config(updates, device, _read_config(repository, updates, device), report, wait)


def _now() -> int:
    return int(time.time())


def publish(
    repository: Path,
    updates: Updates,
    now: "Callable[[], int]" = _now,
    check_clock: "Callable[[], object]" = require_good_clock,
    report: Report = print,
    wait: "Callable[[float], object]" = time.sleep,
) -> None:
    """Build a release from a checkout without uncommitted changes, and offer it to the bench Presto, with the config
    file that is there now."""
    changes = _without_wiki(changed_paths(repository))
    if changes:
        raise ReleaseError(f"the checkout has uncommitted changes, and a release comes from a commit: {changes}")
    check_clock()
    config = _read_config(repository, updates, BENCH)
    sequence = now()
    before = _published(updates, BENCH)
    if before is not None and before[0]["sequence"] >= sequence:
        raise ReleaseError(f"release {before[0]['sequence']} is already published, and {sequence} is not newer")
    release = build_release(repository, sequence)
    pack = pack_release(release)
    body = manifest_body(release, pack)
    pack_path = f"packs/{sequence}.gz"
    report(
        f"release {sequence}: {release.version} from {release.commit}, {len(release.files)} files, {len(pack)} bytes"
    )
    # The pack first, and then a look at it from outside, so that no Presto reads of a pack that it cannot fetch.
    updates.bucket.put(pack_path, pack, "application/gzip", PACK_CACHE_RULE)
    _require_public(updates, pack_path, pack, wait)
    _put_config(updates, BENCH, config, report, wait)
    _put_manifest(updates, BENCH, body, wait)
    report(f"{BENCH} is offered release {sequence}. It checks every six hours, or when it gets `check_update`.")


def promote(
    repository: Path,
    updates: Updates,
    wait_for_confirmation: "Callable[[int], object]",
    report: Report = print,
    wait: "Callable[[float], object]" = time.sleep,
) -> None:
    """Offer Mog's Presto the release that the bench one is offered, once that one has reported it as confirmed, with
    the config file that the bench one has. The pack and the manifest's fields stay the same, and only the key differs."""
    _read_config(repository, updates, MOG)
    bench = _published(updates, BENCH)
    if bench is None:
        raise ReleaseError(f"nothing is published for {BENCH}, so there is nothing to promote")
    fields, content = bench
    sequence = fields["sequence"]
    before = _published(updates, MOG)
    if before is not None and before[0]["sequence"] >= sequence:
        raise ReleaseError(f"release {before[0]['sequence']} is already published for {MOG}")
    for pack in fields["packs"]:
        found = fetch_public(f"{updates.address}/{pack['path']}")
        if found is None or hashlib.sha256(found).hexdigest() != pack["sha256"]:
            raise ReleaseError(f"{pack['path']} is not the pack that the manifest names")
    report(f"release {sequence}: {fields['version']} from {fields['commit']}. Waiting for {BENCH} to confirm it")
    wait_for_confirmation(sequence)
    # Read again, because `just config` may have put a newer file up during the wait.
    _put_config(updates, MOG, _read_config(repository, updates, MOG), report, wait)
    _put_manifest(updates, MOG, content.partition(b"\n")[2], wait)
    report(f"{MOG} is offered release {sequence}. It checks every six hours, or when it gets `check_update`.")


# ─── Deploying over USB ──────────────────────────────────────────────────────


def _update_settings(secrets: Path) -> "tuple[str, str]":
    """Return the update address and key in a secrets.py. Raises ReleaseError unless it has both. It reads the file
    without running it, and says nothing about what else the file holds."""
    values = {"UPDATE_URL": "", "UPDATE_KEY": ""}
    try:
        statements = ast.parse(secrets.read_text(encoding="utf-8")).body
    except SyntaxError as error:
        raise ReleaseError(f"{secrets.name} is no Python: line {error.lineno}") from None
    for statement in statements:
        if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Constant):
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id in values:
                    values[target.id] = str(statement.value.value)
    if not any(values.values()):
        raise ReleaseError(
            f"{secrets.name} has no UPDATE_URL and no UPDATE_KEY. That Presto would get no updates and no config file, "
            "which is beside them, so it would send its telemetry and its log to the default broker, which is public"
        )
    if not all(values.values()):
        raise ReleaseError(f"{secrets.name} has only one of UPDATE_URL and UPDATE_KEY, and updates need both")
    return values["UPDATE_URL"], values["UPDATE_KEY"]


def _check_secrets_fit(secrets: Path, address: str, presto: str, report: Report) -> None:
    """Raise ReleaseError if the secrets file is for another Presto than `presto`, the identifier of the one that is
    plugged in. Its update address says which it is for. The config file beside the updates says what the Presto is
    called, and when it cannot, this only warns, because a deploy is also the way to mend a Presto. A file that gives two
    Prestos one name raises too, because a name in it may be the wrong one."""
    config_url = f"{address.rpartition('/')[0]}/{CONFIG_FILE_NAME}"
    try:
        content = fetch_public(config_url)
        if content is None:
            raise ReportError(f"there is nothing at {config_url}. Put the config file there with `just config`")
        name = device_names(content).get(presto)
        problem = f"{config_url} has no name for it"
    except SharedNameError as error:
        raise ReleaseError(f"{error}, so nothing says whose {secrets.name} is. Mend {config_url} first") from None
    except (ReleaseError, ReportError) as error:
        name, problem = None, str(error)
    if name is None:
        report(f"warning: nothing says whether {secrets.name} is for Presto {presto}: {problem}")
        return
    folder = PurePosixPath(urllib.parse.urlsplit(address).path).parent.name
    if name != folder:
        raise ReleaseError(
            f"{secrets.name} is for {folder}, and Presto {presto} is {name}. Name its own file in PRESTO_SECRETS, or "
            "the other Presto in PRESTO_PORT"
        )
    report(f"{secrets.name} is for {folder}, and so is Presto {presto}")


def stage(
    repository: Path,
    directory: Path,
    secrets: "Path | None" = None,
    presto: "str | None" = None,
    now: "Callable[[], int]" = _now,
    check_clock: "Callable[[], object]" = require_good_clock,
    report: Report = print,
) -> None:
    """Lay out what `just deploy` copies to the flash in `directory`: the boot stage, and the checkout as the factory
    release. `secrets` is the secrets.py that goes with them, which says what that Presto is offered already and which
    one it is. `presto` is the identifier of the one that is plugged in, if it is known."""
    check_clock()
    sequence = now()
    if secrets is not None:
        address, key = _update_settings(secrets)
        if presto is not None:
            _check_secrets_fit(secrets, address, presto, report)
        content = fetch_public(address)
        published = 0 if content is None else read_signed(content, key)["sequence"]
        if published >= sequence:
            raise ReleaseError(f"release {published} is already published for this Presto, and {sequence} is not newer")
    release = build_release(repository, sequence)
    files = {path.removeprefix("boot/"): (repository / path).read_bytes() for path in tracked_files(repository, "boot")}
    files.update({f"factory/{each.path}": each.content for each in release.files})
    for path, content in files.items():
        (directory / path).parent.mkdir(parents=True, exist_ok=True)
        (directory / path).write_bytes(content)
    report(f"factory release {sequence}: {release.version} from {release.commit}, {len(release.files)} files")
    if secrets is None:
        report("no secrets file here, so the Presto keeps the one it has")


# ─── Command line ────────────────────────────────────────────────────────────


def _setting(environment: "Mapping[str, str]", name: str) -> str:
    value = environment.get(name, "").strip()
    if not value or value.startswith("op://"):
        raise ReleaseError(f"{name} is not set. Copy .env.example to .env and fill it in, and run this through `just`.")
    return value


def _https_setting(environment: "Mapping[str, str]", name: str) -> str:
    value = _setting(environment, name).rstrip("/")
    if not value.startswith("https://"):
        raise ReleaseError(f"{name} must start with https://")
    return value


def updates_from(environment: "Mapping[str, str]") -> Updates:
    """Return where releases go, as the environment has it."""
    return Updates(
        address=_https_setting(environment, "MIASMA_UPDATES_URL"),
        bucket=Bucket(
            _https_setting(environment, "MIASMA_R2_ENDPOINT"),
            _setting(environment, "MIASMA_R2_BUCKET"),
            _setting(environment, "MIASMA_R2_ACCESS_KEY_ID"),
            _setting(environment, "MIASMA_R2_SECRET_ACCESS_KEY"),
        ),
        keys={
            BENCH: _setting(environment, "MIASMA_UPDATE_KEY_BENCH"),
            MOG: _setting(environment, "MIASMA_UPDATE_KEY_MOG"),
        },
    )


def confirmation_from(environment: "Mapping[str, str]") -> "Callable[[int], object]":
    """Return what waits for the bench Presto to report a release as confirmed, on the broker that its config file
    names."""
    config_url = f"{_https_setting(environment, 'MIASMA_UPDATES_URL')}/{BENCH}/{CONFIG_FILE_NAME}"
    username = _setting(environment, "MIASMA_MQTT_USERNAME")
    password = _setting(environment, "MIASMA_MQTT_PASSWORD")

    def fetch(url: str) -> bytes:
        content = fetch_public(url)
        if content is None:
            raise ReleaseError(f"{url}: there is nothing")
        return content

    def wait_for(sequence: int) -> None:
        config = fetch(config_url)
        broker = read_broker(config)
        identifier = identifier_of(BENCH, config)
        ca_pem = None if broker.ca_url is None else fetch(broker.ca_url).decode()
        try:
            connection = connect(broker, ca_pem)
        except OSError as error:
            raise ReportError(f"could not connect to the broker at {broker.host}: {error}") from None
        with connection:
            wait_for_confirmation(
                connection, broker.topic, username, password, sequence, identifier, broker.report_timeout_seconds
            )

    return wait_for


def main(arguments: "Sequence[str]") -> int:
    parser = argparse.ArgumentParser(description="Build a release of Miasma, and put it where a Presto finds it.")
    commands = parser.add_subparsers(dest="command", required=True)
    stage_parser = commands.add_parser("stage", help="lay out the boot stage and the factory release for a deploy")
    stage_parser.add_argument("directory", type=Path, help="an empty folder")
    stage_parser.add_argument("--secrets", type=Path, help="the secrets.py that goes to the same Presto, if it exists")
    stage_parser.add_argument("--port", help="the port of that Presto, `auto`, or its identifier, to check the secrets")
    release_parser = commands.add_parser(
        "release", help="offer the bench Presto a new release, or Mog's the one that the bench one has confirmed"
    )
    release_parser.add_argument("device", choices=(BENCH, MOG), help="the Presto that it is for")
    config_parser = commands.add_parser("config", help="give the Prestos the config file, without a release")
    config_parser.add_argument(
        "device", nargs="?", choices=(BENCH, MOG, EVERY_PRESTO), default=EVERY_PRESTO, help="one Presto, or all of them"
    )
    options = parser.parse_args(arguments)
    repository = Path(__file__).resolve().parent.parent
    try:
        if options.command == "stage":
            secrets = options.secrets if options.secrets is not None and options.secrets.is_file() else None
            presto = None if options.port is None else require_identifier(options.port, list_ports())
            stage(repository, options.directory, secrets, presto)
        elif options.command == "config":
            updates = updates_from(os.environ)
            # The bench Presto comes first, because Mog's gets only a file that the bench one has.
            for device in (BENCH, MOG) if options.device == EVERY_PRESTO else (options.device,):
                publish_config(repository, updates, device)
        elif options.device == BENCH:
            publish(repository, updates_from(os.environ))
        else:
            promote(repository, updates_from(os.environ), confirmation_from(os.environ))
    except (
        BucketError,
        ClockCheckError,
        ConfigFileError,
        PortNotFoundError,
        ReleaseError,
        ReportError,
        SyncError,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
