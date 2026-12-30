"""Have pytest report the passing asserts of the helper files in the project's tests folder.

pytest rewrites, and so reports, only the asserts of test files, ``conftest.py`` files and
modules registered by name before they are imported. How a project imports a helper
(``pythonpath``, its root folder, a package) decides its name, so every name its path allows
is registered.
"""

from __future__ import annotations

import fnmatch
import functools
import glob
import os
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest

from testerkit.pytest_plugin.helpers import run_folder

_FOLDERS: pytest.StashKey[list[Path]] = pytest.StashKey()
# The names TesterKit registered: a module imported under one is rewritten because of that.
_NAMES: pytest.StashKey[set[str]] = pytest.StashKey()


def tests_folders(config: pytest.Config) -> list[Path]:
    """The folders of the project's ``testpaths``; without it, the project's ``tests/``; without
    that, the folders pytest was given. Never the folder pytest was only started in. Each is
    listed once, and none that lies in another."""
    named = [
        Path(found)
        for pattern in config.getini("testpaths")
        for found in glob.glob(str(config.rootpath / pattern), recursive=True)
    ]
    if not named and (conventional := run_folder(config) / "tests").is_dir():
        named = [conventional]
    if not named:
        started = Path(config.invocation_params.dir)
        given = getattr(config.known_args_namespace, "file_or_dir", None) or []
        named = [started / arg.partition("::")[0] for arg in given]
        # A sequence file is no test folder, and a mistake is pytest's to report.
        named = [path for path in named if path.is_dir() or path.suffix == ".py"]
    folders: list[Path] = []
    for path in sorted({(p if p.is_dir() else p.parent).resolve() for p in named}):
        if not any(path.is_relative_to(kept) for kept in folders):
            folders.append(path)
    return folders


@functools.cache
def _resolved(filename: str) -> Path:
    return Path(filename).resolve()


def assert_counts(filename: str, module: str, item: pytest.Item) -> bool:
    """Whether a passing ``assert`` in the project's file *filename*, imported as *module*,
    judges the unit: one in the item's own file, in a file of the tests folder, or in a file
    pytest rewrites without TesterKit (a test file, a ``conftest.py``, a module the project
    registered), and none below a folder named ``drivers``.

    Another module may share a helper's name and be rewritten for that: the file tells them
    apart.
    """
    path = _resolved(filename)
    if path == _resolved(str(item.path)):
        return True
    root = run_folder(item.config).resolve()
    inside = path.relative_to(root) if path.is_relative_to(root) else path
    if "drivers" in inside.parts[:-1]:
        return False
    if path.name == "conftest.py" or any(
        path.is_relative_to(folder) for folder in item.config.stash.get(_FOLDERS, [])
    ):
        return True
    tails = module.split(".")
    by_name = {".".join(tails[: n + 1]) for n in range(len(tails))}
    return not by_name & item.config.stash.get(_NAMES, set())


def _helper_files(folder: Path, skip_dirs: Iterable[str]) -> Iterator[Path]:
    for current, dirs, names in os.walk(folder):
        dirs[:] = [
            d
            for d in dirs
            if not any(fnmatch.fnmatch(d, pattern) for pattern in skip_dirs)
            and d not in ("__pycache__", "site-packages")
            and not os.path.exists(os.path.join(current, d, "pyvenv.cfg"))
        ]
        for name in names:
            file = Path(current, name)
            # A regular file only: reading a named pipe would wait for a writer.
            if name.endswith(".py") and name != "conftest.py" and file.is_file():
                yield file


def _module_names(file: Path, root: Path) -> Iterator[str]:
    """Each name *file* can be imported under: every tail of its path below *root*'s parent."""
    base = root.parent if file.is_relative_to(root.parent) else Path(file.anchor)
    parts = list(file.relative_to(base).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    for start in range(len(parts)):
        tail = parts[start:]
        if all(part.isidentifier() for part in tail):
            yield ".".join(tail)


def register_helper_asserts(config: pytest.Config) -> None:
    """Register the helper files that hold an ``assert``, before anything imports them."""
    names: set[str] = set()
    skip_dirs = config.getini("norecursedirs")
    tests = config.getini("python_files")  # pytest rewrites these itself
    folders = config.stash[_FOLDERS] = tests_folders(config)
    for folder in folders:
        for file in _helper_files(folder, skip_dirs):
            if any(fnmatch.fnmatch(file.name, pattern) for pattern in tests):
                continue
            try:
                holds_assert = b"assert" in file.read_bytes()
            except OSError:
                continue
            if holds_assert:
                names.update(_module_names(file, config.rootpath))
    # A name imported already is another module's (``logging``): registering it would warn.
    names = config.stash[_NAMES] = names - sys.modules.keys()
    if names:
        pytest.register_assert_rewrite(*sorted(names))
