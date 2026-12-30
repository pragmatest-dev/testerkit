"""A run made with ``--test-profile`` records the profile name as ``profile_id``.

The inner pytest subprocess inherits our ``TESTERKIT_HOME`` (set in ``conftest.py``); the run is
scoped by a unique ``_TESTERKIT_SESSION_ID`` and read back through the public ``RunsQuery``.
"""

from __future__ import annotations

import time
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunRow, RunsQuery
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]


def _run_for_session(session_id: str, *, timeout: float = 15.0) -> RunRow | None:
    deadline = time.monotonic() + timeout
    q = RunsQuery()
    try:
        while time.monotonic() < deadline:
            runs = q.list_for_session(session_id)
            if runs:
                return runs[0]
            time.sleep(0.2)
    finally:
        q.close()
    return None


def test_profile_name_reads_back_as_profile_id(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makefile(".yaml", testerkit="name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bench_a.yaml").write_text("test_phase: development\n")
    pytester.makepyfile(
        """
        def test_dummy(context, measure):
            measure("dummy", 1.0)
        """
    )
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(
        pytester,
        f"--uut-serial-number=SN-{uuid4().hex[:8]}",
        "--test-profile=bench_a",
        "--mock-instruments",
        "-q",
    )
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.profile_id == "bench_a"
    assert run.sequence_id is None


def test_default_profile_reads_back_as_profile_id(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytester.makefile(".yaml", testerkit="name: demo\ndefault_profile: bench_a\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bench_a.yaml").write_text("test_phase: development\n")
    pytester.makepyfile(
        """
        def test_dummy(context, measure):
            measure("dummy", 1.0)
        """
    )
    session_id = str(uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    result = run_pytest(
        pytester, f"--uut-serial-number=SN-{uuid4().hex[:8]}", "--mock-instruments", "-q"
    )
    result.assert_outcomes(passed=1)

    run = _run_for_session(session_id)
    assert run is not None, f"no run materialized for session {session_id}"
    assert run.profile_id == "bench_a"
