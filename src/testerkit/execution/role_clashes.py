"""One instrument name defined in both ``conftest.py`` and the station.

The ``conftest.py`` fixture wins over the station role's own fixture, so a test reads from it
while the run connects, records and calibration-checks the station's instrument. The check is
made when a station is saved (a warning), and by ``testerkit validate`` and the run when it lists
the tests (an error).

A save and ``validate`` read the ``conftest.py`` files without running them, so they see a
fixture written there, not one that a ``conftest.py`` only imports. The run asks pytest.
"""

from __future__ import annotations

import ast
import os
from collections.abc import Collection, Iterator
from pathlib import Path

from testerkit.config_errors import ConfigError
from testerkit.models.names_and_units import find_project_root
from testerkit.store import (
    declaring_file,
    find_definition_file,
    load_project_data_dir,
    load_station,
)

_SKIPPED_DIRS = frozenset({"__pycache__", "node_modules", "site-packages", "venv"})


def role_clash(role: str, conftest: Path, station_file: Path) -> ConfigError:
    """The message for *role*, defined in *conftest* and by the station at *station_file*."""
    declared = declaring_file(station_file, role, kind="station")
    return ConfigError(
        file=declared,
        field=f"instruments.{role}",
        problem=(
            f"`{role}` is a fixture in {conftest} and an instrument in {declared}: a test reads "
            "from the conftest.py fixture, while the run records the station's instrument"
        ),
        fix=(
            f"delete `{role}` from conftest.py, or give a wrapper its own name that takes the "
            f"role, for example `def my_{role}({role}):`"
        ),
    )


def conftest_clashes(root: Path, station_file: Path, roles: Collection[str]) -> list[ConfigError]:
    """The clashes between *roles* and the fixtures written in the project's ``conftest.py`` files.

    A folder with its own ``testerkit.yaml`` is another project and is not read.
    """
    found: dict[str, Path] = {}
    for conftest in _conftest_files(root):
        for name in _fixture_names(conftest):
            if name in roles:
                found.setdefault(name, conftest)
    return [role_clash(role, conftest, station_file) for role, conftest in sorted(found.items())]


def station_save_warnings(station_id: str, project_root: Path | None = None) -> list[str]:
    """The warnings for the station just saved as *station_id*: its clashes with ``conftest.py``."""
    root = project_root or find_project_root(Path.cwd())
    path = find_definition_file(root / "stations", station_id) if root else None
    if root is None or path is None:
        return []
    return [str(clash) for clash in conftest_clashes(root, path, load_station(path).instruments)]


def _conftest_files(root: Path) -> Iterator[Path]:
    data_dir = load_project_data_dir(root)  # thousands of files, none of them a conftest.py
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
        if "conftest.py" in files:
            yield here / "conftest.py"


def _fixture_names(conftest: Path) -> set[str]:
    """The fixtures *conftest* defines at module level."""
    try:
        tree = ast.parse(conftest.read_bytes(), filename=str(conftest))
    except (OSError, SyntaxError, ValueError):
        return set()  # pytest reports a conftest.py it cannot load
    names: set[str] = set()
    pending: list[ast.AST] = list(tree.body)
    while pending:
        node = pending.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names.update(
                name
                for decorator in node.decorator_list
                if (name := _fixture_name(decorator, node.name))
            )
        elif not isinstance(node, ast.ClassDef):
            pending.extend(ast.iter_child_nodes(node))  # under ``if`` / ``try``
    return names


def _fixture_name(decorator: ast.expr, function: str) -> str | None:
    """The fixture name *decorator* gives *function*, or ``None`` when it is not a fixture."""
    call = decorator if isinstance(decorator, ast.Call) else None
    target = call.func if call is not None else decorator
    spelled = target.attr if isinstance(target, ast.Attribute) else getattr(target, "id", None)
    if spelled != "fixture":
        return None
    for keyword in call.keywords if call is not None else []:
        if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
            return str(keyword.value.value)
    return function
