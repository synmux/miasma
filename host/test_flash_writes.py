"""Fail when code that runs on the Presto writes files without going through `miasma.storage`.

A write to the Presto's flash hangs it while the display runs, as docs/Storage.md explains. The helpers in
`miasma.storage` refuse such a write, but they cannot see one that another module makes itself. So these tests read the
source of everything that runs on the Presto, the third-party drivers and the firmware's frozen modules included, and
list each call that could write to the flash. They read the code without running it, so they miss a write that hides
behind `getattr()` or `exec()`, and one inside the firmware's C code.

Run on the computer with `just test-host`, never on the Presto.
"""

import ast
import tempfile
import unittest
from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

PROJECT_DIRECTORY = Path(__file__).resolve().parents[1]
STORAGE_MODULE = PROJECT_DIRECTORY / "src" / "miasma" / "storage.py"
# `just mip` installs the drivers in stubs/drivers on the Presto, and the firmware holds the modules in stubs/frozen.
DEVICE_CODE_DIRECTORIES = (
    PROJECT_DIRECTORY / "src",
    PROJECT_DIRECTORY / "stubs" / "drivers",
    PROJECT_DIRECTORY / "stubs" / "frozen",
)
# The firmware's module that mounts a file system in PSRAM, which is not the flash. Miasma never imports it.
PSRAM_MODULE = PROJECT_DIRECTORY / "stubs" / "frozen" / "psram.py"

# The names in MicroPython's modules that write to a file system, change what is mounted, or reach the flash itself.
# `rp2.bootsel_button()` and `machine.freq()` write nothing, but they pause the display's core just as a write does.
GUARDED_NAMES = {
    "builtins": {"open"},
    "io": {"open"},
    "machine": {"freq"},
    "os": {"VfsFat", "VfsLfs2", "mkdir", "mount", "remove", "rename", "rmdir", "umount", "unlink"},
    "rp2": {"Flash", "bootsel_button"},
    "vfs": {"VfsFat", "VfsLfs2", "VfsRom", "mount", "rom_ioctl", "umount"},
}
WRITING_MODE_LETTERS = set("wax+")


class GuardedUse(NamedTuple):
    line: int
    name: str


def guarded_module(imported_name: str) -> str:
    """The module in GUARDED_NAMES that an import names, or an empty string. MicroPython answers to `uos` for `os`, and
    so on."""
    for name in (imported_name, imported_name.removeprefix("u")):
        if name in GUARDED_NAMES:
            return name
    return ""


def only_reads(call: ast.Call) -> bool:
    """Whether this is `open()` in a mode that only reads, or `freq()` or `mount()` with no argument, which read the
    clock speed and the table of mounted file systems.
    An `open()` with no mode reads. One whose mode is not a plain string counts as writing, because nothing here can
    tell."""
    function_name = call.func.attr if isinstance(call.func, ast.Attribute) else getattr(call.func, "id", "")
    if function_name in ("freq", "mount"):
        return not call.args and not call.keywords
    if function_name != "open":
        return False
    modes = call.args[1:2] + [keyword.value for keyword in call.keywords if keyword.arg == "mode"]
    if not modes:
        return True
    mode = modes[0]
    return isinstance(mode, ast.Constant) and isinstance(mode.value, str) and not WRITING_MODE_LETTERS & set(mode.value)


