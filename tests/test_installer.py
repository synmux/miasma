"""Tests for miasma.installer: unpacking a release beside the others, checking it, and losing the power on the way."""

import os

from assertions import expect_error
from power_cut_flash import PowerCutFlash
from sample_release import FILES, KEY, SEQUENCE, finish, gzip_stored, manifest_fields, pack_of, read_manifest, signed
from scratch_files import empty_scratch_folder, read_text, write_text

from miasma.installer import PARTIAL_SUFFIX, InstallError, clean_up, install, is_whole, rehearse, require_room
from miasma.manifest import Pack
from miasma.storage import FlashWriteForbiddenError, allow_flash_writes, forbid_flash_writes


def pack_for(files=FILES, content: "bytes | None" = None) -> Pack:
    return read_manifest(signed(manifest_fields(files, content)), KEY).pack


def release_folder() -> str:
    return empty_scratch_folder("miasma-installer-test")


def content_of(directory: str) -> dict:
    """Every file under `directory`, by its path inside it."""
    found = {}
    for name in os.listdir(directory):
        path = f"{directory}/{name}"
        try:
            for inner_path, content in content_of(path).items():
                found[f"{name}/{inner_path}"] = content
        except OSError:
            with open(path, "rb") as opened_file:
                found[name] = opened_file.read()
    return found


def test_a_release_lands_whole_under_its_sequence():
    releases = release_folder()
    finish(install(pack_of(), pack_for(), releases, SEQUENCE))
    assert os.listdir(releases) == [str(SEQUENCE)]
    assert content_of(f"{releases}/{SEQUENCE}") == dict(FILES)


def test_the_first_release_makes_the_releases_directory():
    releases = release_folder() + "/releases"
    finish(install(pack_of(), pack_for(), releases, SEQUENCE))
    assert content_of(f"{releases}/{SEQUENCE}") == dict(FILES)


def test_an_install_yields_often_enough_to_feed_a_watchdog():
    steps = install(pack_of(), pack_for(), release_folder(), SEQUENCE)
    assert sum(1 for _ in steps) > 2 * len(FILES)


def test_what_an_interrupted_install_left_makes_way():
    releases = release_folder()
    os.mkdir(f"{releases}/{SEQUENCE}{PARTIAL_SUFFIX}")
    write_text(f"{releases}/{SEQUENCE}{PARTIAL_SUFFIX}/stray.py", "")
    finish(install(pack_of(), pack_for(), releases, SEQUENCE))
    assert content_of(f"{releases}/{SEQUENCE}") == dict(FILES)


def failed_install(content: bytes, pack: Pack) -> str:
    """Install what must fail, check that no release came of it, and return why it failed."""
    releases = release_folder()
    error = expect_error(InstallError, lambda: finish(install(content, pack, releases, SEQUENCE)))
    assert str(SEQUENCE) not in os.listdir(releases)
    return str(error)


def test_a_pack_of_the_wrong_size_or_hash_touches_nothing():
    releases = release_folder()
    content = pack_of()
    changed = bytearray(content)
    changed[100] ^= 1
    for bad_content in (content[:-1], content + b"x", bytes(changed), b""):
        expect_error(InstallError, lambda bad=bad_content: finish(install(bad, pack_for(), releases, SEQUENCE)))
        assert os.listdir(releases) == []


def test_a_pack_that_does_not_hold_what_the_manifest_says_is_refused():
    """The signature covers both, so only a fault in host/release.py could bring this about."""
    short = gzip_stored(b"".join(content for _, content in FILES[:-1]))
    assert "ends" in failed_install(short, pack_for(content=short))
    long = gzip_stored(b"".join(content for _, content in FILES) + b"more")
    assert "more" in failed_install(long, pack_for(content=long))
    other = gzip_stored(b"".join(content for _, content in FILES).replace(b"cat", b"dog"))
    assert "miasma/app.py" in failed_install(other, pack_for(content=other))
    not_gzip = b"this is no gzip file, whatever its hash says"
    assert "gzip" in failed_install(not_gzip, pack_for(content=not_gzip))


def test_a_rehearsal_checks_everything_and_leaves_nothing():
    releases = release_folder()
    finish(install(pack_of(), pack_for(), releases, SEQUENCE))
    finish(rehearse(pack_of(), pack_for(), releases, SEQUENCE))
    assert os.listdir(releases) == [str(SEQUENCE)]
    assert content_of(f"{releases}/{SEQUENCE}") == dict(FILES)
    other = pack_of().replace(b"cat", b"dog")
    expect_error(InstallError, lambda: finish(rehearse(other, pack_for(content=other), releases, SEQUENCE)))


