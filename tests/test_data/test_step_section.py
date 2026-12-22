"""``step_section``: which list of a sequence a step sat in (``setup``, ``steps`` or ``cleanup``).

It travels beside ``step_type``: step events and plan entries -> the run Parquet's step, vector
and measurement rows -> the daemon's ``steps``, ``vectors`` and ``measurements`` views -> the
read models, ``StepsQuery`` and ``MeasurementsQuery``. It is empty for a plain pytest run and for
a file written before the column existed; both still read.
"""

from __future__ import annotations

import csv
import json
import os
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import duckdb
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

from testerkit.analysis.measurement_facets import MEASUREMENT_FACETS, FilterSet
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.schemas import load_run_view
from testerkit.cli import main
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data import read_models
from testerkit.data._runs_duckdb_daemon import (
    _create_inflight_tables,
    _create_views,
    _ensure_schema,
    _ingest_file_batch,
    _open_index,
    _projection_fingerprint,
)
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import _build_unified_rows_from_acc, materialize_run_to_parquet
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.events import (
    MeasurementRecorded,
    RunEnded,
    RunStarted,
    StepEnded,
    StepsDiscovered,
    StepStarted,
    VectorEnded,
    VectorStarted,
)
from testerkit.data.exporters.csv_exporter import CsvSubscriber
from testerkit.data.exporters.json_exporter import JsonSubscriber
from testerkit.data.run_store import RunStore
from testerkit.data.schemas import ADDITIVE_RUN_COLUMNS, RUN_ROW_SCHEMA
from testerkit.reports.core import generate_report, load_run_data

_T0 = datetime(2026, 12, 19, 12, 0, 0, tzinfo=UTC)

# (step name, section, swept?). A plain pytest step carries no section.
_STEPS = [
    ("power_on", "setup", False),
    ("rail", "steps", True),
    ("power_off", "cleanup", False),
    ("plain", None, False),
]


def _build_acc(
    tag: str, *, session_id: UUID | None = None, sink: list[Any] | None = None
) -> tuple[EventAccumulator, str, UUID]:
    acc = EventAccumulator()
    run_id, session_id = uuid4(), session_id or uuid4()

    def emit(event: Any) -> None:
        acc.on_event(event)
        if sink is not None:
            sink.append(event)

    emit(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-SEC-1",
            station_hostname="bench-sec",
            uut_serial_number=f"SN-SEC-{run_id}",
            uut_part_number="PN-SEC-1",
            part_definition="PART-SEC-1",
            test_phase="development",
        )
    )
    emit(
        StepsDiscovered(
            session_id=session_id,
            run_id=run_id,
            items=[
                {
                    "step_target": "tests/test_sec.py::never",
                    "step_index": 4,
                    "step_path": "never",
                    "step_type": "test",
                    "step_section": "cleanup",
                    "markers": None,
                }
            ],
        )
    )
    for index, (name, section, swept) in enumerate(_STEPS):
        step = {
            "session_id": session_id,
            "run_id": run_id,
            "step_name": name,
            "step_index": index,
            "step_path": name,
            "step_type": "test",
            "step_target": f"tests/test_sec.py::{name}",
        }
        started = {**step, "step_section": section} if section else step
        emit(StepStarted(**started))
        if swept:
            vec = dict(step)
            emit(VectorStarted(**vec, vector_index=0, inputs={"v": 1}))
            emit(
                MeasurementRecorded(
                    **vec,
                    vector_index=0,
                    measurement_name=f"m_{name}_{tag}",
                    value=1.0,
                    unit="V",
                    outcome="passed",
                )
            )
            emit(VectorEnded(**vec, vector_index=0, outcome="passed"))
        else:
            emit(
                MeasurementRecorded(
                    **step,
                    measurement_name=f"m_{name}_{tag}",
                    value=1.0,
                    unit="V",
                    outcome="passed",
                )
            )
        ended = {**step, "step_section": section} if section else step
        emit(StepEnded(**ended, outcome="passed"))
    emit(RunEnded(session_id=session_id, run_id=run_id, outcome="terminated", occurred_at=_T0))
    return acc, str(run_id), session_id


