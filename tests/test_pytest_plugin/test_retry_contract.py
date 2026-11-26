"""Retry works for anyone who installs TesterKit.

``testerkit_retry`` only adds a ``flaky`` mark; the re-runs come from
``pytest-rerunfailures``. TesterKit reads that plugin's per-item
``execution_count`` to stamp ``step_retry``, so a rename there would silently
break the step rows.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from importlib.metadata import requires
from pathlib import Path
from uuid import uuid4

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery


def test_distribution_requires_rerunfailures() -> None:
    names = {r.split(";")[0].strip().lower() for r in requires("testerkit") or []}
    assert any(n.startswith("pytest-rerunfailures") for n in names), sorted(names)


def test_retry_marker_fails_once_then_passes_as_two_step_rows(tmp_path: Path) -> None:
    session_id = str(uuid4())
    counter = tmp_path / "attempts.txt"
    test_file = tmp_path / "test_flaky_once.py"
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
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-v"],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "_TESTERKIT_SESSION_ID": session_id},
    )
    assert result.returncode == 0, result.stdout + result.stderr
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
