"""A small release, packed and signed as host/release.py does it, for the tests of the manifest and the installer.

The Unix port cannot compress, so `gzip_stored()` wraps the pack in gzip without compressing it. host/test_release.py
builds the real thing, and has the Unix port install it.
"""

import binascii
import hashlib
import json
import struct

from miasma.manifest import hmac_sha256, manifest_steps

KEY = "a key that only the tests use, and no Presto"
FIRMWARE = "the firmware that the tests are for"
SEQUENCE = 1_798_761_600
FILES = (
    ("LICENSE", b"Do as you like.\n"),
    ("miasma/__init__.py", b""),
    ("miasma/app.py", b"print('a cat')\n" * 700),
    ("miasma/data/table.json", b"{}"),
    ("images/splash.png", bytes(range(256)) * 20),
)


def sha256_hex(content: bytes) -> str:
    return binascii.hexlify(hashlib.sha256(content).digest()).decode()


def gzip_stored(content: bytes) -> bytes:
    """Return `content` as a gzip file of uncompressed blocks, which hold 65,535 bytes each at most."""
    parts = [b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xff"]
    for start in range(0, max(len(content), 1), 65_535):
        block = content[start : start + 65_535]
        last = start + 65_535 >= len(content)
        parts.append(struct.pack("<BHH", 1 if last else 0, len(block), len(block) ^ 0xFFFF) + block)
    parts.append(struct.pack("<II", binascii.crc32(content), len(content)))
    return b"".join(parts)


def pack_of(files=FILES) -> bytes:
    return gzip_stored(b"".join(content for _, content in files))


def manifest_fields(files=FILES, pack=None, **changes) -> dict:
    """The manifest's fields for `files` and the bytes of `pack`, with `changes` made to the top level. The pack's path
    follows the sequence, as host/release.py has it."""
    content = pack_of(files) if pack is None else pack
    fields = {
        "sequence": SEQUENCE,
        "version": "0.2.0",
        "commit": "ebdfd4f",
        "firmware": FIRMWARE,
        "packs": [
            {
                "target": "presto",
                "path": f"packs/{changes.get('sequence', SEQUENCE)}.gz",
                "size": len(content),
                "sha256": sha256_hex(content),
                "files": [{"path": path, "size": len(data), "sha256": sha256_hex(data)} for path, data in files],
            }
        ],
    }
    fields.update(changes)
    return fields


def signed(fields, key: str = KEY) -> bytes:
    """Return the manifest's bytes: the signature, a line end, then `fields` as JSON."""
    body = json.dumps(fields).encode()
    return binascii.hexlify(hmac_sha256(key.encode(), body)) + b"\n" + body


def finish(steps):
    """Run a generator to its end, and return what it returns."""
    while True:
        try:
            next(steps)
        except StopIteration as stop:
            return stop.value


def read_manifest(content: bytes, key: str = KEY):
    """Read a manifest in one go, as nothing on the Presto does."""
    return finish(manifest_steps(content, key))
