"""The Tests page knows the test that a step of a sequence ran."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from testerkit.ui.shared import services

_TEST = "tests/test_rail.py::test_rail"


@pytest.fixture
def steps(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    """A ``steps`` table in memory that the page's step query reads, in a project with one test
    file. Returns the function that adds a step."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_rail.py").write_text("def test_rail(): pass\n")
    monkeypatch.chdir(tmp_path)
    db = duckdb.connect()
    db.execute(
        "CREATE TABLE steps (run_id VARCHAR, step_path VARCHAR, step_type VARCHAR, "
        "step_target VARCHAR, outcome VARCHAR, started_at TIMESTAMP)"
    )

    def add(run_id: str, path: str, kind: str, target: str) -> None:
        db.execute(
            "INSERT INTO steps VALUES (?, ?, ?, ?, 'passed', TIMESTAMP '2026-03-10 09:00')",
            [run_id, path, kind, target],
        )

    class Steps:
        def __enter__(self) -> Steps:
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def _query_dicts(self, sql: str) -> list[dict[str, Any]]:
            result = db.execute(sql)
            names = [column[0] for column in result.description]
            return [dict(zip(names, row, strict=True)) for row in result.fetchall()]

    monkeypatch.setattr(services, "StepsQuery", Steps)
    return add


def _module() -> tuple[services.TestModuleRow, str]:
    test = services.TestFunctionRow.model_construct(name="test_rail", class_name=None)
    module = services.TestModuleRow.model_construct(path="tests/test_rail.py", tests=[test])
    return module, services.module_test_key(module, test)


def test_a_step_of_a_sequence_is_matched_to_its_test(steps: Any) -> None:
    steps("r1", "rail_3v3", "test", _TEST)
    steps("r1", "rail_5v", "test", "tests.test_rail::test_rail")
    steps("r2", "test_rail", "test", _TEST + "[3.3]")
    steps("r2", "power_up", "sequence", "power_up")
    steps("r2", "insert_board", "prompt", "Insert the board")
    steps("r2", "rail_gone", "test", "tests/test_old.py::test_gone")
    module, key = _module()

    assert key == _TEST
    stats = services.step_path_stats()[key]
    assert (stats.runs, stats.passed) == (2, 3)

    # A deleted test is listed as itself, not by the name a sequence gave its step.
    assert [o.test for o in services.observed_only_step_paths([module])] == [
        "tests/test_old.py::test_gone"
    ]


def test_history_from_a_pytest_root_above_the_project_is_matched(steps: Any) -> None:
    steps("r1", "test_rail", "test", "bench/" + _TEST)
    steps("r1", "test_rail", "test", _TEST)
    steps("r2", "test_rail", "test", "bench/" + _TEST)
    module, key = _module()

    stats = services.step_path_stats()[key]
    assert (stats.runs, stats.passed) == (2, 3)
    assert services.observed_only_step_paths([module]) == []
