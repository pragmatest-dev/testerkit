"""``action:`` steps run exactly like ``test:`` steps, record ``step_type`` ``action``, and are
not meant to judge: nothing judged is DONE, and code that judges anyway counts and warns once."""

from __future__ import annotations

import textwrap

import pytest

from testerkit.data.models import Outcome, TestStep, retry_aware_rollup
from tests.test_execution.test_sequence_run import DEFAULTS, run_sequence, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pathlib

    def test_plain(context):
        pass

    def test_asserts_ok(context):
        assert 1 + 1 == 2

    def test_asserts_bad(context):
        assert 1 + 1 == 3

    def test_boom(context):
        raise RuntimeError("boom")

    def test_verifies(context, verify, v=3.3):
        verify("v_rail", v)

    def test_flaky(context):
        mark = pathlib.Path("seen_flaky")
        first = not mark.exists()
        mark.write_text("x")
        assert not first
    """
)

BODY = (
    f"{DEFAULTS}\n"
    "setup:\n  - {name: power_on, action: tests/test_rail.py::test_plain}\n"
    "steps:\n  - {name: rail, test: tests/test_rail.py::test_verifies}\n"
    "cleanup:\n  - {name: power_off, action: tests/test_rail.py::test_plain}\n"
)


def _run(pytester: pytest.Pytester, sequence: str, *, want: int):
    write_project(pytester, sequence, test_src=TESTS)
    result, run, rows = run_sequence(pytester, "--sequence", "buck", want=want)
    return result, run, {r.step_name: r for r in rows}, result.stdout.str() + result.stderr.str()


def test_an_action_in_each_list_records_as_an_action_and_is_done(
    pytester: pytest.Pytester,
) -> None:
    result, run, rows, out = _run(pytester, BODY, want=3)
    assert [rows[n].step_type for n in ("power_on", "rail", "power_off")] == [
        "action",
        "test",
        "action",
    ]
    assert [rows[n].outcome for n in ("power_on", "rail", "power_off")] == [
        "done",
        "passed",
        "done",
    ]
    assert run.outcome == "passed"
    assert "takes `verify`" not in out


def test_an_action_that_takes_verify_warns_at_the_start_and_its_verdict_counts(
    pytester: pytest.Pytester,
) -> None:
    sequence = (
        f"{DEFAULTS}\nsteps:\n"
        "  - {name: go, action: tests/test_rail.py::test_verifies, sweeps: [{v: [3.3, 9.9]}]}\n"
    )
    result, run, rows, out = _run(pytester, sequence, want=1)
    assert rows["go"].step_type == "action"
    assert rows["go"].outcome == "failed"  # the sequence's limits apply; 9.9 is outside
    assert run.outcome == "failed"
    assert out.count("action 'go' takes `verify`") == 1, out
    assert "Use `test:`" in out


def test_an_action_that_asserts_without_verify_warns_when_it_judges_once_per_step(
    pytester: pytest.Pytester,
) -> None:
    sequence = (
        "steps:\n"
        "  - {name: ok, action: tests/test_rail.py::test_asserts_ok}\n"
        "  - {name: bad, action: tests/test_rail.py::test_asserts_bad}\n"
        "  - name: bad_again\n    action: tests/test_rail.py::test_asserts_bad\n"
        "    retry: {max_retries: 1}\n"
    )
    result, run, rows, out = _run(pytester, sequence, want=3)
    assert (rows["ok"].outcome, rows["bad"].outcome) == ("passed", "failed")
    for name in ("ok", "bad", "bad_again"):
        assert out.count(f"action '{name}' judged") == 1, out


def test_an_action_that_breaks_is_errored_like_a_test(pytester: pytest.Pytester) -> None:
    sequence = "steps:\n  - {name: boom, action: tests/test_rail.py::test_boom}\n"
    result, run, rows, out = _run(pytester, sequence, want=1)
    assert rows["boom"].outcome == "errored"
    assert run.outcome == "errored"
    assert "judged" not in out


def test_a_flaky_action_retries_and_its_last_attempt_is_its_outcome(
    pytester: pytest.Pytester,
) -> None:
    sequence = (
        "steps:\n  - {name: flaky, action: tests/test_rail.py::test_flaky, "
        "retry: {max_retries: 1}}\n"
    )
    result, run, rows, out = _run(pytester, sequence, want=2)
    assert run.outcome == "passed"


def _attempt(outcome: Outcome, step_type: str) -> TestStep:
    return TestStep(name="s", step_path="s", step_target="t", step_type=step_type, outcome=outcome)


@pytest.mark.parametrize("step_type", ["test", "action"])
def test_the_rollup_counts_only_the_last_attempt_of_a_test_or_an_action(step_type: str) -> None:
    attempts = [_attempt(Outcome.FAILED, step_type), _attempt(Outcome.PASSED, step_type)]
    assert retry_aware_rollup(attempts) == Outcome.PASSED


def test_the_rollup_does_not_collapse_other_step_types() -> None:
    attempts = [_attempt(Outcome.FAILED, "prompt"), _attempt(Outcome.PASSED, "prompt")]
    assert retry_aware_rollup(attempts) == Outcome.FAILED
