"""A Pareto ranks only real values: a run or step without one for the grouped column has no row.

The command and the page say so when that leaves nothing to rank although something failed.
Runs go through the canonical runs daemon, isolated by a unique lot.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_store import RunStore
from testerkit.ui.pages import metrics_page
from tests.test_read_models import _Meas, _synthetic_run

_NO_PART = "The failed runs have no part number, so there is no part to rank."
_NO_PATH = "The failed steps have no step path, so there is no step to rank."


def _lot(*runs: tuple[str | None, str], step_path: str = "sum/step") -> str:
    """One lot holding ``runs``, each a (part number, outcome)."""
    lot = f"LOT-NOVALUE-{uuid4().hex[:8]}"
    runs_dir = resolve_data_dir() / "runs" / "test-pareto-no-value"
    for i, (part, outcome) in enumerate(runs):
        path, _ = _synthetic_run(
            Path("."),
            [_Meas(value=9.9, outcome=outcome, step_path=step_path)],
            part=part,  # type: ignore[arg-type]
            lot=lot,
            started=datetime(2026, 4, 1 + i, 10, 0, tzinfo=UTC),
            output_dir=runs_dir,
            outcome=outcome,
        )
        notifier = RunStore()
        try:
            notifier.notify_new_run(path)
        finally:
            notifier.close()
    return lot


@pytest.fixture(scope="module")
def lots() -> dict[str, str]:
    return {
        "mixed": _lot(("PN-A", "failed"), (None, "failed"), ("", "failed"), ("PN-B", "passed")),
        "no part": _lot((None, "failed"), ("", "errored"), ("PN-B", "passed")),
        "all passed": _lot((None, "passed"), ("", "passed")),
        "no path": _lot(("PN-A", "failed"), step_path=""),
    }


@pytest.mark.parametrize(
    ("group_by", "expected"),
    [
        ("uut_part_number", {"PN-A": 1}),
        ("station_hostname", {"bench-sum": 3}),
        ("operator_id", {}),
        ("test_phase", {"production": 3}),
        ("fixture_definition", {"FIX-RM-1": 3}),
    ],
)
def test_only_real_values_are_ranked(
    lots: dict[str, str], group_by: str, expected: dict[str, int]
) -> None:
    with RunsQuery() as q:
        rows = q.pareto(group_by=group_by, uut_lot_number=lots["mixed"])
    assert {r["bucket"]: r["failed_count"] for r in rows} == expected


def test_by_step_still_counts_every_run(lots: dict[str, str]) -> None:
    with StepsQuery() as q:
        rows = q.pareto(uut_lot_number=lots["mixed"])
        no_path = q.pareto(uut_lot_number=lots["no path"])
    assert [(r["bucket"], r["failed_count"], r["total"]) for r in rows] == [("sum/step", 3, 4)]
    assert no_path == []


def _command(lot: str, *args: str) -> str:
    result = CliRunner().invoke(main, ["metrics", "pareto", "--uut-lot-number", lot, *args])
    assert result.exit_code == 0, result.output
    return result.output.strip()


def test_the_command_says_why_nothing_is_ranked(lots: dict[str, str]) -> None:
    assert _command(lots["no part"]) == f"{_NO_PART} Use --group-by step."
    assert _command(lots["no path"], "--group-by", "step") == (
        f"{_NO_PATH} Use --group-by measurement."
    )
    assert json.loads(_command(lots["no part"], "--json")) == []
    assert _command(lots["all passed"]) == "No data found."
    assert _command("LOT-NONE") == "No data found."
    assert "PN-A" in _command(lots["mixed"])


def _card(monkeypatch: pytest.MonkeyPatch, lot: str, group_by: str) -> str:
    """The message of the Pareto tab's empty state."""
    messages: list[str] = []
    monkeypatch.setattr(
        metrics_page, "render_empty_card", lambda _c, _title, message: messages.append(message)
    )
    rows, title, subtitle, label, nothing_to_rank = metrics_page._fetch_pareto_data(
        str(resolve_data_dir()), group_by, None, None, None, None, None, lot
    )
    metrics_page._render_pareto_chart(
        MagicMock(),
        rows,
        title=title,
        subtitle=subtitle,
        bucket_label=label,
        nothing_to_rank=nothing_to_rank,
    )
    assert len(messages) == 1
    return messages[0]


def test_the_page_says_why_nothing_is_ranked(
    lots: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _card(monkeypatch, lots["no part"], "part") == f"{_NO_PART} Set Group by to Step."
    assert _card(monkeypatch, lots["no path"], "step") == (
        f"{_NO_PATH} Set Group by to Measurement."
    )
    assert _card(monkeypatch, lots["all passed"], "part").startswith("No failed runs/steps")
