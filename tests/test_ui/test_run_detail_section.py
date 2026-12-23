"""The run page's steps table shows each step's section only when the run has setup or
cleanup steps: a run of `steps:` alone (or of plain pytest) keeps the table as it was."""

from __future__ import annotations

from datetime import UTC, datetime

from testerkit.analysis.steps_query import StepRow
from testerkit.ui.pages.results.detail import _STEP_COLUMNS, _build_step_rows, _step_columns

_T0 = datetime(2026, 1, 1, tzinfo=UTC)
_T1 = datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC)


def _step(path: str, index: int, section: str | None) -> StepRow:
    return StepRow(
        step_path=path,
        step_name=path,
        step_index=index,
        outcome="passed",
        started_at=_T0,
        ended_at=_T1,
        step_section=section,
    )


def _names(columns: list[dict]) -> list[str]:
    return [c["name"] for c in columns]


def test_a_run_with_setup_or_cleanup_gets_a_section_column_after_step() -> None:
    steps = [_step("on", 0, "setup"), _step("rail", 1, "steps"), _step("off", 2, "cleanup")]
    names = _names(_step_columns(steps))
    assert names[: names.index("step_name") + 2] == ["step_index", "step_name", "step_section"]
    assert [r["step_section"] for r in _build_step_rows(steps, parent_ended_at=_T1)] == [
        "setup",
        "steps",
        "cleanup",
    ]


def test_a_cleanup_only_run_gets_it_too() -> None:
    steps = [_step("rail", 0, "steps"), _step("off", 1, "cleanup")]
    assert "step_section" in _names(_step_columns(steps))


def test_a_run_of_steps_only_or_plain_pytest_keeps_the_table_as_it_was() -> None:
    for sections in (["steps", "steps"], [None, None]):
        steps = [_step("a", 0, sections[0]), _step("b", 1, sections[1])]
        assert _step_columns(steps) == _STEP_COLUMNS
    assert _step_columns([]) == _STEP_COLUMNS
