"""Retry works for anyone who installs TesterKit.

``testerkit_retry`` only adds a ``flaky`` mark; the re-runs come from
``pytest-rerunfailures``. TesterKit reads that plugin's per-item
``execution_count`` to stamp ``step_retry``, so a rename there would silently
break the step rows.
"""

from __future__ import annotations

import textwrap
import time
from importlib.metadata import requires
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.inner_run import run_file, run_inner

pytest_plugins = ["pytester"]


def test_distribution_requires_rerunfailures() -> None:
    names = {r.split(";")[0].strip().lower() for r in requires("testerkit") or []}
    assert any(n.startswith("pytest-rerunfailures") for n in names), sorted(names)


def test_retry_marker_fails_once_then_passes_as_two_step_rows(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    counter = pytester.path / "attempts.txt"
    test_file = pytester.path / "test_flaky_once.py"
    test_file.write_text(
        textwrap.dedent(
            f"""\
            from pathlib import Path

            import pytest

            @pytest.mark.testerkit_retry(max_retries=1)
            def test_flaky_once():
                counter = Path({str(counter)!r})
                attempts = int(counter.read_text()) if counter.exists() else 0
                counter.write_text(str(attempts + 1))
                assert attempts >= 1
            """
        )
    )
    result = run_file(pytester, test_file, session_id=session_id)
    assert result.ret == 0, result.stdout.str() + result.stderr.str()
    assert counter.read_text() == "2"

    runs_q = RunsQuery()
    try:
        deadline = time.monotonic() + 15.0
        run_id = None
        run_outcome = None
        while run_id is None and time.monotonic() < deadline:
            runs = runs_q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                run_id = runs[0].run_id
                run_outcome = runs[0].outcome
            else:
                time.sleep(0.2)
        assert run_id is not None, f"run for session {session_id} never materialized"
    finally:
        runs_q.close()

    with StepsQuery() as q:
        steps = q.list_for_run(run_id)

    assert [(s.step_retry, s.outcome) for s in steps] == [(0, "failed"), (1, "passed")]
    assert run_outcome == "passed"


def test_positional_retry_argument_is_refused(pytester: pytest.Pytester) -> None:
    result, _ = run_inner(
        pytester,
        "import pytest\n\n@pytest.mark.testerkit_retry(1)\ndef test_one():\n    pass\n",
    )
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*testerkit_retry(max_retries=1)*"])


def _recorded(pytester: pytest.Pytester, source: str) -> tuple[int, str | None, list]:
    """Run *source* and read back the exit code, the run outcome and the step rows."""
    session_id = str(uuid4())
    test_file = pytester.path / "test_case.py"
    test_file.write_text(textwrap.dedent(source))
    result = run_file(pytester, test_file, session_id=session_id)
    run = None
    with RunsQuery() as runs_q:
        deadline = time.monotonic() + 15.0
        while run is None and time.monotonic() < deadline:
            runs = runs_q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                run = runs[0]
            else:
                time.sleep(0.2)
    assert run is not None and run.run_id is not None, result.stdout.str()
    with StepsQuery() as q:
        return int(result.ret), run.outcome, q.list_for_run(run.run_id)


def test_a_recovered_setup_failure_does_not_error_the_run(pytester: pytest.Pytester) -> None:
    ret, outcome, steps = _recorded(
        pytester,
        """
        import pytest

        seen = set()

        @pytest.fixture
        def bench(request):
            if request.node.name not in seen:
                seen.add(request.node.name)
                raise RuntimeError("no reply")

        @pytest.mark.testerkit_retry(max_retries=1)
        def test_plain(bench):
            pass

        @pytest.mark.parametrize("vin", [5])
        @pytest.mark.testerkit_retry(max_retries=1)
        def test_swept(bench, vin):
            pass

        @pytest.mark.testerkit_params(mode="fast")
        @pytest.mark.testerkit_retry(max_retries=1)
        def test_with_params(bench, mode):
            pass

        @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
        @pytest.mark.testerkit_retry(max_retries=1)
        def test_loop(bench, vectors):
            for vector in vectors:
                pass

        @pytest.fixture
        def second_only(vin):
            if vin == 2 and "later" not in seen:
                seen.add("later")
                raise RuntimeError("no reply at 2")

        @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
        @pytest.mark.testerkit_retry(max_retries=1)
        def test_later_vector(vin, second_only):
            pass
        """,
    )
    rows = [(s.step_name, s.step_retry, s.outcome, s.message) for s in steps]
    # Nothing was judged, so the run is done, not errored.
    assert (ret, outcome) == (0, "done"), rows
    # The failed setup of the second vector is on record, under the attempt it broke.
    assert ("test_later_vector", 0, "errored", "RuntimeError: no reply at 2") in rows


def test_a_loop_that_never_set_up_stays_errored_beside_one_that_passed(
    pytester: pytest.Pytester,
) -> None:
    ret, outcome, steps = _recorded(
        pytester,
        """
        import pytest

        @pytest.fixture(params=["a", "b"])
        def lane(request):
            if request.param == "a":
                raise RuntimeError("lane a is dead")

        @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
        def test_loop(lane, vectors):
            for vector in vectors:
                pass
        """,
    )
    assert (ret, outcome) == (1, "errored"), [(s.step_name, s.outcome) for s in steps]


def test_a_retry_after_the_last_teardown_failed_stays_in_its_run(
    pytester: pytest.Pytester,
) -> None:
    ret, outcome, steps = _recorded(
        pytester,
        """
        import pytest

        torn_down = []

        @pytest.fixture
        def supply():
            yield
            torn_down.append(1)
            if len(torn_down) == 1:
                raise RuntimeError("supply did not turn off")

        @pytest.mark.testerkit_retry(max_retries=1)
        def test_last(supply):
            pass
        """,
    )
    rows = [(s.step_retry, s.outcome, s.message) for s in steps]
    assert (ret, outcome) == (0, "done"), rows
    assert rows == [
        (0, "errored", "RuntimeError: supply did not turn off"),
        (1, "done", None),
    ]


def test_a_teardown_failure_errors_a_clean_step_not_a_failed_one(pytester: pytest.Pytester) -> None:
    ret, outcome, steps = _recorded(
        pytester,
        """
        import pytest

        @pytest.fixture
        def supply():
            yield
            raise RuntimeError("supply did not turn off")

        def test_rail(supply):
            assert True

        def test_log_rail(supply):
            pass

        def test_weak_rail(supply, verify):
            verify("v_rail", 0.1, limit={"low": 3.2, "high": 3.4})
        """,
    )
    assert (ret, outcome) == (1, "errored")
    assert [(s.step_name, s.outcome) for s in steps] == [
        ("test_rail", "errored"),
        ("test_log_rail", "errored"),
        ("test_weak_rail", "failed"),
    ]
    assert steps[0].message == "RuntimeError: supply did not turn off"