@pytest.fixture(scope="module")
def recorded() -> Iterator[tuple[str, str, Path]]:
    """(run_id, tag, parquet path) of a run notified to the project daemon."""
    tag = uuid4().hex[:8]
    acc, run_id, _ = _build_acc(tag)
    path = materialize_run_to_parquet(
        acc, resolve_data_dir() / "runs" / "test-step-section", outcome="terminated"
    )
    assert path is not None
    notifier = RunStore()
    try:
        notifier.notify_new_run(path)
    finally:
        notifier.close()
    yield run_id, tag, path


def test_the_column_is_on_the_row_schema_and_is_additive() -> None:
    assert "step_section" in RUN_ROW_SCHEMA.names
    assert "step_section" in ADDITIVE_RUN_COLUMNS


def test_step_vector_and_measurement_rows_carry_the_section(
    recorded: tuple[str, str, Path],
) -> None:
    _, _, path = recorded
    rows = pq.read_table(path).to_pylist()
    steps = {r["step_path"]: r["step_section"] for r in rows if r["record_type"] == "step"}
    assert steps == {
        "power_on": "setup",
        "rail": "steps",
        "power_off": "cleanup",
        "plain": None,
        "never": "cleanup",  # a step that never started: its plan entry's section
    }
    (vector,) = [r for r in rows if r["record_type"] == "vector"]
    assert vector["step_section"] == "steps"


def test_not_started_step_takes_its_section_from_the_plan() -> None:
    acc, _, _ = _build_acc("plan")
    rows = _build_unified_rows_from_acc(acc, acc.run_ended_at, acc.run_outcome)
    (never,) = [r for r in rows if r["record_type"] == "step" and r["step_path"] == "never"]
    assert never["step_section"] == "cleanup"
    assert never["step_outcome"] is None


def test_steps_query_reads_the_section_back_and_filters_on_it(
    recorded: tuple[str, str, Path],
) -> None:
    run_id, _, _ = recorded
    with StepsQuery() as q:
        listed = {
            s.step_path: s.step_section for s in q.list_for_run(run_id, include_incomplete=True)
        }
        assert listed == {
            "power_on": "setup",
            "rail": "steps",
            "power_off": "cleanup",
            "plain": None,
            "never": "cleanup",
        }
        only_cleanup = q.list_for_run(run_id, step_section="cleanup", include_incomplete=True)
        assert {s.step_path for s in only_cleanup} == {"power_off", "never"}
        assert {s.step_section for s in only_cleanup} == {"cleanup"}
        two = q.list_for_run(run_id, step_section=["setup", "steps"])
        assert {s.step_path for s in two} == {"power_on", "rail"}
        # A vector row carries its step's section.
        (vec,) = q.list_vectors_for_run(run_id, step_section="steps")
        assert vec.step_path == "rail" and vec.step_section == "steps"
        assert q.list_vectors_for_run(run_id, step_section="setup") == []


def test_measurements_carry_and_filter_on_the_section(recorded: tuple[str, str, Path]) -> None:
    run_id, tag, _ = recorded
    assert any(f.column == "step_section" for f in MEASUREMENT_FACETS)
    names = {s: f"m_{n}_{tag}" for n, s, _ in _STEPS}
    with MeasurementsQuery() as q:
        for section in ("setup", "steps", "cleanup"):
            got = q.distinct_values(
                "measurement_name",
                filters=FilterSet(
                    string_filters={
                        "step_section": [section],
                        "uut_serial_number": [f"SN-SEC-{run_id}"],
                    }
                ),
            )
            assert [o.value for o in got] == [names[section]]
        sections = q.distinct_values(
            "step_section",
            filters=FilterSet(string_filters={"uut_serial_number": [f"SN-SEC-{run_id}"]}),
        )
        assert {o.value for o in sections} == {"setup", "steps", "cleanup"}
        assert "step_section" in {c.name for c in q.describe_columns().fixed}


