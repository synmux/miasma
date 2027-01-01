"""Tests for miasma.manifest: the signature, and every field that a Presto must refuse."""

import binascii

from assertions import expect_error
from sample_release import (
    FILES,
    FIRMWARE,
    KEY,
    SEQUENCE,
    manifest_fields,
    pack_of,
    read_manifest,
    sha256_hex,
    signed,
)

from miasma.manifest import MAX_FILES, MAX_SEQUENCE_LEAD_S, ManifestError, hmac_sha256, manifest_steps, pack_url


def hexadecimal(content: bytes) -> str:
    return binascii.hexlify(content).decode()


def test_hmac_sha256_gives_the_answers_of_rfc_4231():
    """Every test case of https://www.rfc-editor.org/rfc/rfc4231 but case 5, which truncates its answer."""
    cases = (
        (
            b"\x0b" * 20,
            b"Hi There",
            "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7",  # DevSkim: ignore DS173237
        ),
        (
            b"Jefe",
            b"what do ya want for nothing?",
            "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843",  # DevSkim: ignore DS173237
        ),
        (
            b"\xaa" * 20,
            b"\xdd" * 50,
            "773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe",  # DevSkim: ignore DS173237
        ),
        (
            bytes(range(1, 26)),
            b"\xcd" * 50,
            "82558a389a443c0ea4cc819899f2083a85f0faa3e578f8077a2e3ff46729665b",  # DevSkim: ignore DS173237
        ),
        (
            b"\xaa" * 131,
            b"Test Using Larger Than Block-Size Key - Hash Key First",
            "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54",  # DevSkim: ignore DS173237
        ),
        (
            b"\xaa" * 131,
            (
                b"This is a test using a larger than block-size key and a larger than block-size data. The key needs to"
                b" be hashed before being used by the HMAC algorithm."
            ),
            "9b09ffa71b942fcb27635fbcd5b0e944bfdc63644f0713938a7f51535c3a35e2",  # DevSkim: ignore DS173237
        ),
    )
    for key, message, expected in cases:
        assert hexadecimal(hmac_sha256(key, message)) == expected


def test_a_signed_manifest_reads_as_its_fields():
    manifest = read_manifest(signed(manifest_fields()), KEY)
    assert (manifest.sequence, manifest.version, manifest.commit) == (SEQUENCE, "0.2.0", "ebdfd4f")
    assert manifest.firmware == FIRMWARE
    assert manifest.pack.path == f"packs/{SEQUENCE}.gz"
    assert (manifest.pack.size, manifest.pack.sha256) == (len(pack_of()), sha256_hex(pack_of()))
    assert [(each.path, each.size) for each in manifest.pack.files] == [(path, len(data)) for path, data in FILES]
    assert manifest.pack.unpacked_size == sum(len(data) for _, data in FILES)


def test_a_wrong_key_or_any_changed_byte_is_refused():
    content = signed(manifest_fields())
    assert "signature" in str(expect_error(ManifestError, lambda: read_manifest(content, KEY + " ")))
    for index in (0, 63, 65, 90, len(content) - 1):
        changed = bytearray(content)
        changed[index] ^= 1
        expect_error(ManifestError, lambda changed=bytes(changed): read_manifest(changed, KEY))


def test_a_file_with_no_signature_line_is_refused_before_anything_in_it_is_read():
    for content in (b"", b"{}", b"\n{}", b"<html>\n</html>", signed(manifest_fields()).split(b"\n", 1)[1]):
        assert "signature" in str(expect_error(ManifestError, lambda content=content: read_manifest(content, KEY)))


def test_the_packs_address_starts_at_the_root_of_the_manifests_host():
    pack = read_manifest(signed(manifest_fields()), KEY).pack
    for folder in ("bench/", "mog/", ""):
        address = pack_url(f"https://updates.example.org:8443/{folder}manifest.json", pack)
        assert address == f"https://updates.example.org:8443/{pack.path}", address


def test_reading_a_manifest_pauses_after_each_part_and_each_file():
    """A whole one took 460 ms on the Presto, and the monitor's loop allows 350 ms for a step. The signature has to come
    before the first pause, so that nobody does anything with a manifest that is not signed."""
    steps = manifest_steps(signed(manifest_fields()), KEY)
    pauses = sum(1 for _ in steps)
    assert pauses == 2 + len(FILES), pauses
    expect_error(ManifestError, lambda: next(manifest_steps(signed(manifest_fields()), KEY + " ")))


