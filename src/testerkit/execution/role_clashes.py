"""One instrument name defined both as a fixture of the project and by the station.

A fixture in a ``conftest.py``, a test file or a test class wins over the station role's own
fixture, so a test reads from it while the run connects, records and calibration-checks the
station's instrument. The check is made when a station is saved (a warning), and by
``testerkit validate`` and the run when it lists the tests (an error).

A save and ``validate`` read the files without running them, so they see a fixture written
there, not one that a file only imports. The run asks pytest.
"""

from __future__ import annotations

import ast
import configparser
import os
from collections.abc import Collection, Iterator
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.execution.test_source import (
    PYTEST_CONFIG_FILES,
    fixture_names,
    parse_file,
    pytest_selects,
    written_pytest_settings,
)
from testerkit.models.names_and_units import find_project_root
from testerkit.store import (
    declaring_file,
    find_definition_file,
    load_project_data_dir,
    load_station,
)

_SKIPPED_DIRS = frozenset({"__pycache__", "node_modules", "site-packages", "venv"})


# pytest's defaults.
_TEST_FILES = ("test_*.py", "*_test.py")
_TEST_CLASSES = ("Test",)


def role_clash(
    role: str, source: Path, station_file: Path, class_name: str | None = None
) -> ConfigError:
    """The message for *role*, defined in *source* and by the station at *station_file*."""
    declared = declaring_file(station_file, role, kind="station")
    where = f"{source} (class {class_name})" if class_name else f"{source}"
    wrapper = (
        f"give a wrapper its own name that takes the role, for example `def my_{role}({role}):`"
    )
    if source.name == "conftest.py":
        reads, fix = "conftest.py", f"delete `{role}` from conftest.py, or {wrapper}"
    else:
        reads = "test file's"
        fix = (
            f"delete `{role}` from {source.name}, or {wrapper}. For a stand-in, use mocks "
            "(`--mock-instruments`, `mock: true` on the role, or `testerkit_mocks`)"
        )
    return ConfigError(
        file=declared,
        field=f"instruments.{role}",
        problem=(
            f"`{role}` is a fixture in {where} and an instrument in {declared}: a test reads "
            f"from the {reads} fixture, while the run records the station's instrument"
        ),
        fix=fix,
    )


def project_clashes(root: Path, station_file: Path, roles: Collection[str]) -> list[ConfigError]:
    """The clashes between *roles* and the fixtures written in the project's ``conftest.py``
    and test files.

    A folder with its own ``testerkit.yaml`` is another project and is not read.
    """
    found: dict[str, tuple[Path, str | None]] = {}
    files, classes = _test_patterns(root)
    for path in _python_files(root, files):
        for name, class_name in _fixtures(path, classes):
            if name in roles:
                found.setdefault(name, (path, class_name))
    return [
        role_clash(role, path, station_file, class_name)
        for role, (path, class_name) in sorted(found.items())
    ]


def station_save_warnings(station_id: str, project_root: Path | None = None) -> list[str]:
    """The warnings for the station just saved as *station_id*: its clashes with the project's
    fixtures."""
    root = project_root or find_project_root(Path.cwd())
    path = find_definition_file(root / "stations", station_id) if root else None
    if root is None or path is None:
        return []
    return [str(clash) for clash in project_clashes(root, path, load_station(path).instruments)]


def _test_patterns(root: Path) -> tuple[list[str], list[str]]:
    """The project's ``python_files`` and ``python_classes``, as written in the settings file
    pytest reads, without starting pytest."""
    settings: dict = {}
    # As pytest, the project's folder first, then those above it.
    for folder, name in ((f, n) for f in (root, *root.parents) for n in PYTEST_CONFIG_FILES):
        try:
            settings = written_pytest_settings(folder / name)
        except (OSError, ValueError, configparser.Error):
            continue  # pytest reports it
        # pytest takes its own files even when they set nothing.
        if settings or ("pytest" in name and (folder / name).is_file()):
            break

    def words(key: str, default: tuple[str, ...]) -> list[str]:
        value = settings.get(key, default)
        return value.split() if isinstance(value, str) else [str(v) for v in value]

    return words("python_files", _TEST_FILES), words("python_classes", _TEST_CLASSES)


def _python_files(root: Path, patterns: list[str]) -> Iterator[Path]:
    data_dir = load_project_data_dir(root)  # thousands of files, none of them a test
    for folder, dirs, files in os.walk(root):
        here = Path(folder)
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith(".")
            and d not in _SKIPPED_DIRS
            and not (here / d / "pyvenv.cfg").exists()
            and not (here / d / "testerkit.yaml").exists()
            and here / d != data_dir
        )
        # ``conftest.py`` first: its fixture reaches the most tests.
        for name in sorted(files, key=lambda f: (f != "conftest.py", f)):
            if name == "conftest.py" or any((here / name).match(p) for p in patterns):
                yield here / name


def _fixtures(path: Path, classes: list[str]) -> Iterator[tuple[str, str | None]]:
    """The fixtures *path* defines at module level or in a test class, with the class."""
    try:
        body = parse_file(path).body
    except (OSError, SyntaxError, ValueError):
        return  # pytest reports a file it cannot load
    for name in sorted(fixture_names(body)):
        yield name, None
    if path.name == "conftest.py":
        return
    written = {node.name: node for node in body if isinstance(node, ast.ClassDef)}
    for node in written.values():
        if not any(pytest_selects(pattern, node.name) for pattern in classes):
            continue
        # A collected class also has the fixtures of its bases written in this file.
        family = [node]
        for member in family:
            bases = (written.get(base.id) for base in member.bases if isinstance(base, ast.Name))
            family += [base for base in bases if base is not None and base not in family]
        for member in family:
            for name in sorted(fixture_names(member.body)):
                yield name, member.name
