"""``testerkit show`` says what each measurement was judged against, and a lookup never calls a
run missing while the index is still reading the run files."""

from __future__ import annotations

from typing import Any

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.cli.runs import show
from testerkit.data.measurement_text import conditions_text, limit_text, number_text


@pytest.mark.parametrize(
    ("limit", "text"),
    [
        ({"limit_high": 0.19799999999999998, "limit_comparator": "LE"}, "<= 0.198"),
        ({"limit_low": 3.2, "limit_high": 3.4, "limit_comparator": "GELE"}, "3.2 to 3.4"),
        ({"limit_low": 3.2, "limit_high": 3.4}, "3.2 to 3.4"),
        ({"limit_low": 1.6, "limit_comparator": "GE"}, ">= 1.6"),
        ({"limit_low": 1, "limit_high": 2, "limit_comparator": "GTLE"}, "> 1 and <= 2"),
        ({"limit_nominal": 5, "limit_comparator": "EQ"}, "== 5"),
        ({"limit_high": 5}, "<= 5"),
        ({"limit_nominal": 5}, ""),
        ({}, ""),
    ],
)
def test_the_limit_reads_as_its_comparator_judges(limit: dict[str, Any], text: str) -> None:
    bounds = {key.removeprefix("limit_"): value for key, value in limit.items()}
    assert limit_text(**bounds) == text


def test_conditions_leave_out_stored_recordings() -> None:
    inputs = {"load_current": 0.15, "mode": "low", "wave": "channel://dmm.v?session=1"}
    assert conditions_text(inputs) == "load_current=0.15, mode=low"
    assert conditions_text({}) == ""


def test_a_reading_just_over_its_limit_does_not_read_as_equal_to_it() -> None:
    assert number_text(0.1980001) != number_text(0.19799999999999998)


def _lookup(
    monkeypatch: pytest.MonkeyPatch, rows: list[RunRow | None], built: list[bool]
) -> RunRow | None:
    found, answers = iter(rows), iter(built)
    monkeypatch.setattr(RunsQuery, "_row_of", lambda self, run_id: next(found))
    monkeypatch.setattr(RunsQuery, "index_built", lambda self: next(answers))
    monkeypatch.setattr("testerkit.analysis.runs_query.time.sleep", lambda s: None)
    return RunsQuery.get(RunsQuery.__new__(RunsQuery), "abc")


def test_a_run_not_read_yet_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    run = RunRow.model_construct(run_id="abc")
    assert _lookup(monkeypatch, [None, None, run], [False, False]) is run


def test_a_run_read_as_the_index_finishes_is_found(monkeypatch: pytest.MonkeyPatch) -> None:
    run = RunRow.model_construct(run_id="abc")
    assert _lookup(monkeypatch, [None, run], [True]) is run


def test_an_unknown_run_is_missing_once_every_file_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _lookup(monkeypatch, [None, None, None], [False, True]) is None


def test_an_unknown_run_exits_1() -> None:
    result = CliRunner().invoke(show, ["00000000-no-such-run"])
    assert result.exit_code == 1
    assert "not found" in result.stderr