def test_an_empty_key_is_refused():
    """A Presto with no key must never take a manifest signed with nothing."""
    expect_error(ManifestError, lambda: read_manifest(signed(manifest_fields(), ""), ""))


def refusal(fields) -> str:
    return str(expect_error(ManifestError, lambda: read_manifest(signed(fields), KEY)))


def test_a_missing_or_mistyped_field_is_refused_by_name():
    for name in ("sequence", "version", "commit", "firmware", "packs"):
        fields = manifest_fields()
        del fields[name]
        assert name in refusal(fields), name
    for name, value in (("sequence", "1798761600"), ("sequence", True), ("sequence", 0), ("sequence", -5)):
        assert "sequence" in refusal(manifest_fields(**{name: value})), value
    for name in ("version", "commit", "firmware"):
        assert name in refusal(manifest_fields(**{name: 7}))
    for value in ({}, None, [], [7]):
        assert "pack" in refusal(manifest_fields(packs=value)), value
    for content in (b"[]", b"7", b"{"):
        signature = binascii.hexlify(hmac_sha256(KEY.encode(), content))
        expect_error(ManifestError, lambda content=content, mac=signature: read_manifest(mac + b"\n" + content, KEY))


def with_pack(**changes) -> dict:
    fields = manifest_fields()
    fields["packs"][0].update(changes)
    return fields


def test_a_pack_with_a_bad_field_is_refused():
    for name, value in (
        ("path", 7),
        ("path", "https://elsewhere.example/pack.gz"),
        ("path", "//elsewhere.example/pack.gz"),
        ("path", "/packs/1.gz"),
        ("path", "packs/../../1.gz"),
        ("size", 0),
        ("size", "300138"),
        ("size", 50_000_000),
        ("sha256", "abc"),
        ("sha256", "G" * 64),
        ("files", {}),
        ("files", []),
        ("files", [{"path": "a.py", "size": 1, "sha256": "0" * 64}] * (MAX_FILES + 1)),
    ):
        assert name in refusal(with_pack(**{name: value})), (name, value)


def test_only_the_prestos_own_pack_counts():
    """A co-processor may have a pack of its own one day, and today's Presto has to ignore it."""
    fields = manifest_fields()
    fields["packs"].insert(0, {"target": "co-processor", "path": 7})
    assert read_manifest(signed(fields), KEY).pack.path == f"packs/{SEQUENCE}.gz"
    assert "presto" in refusal(with_pack(target="co-processor"))
    fields["packs"] = [fields["packs"][1]] * 2
    assert "presto" in refusal(fields)


def test_a_file_that_would_land_outside_the_release_is_refused():
    for path in (
        "/main.py",
        "../main.py",
        "miasma/../../main.py",
        "miasma/..",
        "./main.py",
        "miasma//app.py",
        "miasma/",
        "",
        "miasma\\app.py",
        "a\x00b",
        "secrets.py",
        "lib/secrets.py",
        "Secrets.py",
        "secrets.mpy",
        "secrets/__init__.py",
        "lib/secrets/__init__.py",
    ):
        fields = with_pack(files=[{"path": path, "size": 1, "sha256": "0" * 64}])
        assert "path" in refusal(fields), path


def test_two_files_in_one_place_are_refused():
    entry = {"path": "miasma/app.py", "size": 1, "sha256": "0" * 64}
    assert "twice" in refusal(with_pack(files=[entry, entry]))


def test_fields_that_this_release_does_not_know_are_ignored():
    fields = with_pack(notes="new")
    fields["colour"] = "green"
    fields["packs"][0]["files"][0]["mode"] = 420
    assert read_manifest(signed(fields), KEY).sequence == SEQUENCE


def test_a_manifest_for_other_firmware_or_from_the_future_is_refused():
    manifest = read_manifest(signed(manifest_fields()), KEY)
    manifest.check(FIRMWARE, SEQUENCE)
    manifest.check(FIRMWARE, SEQUENCE - MAX_SEQUENCE_LEAD_S)
    assert "firmware" in str(expect_error(ManifestError, lambda: manifest.check("0" * 40, SEQUENCE)))
    error = expect_error(ManifestError, lambda: manifest.check(FIRMWARE, SEQUENCE - MAX_SEQUENCE_LEAD_S - 1))
    assert "ahead" in str(error)
