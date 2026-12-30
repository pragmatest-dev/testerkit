"""A run, step or vector that ended and was saved without an outcome is ``done`` to every reader.

One with no end has no outcome.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.schemas import load_run_view
from testerkit.cli import main
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data.backends.parquet import ParquetBackend, reconstruct_test_run_from_file
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector
from testerkit.data.run_store import RunStore


def _save(ended: bool) -> tuple[TestRun, Path]:
    """A run file without an outcome, as an older results client wrote it."""
    now = datetime.now(UTC)
    end = now if ended else None
    start = now - timedelta(seconds=5)
    vector = TestVector(
        started_at=start,
        ended_at=end,
        measurements=[Measurement(name="width", value=1.0, measured_at=start)],
    )
    run = TestRun(
        started_at=start,
        ended_at=end,
        uut=UUT(serial=f"NO-OUTCOME-{uuid4().hex[:8]}"),
        station_definition="st",
        test_phase="development",
        steps=[
            TestStep(name="ran", started_at=start, ended_at=end, vectors=[vector]),
            TestStep(name="cut_off", started_at=start),
            TestStep(name="never", vectors=[TestVector()]),
        ],
    )
    path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(run)
    # This writer fills in every start and end: take out the ones that never happened.
    table = pq.read_table(path)
    ran = ["ran"] if ended else []
    started = ["ran", "cut_off"]
    for name, kept in (
        ("step_started_at", started),
        ("vector_started_at", started),
        ("step_ended_at", ran),
        ("vector_ended_at", ran),
    ):
        column = table.schema.get_field_index(name)
        field = table.schema.field(column)
        steps = table["step_name"].to_pylist()
        times = table[name].to_pylist()
        times = [t if step in kept else None for step, t in zip(steps, times, strict=True)]
        table = table.set_column(column, field, pa.array(times, field.type))
    pq.write_table(table, path)
    return run, path


@pytest.fixture
def saved() -> Iterator[list[tuple[TestRun, Path]]]:
    runs = [_save(ended=True), _save(ended=False)]
    with RunStore() as store:
        for _, path in runs:
            store.notify_new_run(path)
        yield runs
    for _, path in runs:
        path.unlink()


def _cli(*args: str) -> str:
    result = CliRunner().invoke(main, list(args))
    assert result.exit_code == 0, result.output
    return result.output


@pytest.mark.parametrize(
    ("index", "stored", "listed", "shown"),
    [(0, "done", "done", "done"), (1, None, "RUNNING", "running")],
    ids=["ended", "open"],
)
def test_every_reader_gives_the_same_outcome(
    saved: list[tuple[TestRun, Path]],
    index: int,
    stored: str | None,
    listed: str,
    shown: str,
) -> None:
    run, path = saved[index]
    run_id, serial = str(run.id), run.uut.serial

    with RunsQuery() as runs:
        row = runs.get(run_id)
    assert row is not None
    assert row.outcome == stored
    view = load_run_view(run_id)
    assert view is not None
    assert view.outcome == stored
    rows = ParquetBackend().get_measurements(run_id)
    assert [m["run_outcome"] for m in rows] == [stored]
    assert [m["vector_outcome"] for m in rows] == [stored]

    with StepsQuery() as query:
        steps = query.list_for_run(run_id, include_incomplete=True)
        vectors = query.list_vectors_for_run(run_id, include_incomplete=True)
    unrun = {"cut_off": None, "never": None}
    assert {s.step_name: s.outcome for s in steps} == {"ran": stored, **unrun}
    assert {v.step_name: v.outcome for v in vectors} == {"ran": stored, "never": None}

    rebuilt = reconstruct_test_run_from_file(path)
    assert rebuilt.outcome == stored
    assert {s.name: s.outcome for s in rebuilt.steps} == {"ran": stored, **unrun}
    assert {s.name: v.outcome for s in rebuilt.steps for v in s.vectors} == {
        "ran": stored,
        "never": None,
    }

    only = ("--uut-serial-number", serial)
    assert listed in _cli("runs", *only).split()
    assert json.loads(_cli("runs", "--json", *only))[0]["outcome"] == stored
    assert (serial in _cli("runs", "--outcome", "done", *only)) == (stored == "done")
    printed = _cli("show", run_id)
    assert f"  Outcome: {shown}\n" in printed
    assert "never: never_ran" in printed
    if stored:
        assert "ran: done" in printed
        assert "cut_off: aborted" in printed
    else:
        assert "cut_off: running" in printed


@pytest.mark.parametrize(
    ("of_vectors", "of_step"),
    [
        ([], Outcome.DONE),
        ([None], Outcome.DONE),
        ([Outcome.SKIPPED], Outcome.SKIPPED),
        ([Outcome.PASSED, None], Outcome.PASSED),
        ([Outcome.FAILED, Outcome.ERRORED], Outcome.ERRORED),
    ],
)
def test_an_ended_step_takes_the_worst_outcome_of_its_vectors(
    tmp_path: Path, of_vectors: list[Outcome | None], of_step: Outcome
) -> None:
    now = datetime.now(UTC)
    vectors = [
        TestVector(index=i, outcome=outcome, started_at=now, ended_at=now)
        for i, outcome in enumerate(of_vectors)
    ]
    run = TestRun(
        started_at=now,
        ended_at=now,
        uut=UUT(serial="SN"),
        station_definition="st",
        steps=[TestStep(name="s", started_at=now, ended_at=now, vectors=vectors)],
    )
    path = ParquetBackend(data_dir=tmp_path).save_test_run(run)
    [step] = reconstruct_test_run_from_file(path).steps
    assert step.outcome == of_step


def test_an_index_built_without_the_rule_is_not_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rule is in the ingest SQL, so the index file name changes with it."""
    with_rule = daemon._projection_fingerprint()
    monkeypatch.setattr(daemon, "saved_run_outcome", lambda outcome, *, ended: outcome)
    assert daemon._projection_fingerprint() != with_rule
