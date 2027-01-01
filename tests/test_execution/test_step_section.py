"""A recorded step says which list of its sequence it sat in: ``step_section`` is ``setup``,
``steps`` or ``cleanup`` for a sequence step and empty for a plain pytest run.

A step of a called sequence carries its own section in that sequence; the call step carries the
section it sits in. Swept, skipped and never-started steps carry it too.
"""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import DEFAULTS, INI, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    def test_ok(context, verify, vin=5.0):
        verify("v_rail", 3.3)

    def test_bad(context, verify):
        verify("v_rail", 9.9)

    def test_plain(context):
        pass
    """
)

CALLEE = """
setup:
  - {name: c_on, action: tests/test_rail.py::test_plain}
steps:
  - {name: c_rail, test: tests/test_rail.py::test_ok, sweeps: [{vin: [3, 4]}]}
cleanup:
  - {name: c_off, test: tests/test_rail.py::test_ok, sweeps: [{vin: [3, 4]}]}
"""


def run_all(
    pytester: pytest.Pytester, *args: str, want: int
) -> tuple[list[StepRow], list[StepRow]]:
    serial = uuid.uuid4().hex
    run_pytest(pytester, *args, "-v", f"--uut-serial-number={serial}")
    deadline = time.monotonic() + 30.0
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        if runs and runs[0].run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(runs[0].run_id, include_incomplete=True)
                vectors = sq.list_vectors_for_run(runs[0].run_id, include_incomplete=True)
            if len(rows) >= want and all(r.file_path for r in rows):
                return rows, vectors
        time.sleep(0.05)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


def _sections(rows: list[StepRow]) -> dict[str, str | None]:
    return {r.step_path or "": r.step_section for r in rows}


def test_each_list_of_a_sequence_stamps_its_steps(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
setup:
  - {{name: power_on, action: tests/test_rail.py::test_plain}}
steps:
  - {{name: rail, test: tests/test_rail.py::test_ok}}
  - name: swept
    test: tests/test_rail.py::test_ok
    sweeps: [{{vin: [3, 4]}}]
  - {{name: left_out, test: tests/test_rail.py::test_ok, skip: "not on this bench"}}
cleanup:
  - {{name: power_off, action: tests/test_rail.py::test_plain}}
""",
        test_src=TESTS,
    )
    rows, vectors = run_all(pytester, "--sequence", "buck", want=5)
    assert _sections(rows) == {
        "power_on": "setup",
        "rail": "main",
        "swept": "main",
        "left_out": "main",  # skipped without running
        "power_off": "cleanup",
    }
    # The vector rows of a swept step carry its section.
    assert {v.step_section for v in vectors if v.step_path == "swept"} == {"main"}


def test_a_step_that_never_started_still_has_its_section(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
setup:
  - {{name: gate, test: tests/test_rail.py::test_bad, on_fail: stop}}
  - {{name: after_gate, action: tests/test_rail.py::test_plain}}
steps:
  - {{name: rail, test: tests/test_rail.py::test_ok}}
cleanup:
  - {{name: power_off, action: tests/test_rail.py::test_plain}}
""",
        test_src=TESTS,
    )
    rows, _ = run_all(pytester, "--sequence", "buck", want=4)
    by_path = {r.step_path: r for r in rows}
    assert by_path["rail"].outcome is None  # never started
    assert _sections(rows) == {
        "gate": "setup",
        "after_gate": "setup",
        "rail": "main",
        "power_off": "cleanup",
    }


def test_called_sequences_carry_their_own_sections_and_the_call_the_one_it_sits_in(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: top_call, sequence: callee}}
cleanup:
  - {{name: end_call, sequence: callee}}
""",
        test_src=TESTS,
    )
    (pytester.path / "sequences" / "callee.yaml").write_text(CALLEE)
    rows, vectors = run_all(pytester, "--sequence", "buck", want=8)
    assert _sections(rows) == {
        "top_call": "main",  # the call sits in `steps:`
        "top_call/c_on": "setup",  # and its steps keep their own lists in the callee
        "top_call/c_rail": "main",
        "top_call/c_off": "cleanup",
        "end_call": "cleanup",  # a call in `cleanup:`
        "end_call/c_on": "setup",
        "end_call/c_rail": "main",
        "end_call/c_off": "cleanup",
    }
    # A called sequence's swept steps: each vector carries the step's own section, also when
    # the call sits in `cleanup:`.
    assert {(v.step_path, v.step_section) for v in vectors if v.step_path in _sections(rows)} == {
        ("top_call/c_rail", "main"),
        ("top_call/c_off", "cleanup"),
        ("end_call/c_rail", "main"),
        ("end_call/c_off", "cleanup"),
    }


def test_a_plain_pytest_run_has_no_section(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_rail.py").write_text(
        textwrap.dedent(
            """
            def test_rail(context, verify):
                verify("v_rail", 3.3)
            """
        )
    )
    rows, _ = run_all(pytester, "tests/test_rail.py", want=1)
    assert [r.step_section for r in rows] == [None]
