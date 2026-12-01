"""A swept or parametrized step's row carries the variant-less ``step_target``.

The step row's ``step_target`` is the test's node id without the ``[variant]`` id; the
vector rows keep the variant (their own ``step_target``, when present, is not asserted here).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import pyarrow.parquet as pq

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery

_BODY = """\
import pytest


@pytest.mark.parametrize("vin", [1, 2])
def test_rail(vin):
    assert True


class TestGroup:
    @pytest.mark.parametrize("v", [1, 2])
    def test_member(self, v):
        assert True
"""


def test_step_rows_carry_the_variant_less_step_target(tmp_path: Path) -> None:
    session_id = str(uuid4())
    test_file = tmp_path / "test_sweep_target.py"
    test_file.write_text(_BODY)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        timeout=120,
        env={**os.environ, "_TESTERKIT_SESSION_ID": session_id},
    )
    assert result.returncode == 0, result.stdout + result.stderr

    runs_q = RunsQuery()
    try:
        deadline = time.monotonic() + 20.0
        run_id = None
        while run_id is None and time.monotonic() < deadline:
            runs = runs_q.list_for_session(session_id)
            if runs and runs[0].ended_at is not None:
                run_id = runs[0].run_id
            else:
                time.sleep(0.2)
        assert run_id is not None
    finally:
        runs_q.close()

    with StepsQuery() as q:
        steps = q.list_for_run(run_id)
        file_path = steps[0].file_path
    assert file_path is not None
    rows = pq.read_table(file_path).to_pylist()
    step_rows = {r["step_path"]: r for r in rows if r["record_type"] == "step"}
    vector_rows = [r for r in rows if r["record_type"] == "vector"]

    name = test_file.name
    assert step_rows["test_rail"]["step_target"].endswith(f"{name}::test_rail")
    assert step_rows["TestGroup/test_member"]["step_target"].endswith(
        f"{name}::TestGroup::test_member"
    )
    for r in step_rows.values():
        assert "[" not in (r["step_target"] or "")
    # Each variant stays its own vector row.
    assert sorted(r["vector_index"] for r in vector_rows if r["step_path"] == "test_rail") == [0, 1]
