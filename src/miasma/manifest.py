"""The signed description of a release: what it holds, which hashes its files have, and who published it.

The first line is the HMAC-SHA256 of every byte after it, in hexadecimal, made with a key that only the Presto and its
owner hold. The rest is JSON. `manifest_steps()` checks the signature before it looks at the JSON, and after that it
still checks every field that it uses, because MicroPython's `json` is looser than the standard and a slip in
`host/release.py` must not reach the flash. It ignores fields that it does not know, and packs for anything but this
Presto, so the format can grow. host/release.py writes what this reads, and docs/Over-the-air-updates.md describes both.

It is a generator, because the monitor reads a manifest in its loop, where a step may take 350 ms, and the whole of one
took 460 to 488 ms on the Presto on 2027-01-01, with 89 files.

The firmware has SHA-256 and no HMAC, which is a dozen lines on top, from RFC 2104.
"""

import binascii
import hashlib
import json

from micropython import const

TYPE_CHECKING = False
if TYPE_CHECKING:
    from collections.abc import Generator

MAX_MANIFEST_BYTES = const(32_768)
MAX_PACK_BYTES = const(2_097_152)
MAX_FILES = const(400)
# How far ahead of the Presto's clock a release may have been built. More than that means a computer whose clock was
# wrong, whose release would stand in the way of every later one.
MAX_SEQUENCE_LEAD_S = const(86_400)

# The pack in `packs` that is for this Presto.
TARGET = "presto"
# In a path with a slash put before it, either names a module or a package that would hide the Presto's secrets.py.
_SECRETS_NAMES = ("/secrets.", "/secrets/")

_HASH_BLOCK_BYTES = const(64)
_SHA256_DIGITS = const(64)


class ManifestError(ValueError):
    """A manifest that the Presto refuses. The message names the field."""


class ReleaseFile:
    """One file of a pack: its path inside the release, its size, and its SHA-256 in hexadecimal."""

    def __init__(self, path: str, size: int, sha256: str):
        self.path = path
        self.size = size
        self.sha256 = sha256


class Pack:
    """Every file of a release, joined end to end and compressed: where it is, its size and hash, and its files."""

    def __init__(self, path: str, size: int, sha256: str, files: "list[ReleaseFile]"):
        self.path = path
        self.size = size
        self.sha256 = sha256
        self.files = files

    @property
    def unpacked_size(self) -> int:
        return sum(each.size for each in self.files)


class Manifest:
    """A release, and the pack that holds it. `sequence` is the Unix time at which it was built."""

    def __init__(self, sequence: int, version: str, commit: str, firmware: str, pack: Pack):
        self.sequence = sequence
        self.version = version
        self.commit = commit
        self.firmware = firmware
        self.pack = pack

    def check(self, firmware: str, now_s: int) -> None:
        """Raise ManifestError unless the release is for `firmware`, and was not built in the future."""
        if self.firmware != firmware:
            raise ManifestError(f"release {self.sequence} is for firmware {self.firmware[:12]}, not {firmware[:12]}")
        if self.sequence - now_s > MAX_SEQUENCE_LEAD_S:
            raise ManifestError(f"release {self.sequence} is more than a day ahead of the clock, which says {now_s}")


def running_firmware() -> str:
    """Return the firmware that this Presto runs, as a manifest names it, or "" when it does not say. Then every
    manifest is for another one."""
    try:
        from version import PIMORONI_PICO_SHA
    except ImportError:
        return ""
    return PIMORONI_PICO_SHA


def pack_url(manifest_url: str, pack: Pack) -> str:
    """Return the pack's address. Its path starts at the root of the host that the manifest is on, so that every
    Presto's manifest can name the same pack."""
    scheme, _, rest = manifest_url.partition("://")
    return f"{scheme}://{rest.partition('/')[0]}/{pack.path}"


def hmac_sha256(key: bytes, message: bytes) -> bytes:
    """Return the HMAC-SHA256 of `message`, as RFC 2104 defines it."""
    if len(key) > _HASH_BLOCK_BYTES:
        key = hashlib.sha256(key).digest()
    key = key + bytes(_HASH_BLOCK_BYTES - len(key))
    inner = hashlib.sha256(bytes(each ^ 0x36 for each in key))
    inner.update(message)
    outer = hashlib.sha256(bytes(each ^ 0x5C for each in key))
    outer.update(inner.digest())
    return outer.digest()


