"""Step rows and step events carry ``step_type`` and ``step_target``.

A test function's step is ``step_type == "test"`` with its pytest node id as the
``step_target``; a test class's own group step is ``"sequence"`` with the class's
node id. The code-identity fields are gone from the step events. Parametrized and
retried tests still roll up exactly as before.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pyarrow.parquet as pq

from testerkit.analysis.runs_query import RunsQuery
from testerkit.data.event_store import EventStore
from tests.test_execution.test_sequence_run import wait_for_file_path

_REMOVED_KEYS = ("node_id", "file", "module", "class_name", "function")

_TEST_BODY = """\
from pathlib import Path

import pytest


class TestSeq:
    def test_alpha(self):
        assert True

    @pytest.mark.parametrize("v", [1, 2])
    def test_param(self, v):
        assert True


@pytest.mark.testerkit_retry(max_retries=1)
def test_flaky_once():
    counter = Path({counter!r})
    attempts = int(counter.read_text()) if counter.exists() else 0
    counter.write_text(str(attempts + 1))
    assert attempts >= 1
"""


def _run_once(tmp_path: Path) -> tuple[str, str, list[dict[str, Any]], list[dict[str, Any]]]:
    session_id = str(uuid4())
    test_file = tmp_path / "test_target.py"
    test_file.write_text(textwrap.dedent(_TEST_BODY.format(counter=str(tmp_path / "attempts.txt"))))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-v"],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ, "_TESTERKIT_SESSION_ID": session_id},
    )
    assert result.returncode == 0, result.stdout + result.stderr

    runs_q = RunsQuery()
    try:
        deadline = time.monotonic() + 15.0
        run_id = None
        while run_id is None and time.monotonic() < deadline:
            runs = runs_q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                run_id = runs[0].run_id
            else:
                time.sleep(0.05)
        assert run_id is not None, f"run for session {session_id} never materialized"
    finally:
        runs_q.close()

    file_path = wait_for_file_path(run_id)
    rows = pq.read_table(file_path).to_pylist()
    step_rows = [r for r in rows if r["record_type"] == "step"]

    store = EventStore.get_shared()
    sess = UUID(session_id)
    events: list[dict[str, Any]] = []
    for event_type in (
        "test.step_started",
        "test.step_ended",
        "test.vector_started",
        "test.vector_ended",
        "test.steps_discovered",
    ):
        events += store.events(session_id=sess, event_type=event_type)
    return str(test_file), run_id, step_rows, events


def test_step_rows_and_events_carry_type_and_target(tmp_path: Path) -> None:
    test_file, _run_id, step_rows, events = _run_once(tmp_path)
    nodeid = Path(test_file).name

    by_path: dict[str, list[dict[str, Any]]] = {}
    for r in step_rows:
        by_path.setdefault(r["step_path"], []).append(r)

    # The class's own group step is a "sequence" keyed by the class node id.
    (group,) = by_path["TestSeq"]
    assert group["step_type"] == "sequence"
    assert group["step_target"].endswith(f"{nodeid}::TestSeq")

    # A test function's step is a "test" keyed by its pytest node id.
    (alpha,) = by_path["TestSeq/test_alpha"]
    assert alpha["step_type"] == "test"
    assert alpha["step_target"].endswith(f"{nodeid}::TestSeq::test_alpha")

    # Parametrized variants roll up onto one step row; retried tests keep one
    # row per attempt.
    assert len(by_path["TestSeq/test_param"]) == 1
    assert by_path["TestSeq/test_param"][0]["step_type"] == "test"
    assert sorted(r["step_retry"] for r in by_path["test_flaky_once"]) == [0, 1]
    assert {r["step_target"] for r in by_path["test_flaky_once"]} == {
        by_path["test_flaky_once"][0]["step_target"]
    }

    # No old column survives on the step rows.
    for old in ("step_node_id", "step_module", "step_file", "step_class", "step_function"):
        assert old not in step_rows[0]

    # Events: step events carry type + target, none of the removed fields.
    started = [e for e in events if e["event_type"] == "test.step_started"]
    assert {e["step_type"] for e in started if e["step_name"] == "TestSeq"} == {"sequence"}
    assert {e["step_type"] for e in started if e["step_name"] == "test_alpha"} == {"test"}
    for e in events:
        if e["event_type"] in ("test.step_started", "test.step_ended"):
            for key in _REMOVED_KEYS:
                assert e.get(key) is None, (e["event_type"], key)

    # Vector events and discovered items use step_target, never node_id.
    vectors = [e for e in events if e["event_type"].startswith("test.vector_")]
    assert vectors
    assert any(e.get("step_target") for e in vectors)
    for e in vectors:
        assert e.get("node_id") is None

    # Y154: a step row is variant-less; each vector row keeps its own `[variant]` target.
    param_vectors = [
        e
        for e in events
        if e["event_type"] == "test.vector_started" and e["step_name"] == "test_param"
    ]
    assert sorted(e["step_target"].rpartition("::")[2] for e in param_vectors) == [
        "test_param[1]",
        "test_param[2]",
    ]
    assert by_path["TestSeq/test_param"][0]["step_target"].endswith("::TestSeq::test_param")

    (discovered,) = [e for e in events if e["event_type"] == "test.steps_discovered"]
    for item in discovered["items"]:
        assert item["step_target"]
        for key in _REMOVED_KEYS:
            assert key not in item
