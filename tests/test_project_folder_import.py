"""The project folder, the one with ``testerkit.yaml``, is importable (#185).

The runs are in this process, which the test suite prefers to new ones.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from testerkit.cli._common import add_import_folders
from testerkit.data.data_dir import resolve_data_dir

_TEST = """\
import sys
from pathlib import Path

from drivers185.psu import Psu
from helper185 import VALUE


def test_driver():
    root = Path(__file__).parents[1]
    assert Psu() and VALUE
    # Behind the installed packages, unless the project's own setting puts it first.
    if not (root / "pyproject.toml").exists():
        installed = [i for i, entry in enumerate(sys.path) if "site-packages" in entry]
        assert sys.path.index(str(root)) > max(installed)
    (root / "count.txt").write_text(str(sys.path.count(str(root))))
"""


def _write_testerkit_yaml(root: Path) -> None:
    (root / "testerkit.yaml").write_text(f"name: demo\ndata_dir: {resolve_data_dir()}\n")


def _project(root: Path) -> Path:
    (root / "drivers185").mkdir()
    (root / "drivers185" / "psu.py").write_text("class Psu:\n    pass\n")
    (root / "helper185.py").write_text("VALUE = 1\n")
    (root / "tests").mkdir()
    # Imported before any test module is collected.
    (root / "tests" / "conftest.py").write_text("import drivers185.psu  # noqa: F401\n")
    (root / "tests" / "test_a.py").write_text(_TEST)
    return root


@pytest.mark.parametrize("setting", [False, True], ids=["plain", "with-pythonpath"])
def test_a_run_imports_from_the_project_folder_once(
    pytester: pytest.Pytester, setting: bool
) -> None:
    root = _project(pytester.path)
    _write_testerkit_yaml(root)
    if setting:
        pytester.makepyprojecttoml('[tool.pytest.ini_options]\npythonpath = ["."]\n')
    before = list(sys.path)

    pytester.runpytest().assert_outcomes(passed=1)

    assert (root / "count.txt").read_text() == "1"
    assert sys.path == before


def test_without_testerkit_yaml_nothing_is_added(pytester: pytest.Pytester) -> None:
    _project(pytester.path)

    result = pytester.runpytest()

    assert result.ret != 0
    result.stderr.fnmatch_lines(["*No module named 'drivers185'*"])


def test_a_command_imports_from_the_project_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path).resolve()
    _write_testerkit_yaml(root)
    monkeypatch.setattr(sys, "path", list(sys.path))

    add_import_folders(root / "tests")
    add_import_folders(root)

    assert sys.path[-1] == str(root)
    assert sys.path.count(str(root)) == 1


_WHICH = """\
import utils185


def test_which():
    assert utils185.WHERE == "mine"
"""


def test_a_pythonpath_folder_comes_before_the_project_folder(pytester: pytest.Pytester) -> None:
    root = pytester.path
    _write_testerkit_yaml(root)
    pytester.makepyprojecttoml('[tool.pytest.ini_options]\npythonpath = ["src"]\n')
    (root / "utils185.py").write_text("WHERE = 'project folder'\n")
    (root / "src").mkdir()
    (root / "src" / "utils185.py").write_text("WHERE = 'mine'\n")
    # Not in the project folder itself: pytest puts a test file's folder first.
    (root / "tests").mkdir()
    (root / "tests" / "test_which.py").write_text(_WHICH)

    pytester.runpytest().assert_outcomes(passed=1)


def test_a_subfolders_pythonpath_comes_before_a_parent_project(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = pytester.path
    _write_testerkit_yaml(root)
    (root / "utils185.py").write_text("WHERE = 'project folder'\n")
    service = root / "service"
    (service / "tests").mkdir(parents=True)
    (service / "pyproject.toml").write_text('[tool.pytest.ini_options]\npythonpath = ["."]\n')
    (service / "utils185.py").write_text("WHERE = 'mine'\n")
    (service / "tests" / "test_which.py").write_text(_WHICH)
    monkeypatch.chdir(service)

    pytester.runpytest().assert_outcomes(passed=1)
