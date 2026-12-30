"""A passing ``assert`` counts in every file of the tests folder, and in no driver."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

from testerkit.pytest_plugin import helper_asserts
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import outcomes
from tests.test_execution.test_sequence_run import DEFAULTS, INI, run_sequence, write_project

pytest_plugins = ["pytester"]

# No module name is used twice: an earlier inner run's module must not answer for a later one.
CHECK = "def check(on):\n    assert on\n"


def _names() -> dict[str, str]:
    tag = uuid.uuid4().hex[:8]
    return {key: f"{key}_{tag}" for key in ("beside", "pkg", "early", "drv")}


def _project(pytester: pytest.Pytester) -> None:
    n = _names()
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: a, test: "tests/test_rail.py::test_beside"}}
  - {{name: b, test: "tests/test_rail.py::test_driver"}}
""",
        test_src=f"""
from {n["beside"]} import check as beside
from {n["pkg"]}.deep import check as in_package
from {n["early"]} import check as early
from drivers.{n["drv"]} import check as driver

def test_beside():
    beside(True)

def test_package():
    in_package(True)

def test_imported_by_conftest():
    early(True)

def test_driver():
    driver(True)
""",
    )
    tests = pytester.path / "tests"
    (tests / f"{n['beside']}.py").write_text(CHECK)
    (tests / n["pkg"]).mkdir()
    (tests / n["pkg"] / "__init__.py").write_text("")
    (tests / n["pkg"] / "deep.py").write_text(CHECK)
    (tests / f"{n['early']}.py").write_text(CHECK)
    (tests / "conftest.py").write_text(f"import {n['early']}\n")
    (pytester.path / "drivers").mkdir()
    (pytester.path / "drivers" / f"{n['drv']}.py").write_text(CHECK)
    # pytest rewrites a registered driver: its asserts still do not count.
    (pytester.path / "conftest.py").write_text(
        f"import pytest\npytest.register_assert_rewrite('drivers.{n['drv']}')\n"
    )


@pytest.mark.parametrize(
    ("test", "outcome"),
    [
        ("test_beside", "passed"),
        ("test_package", "passed"),
        ("test_imported_by_conftest", "passed"),
        ("test_driver", "done"),
    ],
)
def test_a_helpers_assert_counts_and_a_drivers_does_not(
    pytester: pytest.Pytester, test: str, outcome: str
) -> None:
    _project(pytester)
    result, _, rows = run_sequence(pytester, f"tests/test_rail.py::{test}", want=1)
    assert outcomes(rows) == {test: outcome}
    assert "cannot be rewritten" not in result.stdout.str() + result.stderr.str()


def test_a_helpers_assert_counts_in_a_sequence_step(pytester: pytest.Pytester) -> None:
    _project(pytester)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert outcomes(rows) == {"a": "passed", "b": "done"}
    assert "cannot be rewritten" not in result.stdout.str() + result.stderr.str()


def _files(pytester: pytest.Pytester, files: dict[str, str], *, ini: str = "") -> None:
    pytester.makeini(INI + ini)
    for name, text in files.items():
        path = pytester.path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)


def _run(pytester: pytest.Pytester, *args: str) -> str | None:
    """The outcome of the one test that *args* run."""
    result, _, rows = run_sequence(pytester, *args, want=1)
    result.assert_outcomes(passed=1)
    return rows[0].outcome


def _calls(module: str, folder: str) -> str:
    """A test that only calls ``check`` of *module*, found in *folder*."""
    return (
        f"import sys\nsys.path.insert(0, {folder!r})\nfrom {module} import check\n\n"
        "def test_a():\n    check(True)\n"
    )


def test_a_module_outside_the_tests_folder_that_shares_a_helpers_name_does_not_count(
    pytester: pytest.Pytester,
) -> None:
    name = _names()["beside"]
    _files(
        pytester,
        {
            f"tests/mocks/{name}.py": CHECK,
            f"lib/{name}.py": CHECK,
            "tests/test_a.py": _calls(name, str(pytester.path / "lib")),
        },
    )
    assert _run(pytester, "tests/test_a.py") == "done"


@pytest.mark.parametrize("given", [(), ("tests/power/test_a.py",)], ids=["bare", "one_file"])
def test_without_testpaths_the_tests_folder_is_the_projects_tests(
    pytester: pytest.Pytester, given: tuple[str, ...]
) -> None:
    n = _names()
    _files(
        pytester,
        {
            f"tests/common/{n['beside']}.py": CHECK,
            "tests/power/test_a.py": _calls(n["beside"], str(pytester.path / "tests" / "common")),
        },
    )
    assert _run(pytester, *given) == "passed"


def test_the_folder_pytest_was_started_in_is_no_tests_folder(pytester: pytest.Pytester) -> None:
    name = _names()["beside"]
    _files(
        pytester,
        {
            f"src/{name}.py": CHECK,
            "test_a.py": _calls(name, str(pytester.path / "src")),
        },
    )
    assert _run(pytester) == "done"


def test_testpaths_naming_a_file_means_its_folder(pytester: pytest.Pytester) -> None:
    name = _names()["beside"]
    _files(
        pytester,
        {
            f"bench/{name}.py": CHECK,
            "bench/test_a.py": _calls(name, str(pytester.path / "bench")),
        },
        ini="testpaths = bench/test_a.py\n",
    )
    assert _run(pytester) == "passed"


def test_a_drivers_folder_inside_the_tests_folder_does_not_count(
    pytester: pytest.Pytester,
) -> None:
    name = _names()["drv"]
    _files(
        pytester,
        {
            f"tests/drivers/{name}.py": CHECK,
            "tests/test_a.py": _calls(name, str(pytester.path / "tests" / "drivers")),
        },
    )
    assert _run(pytester) == "done"


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_named_pipe_in_the_tests_folder_is_not_read(pytester: pytest.Pytester) -> None:
    _files(pytester, {"tests/test_a.py": "def test_a():\n    pass\n"})
    os.mkfifo(pytester.path / "tests" / "pipe.py")
    run_pytest(pytester, "tests/test_a.py").assert_outcomes(passed=1)


def test_each_tests_folder_is_scanned_once(pytester: pytest.Pytester) -> None:
    _files(pytester, {"bench/power/test_a.py": ""})
    args = ["bench/power/test_a.py::a", "bench/power/test_a.py::b", "bench", "bench/power"]
    config = pytester.parseconfig(*args)
    assert helper_asserts.tests_folders(config) == [Path(pytester.path / "bench").resolve()]
