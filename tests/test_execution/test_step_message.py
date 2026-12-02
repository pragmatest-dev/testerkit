"""A record keeps any explicitly stated reason on any outcome, and only that.

A skipped step keeps the skip text, an errored step ``ExcType: message``, an assertion
its own text, an operator-stopped step the prompt's text, a ``fail("why")`` its text.
A failure judged by limits and a passing step keep none. A run that ends abnormally
keeps why in ``run_message``; a normal run has none.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow.parquet as pq

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.client import TesterKitClient
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from tests.test_execution.test_sequence_run import wait_for_file_path

_BODY = """\
import pytest

from testerkit.prompts import PromptCancelledError


def test_skipped():
    pytest.skip("bench is down")


def test_errored():
    raise ValueError("boom")


def test_asserts():
    assert 1 == 2, "wrong rail"


@pytest.mark.testerkit_limits(m={"low": 0, "high": 5})
def test_limit_failure(verify):
    verify("m", 7)


def test_passes():
    assert True


@pytest.mark.parametrize("v", [1, 2])
def test_swept(v):
    assert v == 1, "v too high"


{tail}
"""

_STOP = """\
def test_stopped():
    raise PromptCancelledError("operator pressed Stop")
"""


def _run(tmp_path: Path, tail: str) -> tuple[list[dict[str, Any]], dict[str, str | None]]:
    session_id = str(uuid4())
    test_file = tmp_path / "test_msg.py"
    test_file.write_text(_BODY.replace("{tail}", textwrap.dedent(tail)))
    subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "_TESTERKIT_SESSION_ID": session_id},
    )
    runs_q = RunsQuery()
    try:
        deadline = time.monotonic() + 20.0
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
    with StepsQuery() as q:
        steps = {s.step_path or "": s.message for s in q.list_for_run(run_id)}
    return pq.read_table(file_path).to_pylist(), steps


def test_messages_at_rest_and_in_steps_query(tmp_path: Path) -> None:
    rows, steps = _run(tmp_path, "")
    step_rows = {r["step_path"]: r for r in rows if r["record_type"] == "step"}

    assert step_rows["test_skipped"]["step_message"] == "bench is down"
    assert step_rows["test_errored"]["step_message"] == "ValueError: boom"
    assert step_rows["test_asserts"]["step_message"].startswith("wrong rail")
    assert step_rows["test_limit_failure"]["step_message"] is None
    assert step_rows["test_passes"]["step_message"] is None

    vector_rows = {
        r["vector_index"]: r
        for r in rows
        if r["record_type"] == "vector" and r["step_path"] == "test_swept"
    }
    assert vector_rows[0]["vector_message"] is None
    assert vector_rows[1]["vector_message"].startswith("v too high")

    assert steps["test_skipped"] == "bench is down"
    assert steps["test_errored"] == "ValueError: boom"
    assert steps["test_limit_failure"] is None

    (run_row,) = [r for r in rows if r["record_type"] == "run"]
    assert run_row["run_message"] is None


def test_an_operator_stop_is_kept_on_the_step_and_the_run(tmp_path: Path) -> None:
    rows, steps = _run(tmp_path, _STOP)
    assert steps["test_stopped"] == "operator pressed Stop"
    (run_row,) = [r for r in rows if r["record_type"] == "run"]
    assert run_row["run_message"] == "operator pressed Stop"


_SETUP_ERROR = """\
import pytest


@pytest.fixture
def broken_rig():
    raise ValueError("rig missing")


def test_setup_error(broken_rig):
    pass


def test_after():
    assert True
"""


def test_a_setup_error_marks_its_step_not_the_run(tmp_path: Path) -> None:
    rows, steps = _run(tmp_path, _SETUP_ERROR)
    step_rows = {r["step_path"]: r for r in rows if r["record_type"] == "step"}
    assert step_rows["test_setup_error"]["step_message"] == "ValueError: rig missing"
    assert step_rows["test_setup_error"]["step_outcome"] == "errored"
    assert step_rows["test_after"]["step_outcome"] in ("passed", "done")
    (run_row,) = [r for r in rows if r["record_type"] == "run"]
    assert run_row["run_message"] is None


def test_results_client_keeps_an_explicit_fail_text(tmp_path: Path) -> None:
    client = TesterKitClient(data_dir=tmp_path)
    run = client.start_run(uut_serial=f"SN-{uuid4()}", station_definition="bench")
    with run.step("rail_check") as step:
        step.fail("rail sagged")
    with run.step("sweep") as sweep, sweep.vector(v=1) as vec:
        vec.fail("vector sagged")
    with run.step("fine") as fine:
        fine.measure("vcc", 3.3, unit="V", low=3.0, high=3.6)
    test_run = run.finish()

    assert [s.message for s in test_run.steps] == ["rail sagged", None, None]
    rows: list[dict[str, Any]] = []
    ParquetBackend(data_dir=resolve_data_dir())._append_step_rows(test_run, rows)
    by_path = {(r["record_type"], r["step_path"]): r for r in rows}
    assert by_path[("step", "rail_check")]["step_message"] == "rail sagged"
    assert by_path[("vector", "sweep")]["vector_message"] == "vector sagged"
    assert by_path[("step", "fine")]["step_message"] is None
