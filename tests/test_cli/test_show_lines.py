"""``testerkit show`` says what each measurement was judged against, and a lookup never calls a
run missing while the index is still reading the run files."""

from __future__ import annotations

import csv
import time
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunRow, RunsQuery
from testerkit.cli import main
from testerkit.cli.runs import show
from testerkit.data.measurement_text import (
    conditions_text,
    limit_text,
    number_text,
    step_status,
)
from testerkit.ui.shared.components import display_status
from testerkit.ui.shared.services import step_counts
from tests.test_execution.inner_run import run_file

pytest_plugins = ["pytester"]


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


@pytest.mark.parametrize(
    ("started", "ended", "outcome", "status", "over"),
    [
        (True, False, None, "running", "aborted"),  # 0.7 saved a step that was cut off like this
        (True, False, "failed", "running", "failed"),  # a reading failed, and the step goes on
        (True, False, "aborted", "aborted", "aborted"),
        (True, True, "passed", "passed", "passed"),
        (False, False, None, "not_started", "not_started"),
        (False, False, "skipped", "skipped", "skipped"),
    ],
)
def test_a_step_is_running_until_it_or_its_run_ends(
    started: bool, ended: bool, outcome: str | None, status: str, over: str
) -> None:
    step = SimpleNamespace(started_at=started, ended_at=ended, outcome=outcome)
    assert step_status(step, run_ended=False) == status
    assert step_status(step, run_ended=True) == over
    if started:  # the run page's word
        times = {"started_at": 1, "ended_at": 1 if ended else None}
        assert display_status(**times, outcome=outcome, parent_ended_at=1) == over.title()


def test_conditions_leave_out_stored_recordings() -> None:
    inputs = {"load_current": 0.15, "mode": "low", "wave": "channel://dmm.v?session=1"}
    assert conditions_text(inputs) == "load_current=0.15, mode=low"
    assert conditions_text({"temp": 25, "load": 1}) == "load=1, temp=25"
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


_RUN = """
import pytest

@pytest.mark.testerkit_retry(max_retries=1)
def test_rail(verify, observe, seen=[]):
    observe("chamber_temp", 24.5)
    seen.append(1)
    verify("v_rail", 3.3 if len(seen) > 1 else 0.1, limit={"low": 3.2, "high": 3.4})

def test_skipped():
    pytest.skip("no load board")

@pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
class TestChamber:
    @pytest.mark.testerkit_sweeps([{"load": [1, 2]}])
    def test_load(self, observe, temp, load):
        observe("reading", temp * 10 + load)
"""


def test_show_and_export_of_a_run(pytester: pytest.Pytester, tmp_path) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_shown.py"
    test_file.write_text(_RUN)
    run_file(pytester, test_file, session_id=session_id)
    with RunsQuery() as q:
        deadline = time.monotonic() + 15.0
        while not (runs := q.list_for_session(session_id)) and time.monotonic() < deadline:
            time.sleep(0.2)
    run_id = str(runs[0].run_id)
    cli = CliRunner()

    shown = cli.invoke(main, ["show", run_id]).output
    assert "\n      no load board" in shown
    # test_rail's retry is one step: test_rail, test_skipped, TestChamber, test_load at each temp.
    assert "  Steps: 5\n" in shown, shown
    assert step_counts([run_id, "no-such-run"]) == {run_id: 5}  # the Results screen's number
    assert "observed chamber_temp=24.5" in shown
    # Each pass of the class lists its own values, once each.
    for reading, load in ((251, 1), (252, 2)):
        assert f"      observed reading={reading} at load={load}, temp=25\n" in shown, shown
    assert shown.count("reading=") == 4

    out = tmp_path / "exports"
    out.mkdir()
    (out / "older.csv").write_text("")
    exported = cli.invoke(main, ["export", run_id, "-f", "csv", "-o", str(out)]).output
    assert "older.csv" not in exported
    (written,) = [p for p in out.iterdir() if p.name != "older.csv"]
    assert str(written) in exported
    with written.open() as f:
        rows = list(csv.DictReader(f))
    assert [row["retry"] for row in rows] == ["0", "1"]


def test_a_limit_given_to_measure_judges_nothing(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_measured.py"
    test_file.write_text(
        "def test_width(measure):\n    measure('width', 99, limit={'low': 1, 'high': 2})\n"
    )
    run_file(pytester, test_file, session_id=session_id)
    with RunsQuery() as q:
        deadline = time.monotonic() + 15.0
        while not (runs := q.list_for_session(session_id)) and time.monotonic() < deadline:
            time.sleep(0.2)

    shown = CliRunner().invoke(main, ["show", str(runs[0].run_id)]).output

    assert runs[0].outcome == "done"
    assert "test_width: done" in shown, shown
    assert "width: 99 [done]  limit 1 to 2 (not judged)" in shown, shown


_RUN_LEVEL = """
import pytest

import testerkit

def test_room(observe, context):
    observe("room", 23, level="run")
    testerkit.observe("humidity", 40, level="run")
    context.configure("supply", 5, level="run")
    with pytest.raises(pytest.UsageError, match='use level="run"'):
        observe("room", 23, level="step")
"""


def test_show_gives_the_values_saved_on_the_run(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_room.py"
    test_file.write_text(_RUN_LEVEL)
    run_file(pytester, test_file, session_id=session_id)
    with RunsQuery() as q:
        deadline = time.monotonic() + 15.0
        while not (runs := q.list_for_session(session_id)) and time.monotonic() < deadline:
            time.sleep(0.2)

    # The run is listed before its file is written; the values come from the file. A service
    # that builds its index first can take a while on a busy machine.
    deadline = time.monotonic() + 60.0
    while True:
        shown = CliRunner().invoke(main, ["show", str(runs[0].run_id)]).output
        if "Inputs:" in shown or time.monotonic() > deadline:
            break
        time.sleep(0.2)

    assert "\n  Inputs: supply=5\n" in shown, shown
    assert "\n  Outputs: room=23, humidity=40\n" in shown, shown
    assert "observed" not in shown, shown  # on the run, not on the step


def test_an_unknown_run_exits_1() -> None:
    result = CliRunner().invoke(show, ["00000000-no-such-run"])
    assert result.exit_code == 1
    assert "not found" in result.stderr