def test_a_release_is_whole_only_while_every_file_is_as_the_manifest_says():
    releases = release_folder()
    directory = f"{releases}/{SEQUENCE}"
    assert not finish(is_whole(pack_for(), directory))
    finish(install(pack_of(), pack_for(), releases, SEQUENCE))
    assert finish(is_whole(pack_for(), directory))
    os.remove(directory + "/LICENSE")
    assert not finish(is_whole(pack_for(), directory))
    write_text(directory + "/LICENSE", "Do as you LIKE.\n")
    assert not finish(is_whole(pack_for(), directory))


def test_cleaning_up_leaves_only_the_releases_to_keep():
    releases = release_folder()
    for name in ("1000", "2000", "3000", f"4000{PARTIAL_SUFFIX}", "notes"):
        os.mkdir(f"{releases}/{name}")
        os.mkdir(f"{releases}/{name}/miasma")
        write_text(f"{releases}/{name}/miasma/app.py", name)
    write_text(releases + "/stray.txt", "")
    finish(clean_up(releases, (1000, 3000)))
    assert sorted(os.listdir(releases)) == ["1000", "3000"]
    assert read_text(releases + "/3000/miasma/app.py") == "3000"
    finish(clean_up(releases + "/no-such-folder", ()))


def test_a_flash_without_room_is_refused_before_anything_is_written():
    flash = PowerCutFlash(block_count=32)
    root = flash.mount()
    try:
        require_room(pack_for(), root)
        with open(root + "/history", "wb") as big_file:
            big_file.write(bytes(90_000))
        assert "room" in str(expect_error(InstallError, lambda: require_room(pack_for(), root)))
    finally:
        flash.unmount()


def test_nothing_touches_the_flash_once_the_display_may_run():
    releases = release_folder()
    os.mkdir(f"{releases}/{SEQUENCE}")
    forbid_flash_writes()
    try:
        for steps in (
            install(pack_of(), pack_for(), releases, SEQUENCE),
            rehearse(pack_of(), pack_for(), releases, SEQUENCE),
            clean_up(releases, ()),
        ):
            expect_error(FlashWriteForbiddenError, lambda steps=steps: finish(steps))
    finally:
        allow_flash_writes()
    assert os.listdir(releases) == [str(SEQUENCE)]


# ─── Power cuts, on a real littlefs ──────────────────────────────────────────

RUNNING = (("miasma/app.py", b"print('the release that runs')\n" * 40), ("LICENSE", b"Do as you like.\n"))
RUNNING_SEQUENCE = SEQUENCE - 86_400


def flash_with_a_running_release() -> PowerCutFlash:
    flash = PowerCutFlash()
    root = flash.mount()
    finish(install(pack_of(RUNNING), pack_for(RUNNING), root + "/releases", RUNNING_SEQUENCE))
    flash.unmount()
    return flash


def cut_power_at_every_operation(action, check_after_cut):
    """Run `action(root)` once to count its flash operations, then once more for each, with the power lost there. After
    each cut, `check_after_cut(root)` runs on what the flash still holds."""
    flash = flash_with_a_running_release()
    before = {block: bytes(content) for block, content in flash.blocks.items()}
    action(flash.mount())
    operations = flash.operations
    flash.unmount()
    assert operations > 20, operations
    for allowed in range(operations):
        flash.blocks = {block: bytearray(content) for block, content in before.items()}
        root = flash.mount()
        flash.cut_after(allowed)
        try:
            action(root)
        except OSError:
            pass
        else:
            raise AssertionError(f"the power went at operation {allowed} of {operations} and nobody noticed")
        root = flash.mount()
        try:
            assert content_of(f"{root}/releases/{RUNNING_SEQUENCE}") == dict(RUNNING), allowed
            check_after_cut(root)
        finally:
            flash.unmount()


def test_a_power_cut_anywhere_in_an_install_leaves_the_old_release_whole_and_the_new_one_whole_or_absent():
    def install_release(root: str):
        finish(install(pack_of(), pack_for(), root + "/releases", SEQUENCE))

    def check(root: str):
        if str(SEQUENCE) in os.listdir(root + "/releases"):
            assert content_of(f"{root}/releases/{SEQUENCE}") == dict(FILES)
            return
        install_release(root)
        assert content_of(f"{root}/releases/{SEQUENCE}") == dict(FILES)

    cut_power_at_every_operation(install_release, check)


def test_a_power_cut_anywhere_in_a_clean_up_never_leaves_half_a_release_under_its_own_name():
    def install_and_remove(root: str):
        finish(install(pack_of(), pack_for(), root + "/releases", SEQUENCE))
        finish(clean_up(root + "/releases", (RUNNING_SEQUENCE,)))

    def check(root: str):
        if str(SEQUENCE) in os.listdir(root + "/releases"):
            assert content_of(f"{root}/releases/{SEQUENCE}") == dict(FILES)
        finish(clean_up(root + "/releases", (RUNNING_SEQUENCE,)))
        assert os.listdir(root + "/releases") == [str(RUNNING_SEQUENCE)]

    cut_power_at_every_operation(install_and_remove, check)
