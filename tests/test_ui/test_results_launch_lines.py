"""Results: the runs of one launch with several sites stand under one line."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from testerkit.analysis.runs_query import RunRow
from testerkit.ui.pages.results import launch_lines


def _run(launch: str, site: int, outcome: str) -> RunRow:
    now = datetime.now(UTC)
    return RunRow(
        run_id=str(uuid4()),
        session_id=launch,
        site_index=site,
        started_at=now,
        ended_at=now,
        outcome=outcome,
    )


def _row(run: RunRow) -> dict[str, Any]:
    return {"full_run_id": run.run_id, **launch_lines.site_fields(run)}


@pytest.mark.parametrize(
    "second, summary, opened",
    [("failed", "1 failed, 1 passed", True), ("passed", "2 passed", False)],
)
def test_a_launch_has_one_line_open_unless_all_passed(
    monkeypatch: pytest.MonkeyPatch, second: str, summary: str, opened: bool
) -> None:
    launch, alone = str(uuid4()), _run(str(uuid4()), 0, "passed")
    boards = [_run(launch, 0, "passed"), _run(launch, 1, second)]
    monkeypatch.setattr(launch_lines, "get_runs_of_launches", lambda ids: [*boards, alone])
    shown = launch_lines.LaunchLines().group([_row(boards[1]), _row(alone), _row(boards[0])])
    line = shown[0]
    assert (line["sites"], line["summary"], line["opened"]) == (2, summary, opened)
    assert line["open_id"] == boards[0].run_id
    under = [boards[0].run_id, boards[1].run_id] if opened else []
    assert [r["full_run_id"] for r in shown[1:]] == [*under, alone.run_id]


def test_a_filter_shows_what_it_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """Searching for one unit of a launch that passed: its run is shown, not folded away."""
    launch = str(uuid4())
    boards = [_run(launch, 0, "passed"), _run(launch, 1, "passed")]
    monkeypatch.setattr(launch_lines, "get_runs_of_launches", lambda ids: boards)
    lines = launch_lines.LaunchLines()
    lines.filtered = True
    shown = lines.group([_row(boards[1])])
    assert [r["full_run_id"] for r in shown[1:]] == [boards[1].run_id]


def test_a_line_counts_the_sites_that_are_not_on_the_page(monkeypatch: pytest.MonkeyPatch) -> None:
    launch = str(uuid4())
    boards = [_run(launch, 0, "failed"), _run(launch, 1, "passed")]
    monkeypatch.setattr(launch_lines, "get_runs_of_launches", lambda ids: boards)
    shown = launch_lines.LaunchLines().group([_row(boards[1])])
    assert shown[0]["sites"] == 2 and len(shown) == 2


@pytest.mark.parametrize(
    "outcomes, status, opened",
    [
        (("done", "done"), "Done", False),
        (("passed", "done"), "Passed", False),
        (("failed", "aborted"), "Aborted", True),
        (("passed", "skipped"), "Passed", True),
    ],
)
def test_the_lines_outcome_is_ranked_as_everywhere(
    monkeypatch: pytest.MonkeyPatch, outcomes: tuple[str, str], status: str, opened: bool
) -> None:
    launch = str(uuid4())
    boards = [_run(launch, i, outcome) for i, outcome in enumerate(outcomes)]
    monkeypatch.setattr(launch_lines, "get_runs_of_launches", lambda ids: boards)
    line = launch_lines.LaunchLines().group([_row(boards[0])])[0]
    assert (line["outcome"], line["opened"]) == (status, opened)
