"""Integration tests for Phase C: step_path + sub-sequence group rows.

Runs pytester sessions end-to-end and reads the emitted `_steps.parquet`
to verify that group rows open/close around their descendants and that
every step row carries a plan-derived `step_path`.
"""

from __future__ import annotations

import textwrap
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

pytest_plugins = ["pytester"]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _write_nested_sequence(pytester: pytest.Pytester) -> None:
    """Root → warmup sub-sequence (two tests) → tail test."""
    # Each test requests `litmus_step` so a leaf step row is actually
    # written (plain tests with no fixture never emit step events, which
    # is correct behavior but makes step_path / outcome unobservable).
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            def test_voltage(litmus_step):
                pass

            def test_current(litmus_step):
                pass

            def test_tail(litmus_step):
                pass
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "warmup.yaml").write_text(
        textwrap.dedent(
            """
            id: warmup
            description: warmup sub-sequence
            steps:
              - id: v
                test: test_work.py::test_voltage
              - id: i
                test: test_work.py::test_current
            """
        )
    )
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: top-level sequence
            steps:
              - id: warm
                sequence: warmup
              - id: tail
                test: test_work.py::test_tail
            """
        )
    )


def _read_steps(results_root: Path) -> list[dict[str, Any]]:
    """Return TestStep rows (across all runs) in their written order."""
    rows: list[dict[str, Any]] = []
    for parquet in results_root.rglob("*_steps.parquet"):
        table = pq.read_table(parquet)
        rows.extend(table.to_pylist())
    return rows


def _parent_of(step_path: str) -> str:
    i = step_path.rfind("/")
    return step_path[:i] if i >= 0 else ""


# ---------------------------------------------------------------------------
# step_path populated on leaves (bare pytest + sequence)
# ---------------------------------------------------------------------------


def test_bare_pytest_leaf_has_nonempty_step_path(pytester: pytest.Pytester, tmp_path: Path):
    # The `litmus_step` fixture is what emits a step row — bare pytest
    # functions that don't request it produce no TestStep.
    pytester.makepyfile(
        textwrap.dedent(
            """
            def test_one(litmus_step):
                pass
            """
        )
    )
    results = tmp_path / "results"
    result = pytester.runpytest("-q", f"--results-dir={results}")
    result.assert_outcomes(passed=1)

    steps = _read_steps(results)
    assert steps, "no step rows written"
    assert all(s["step_path"] for s in steps)


def test_sequence_leaf_step_path_has_root_prefix(pytester: pytest.Pytester, tmp_path: Path):
    _write_nested_sequence(pytester)
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "--sequence=root", f"--results-dir={results}")
    result.assert_outcomes(passed=3)

    steps = _read_steps(results)
    by_name = {s["name"]: s for s in steps}
    assert by_name["test_voltage"]["step_path"] == "root/warm/v"
    assert _parent_of(by_name["test_voltage"]["step_path"]) == "root/warm"
    assert by_name["test_tail"]["step_path"] == "root/tail"
    assert _parent_of(by_name["test_tail"]["step_path"]) == "root"


# ---------------------------------------------------------------------------
# Group rows: open/close around descendants, aggregate outcome
# ---------------------------------------------------------------------------


def test_nested_sequence_emits_group_row(pytester: pytest.Pytester, tmp_path: Path):
    _write_nested_sequence(pytester)
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "--sequence=root", f"--results-dir={results}")
    result.assert_outcomes(passed=3)

    steps = _read_steps(results)
    # Exactly one group row at `root/warm` (the sub-sequence call-site). The
    # root sequence itself gets no row; `tail` is a leaf, not a group.
    group_rows = [s for s in steps if s["step_path"] == "root/warm"]
    assert len(group_rows) == 1
    group = group_rows[0]
    assert group["name"] == "warm"

    # Group opens before its first descendant and closes after the last.
    by_name = {s["name"]: s for s in steps}
    voltage = by_name["test_voltage"]
    current = by_name["test_current"]
    assert group["started_at"] <= voltage["started_at"]
    assert group["ended_at"] >= current["ended_at"]

    # All tests passed → group outcome passes.
    assert group["outcome"] == "pass"


def test_flat_sequence_emits_no_group_rows(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makepyfile(
        test_flat=textwrap.dedent(
            """
            def test_a(litmus_step):
                pass

            def test_b(litmus_step):
                pass
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "flat.yaml").write_text(
        textwrap.dedent(
            """
            id: flat
            description: no sub-sequences
            steps:
              - id: a
                test: test_flat.py::test_a
              - id: b
                test: test_flat.py::test_b
            """
        )
    )
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "--sequence=flat", f"--results-dir={results}")
    result.assert_outcomes(passed=2)

    steps = _read_steps(results)
    # Two leaves, zero groups.
    assert {s["step_path"] for s in steps} == {"flat/a", "flat/b"}


def test_group_outcome_escalates_on_descendant_fail(pytester: pytest.Pytester, tmp_path: Path):
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            def test_ok(litmus_step):
                pass

            def test_bad(litmus_step):
                assert False
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "sub.yaml").write_text(
        textwrap.dedent(
            """
            id: sub
            description: contains a failing test
            steps:
              - id: ok
                test: test_work.py::test_ok
              - id: bad
                test: test_work.py::test_bad
            """
        )
    )
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: calls sub
            steps:
              - id: grp
                sequence: sub
            """
        )
    )
    results = tmp_path / "results"
    result = pytester.runpytest("-q", "--sequence=root", f"--results-dir={results}")
    result.assert_outcomes(passed=1, failed=1)

    steps = _read_steps(results)
    group = next(s for s in steps if s["step_path"] == "root/grp")
    # Descendant failed → group escalates to fail.
    assert group["outcome"] == "fail"
