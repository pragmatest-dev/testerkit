"""Integration tests for Phase D: `TestStep.status` values.

Verifies that step rows carry one of three status values:
- ``ran`` — the step executed during the session.
- ``not_run`` — the step was planned/collected but never executed.
- ``skipped_by_prereq`` — pytest.skip fired because a ``skip_on`` dependency failed.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

pytest_plugins = ["pytester"]


def _read_steps(results_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for parquet in results_root.rglob("*_steps.parquet"):
        table = pq.read_table(parquet)
        rows.extend(table.to_pylist())
    return rows


def test_filtered_test_has_status_not_run(pytester: pytest.Pytester, tmp_path: Path):
    """A -k-filtered test should appear in the step manifest with status='not_run'."""
    pytester.makepyfile(
        textwrap.dedent(
            """
            def test_keep(litmus_step):
                pass

            def test_drop(litmus_step):
                pass
            """
        )
    )
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "-k", "keep", f"--results-dir={results}")
    result.assert_outcomes(passed=1, deselected=1)

    steps = _read_steps(results)
    by_name = {s["name"]: s for s in steps}
    assert by_name["test_keep"]["status"] == "ran"
    # The deselected test is still collected → should appear as not_run.
    assert "test_drop" in by_name
    assert by_name["test_drop"]["status"] == "not_run"
    assert by_name["test_drop"]["outcome"] == "not_started"


def test_skip_on_dep_fail_emits_skipped_by_prereq(pytester: pytest.Pytester, tmp_path: Path):
    """When a `skip_on` dependency failed, the dependent step gets status='skipped_by_prereq'."""
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            def test_first(litmus_step):
                assert False

            def test_second(litmus_step):
                pass
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: cascade test
            steps:
              - id: one
                test: test_work.py::test_first
              - id: two
                test: test_work.py::test_second
                skip_on: [one]
            """
        )
    )
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "--sequence=root", f"--results-dir={results}")
    # one fails, two skips
    result.assert_outcomes(failed=1, skipped=1)

    steps = _read_steps(results)
    by_step_id = {s["step_path"]: s for s in steps}
    assert by_step_id["root/one"]["status"] == "ran"
    assert by_step_id["root/one"]["outcome"] == "fail"
    assert by_step_id["root/two"]["status"] == "skipped_by_prereq"
    assert by_step_id["root/two"]["outcome"] == "skip"
