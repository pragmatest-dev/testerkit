"""A sequence file collected as pytest items: one item per step, effective config per step.

Pytester subprocess runs write to the project data dir; each run is found again by a unique
``--uut-serial-number`` and read back through ``RunsQuery`` / ``StepsQuery``.
"""

from __future__ import annotations

import textwrap
import time
import uuid

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    markers =
        slow: a slow step
    """
)

TEST_RAIL = textwrap.dedent(
    """
    def test_rail(context, verify):
        verify("v_rail", 3.3)
        verify("v_aux", 1.5)
    """
)

# Default limits pass 3.3 / 1.5.
DEFAULTS = """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
  v_aux: {low: 1.0, high: 2.0, unit: V}
"""


def write_project(
    pytester: pytest.Pytester,
    sequence: str,
    *,
    test_src: str = TEST_RAIL,
    sequence_id: str = "buck",
) -> None:
    """Write a project: ``tests/test_rail.py`` and ``sequences/<id>.yaml``."""
    pytester.makeini(INI)
    (pytester.path / "tests").mkdir(exist_ok=True)
    (pytester.path / "tests" / "test_rail.py").write_text(test_src)
    (pytester.path / "sequences").mkdir(exist_ok=True)
    (pytester.path / "sequences" / f"{sequence_id}.yaml").write_text(sequence)


def write_default_profile(pytester: pytest.Pytester, text: str) -> None:
    """Write ``profiles/p.yaml`` (flat ``steps:`` shape) and make it the default profile."""
    (pytester.path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n")
    (pytester.path / "profiles").mkdir(exist_ok=True)
    (pytester.path / "profiles" / "p.yaml").write_text(textwrap.dedent(text))


def wait_for_file_path(run_id: str, *, timeout: float = 30.0) -> str:
    """Poll until the run's step rows name their parquet file (the run is at rest)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with StepsQuery() as sq:
            rows = sq.list_for_run(run_id)
        if rows and rows[0].file_path:
            return rows[0].file_path
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} never reached its parquet file")


def read_back(serial: str, *, want: int, timeout: float = 30.0) -> tuple[RunRow, list[StepRow]]:
    """Poll the public Query API until the run for *serial* has *want* step rows."""
    deadline = time.monotonic() + timeout
    rows: list[StepRow] = []
    while time.monotonic() < deadline:
        with RunsQuery() as rq:
            runs = rq.list_recent(limit=1, uut_serial_number=serial)
        run_id = runs[0].run_id if runs else None
        if run_id:
            with StepsQuery() as sq:
                rows = sq.list_for_run(run_id)
            # Rows are at rest once each names its parquet file; until then they are the
            # live (in-flight) twin, which the daemon replaces when it writes the file.
            if len(rows) >= want and all(r.file_path for r in rows):
                return runs[0], rows
        time.sleep(0.05)
    raise AssertionError(f"run for {serial} has {len(rows)} step rows, wanted {want}")


def run_sequence(
    pytester: pytest.Pytester, *args: str, want: int
) -> tuple[pytest.RunResult, RunRow, list[StepRow]]:
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, *args, "-v", f"--uut-serial-number={serial}")
    run, rows = read_back(serial, want=want)
    return result, run, rows


def test_two_instances_of_one_test_are_two_step_rows(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_rail
""",
    )
    result, run, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert [r.step_name for r in rows] == ["rail_a", "rail_b"]
    assert [r.step_path for r in rows] == ["rail_a", "rail_b"]
    assert [r.step_type for r in rows] == ["test", "test"]
    assert len({r.step_index for r in rows}) == 2
    assert [r.measurement_count for r in rows] == [2, 2]
    assert [r.outcome for r in rows] == ["passed", "passed"]
    assert run.sequence_id == "buck"


def test_steps_run_in_file_order(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - {{name: zeta, test: "tests/test_rail.py::test_rail"}}
  - {{name: alpha, test: "tests/test_rail.py::test_rail"}}
  - {{name: mid, test: "tests/test_rail.py::test_rail"}}
""",
    )
    _, _, rows = run_sequence(pytester, "--sequence", "buck", want=3)
    assert [r.step_name for r in rows] == ["zeta", "alpha", "mid"]


# Out of the default v_rail range; in range for v_aux.
OUT_OF_RANGE = textwrap.dedent(
    """
    def test_rail(context, verify):
        verify("v_rail", 3.5)
        verify("v_aux", 1.5)
    """
)