def test_run_store_steps_include_the_section(recorded: tuple[str, str, Path]) -> None:
    run_id, _, _ = recorded
    store = RunStore()
    try:
        rows = store.get_steps(run_id)
    finally:
        store.close()
    assert {r["step_path"]: r["step_section"] for r in rows}["power_on"] == "setup"


# ── older files and older indexes ─────────────────────────────────────────


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    _ensure_schema(c)
    _create_inflight_tables(c)
    _create_views(c)
    yield c
    c.close()


def _file_without_the_column(tmp_path: Path) -> Path:
    acc, _, _ = _build_acc("old")
    path = materialize_run_to_parquet(acc, tmp_path / "runs", outcome="terminated")
    assert path is not None
    table = pq.read_table(path)
    old = table.drop_columns(["step_section"])
    out = tmp_path / "old.parquet"
    pq.write_table(old, out)
    return out


def test_a_file_without_the_column_is_ingested_with_empty_sections(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _file_without_the_column(tmp_path)
    stat = path.stat()
    _ingest_file_batch(
        conn, [(str(path), stat.st_mtime, stat.st_size, stat)], collect_run_ids=False
    )
    assert {r[0] for r in conn.execute("SELECT status FROM _ingested").fetchall()} == {"ok"}
    assert conn.execute("SELECT DISTINCT step_section FROM steps").fetchall() == [(None,)]
    assert conn.execute("SELECT DISTINCT step_section FROM measurements").fetchall() == [(None,)]
    assert conn.execute("SELECT DISTINCT step_section FROM vectors").fetchall() == [(None,)]


def test_a_file_without_the_column_reads_through_the_read_models(tmp_path: Path) -> None:
    path = _file_without_the_column(tmp_path)
    detail = read_models.run_detail(path)
    assert detail.steps and {s.step_section for s in detail.steps} == {None}
    assert detail.measurements and {m.step_section for m in detail.measurements} == {None}
    derived = read_models.derive_run(path)
    assert {s.step_section for s in derived.steps_at_rest} == {None}
    assert {m.step_section for m in derived.measurements_at_rest} == {None}


def test_a_new_file_reads_through_the_read_models(tmp_path: Path) -> None:
    acc, _, _ = _build_acc("new")
    path = materialize_run_to_parquet(acc, tmp_path / "runs", outcome="terminated")
    assert path is not None
    detail = read_models.run_detail(path)
    by_path = {s.step_path: s.step_section for s in detail.steps}
    assert by_path["power_on"] == "setup" and by_path["plain"] is None
    assert {m.step_path: m.step_section for m in detail.measurements}["rail"] == "steps"
    derived = read_models.derive_run(path)
    assert {s.step_path: s.step_section for s in derived.steps_at_rest}["power_off"] == "cleanup"
    assert {m.step_path: m.step_section for m in derived.measurements_at_rest}["rail"] == "steps"


def test_an_index_made_before_the_column_is_not_reused(tmp_path: Path) -> None:
    """The index file is named after the projection's fingerprint, and the new column changes
    it: an index built before is never opened (nor altered), so it cannot be misread as having
    the column; the new daemon builds its own from the Parquet files."""
    # The fingerprint of the index built without the column.
    before = "3af8cc46f56b17a7ac7a1f7492296a7cbcf820745dd62b9825f3bc6fa40605c7"
    current = _projection_fingerprint()
    assert current != before
    old_file = tmp_path / daemon._index_file_name(before)
    old = duckdb.connect(str(old_file))
    old.execute("CREATE TABLE steps_materialized (run_id VARCHAR, step_type VARCHAR)")
    old.execute("INSERT INTO steps_materialized VALUES ('r1', 'test')")
    old.close()
    saved = old_file.read_bytes()

    new_file = tmp_path / daemon._index_file_name(current)
    assert new_file != old_file
    conn, is_fresh = _open_index(new_file)
    try:
        assert is_fresh is True  # rebuilt from the Parquet files, not read from the old index
        conn.execute("SELECT step_section FROM steps_materialized").fetchall()
    finally:
        conn.close()
    assert old_file.read_bytes() == saved


def test_the_batch_ingest_keeps_each_files_own_section(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    old = _file_without_the_column(tmp_path)
    acc, _, _ = _build_acc("mix")
    new = materialize_run_to_parquet(acc, tmp_path / "runs-new", outcome="terminated")
    assert new is not None
    paths = [old, new]
    stats = [p.stat() for p in paths]
    _ingest_file_batch(
        conn,
        [(str(p), s.st_mtime, s.st_size, s) for p, s in zip(paths, stats, strict=True)],
        collect_run_ids=False,
    )
    by_file = {
        Path(fp).name: section
        for fp, section in conn.execute(
            "SELECT file_path, step_section FROM steps WHERE step_path = 'power_on'"
        ).fetchall()
    }
    assert by_file == {old.name: None, new.name: "setup"}
    assert os.path.exists(new)


def _live_acc_with_outer_vector() -> EventAccumulator:
    """A step run once per outer sweep point (``vector_outer_index`` 2), vector 5 inside."""
    acc = EventAccumulator()
    run_id, session_id = uuid4(), uuid4()
    acc.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-SEC-1",
            station_hostname="bench-sec",
            uut_serial_number=f"SN-SEC-{run_id}",
            uut_part_number="PN-SEC-1",
            part_definition="PART-SEC-1",
            test_phase="development",
        )
    )
    base = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": "boot",
        "step_index": 0,
        "step_path": "boot",
        "step_type": "call",
        "step_target": "tests/test_sec.py::boot",
        "vector_outer_index": 2,
    }
    acc.on_event(StepStarted(**base, step_section="setup"))
    acc.on_event(
        MeasurementRecorded(
            **base, vector_index=5, measurement_name="m_boot", value=1.0, outcome="passed"
        )
    )
    return acc


