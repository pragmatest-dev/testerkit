"""One ``context`` for every level: ``level="run"`` writes the run record.

Pytester subprocess runs write to the project data dir; runs are found by a unique ``--uut-serial``.
"""

from __future__ import annotations

import textwrap

import pytest

from testerkit.data.events import RunStarted
from testerkit.execution.harness import Context, TestHarness
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_calls import TestParamsAtTheirLevel, run_all
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

CONFTEST = textwrap.dedent(
    """
    import pytest

    @pytest.fixture(autouse=True, scope="session")
    def _run_facts(context):
        context.configure("x", 1, level="run")
        context.configure("shift", "day", unit="h")
        context.observe("lab_temp", 21.5, level="run")
    """
)

TESTS = textwrap.dedent(
    """
    def test_rail(context, verify):
        context.observe("vin_seen", 5.0)
        context.observe("humidity", 40.0, level="run")
        context.configure("vin", 5.0)
        verify("v_rail", 3.3)
    """
)


def _run_io(pytester: pytest.Pytester, sequence: str) -> dict[str, dict[str, object]]:
    write_project(pytester, sequence, test_src=TESTS)
    (pytester.path / "conftest.py").write_text(CONFTEST)
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    return TestParamsAtTheirLevel._run_row_io(rows)


def test_a_session_fixture_and_a_test_write_the_run_record(pytester: pytest.Pytester) -> None:
    io = _run_io(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
""",
    )
    assert io["inputs"] == {"x": 1, "shift": "day"}
    assert str(io["outputs"].pop("run_config")).startswith("file://")  # every run's manifest
    assert io["outputs"] == {"lab_temp": 21.5, "humidity": 40.0}


FIXTURE_TESTS = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def psu_setup(context, request):
        context.configure("psu_v", 5.0 if request.node.name == "first" else 12.0)

    def test_a(psu_setup, context):
        context.observe("x", 1)

    def test_b(psu_setup, context):
        context.observe("x", 2)
    """
)


def test_a_function_fixture_writes_its_own_tests_record_not_the_run_record(
    pytester: pytest.Pytester,
) -> None:
    """A function-scoped fixture runs before its step opens, but it is not "before the first
    step of the session": its value belongs to its own test (L3c review M2)."""
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: first
    test: tests/test_rail.py::test_a
  - name: second
    test: tests/test_rail.py::test_b
""",
        test_src=FIXTURE_TESTS,
    )
    result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert {r.step_path: r.inputs.get("psu_v") for r in rows} == {"first": 5.0, "second": 12.0}
    assert "psu_v" not in TestParamsAtTheirLevel._run_row_io(rows)["inputs"]


def test_a_test_writes_its_own_record_by_default(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
""",
        test_src=TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    result, _, rows, _ = run_all(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    (step,) = rows
    assert step.outputs["vin_seen"] == 5.0
    assert step.inputs.get("vin") == 5.0
    # a run-level value is written once, on the run record, not on the emitting step
    assert "humidity" not in step.outputs


def test_a_prompt_step_with_level_run_answers_on_the_run_record(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: badge
    level: run
    prompt: {{message: Scan badge, prompt_type: text}}
    auto_answer: EMP-1
""",
        test_src=TESTS,
    )
    result, run, rows = run_sequence(pytester, "--sequence", "buck", "--auto-confirm", want=1)
    result.assert_outcomes(passed=1)
    outputs = TestParamsAtTheirLevel._run_row_io(rows)["outputs"]
    assert str(outputs.pop("run_config")).startswith("file://")
    assert outputs == {"badge": "EMP-1"}


@pytest.mark.parametrize("method", ["configure", "observe"])
def test_any_other_level_is_a_usage_error_naming_run(method: str) -> None:
    ctx = Context()
    with pytest.raises(pytest.UsageError, match='level="run"'):
        getattr(ctx, method)("a", 1, level="step")


def test_the_run_context_fixture_errors_with_the_replacement(pytester: pytest.Pytester) -> None:
    pytester.makeini("[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n")
    pytester.makepyfile("def test_x(run_context):\n    pass\n")
    result = run_pytest(pytester)
    out = "\n".join(result.outlines + result.errlines)
    assert result.ret != 0
    assert "context" in out
    assert 'level="run"' in out


def test_the_harness_run_context_errors_with_the_replacement() -> None:
    harness = TestHarness.__new__(TestHarness)
    with pytest.raises(pytest.UsageError, match='level="run"'):
        harness.run_context  # noqa: B018


def test_run_started_carries_no_custom_metadata() -> None:
    assert "custom_metadata" not in RunStarted.model_fields