def guarded_uses(source: str) -> "list[GuardedUse]":
    """Every use in `source` of a name that could write to the flash or stop it, in line order."""
    nodes = list(ast.walk(ast.parse(source)))
    modules = {}
    uses = []
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules[alias.asname or alias.name] = guarded_module(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = guarded_module(node.module or "")
            uses.extend(
                GuardedUse(node.lineno, f"{module}.{alias.name}")
                for alias in node.names
                if alias.name in GUARDED_NAMES.get(module, ()) or (module and alias.name == "*")
            )
    reading_functions = {node.func for node in nodes if isinstance(node, ast.Call) and only_reads(node)}
    for node in nodes:
        if node in reading_functions:
            continue
        if isinstance(node, ast.Name) and node.id == "open":
            uses.append(GuardedUse(node.lineno, "open"))
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = modules.get(node.value.id, "")
            if node.attr in GUARDED_NAMES.get(module, ()):
                uses.append(GuardedUse(node.lineno, f"{module}.{node.attr}"))
    return sorted(uses)


def secrets_modules(source_directory: Path) -> "set[Path]":
    """syn's credentials, one file for each Presto, which only a checkout that deploys has. Nothing here may read
    them."""
    return set(source_directory.glob("secrets*.py")) - {source_directory / "secrets.example.py"}


def device_source_paths(directories: "Iterable[Path]" = DEVICE_CODE_DIRECTORIES) -> "list[Path]":
    """Every Python file that runs on the Presto, except `miasma.storage`, syn's credentials and the PSRAM module."""
    return sorted(
        path
        for directory in directories
        for path in directory.rglob("*.py")
        if path not in {STORAGE_MODULE, PSRAM_MODULE, *secrets_modules(directory)}
    )


class GuardedUsesTest(unittest.TestCase):
    def names_in(self, source: str) -> "list[str]":
        return [use.name for use in guarded_uses(source)]

    def test_it_finds_every_way_to_write_a_file(self):
        for source, name in (
            ('open("/log.txt", "w")', "open"),
            ('open("/log.txt", mode="ab")', "open"),
            ('open("/log.txt", "r+")', "open"),
            ('open("/log.txt", chosen_mode)', "open"),
            ("write_with(open)", "open"),
            ('import io\nio.open("/log.txt", "w")', "io.open"),
            ('import builtins\nbuiltins.open("/log.txt", "w")', "builtins.open"),
            ('import os\nos.mkdir("/logs")', "os.mkdir"),
            ('import uos as files\nfiles.remove("/log.txt")', "os.remove"),
            ("from os import rename as move", "os.rename"),
            ('from uos import *\nmkdir("/logs")', "os.*"),
            ('import vfs\nvfs.umount("/sd")', "vfs.umount"),
            ("import rp2\nrp2.Flash().writeblocks(0, block)", "rp2.Flash"),
            ("import rp2\nrp2.bootsel_button()", "rp2.bootsel_button"),
            ("import machine\nmachine.freq(200_000_000)", "machine.freq"),
        ):
            with self.subTest(source):
                self.assertEqual(self.names_in(source), [name])

    def test_it_gives_the_line_of_each_use_in_order(self):
        source = 'import os\n\nos.rename("/a", "/b")\nopen("/c", "w")\n'
        self.assertEqual(guarded_uses(source), [GuardedUse(3, "os.rename"), GuardedUse(4, "open")])

    def test_it_allows_code_that_only_reads(self):
        for source in (
            'open("/log.txt")',
            'open("/image.png", "rb")',
            'open("/log.txt", mode="r")',
            'import os\nos.stat("/log.txt")\nos.listdir("/")',
            "import machine\nmachine.freq()\nmachine.reset()",
            "import vfs\nvfs.mount()",
            "probe.open(route)",
            "display.remove(tile)",
            "from miasma.storage import replace_file_text",
            "from micropython import *",
        ):
            with self.subTest(source):
                self.assertEqual(self.names_in(source), [])


class DeviceCodeTest(unittest.TestCase):
    def test_the_check_reads_the_application_the_drivers_and_the_frozen_modules(self):
        names = {path.relative_to(PROJECT_DIRECTORY).as_posix() for path in device_source_paths()}
        expected = {"src/main.py", "src/miasma/app.py", "stubs/drivers/ds3231_gen.py", "stubs/frozen/presto.py"}
        self.assertLessEqual(expected, names)

    def test_the_check_reads_no_credentials(self):
        names = {path.name for path in device_source_paths() if path.name.startswith("secrets")}
        self.assertEqual(names, {"secrets.example.py"})
        # Most checkouts hold no credentials, so try one that does.
        with tempfile.TemporaryDirectory() as directory:
            for name in ("main.py", "secrets.py", "secrets.mog.py", "secrets.example.py"):
                Path(directory, name).write_text("")
            names = [path.name for path in device_source_paths([Path(directory)])]
        self.assertEqual(names, ["main.py", "secrets.example.py"])

    def test_the_boot_stage_writes_only_where_it_may(self):
        """It writes before the display starts, with `files.py`. The one write that can come after is the crash file's,
        and `_write_crash_file()` asks the mount table for a card first."""
        boot_stage = PROJECT_DIRECTORY / "boot"
        found = [
            (path.relative_to(boot_stage).as_posix(), use.name)
            for path in sorted(boot_stage.rglob("*.py"))
            for use in guarded_uses(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(
            found,
            [("boot_stage/files.py", "open"), ("boot_stage/files.py", "os.rename"), ("boot_stage/start.py", "open")],
        )

    def test_only_miasma_storage_writes_files_on_the_presto(self):
        found = [
            f"{path.relative_to(PROJECT_DIRECTORY)}:{use.line} uses {use.name}"
            for path in device_source_paths()
            for use in guarded_uses(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(
            found,
            [],
            "A write to the flash hangs the Presto while the display runs. Write through miasma.storage, which refuses "
            "any path off the microSD card:\n" + "\n".join(found),
        )


if __name__ == "__main__":
    unittest.main()
