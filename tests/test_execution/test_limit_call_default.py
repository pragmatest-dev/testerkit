"""A limit in the ``verify`` call is a default: a sequence or profile replaces it (Y289)."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

_TEST = """\
import pytest

WIDE = {"low": 0, "high": 10}

def test_top(verify):
    verify("v_top", 9.0, limit=WIDE)

def test_step(verify):
    verify("v_step", 9.0, limit=WIDE)

def test_null(verify):
    assert verify("v_null", 9.0, limit={"low": 0, "high": 1}).outcome == "done"

def test_unset(verify):
    verify("v_unset", 9.0, limit=WIDE)

@pytest.mark.testerkit_limits(v_marker={"low": 0, "high": 1}, v_marker_null=None)
def test_marker(verify):
    assert verify("v_marker", 9.0, limit=WIDE).limit_high == 10
    assert verify("v_marker_null", 9.0, limit=WIDE).limit_high == 10
"""

_SEQUENCE = """\
limits:
  v_top: {low: 3, high: 4}
steps:
  - {name: top, test: "tests/test_rail.py::test_top"}
  - name: step
    test: tests/test_rail.py::test_step
    limits: {v_step: {low: 3, high: 4}}
  - name: nulled
    test: tests/test_rail.py::test_null
    limits: {v_null: null}
  - {name: unset, test: "tests/test_rail.py::test_unset"}
  - {name: marker, test: "tests/test_rail.py::test_marker"}
"""


def test_a_sequence_limit_replaces_the_one_in_the_call(pytester: pytest.Pytester) -> None:
    write_project(pytester, _SEQUENCE, sequence_id="s", test_src=_TEST)
    result = run_pytest(pytester, "--sequence=s")
    result.assert_outcomes(failed=2, passed=3)
    result.stdout.fnmatch_lines(
        ["*v_top = 9.0 fails limit 3 ≤ v_top ≤ 4*", "*v_step = 9.0 fails limit 3 ≤ v_step ≤ 4*"]
    )


@pytest.mark.parametrize(
    ("profile", "key"),
    [("sequence: s\n", "step"), ("", "test_unset")],
    ids=["over-a-sequence", "plain-test"],
)
def test_a_profile_limit_replaces_the_one_in_the_call(
    pytester: pytest.Pytester, profile: str, key: str
) -> None:
    write_project(pytester, _SEQUENCE, sequence_id="s", test_src=_TEST)
    name = "v_step" if key == "step" else "v_unset"
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        f"{profile}steps:\n  {key}:\n    limits: {{{name}: {{low: 0, high: 2}}}}\n"
    )
    result = run_pytest(pytester, "--test-profile=p", "-k", key)
    result.stdout.fnmatch_lines([f"*{name} = 9.0 fails limit 0 ≤ {name} ≤ 2*"])


def test_a_profile_null_removes_the_limit_of_the_call(pytester: pytest.Pytester) -> None:
    pytester.makepyfile(
        test_a="""
        def test_a(verify):
            assert verify("v", 9.0, limit={"high": 1}).outcome == "done"
        """
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text("steps:\n  test_a:\n    limits: {v: null}\n")
    run_pytest(pytester, "--test-profile=p").assert_outcomes(passed=1)