def test_a_live_measurement_of_a_swept_step_carries_the_steps_section_type_and_target() -> None:
    row = _live_acc_with_outer_vector().snapshot_measurement_rows()[0]
    assert row["step_section"] == "setup"
    assert row["step_type"] == "call"
    assert row["step_target"] == "tests/test_sec.py::boot"


def test_a_retried_prompt_step_keeps_its_section() -> None:
    run_id = uuid4()
    session_id = uuid4()
    acc2 = EventAccumulator()
    acc2.on_event(
        RunStarted(
            session_id=session_id,
            run_id=run_id,
            occurred_at=_T0,
            station_definition="STA-SEC-1",
            station_hostname="bench-sec",
            uut_serial_number=f"SN-SEC-{run_id}",
            uut_part_number="PN-SEC-1",
            part_definition="PART-SEC-1",
            test_phase="development",
        )
    )
    step = {
        "session_id": session_id,
        "run_id": run_id,
        "step_name": "ask",
        "step_index": 0,
        "step_path": "ask",
        "step_type": "prompt",
        "step_target": "tests/test_sec.py::ask",
        "step_section": "setup",
    }
    for retry in (0, 1):
        acc2.on_event(StepStarted(**step, retry=retry))
        acc2.on_event(StepEnded(**step, retry=retry, outcome="passed"))
    acc2.on_event(RunEnded(session_id=session_id, run_id=run_id, outcome="passed", occurred_at=_T0))
    rows = [r for r in acc2.snapshot_step_rows() if r["step_path"] == "ask"]
    assert {r["step_retry"] for r in rows} == {0, 1}
    assert {r["step_section"] for r in rows} == {"setup"}
    assert {r["step_type"] for r in rows} == {"prompt"}


