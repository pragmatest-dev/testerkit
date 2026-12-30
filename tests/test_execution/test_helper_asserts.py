"""A passing ``assert`` counts in every file of the tests folder, and in no driver."""

from __future__ import annotations

import uuid

import pytest

from tests.test_execution.test_sequence_on_fail import outcomes
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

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
