"""A limit written on a step that no ``verify`` asked for gives a warning (Y288)."""

from __future__ import annotations

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import write_project

pytest_plugins = ["pytester"]

_TEST = """\
import pytest

def test_rail(verify):
    verify("v_rail", 9.0)

def test_sweep(verify, load):
    verify("v_rail", 9.0)
    if load == 2:
        verify("v_drop", 0.1)

def test_walk(vectors, verify):
    for vector in vectors:
        if vector.params["load"] == 1:
            verify("v_drop", 0.1)

def test_fixture_reads(limits, measure):
    measure("v_rail", 9.0)

def test_skips(verify):
    pytest.skip("no load")

def test_stops(verify):
    raise RuntimeError("supply tripped")
"""

_NOT_USED = "*the limit* for *not used*"


def _sequence(steps: str) -> str:
    return "limits:\n  v_rail: {low: 0, high: 100}\n  v_shared: {low: 0, high: 1}\nsteps:\n" + steps


def _step(test: str, more: str) -> str:
    return f'  - name: rail\n    test: "tests/test_rail.py::{test}"\n{more}'


def _run(pytester: pytest.Pytester, sequence: str, *args: str) -> pytest.RunResult:
    write_project(pytester, sequence, sequence_id="s", test_src=_TEST)
    return run_pytest(pytester, "--sequence=s", *args)


def test_a_misspelled_name_is_reported(pytester: pytest.Pytester) -> None:
    step = _step("test_rail", "    limits: {v_rial: {low: 3.2, high: 3.4}}\n")
    result = _run(pytester, _sequence(step))
    result.assert_outcomes(passed=1, warnings=1)
    result.stdout.fnmatch_lines(
        [
            "*sequences/s.yaml: step rail: the limit for 'v_rial' was not used.",
            "*Measured: v_rail",
        ]
    )


def test_a_measurement_the_test_leaves_out_is_reported(pytester: pytest.Pytester) -> None:
    step = _step("test_rail", "    limits: {v_drop: {high: 1}, i_in: {high: 2}}\n")
    result = _run(pytester, _sequence(step))
    result.stdout.fnmatch_lines(["*the limits for 'i_in', 'v_drop' were not used."])


@pytest.mark.parametrize(
    "step",
    [
        _step("test_sweep", "    sweeps: [{load: [1, 2, 3]}]\n    limits: {v_drop: {high: 1}}\n"),
        _step("test_walk", "    sweeps: [{load: [1, 2, 3]}]\n    limits: {v_drop: {high: 1}}\n"),
    ],
    ids=["one-item-per-vector", "vectors-fixture"],
)
def test_use_in_one_of_several_vectors_is_enough(pytester: pytest.Pytester, step: str) -> None:
    result = _run(pytester, _sequence(step))
    result.stdout.no_fnmatch_line(_NOT_USED)


def test_a_step_warns_once_for_all_its_vectors(pytester: pytest.Pytester) -> None:
    step = _step("test_sweep", "    sweeps: [{load: [1, 3, 4]}]\n    limits: {v_drop: {high: 1}}\n")
    result = _run(pytester, _sequence(step))
    result.assert_outcomes(passed=3, warnings=1)


@pytest.mark.parametrize(
    ("test", "more"),
    [
        ("test_rail", ""),
        ("test_rail", "    limits: {v_rial: null}\n"),
        ("test_skips", "    limits: {v_drop: {high: 1}}\n"),
        ("test_stops", "    limits: {v_drop: {high: 1}}\n"),
        ("test_rail", "    skip: true\n    limits: {v_drop: {high: 1}}\n"),
    ],
    ids=["shared-limit", "null", "skipped-by-the-test", "stopped", "skipped-by-the-sequence"],
)
def test_no_warning(pytester: pytest.Pytester, test: str, more: str) -> None:
    result = _run(pytester, _sequence(_step(test, more)))
    result.stdout.no_fnmatch_line(_NOT_USED)


def test_a_name_only_measured_is_reported(pytester: pytest.Pytester) -> None:
    step = _step("test_fixture_reads", "    limits: {v_rail: {high: 10}}\n")
    result = _run(pytester, _sequence(step))
    result.stdout.fnmatch_lines(["*the limit for 'v_rail' was not used.", "*Measured: v_rail"])


@pytest.mark.parametrize(
    ("profile", "step", "args"),
    [
        ("sequence: s\n", "rail", []),
        ("", "test_rail", ["-k", "test_rail"]),
    ],
    ids=["over-a-sequence", "plain-test"],
)
def test_a_profile_limit_on_a_step_is_reported(
    pytester: pytest.Pytester, profile: str, step: str, args: list[str]
) -> None:
    write_project(
        pytester,
        _sequence(_step("test_rail", "")),
        sequence_id="s",
        test_src=_TEST,
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        f"{profile}steps:\n  {step}:\n    limits: {{v_rial: {{high: 1}}}}\n"
    )
    result = run_pytest(pytester, "--test-profile=p", *args)
    result.stdout.fnmatch_lines([f"*profiles/p.yaml: step {step}: the limit for 'v_rial' was *"])