def test_a_live_run_reports_the_section_on_steps_and_measurements() -> None:
    acc, _, _ = _build_acc("live")
    sections = {r["step_path"]: r["step_section"] for r in acc.snapshot_step_rows()}
    assert sections["power_on"] == "setup"
    assert sections["power_off"] == "cleanup"
    assert sections["plain"] is None
    meas = {r["step_name"]: r["step_section"] for r in acc.snapshot_measurement_rows()}
    assert meas["power_on"] == "setup"
    assert meas["rail"] == "steps"
    assert meas["plain"] is None


def test_sites_of_one_session_each_list_their_own_sections(
    recorded: tuple[str, str, Path],
) -> None:
    session_id = uuid4()
    paths = []
    for tag in ("a", "b"):
        acc, _, _ = _build_acc(tag, session_id=session_id)
        path = materialize_run_to_parquet(
            acc, resolve_data_dir() / "runs" / "test-step-section", outcome="terminated"
        )
        assert path is not None
        paths.append(path)
    notifier = RunStore()
    try:
        for path in paths:
            notifier.notify_new_run(path)
    finally:
        notifier.close()
    q = StepsQuery()
    try:
        everything = q.list_for_session(str(session_id))
        only_cleanup = q.list_for_session(str(session_id), step_section="cleanup")
        either = q.list_for_session(str(session_id), step_section=["setup", "cleanup"])
    finally:
        q.close()
    assert len({s.run_id for s in everything}) == 2
    assert {s.step_section for s in only_cleanup} == {"cleanup"}
    assert len(only_cleanup) == 2  # power_off, once per site
    assert {s.step_section for s in either} == {"setup", "cleanup"}


def test_the_csv_and_json_exports_carry_the_section() -> None:
    events: list[Any] = []
    _build_acc("exp", sink=events)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)
        csv_sub, json_sub = CsvSubscriber(out / "c"), JsonSubscriber(out / "j")
        for sub in (csv_sub, json_sub):
            sub.open()
            for event in events:
                sub.on_event(event)
            sub.close()
        with next((out / "c").glob("*.csv")).open() as f:
            by_step = {r["step_name"]: r["step_section"] for r in csv.DictReader(f)}
        doc = json.loads(next((out / "j").glob("*.json")).read_text())
    assert by_step["power_on"] == "setup"
    assert by_step["power_off"] == "cleanup"
    assert by_step["plain"] == ""
    steps = {s["name"]: s.get("step_section") for s in doc["steps"]}
    assert steps["power_on"] == "setup"
    assert steps["plain"] is None


def test_the_run_view_and_reports_carry_the_section(
    recorded: tuple[str, str, Path], tmp_path: Path
) -> None:
    run_id, _, _ = recorded
    view = load_run_view(run_id)
    assert view is not None
    assert {s.step_name: s.step_section for s in view.steps}["power_on"] == "setup"
    data = load_run_data(run_id)
    csv_out = generate_report(data, tmp_path / "r.csv", fmt="csv")
    assert "step_section" in csv_out.read_text().splitlines()[0]
    assert "cleanup" in csv_out.read_text()
    json_out = generate_report(data, tmp_path / "r.json", fmt="json")
    sections = {
        m["step_name"]: m["step_section"] for m in json.loads(json_out.read_text())["measurements"]
    }
    assert sections["power_off"] == "cleanup"
    html = generate_report(data, tmp_path / "r.html", fmt="html").read_text()
    assert "<th>Section</th>" in html


def test_show_marks_the_section_only_for_runs_with_setup_or_cleanup(
    recorded: tuple[str, str, Path],
) -> None:
    run_id, _, _ = recorded
    result = CliRunner().invoke(main, ["show", run_id])
    assert result.exit_code == 0, result.output
    assert "power_on [setup]" in result.output
    assert "power_off [cleanup]" in result.output
