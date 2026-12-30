"""A data folder written by the released testerkit 0.7.4 still opens with today's code.

``tests/fixtures/data_074`` was saved by 0.7.4 from PyPI (its README says how). Every test reads
a copy of it with the in-process readers: no daemon, no process. The folder holds three sessions:
a pytest run of one board (``SN-A1``), a two-site pytest launch (``SN-B1`` left, ``SN-B2``
right), and one run saved with ``TesterKitClient`` (``SN-C1``).
"""

from __future__ import annotations

import shutil
import threading
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import duckdb
import numpy as np
import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.data import _duckdb_daemon, _runs_duckdb_daemon, retention
from testerkit.data.backends.parquet import reconstruct_test_run_from_file
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import read_event_file
from testerkit.data.files.catalog import ensure_schema, scan_sidecars
from testerkit.data.files.store import FileStore
from testerkit.data.read_models import RunDetail, run_detail
from testerkit.replication import (
    ChannelScanner,
    read_channel_file,
    read_new_file_records,
    read_new_run_artifacts,
    read_segments,
)

_FIXTURE = Path(__file__).parents[1] / "fixtures" / "data_074" / "data"

_ONE_SITE = "00224ea4-d044-48d4-b60e-ff6f9db2c3d6"
_TWO_SITES = "cbb126bb-0a17-417f-9480-594ada274571"

# serial -> (run id, outcome, site name)
_RUNS = {
    "SN-A1": ("e897fc54-86c3-460f-8c67-314c9ff11aff", "failed", None),
    "SN-B1": ("6d50dc97-ba4b-4ef9-8b19-504e5b25239f", "failed", "left"),
    "SN-B2": ("9ba48dc6", "failed", "right"),
    "SN-C1": ("123917e5-9e5c-464c-919b-787a788b7d53", "failed", None),
}
_PYTEST_SERIALS = ["SN-A1", "SN-B1", "SN-B2"]


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    """A copy of the 0.7.4 data folder; readers may write their index files beside the data."""
    return Path(shutil.copytree(_FIXTURE, tmp_path / "data"))


def _run_file(data_dir: Path, serial: str) -> Path:
    (path,) = data_dir.glob(f"runs/**/*_{serial}.parquet")
    return path


