"""Have pytest report the passing asserts of the helper files in the project's tests folder.

pytest rewrites, and so reports, only the asserts of test files, ``conftest.py`` files and
modules registered by name before they are imported. How a project imports a helper
(``pythonpath``, its root folder, a package) decides its name, so every name its path allows
is registered.
"""

from __future__ import annotations

import fnmatch
import glob
import os
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

import pytest


def tests_folders(config: pytest.Config) -> list[Path]:
    """The project's ``testpaths``, and what pytest was given outside them; with neither, the
    folder pytest was started in."""
    started = Path(config.invocation_params.dir)
    named = [
        Path(found)
        for pattern in config.getini("testpaths")
        for found in glob.glob(str(config.rootpath / pattern), recursive=True)
    ]
    folders = list(named)
    for arg in getattr(config.known_args_namespace, "file_or_dir", None) or []:
        path = (started / arg.partition("::")[0]).resolve()
        if path.suffix == ".py":
            path = path.parent
        if not path.is_dir():
            continue  # a sequence file, or a mistake pytest reports
        if not any(path.is_relative_to(n) or n.is_relative_to(path) for n in named):
            folders.append(path)
    return folders or [started]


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
            if name.endswith(".py") and name != "conftest.py":
                yield Path(current, name)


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
    for folder in tests_folders(config):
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
    if names := names - sys.modules.keys():
        pytest.register_assert_rewrite(*sorted(names))
