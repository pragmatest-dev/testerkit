"""A sweep that stops lists the vectors that did not start, with their values and the reason:
``testerkit show``, the HTML report and the run page."""

from __future__ import annotations

import time
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.cli import main
from testerkit.reports.core import load_run_data
from testerkit.ui.pages.results.detail import _build_step_rows, _load_runs
from testerkit.ui.shared.services import get_run_detail
from tests.test_execution.inner_run import run_file

pytest_plugins = ["pytester"]

_STOPPED = """
import pytest

@pytest.mark.testerkit_sweeps([{"temp": [25, 55, 85]}])
def test_rail(temp, verify):
    verify("rail", 9, limit={"high": 1})
"""


def test_a_stopped_sweep_lists_the_vectors_that_did_not_start(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_stopped.py"
    test_file.write_text(_STOPPED)
    pytester.makeini("[pytest]\naddopts = -x\n")  # stops the sweep at its first vector
    run_file(pytester, test_file, session_id=session_id)
    with RunsQuery() as q:
        deadline = time.monotonic() + 15.0
        while not (runs := q.list_for_session(session_id)) and time.monotonic() < deadline:
            time.sleep(0.2)
    run_id = str(runs[0].run_id)

    shown = CliRunner().invoke(main, ["show", run_id]).output
    for temp in (55, 85):
        assert f"      not_started at temp={temp}: " in shown, shown
    assert shown.count("not_started at") == 2, shown
    assert "not started: " not in shown, shown  # the word above says it

    notes = load_run_data(run_id).step_notes
    unrun = [n for n in notes if n["message"].startswith("at temp=")]
    assert [n["step_name"] for n in unrun] == ["test_rail", "test_rail"]
    assert [n["message"].split(": ")[0] for n in unrun] == ["at temp=55", "at temp=85"]
    assert not [n for n in unrun if "not started" in n["message"]]  # the outcome says it
    assert "  Steps: 1\n" in shown, shown

    run, _, _, _ = get_run_detail(run_id)
    assert run is not None
    (data,) = _load_runs([run])
    assert len(data.steps) == 1  # the vectors are not counted as steps
    (_, group) = _build_step_rows(data.step_records())
    assert group["message"] == "2 vectors not started: temp 55…85"
    expanded = _build_step_rows(data.step_records(), expanded=frozenset({group["group_key"]}))
    assert [r["inputs"] for r in expanded[2:]] == ["temp=55", "temp=85"]


_MARKED = """
import pytest

ran = []

@pytest.mark.parametrize(
    "vin", [3.3, pytest.param(12, marks=pytest.mark.skip(reason="board max 6 V")), 5]
)
@pytest.mark.testerkit_sweeps([{"load": [1, {"value": 2, "marks": ["skip"]}]}])
def test_crossed(vectors, measure):
    assert len(vectors) == 2
    for v in vectors:
        measure("v", v["vin"])
        ran.append((v["vin"], v["load"]))
    assert ran == [(3.3, 1), (5, 1)]

@pytest.mark.parametrize(
    "vin", [pytest.param(12, marks=pytest.mark.skipif("1 > 0", reason="too high"))]
)
def test_all(vectors):
    raise AssertionError("the body ran")

@pytest.mark.parametrize("vin", [pytest.param(1, marks=pytest.mark.skipif(False, reason="x"))])
def test_condition_false(vectors):
    assert [v["vin"] for v in vectors] == [1]

@pytest.mark.parametrize("vin", [pytest.param(1, marks=pytest.mark.xfail)])
def test_refused(vectors):
    raise AssertionError("the body ran")
"""


def test_a_value_marked_skip_is_left_out_of_a_loop(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_marked.py"
    test_file.write_text(_MARKED)
    result = run_file(pytester, test_file, session_id=session_id)
    result.assert_outcomes(passed=2, skipped=1, errors=1)
    result.stdout.fnmatch_lines(["*test_refused: `xfail` marks a value *(vin=1)*"])
    with RunsQuery() as q:
        deadline = time.monotonic() + 15.0
        while not (runs := q.list_for_session(session_id)) and time.monotonic() < deadline:
            time.sleep(0.2)

    shown = CliRunner().invoke(main, ["show", str(runs[0].run_id)]).output
    for at, reason in (
        ("load=1, vin=12", "board max 6 V"),
        ("load=2, vin=3.3", "unconditional skip"),
        ("load=2, vin=5", "unconditional skip"),
        ("load=2, vin=12", "board max 6 V"),
        ("vin=12", "too high"),
    ):
        assert f"      skipped at {at}: {reason}\n" in shown, shown
    assert shown.count("skipped at") == 5, shown
    assert "not_started at vin=12" not in shown, shown
