"""Scratch files for the tests that write real files, which several test modules share."""

import os


def empty_scratch_folder(folder_name: str) -> str:
    """Return a folder called `folder_name` under the system's temporary folder, created if missing and emptied if not.

    Each test module passes a folder name of its own, so that modules never share files. The path has no links in it, so
    a test can compare it with `os.getcwd()`. On macOS the temporary folder's own path goes through one.
    """
    folder = _without_links(os.getenv("TMPDIR") or "/tmp") + "/" + folder_name
    try:
        entry_names = os.listdir(folder)
    except OSError:
        os.mkdir(folder)
        return folder
    for entry_name in entry_names:
        _remove_tree(folder + "/" + entry_name)
    return folder


def _without_links(folder: str) -> str:
    """Return the path that the system gives for `folder` once it is the working directory."""
    working_directory = os.getcwd()
    os.chdir(folder)
    try:
        return os.getcwd().rstrip("/")
    finally:
        os.chdir(working_directory)


def _remove_tree(path: str):
    """Remove a file, or a folder and everything in it, so that one failed test's leftovers cannot fail the next."""
    try:
        entry_names = os.listdir(path)
    except OSError:
        os.remove(path)
        return
    for entry_name in entry_names:
        _remove_tree(path + "/" + entry_name)
    os.rmdir(path)


def write_text(path: str, text: str):
    """Put `text` in the file at `path`, replacing what it held."""
    with open(path, "w") as text_file:
        text_file.write(text)


def read_text(path: str) -> str:
    """Return everything in the file at `path`."""
    with open(path) as text_file:
        return text_file.read()