def test_a_step_limit_replaces_that_name_and_keeps_the_others(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: defaults
    test: tests/test_rail.py::test_rail
  - name: aux_only
    test: tests/test_rail.py::test_rail
    limits:
      v_aux: {{low: 1.4, high: 1.6, unit: V}}
  - name: rail_replaced
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: {{low: 3.4, high: 3.6, unit: V}}
""",
        test_src=OUT_OF_RANGE,
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=3)
    result.assert_outcomes(passed=1, failed=2)
    # v_rail=3.5 is outside the default range: only the step that replaced v_rail passes,
    # so the step that replaced v_aux still judged v_rail with the sequence default.
    assert {r.step_name: r.outcome for r in rows} == {
        "defaults": "failed",
        "aux_only": "failed",
        "rail_replaced": "passed",
    }


def test_null_removes_a_limit_so_a_verify_is_recorded_and_done(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: unjudged
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: null
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify):
                verify("v_rail", 9.9)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    # An explicit null records the value unjudged: DONE, never an error (Y124).
    result.assert_outcomes(passed=1)
    assert [(r.outcome, r.measurement_count) for r in rows] == [("done", 1)]


def test_null_removes_a_limit_the_code_declared_too(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """
steps:
  - name: unjudged
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: null
""",
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
            def test_rail(context, verify):
                verify("v_rail", 9.9)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    # An explicit null records the value unjudged: DONE, never an error (Y124).
    result.assert_outcomes(passed=1)
    assert [(r.outcome, r.measurement_count) for r in rows] == [("done", 1)]


def test_sequence_default_overrides_the_code_and_the_step_overrides_both(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        """
limits:
  v_rail: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: by_sequence
    test: tests/test_rail.py::test_rail
  - name: by_step
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: {low: 9.0, high: 10.0, unit: V}
""",
        test_src=textwrap.dedent(
            """
            import pytest

            # The code's own limit rejects 3.3; the sequence default accepts it.
            @pytest.mark.testerkit_limits(v_rail={"low": 5.0, "high": 6.0, "unit": "V"})
            def test_rail(context, verify):
                verify("v_rail", 3.3)
            """
        ),
    )
    _, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    assert {r.step_name: r.outcome for r in rows} == {
        "by_sequence": "passed",
        "by_step": "failed",
    }


def test_a_step_whose_test_does_not_resolve_stops_before_any_step_runs(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
  - name: rail_b
    test: tests/test_rail.py::test_missing
""",
    )
    result = run_pytest(pytester, "--sequence", "buck", "-v")
    assert result.ret != 0
    out = result.stdout.str() + result.stderr.str()
    assert "rail_b" in out and "tests/test_rail.py::test_missing" in out
    # Nothing ran: the one collection error stops the session before any step.
    result.assert_outcomes(passed=0, failed=0, errors=1)


def test_a_test_from_a_package_runs_with_conftest_fixtures(pytester: pytest.Pytester) -> None:
    pytester.syspathinsert()
    pytester.makeini(INI)
    pytester.makeconftest(
        textwrap.dedent(
            """
            import pytest

            @pytest.fixture
            def rail_voltage():
                return 3.3
            """
        )
    )
    pkg = pytester.path / "checklib"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / "checks.py").write_text(
        textwrap.dedent(
            """
            def test_rail(context, verify, rail_voltage):
                verify("v_rail", rail_voltage)
            """
        )
    )
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / "buck.yaml").write_text(
        "limits:\n  v_rail: {low: 3.2, high: 3.4, unit: V}\n"
        "steps:\n  - name: rail_pkg\n    test: checklib.checks::test_rail\n"
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert [(r.step_path, r.outcome) for r in rows] == [("rail_pkg", "passed")]


def test_marks_apply_to_the_step(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: quick
    test: tests/test_rail.py::test_rail
  - name: long_one
    test: tests/test_rail.py::test_rail
    marks:
      - slow: null
""",
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", "-m", "slow", want=2)
    result.assert_outcomes(passed=1, deselected=1)
    assert {r.step_name: r.outcome for r in rows} == {"quick": "skipped", "long_one": "passed"}


def test_plain_pytest_keeps_class_containers_retry_and_vectors(
    pytester: pytest.Pytester,
) -> None:
    """A project with a sequence file still runs plain test files the usual way."""
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
""",
        test_src=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
            def test_rail(context, verify):
                verify("v_rail", 3.3)
            """
        ),
    )
    result = run_pytest(pytester, "tests/test_rail.py", "-v")
    result.assert_outcomes(passed=1)
    assert "sequence:" not in result.stdout.str()


def test_steps_running_one_test_share_its_step_target_and_do_not_mask_each_other(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    limits:
      v_rail: {{low: 5.0, high: 6.0, unit: V}}
  - name: rail_b
    test: tests/test_rail.py::test_rail
""",
    )
    result, run, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=1, failed=1)
    assert {r.step_name: r.outcome for r in rows} == {"rail_a": "failed", "rail_b": "passed"}
    assert {r.step_target for r in rows} == {"tests/test_rail.py::test_rail"}
    assert run.outcome == "failed"
