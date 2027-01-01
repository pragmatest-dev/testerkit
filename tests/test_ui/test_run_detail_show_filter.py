"""Run detail "Show" filter: Ran / Didn't run, collapsed unrun vectors, the message column."""

from __future__ import annotations

from datetime import UTC, datetime

from testerkit.analysis.steps_query import StepRow
from testerkit.ui.pages.results.detail import (
    _STEP_COLUMNS,
    _build_step_rows,
    _no_steps_message,
    _normalize_show,
)

_T0 = datetime(2026, 1, 1, tzinfo=UTC)
_T1 = datetime(2026, 1, 1, 0, 0, 1, tzinfo=UTC)


def _ran(path: str, index: int = 0, **extra) -> StepRow:
    return StepRow(
        step_path=path,
        step_name=path,
        step_index=index,
        outcome="passed",
        started_at=_T0,
        ended_at=_T1,
        **extra,
    )


def _not_started(
    path: str, vector: int, vin: float, message: str = "not started: stopped"
) -> StepRow:
    return StepRow(
        step_path=path,
        step_name=path,
        step_index=1,
        vector_index=vector,
        outcome="skipped",
        message=message,
        inputs={"vin": vin},
    )


def _run_with_unrun_points() -> list[StepRow]:
    return [
        _ran("wiring"),
        _ran("rail", 1, vector_index=0, inputs={"vin": 3.3}),
        *[_not_started("rail", i, 3.3 + i) for i in range(1, 6)],
    ]


def test_all_shows_every_record() -> None:
    rows = _build_step_rows(_run_with_unrun_points(), parent_ended_at=_T1)

    keys = [r["step_name"] for r in rows]
    assert keys[1:] == ["rail, vector 0", "rail, vectors 1–5"]
    assert len(rows) == 3


def test_ran_hides_every_unrun_record() -> None:
    rows = _build_step_rows(_run_with_unrun_points(), parent_ended_at=_T1, show="ran")

    assert [r["step_name"] for r in rows] == ["wiring", "rail, vector 0"]
    assert all("not started" not in r["message"] for r in rows)


def test_not_run_shows_only_unrun_records_collapsed() -> None:
    rows = _build_step_rows(_run_with_unrun_points(), parent_ended_at=_T1, show="not_run")

    assert len(rows) == 1
    assert rows[0]["message"] == "5 vectors skipped: vin 4.3…8.3"


def test_a_single_unrun_point_is_not_collapsed() -> None:
    steps = [_ran("wiring"), _not_started("rail", 0, 3.3)]

    rows = _build_step_rows(steps, parent_ended_at=_T1, show="not_run")

    assert len(rows) == 1
    assert rows[0]["message"] == "not started: stopped"
    assert "group_key" not in rows[0]


def test_a_summary_row_expands_into_its_points() -> None:
    steps = _run_with_unrun_points()
    collapsed = _build_step_rows(steps, parent_ended_at=_T1, show="not_run")
    group = collapsed[0]["group_key"]

    rows = _build_step_rows(steps, parent_ended_at=_T1, show="not_run", expanded=frozenset({group}))

    assert len(rows) == 6
    assert rows[0]["group_key"] == group
    assert [r["step_name"] for r in rows[1:]] == [f"rail, vector {i}" for i in range(1, 6)]


def _never_came() -> StepRow:
    return StepRow(
        step_path="load", step_name="load", step_index=2, message="not started: stopped with Ctrl-C"
    )


def test_a_step_still_to_come_has_no_status_while_the_run_is_going() -> None:
    (row,) = _build_step_rows([_never_came()], parent_ended_at=None)

    assert (row["outcome"], row["outcome_class"]) == ("", "")


def test_a_step_that_never_came_reads_not_started_when_the_run_has_ended() -> None:
    skipped = _not_started("rail", 0, 3.3, "not started: its call ended")
    rows = _build_step_rows([_never_came(), skipped], parent_ended_at=_T1, show="not_run")

    assert [(r["outcome"], r["message"]) for r in rows] == [
        ("Not Started", "stopped with Ctrl-C"),  # the status says it, so the reason does not
        ("Skipped", "not started: its call ended"),
    ]


def test_a_group_of_vectors_not_started_is_apart_from_the_skipped_ones() -> None:
    waiting = [
        _not_started("rail", i, float(i)).model_copy(update={"outcome": None}) for i in (6, 7)
    ]
    steps = [_not_started("rail", i, float(i)) for i in (4, 5)] + waiting

    rows = _build_step_rows(steps, parent_ended_at=_T1)

    assert [r["message"] for r in rows] == [
        "2 vectors skipped: vin 4…5",
        "2 vectors not started: vin 6…7",
    ]


def test_the_record_message_is_a_column() -> None:
    assert "message" in [c["name"] for c in _STEP_COLUMNS]
    rows = _build_step_rows([_not_started("rail", 0, 3.3, "why")], parent_ended_at=_T1)

    assert rows[0]["message"] == "why"


def test_show_values_default_to_all() -> None:
    assert _normalize_show("") == "all"
    assert _normalize_show("ran") == "ran"
    assert _normalize_show("not_run") == "not_run"
    assert _normalize_show("bogus") == "all"


def test_the_empty_state_names_the_filter_and_the_next_step() -> None:
    text = _no_steps_message("ran")

    assert "Ran" in text
    assert "Show" in text and "All" in text
    assert _no_steps_message("all") == "No steps recorded yet."