@pytest.fixture
def runs_index(data_dir: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """The runs index, built from the run files by the code the runs daemon runs."""
    conn = duckdb.connect(":memory:")
    _runs_duckdb_daemon._ensure_schema(conn)
    _runs_duckdb_daemon._create_inflight_tables(conn)
    _runs_duckdb_daemon._create_views(conn)
    _runs_duckdb_daemon._ingest_parquet_files(
        conn, data_dir / "runs", threading.Lock(), every_folder=True
    )
    yield conn
    conn.close()


def test_the_runs_list_has_every_run(runs_index: duckdb.DuckDBPyConnection) -> None:
    assert runs_index.execute("SELECT DISTINCT status FROM _ingested").fetchall() == [("ok",)]
    listed = runs_index.execute(
        "SELECT uut_serial_number, run_id, outcome, station_definition FROM runs ORDER BY 1"
    ).fetchall()
    assert [row[0] for row in listed] == sorted(_RUNS)
    for serial, run_id, outcome, station in listed:
        assert str(run_id).startswith(_RUNS[serial][0])
        assert (outcome, station) == (_RUNS[serial][1], "bench")


def _detail(data_dir: Path, serial: str) -> RunDetail:
    return run_detail(_run_file(data_dir, serial))


@pytest.mark.parametrize("serial", _PYTEST_SERIALS)
def test_a_pytest_run_shows_its_steps_measurements_and_vectors(data_dir: Path, serial: str) -> None:
    run = _detail(data_dir, serial)
    assert run.run.run_id.startswith(_RUNS[serial][0])
    assert (run.run.outcome, run.run.site_name) == _RUNS[serial][1:]
    # 0.7.4 was asked for "production" and stamped "development" (the project had no commit).
    assert (run.run.test_phase, run.run.operator_id) == ("development", "demo")

    steps = sorted((s.step_index, s.step_name, s.outcome) for s in run.steps)
    assert [(name, outcome) for _, name, outcome in steps] == [
        ("test_setup", "passed"),
        ("test_rail_pass", "passed"),
        ("test_ripple_fail", "failed"),
        ("test_line_regulation", "passed"),
        ("test_capture", "done"),
        ("test_files", "done"),
    ]
    assert sorted((v.vector_index, v.outcome) for v in run.vectors) == [
        (0, "passed"),
        (1, "passed"),
        (2, "passed"),
    ]

    readings = {
        (m.measurement_name, m.vector_index): (
            m.measurement_value,
            m.measurement_outcome,
            m.limit_low,
            m.limit_high,
            m.limit_comparator,
        )
        for m in run.measurements
    }
    assert len(readings) == len(run.measurements) == 8
    assert readings[("vout", None)] == (3.31, "passed", 3.135, 3.465, "GELE")
    assert readings[("ripple", None)] == (0.12, "failed", None, 0.05, "LE")
    for index, (iin, vout) in enumerate([(0.09, 3.295), (0.1, 3.3), (0.11, 3.305)]):
        assert readings[("iin", index)] == (iin, "done", None, 0.2, "LE")
        assert readings[("vout_line", index)] == (pytest.approx(vout), "passed", 3.2, 3.4, "GELE")

    inputs = sorted((i.name, i.value_float) for i in run.inputs)
    assert inputs == [("ambient", 23.0), ("vin", 4.5), ("vin", 5.0), ("vin", 5.5)]
    outputs = {o.name: str(o.value_str) for o in run.outputs}
    assert outputs["lux"] == "420"
    assert outputs["rail_current"].startswith("channel://rail.current?session=")
    # The second site to save a name in the shared session got "boot_log_2.txt".
    assert outputs["boot_log"].rsplit("/", 1)[1].startswith("boot_log")


def test_a_run_saved_with_the_client_shows_its_measurements(data_dir: Path) -> None:
    run = _detail(data_dir, "SN-C1")
    assert run.run.outcome == "failed"
    assert [(s.step_name, s.outcome) for s in run.steps] == [("rail", "failed")]
    readings = sorted(
        (m.measurement_name, m.measurement_value, m.measurement_outcome) for m in run.measurements
    )
    assert readings == [("vdrop", 0.2, "failed"), ("vout", 3.29, "passed")]
    assert [(i.name, i.value_float) for i in run.inputs] == [("load", 0.5)]


@pytest.fixture
def events_index(data_dir: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """The events index, built from the event files by the code the events daemon runs."""
    conn = duckdb.connect(":memory:")
    _duckdb_daemon._ensure_schema(conn)
    _duckdb_daemon._ingest_ipc_files(conn, data_dir / "events", threading.Lock())
    yield conn
    conn.close()


def test_every_event_file_is_read_to_its_end_under_the_current_names(data_dir: Path) -> None:
    files = sorted((data_dir / "events").glob("*/*.arrow"))
    assert len(files) == 6
    for path in files:
        table, complete = read_event_file(path)
        assert complete and table is not None and table.num_rows, path.name
        assert "prompt_id" in table.column_names and "dialog_id" not in table.column_names
        assert not any(t.startswith("dialog.") for t in table.column("event_type").to_pylist())


@pytest.mark.parametrize(
    ("session", "runs"),
    [(_ONE_SITE, 1), (_TWO_SITES, 2)],
)
def test_the_events_of_a_session_are_read_from_its_files(
    events_index: duckdb.DuckDBPyConnection, session: str, runs: int
) -> None:
    statuses = events_index.execute("SELECT DISTINCT status FROM _ingested").fetchall()
    assert statuses == [("ok",)]
    types = Counter(
        row[0]
        for row in events_index.execute(
            "SELECT event_type FROM events WHERE session_id = ?", [session]
        ).fetchall()
    )
    # 0.7.4 saved no "session.started" for the two-site launch.
    assert (types["session.started"], types["session.ended"]) == (1 if runs == 1 else 0, 1)
    assert types["run.started"] == types["run.ended"] == types["run.materialized"] == runs
    assert types["measurement.recorded"] == 8 * runs
    assert types["step.ended"] == 6 * runs + 2 * runs  # six steps, and two more records
    assert types["prompt.opened"] == types["prompt.answered"] == 2 * runs


def test_channel_samples_are_queried_across_the_segment_files(data_dir: Path) -> None:
    channels = data_dir / "channels"
    assert len(list(channels.glob("*/rail.current*_00[12].arrow"))) == 6
    store = ChannelStore(data_dir, UUID(int=0), index=True)
    store.open()
    try:
        ramp = [i / 100.0 for i in range(15)]
        one = store.query("rail.current", session_id=_ONE_SITE)
        assert one.column("value").to_pylist() == pytest.approx(ramp)
        both = store.query("rail.current", session_id=_TWO_SITES)
        assert sorted(both.column("value").to_pylist()) == pytest.approx(sorted(ramp * 2))
        scope = store.query("scope", session_id=_ONE_SITE)
        assert scope.column("value").to_pylist() == [[0.0, 1.0, 0.0, -1.0] * 4]
        volts = store.query("dmm.voltage", session_id=_ONE_SITE)
        assert volts.column("value").to_pylist() == [3.31]
    finally:
        store.close()


def test_saved_files_are_listed_and_read(data_dir: Path) -> None:
    conn = duckdb.connect(":memory:")
    ensure_schema(conn)
    assert scan_sidecars(conn, data_dir / "files") == 9
    listed = conn.execute("SELECT uri, session_id FROM file_catalog ORDER BY uri").fetchall()
    conn.close()
    assert Counter(session for _, session in listed) == {_ONE_SITE: 3, _TWO_SITES: 6}

    store = FileStore(_data_dir=data_dir)
    contents = {uri.rsplit("/", 1)[1]: store.read(uri) for uri, s in listed if s == _ONE_SITE}
    assert contents["boot_log.txt"] == b"boot ok\n"
    assert contents["eeprom.bin"] == b"\x01\x02\x03\x04"
    saved = data_dir / "files" / "2026-12-28" / _ONE_SITE / "calibration.npy"
    assert contents["calibration.npy"] == saved.read_bytes()
    assert np.load(saved).tolist() == [1.002, -0.004]

    # The reference a run holds leads to the file.
    outputs = {o.name: str(o.value_str) for o in _detail(data_dir, "SN-A1").outputs}
    assert store.read(outputs["eeprom"]) == b"\x01\x02\x03\x04"


def test_the_forwarders_readers_read_everything(data_dir: Path) -> None:
    events = read_segments(data_dir / "events", cursor={})
    assert events is not None
    per_file = [read_event_file(p)[0] for p in (data_dir / "events").glob("*/*.arrow")]
    assert events.num_rows == sum(t.num_rows for t in per_file if t is not None)

    streams = ChannelScanner().streams(data_dir / "channels")
    assert len(streams) == 9
    samples = 0
    for files in streams.values():
        assert [f.seq for f in files] == list(range(len(files)))
        for file in files:
            table = read_channel_file(file)
            assert table is not None and table.num_rows
            samples += table.num_rows
    assert samples == 3 * (15 + 1 + 1)  # ramp, scope and dmm reading, for each board

    records = read_new_file_records(data_dir / "files", set())
    assert len(records) == 9 and all(r.data for r in records)

    artifacts = [
        artifact
        for root in (data_dir / "runs", data_dir / "runs" / "runs")
        for artifact in read_new_run_artifacts(root, set())
    ]
    assert sorted(a.path.stem.rsplit("_", 1)[1] for a in artifacts) == sorted(_RUNS)


def test_values_saved_under_the_old_names_are_all_there(
    data_dir: Path,
    runs_index: duckdb.DuckDBPyConnection,
    events_index: duckdb.DuckDBPyConnection,
) -> None:
    detail = _detail(data_dir, "SN-A1")
    assert all(m.measured_at is not None for m in detail.measurements)
    assert {(i.name, i.value_type) for i in detail.inputs} == {
        ("ambient", "float"),
        ("vin", "float"),
    }
    reread = reconstruct_test_run_from_file(_run_file(data_dir, "SN-A1"))
    saved = {m.measured_at for m in detail.measurements}
    read_back = {m.measured_at for s in reread.steps for v in s.vectors for m in v.measurements}
    assert read_back and read_back <= saved

    unfilled = runs_index.execute(
        "SELECT count(*) FILTER (WHERE measured_at IS NULL), count(*) FROM measurements"
    ).fetchone()
    assert unfilled is not None and unfilled[0] == 0 and unfilled[1] > 0
    inputs = runs_index.execute(
        "SELECT DISTINCT value_type, value_float IS NOT NULL FROM inputs"
    ).fetchall()
    assert inputs == [("float", True)]
    assert runs_index.execute(
        "SELECT count(*) FROM outputs WHERE value_type LIKE 'scalar:%'"
    ).fetchone() == (0,)

    listed = events_index.execute("SELECT DISTINCT event_type FROM events").fetchall()
    types = {r[0] for r in listed}
    assert {"step.started", "measurement.recorded", "instrument.connected"} <= types
    assert not {t for t in types if t.startswith(("test.", "fixture."))}


def test_a_prune_dry_run_keeps_what_the_runs_use(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Later(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001, ANN206
            return datetime(2027, 6, 1, tzinfo=tz or UTC)

    monkeypatch.setattr(retention, "datetime", _Later)
    (data_dir.parent / "testerkit.yaml").write_text("name: upgrade\ndata_dir: data\n")
    monkeypatch.chdir(data_dir.parent)
    before = sorted(p for p in data_dir.rglob("*"))

    result = CliRunner().invoke(
        main,
        ["data", "prune", "--store", "all", "--older-than", "30d", "--dry-run"]
        + ["--data-dir", str(data_dir)],
    )

    assert result.exit_code == 0, result.output
    removed = Counter(
        line.removeprefix("[dry-run] Removed ").split("/")[0]
        for line in result.output.splitlines()
        if line.startswith("[dry-run] Removed ")
    )
    # This bench never uploaded, so runs age out. No run refers to the three calibration
    # files; every channel file and every other saved file is kept, and so are the events.
    assert removed == {"runs": 4, "files": 3}, result.output
    assert "Kept 1 event folder(s)" in result.output and "has not sent" in result.output
    assert "cannot be read" not in result.output
    assert sorted(p for p in data_dir.rglob("*")) == before