def manifest_steps(content: bytes, key: str) -> "Generator[None, None, Manifest]":
    """Return the manifest in `content`, whose signature `key` must have made. Raises ManifestError for a signature
    that does not match, before the first pause, and for any field that is missing or that no release may have."""
    signature, _, body = content.partition(b"\n")
    if not key or not _same(signature, binascii.hexlify(hmac_sha256(key.encode(), body))):
        raise ManifestError("the signature does not match")
    yield
    try:
        fields = json.loads(body)
    except ValueError:
        raise ManifestError("not JSON, although the signature matches") from None
    if not isinstance(fields, dict):
        raise ManifestError("not a JSON object")
    yield
    pack = yield from _own_pack(fields.get("packs"))
    return Manifest(
        _whole_number(fields, "sequence", "sequence", 1 << 40),
        _text(fields, "version", "version"),
        _text(fields, "commit", "commit"),
        _text(fields, "firmware", "firmware"),
        pack,
    )


def _same(first: bytes, second: bytes) -> bool:
    """Compare two signatures in a time that says nothing about where they differ."""
    if len(first) != len(second):
        return False
    difference = 0
    for index in range(len(first)):
        difference |= first[index] ^ second[index]
    return difference == 0


def _own_pack(packs) -> "Generator[None, None, Pack]":
    if not isinstance(packs, list):
        raise ManifestError("packs is not a list")
    own = [each for each in packs if isinstance(each, dict) and each.get("target") == TARGET]
    if len(own) != 1:
        raise ManifestError(f"packs holds {len(own)} for the {TARGET}, not one pack")
    pack = own[0]
    entries = pack.get("files")
    if not isinstance(entries, list) or not 0 < len(entries) <= MAX_FILES:
        raise ManifestError(f"files is not a list of 1 to {MAX_FILES} files")
    files = []
    paths = set()
    for index, entry in enumerate(entries):
        where = f"files[{index}]"
        if not isinstance(entry, dict):
            raise ManifestError(f"{where} is not an object")
        path = _path(entry, f"{where}.path")
        if path in paths:
            raise ManifestError(f"{where}.path is there twice: {path!r}")
        paths.add(path)
        files.append(
            ReleaseFile(
                path,
                _whole_number(entry, "size", f"{where}.size", MAX_PACK_BYTES, lowest=0),
                _sha256(entry, f"{where}.sha256"),
            )
        )
        yield
    return Pack(
        _path(pack, "pack path"),
        _whole_number(pack, "size", "pack size", MAX_PACK_BYTES),
        _sha256(pack, "pack sha256"),
        files,
    )


def _whole_number(fields: dict, name: str, where: str, highest: int, lowest: int = 1) -> int:
    value = fields.get(name)
    # `True` is an int to MicroPython, so check the type itself.
    if type(value) is not int or not lowest <= value <= highest:
        raise ManifestError(f"{where} is {value!r}, not a whole number from {lowest} to {highest}")
    return value


def _text(fields: dict, name: str, where: str) -> str:
    value = fields.get(name)
    if not isinstance(value, str) or not value:
        raise ManifestError(f"{where} is {value!r}, not text")
    return value


def _sha256(fields: dict, where: str) -> str:
    value = _text(fields, "sha256", where)
    # No generator expression over the letters here or in `_path()`, which would cost ms for each file on the Presto.
    if len(value) != _SHA256_DIGITS or value.lstrip("0123456789abcdef"):
        raise ManifestError(f"{where} is no SHA-256 in lower-case hexadecimal")
    return value


def _path(fields: dict, where: str) -> str:
    """Return the relative path in `fields`. Refuses one that could leave the release's directory, and any module or
    package called `secrets`, which would come before the Presto's own secrets.py on sys.path."""
    path = _text(fields, "path", where)
    parts = path.split("/")
    if "" in parts or "." in parts or ".." in parts or min(path) <= " " or max(path) >= "\x7f":
        raise ManifestError(f"{where} is no plain relative path: {path!r}")
    lowered = "/" + path.lower()
    if "\\" in path or ":" in path or _SECRETS_NAMES[0] in lowered or _SECRETS_NAMES[1] in lowered:
        raise ManifestError(f"{where} names a file that no release may hold: {path!r}")
    return path
