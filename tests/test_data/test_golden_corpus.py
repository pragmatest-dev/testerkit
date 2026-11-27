"""Layer 1 — frozen golden corpus, one dir per shipped schema epoch.

One real artifact per store, committed as bytes under ``golden/schema_v<epoch>/``
(``schema_v0_1`` is the first baseline, ``schema_v0_2`` the current one). A new
``golden/schema_v<epoch>/`` is frozen each time the schema epoch bumps; prior
epoch dirs are kept, not regenerated. Two jobs:

- **Drift-pin (current epoch):** the current build reads each golden file, it
  still carries this epoch's stamp, and it projects to the current shape. An
  accidental breaking change to the current schema fails HERE, now — before it
  ships.
- **Break-safe apparatus fixture (prior epoch):** the frozen prior-epoch
  artifact is the REAL input — not a synthetic version string — proving a
  new-epoch daemon meeting old-epoch bytes refuses it cleanly (a quarantine or
  a skipped scan, never a crash-loop). This is the crash-safety the epoch
  strategy exists to battle-test
  (``docs/_internal/explorations/pre-1.0-epoch-strategy.md``).

The current epoch's files are generated from the live schemas into its golden
dir on first run if absent (then committed); thereafter they are read-only
fixtures. The ``0.1`` dir is never regenerated.
"""

from __future__ import annotations

import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
import pytest

from testerkit.data._duckdb_daemon import _ensure_schema as _ensure_events_schema
from testerkit.data._duckdb_daemon import _ingest_one_file as _ingest_events_file
from testerkit.data._runs_duckdb_daemon import _ensure_schema as _ensure_runs_schema
from testerkit.data._runs_duckdb_daemon import _ingest_one_file as _ingest_runs_file
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.event_log import _IPC_SCHEMA
from testerkit.data.events import EVENT_CATALOG_VERSION_KEY
from testerkit.data.files.catalog import ensure_schema, scan_sidecars
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.schema_dispatch import dispatch, stamp_from_arrow_metadata
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore
from testerkit.data.schemas import RUN_ROW_SCHEMA

GOLDEN_ROOT = Path(__file__).parent / "golden"
GOLDEN = GOLDEN_ROOT / "schema_v0_2"
GOLDEN_V01 = GOLDEN_ROOT / "schema_v0_1"

_CHANNEL_SEGMENT = "golden_abcd1234.arrow"


def _gen_runs(path: Path) -> None:
    row: dict[str, object] = {f.name: None for f in RUN_ROW_SCHEMA}
    row.update(
        record_type="run",
        run_id="GOLDEN-RUN",
        session_id="GOLDEN-SESSION",
        run_started_at=datetime(2026, 7, 2, tzinfo=UTC),
        run_ended_at=datetime(2026, 7, 2, tzinfo=UTC),
        run_outcome="passed",
    )
    # RUN_ROW_SCHEMA carries the current stamp in its metadata.
    pq.write_table(pa.table({k: [v] for k, v in row.items()}, schema=RUN_ROW_SCHEMA), path)


def _gen_events(path: Path) -> None:
    row: dict[str, object] = {name: None for name in _IPC_SCHEMA.names}
    row.update(
        id="GOLDEN-EVT",
        event_type="RunStarted",
        occurred_at=datetime(2026, 7, 2, tzinfo=UTC),
        received_at=datetime(2026, 7, 2, tzinfo=UTC),
        session_id="GOLDEN-SESSION",
        run_id="GOLDEN-RUN",
        writer_key="w0",
        event_offset=0,
        json='{"event_type": "RunStarted"}',
    )
    # _IPC_SCHEMA carries both stamps (schema_version + event_catalog_version).
    table = pa.table({name: [row[name]] for name in _IPC_SCHEMA.names}, schema=_IPC_SCHEMA)
    with ipc.new_stream(pa.OSFile(str(path), "wb"), table.schema) as writer:
        writer.write_table(table)


def _gen_files(path: Path) -> None:
    # schema_version defaults to the current version.
    meta = FileArtifactMetadata(
        mime="text/plain",
        extension="txt",
        size_bytes=3,
        instrument_role="dmm",
        instrument_resource_name="GPIB0::22::INSTR",
    )
    path.write_text(meta.model_dump_json())


def _gen_channel(path: Path) -> None:
    descriptor = ChannelDescriptor(
        channel_id="golden",
        instrument_role="dmm",
        instrument_resource_name="GPIB0::22::INSTR",
        session_id="GOLDEN-SESSION",
    )
    schema = pa.schema(
        [("session_id", pa.utf8()), ("value", pa.float64())],
        metadata={
            b"testerkit.channel_descriptor": descriptor.model_dump_json().encode(),
            # The stamp the current build writes.
            b"schema_version": CURRENT_SCHEMA_VERSION[SchemaStore.CHANNELS].encode(),
        },
    )
    table = pa.table({"session_id": ["GOLDEN-SESSION"], "value": [1.0]}, schema=schema)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(table)


def _gen_channel_v0_1(path: Path) -> None:
    """The 0.1 channel segment: the descriptor still named the instrument's
    address ``resource``. Frozen bytes — generated once when absent, never
    regenerated from the live schema."""
    descriptor = {
        "channel_id": "golden",
        "value_type": "scalar:float",
        "instrument_role": "dmm",
        "resource": "GPIB0::22::INSTR",
        "session_id": "GOLDEN-SESSION",
    }
    schema = pa.schema(
        [("session_id", pa.utf8()), ("value", pa.float64())],
        metadata={
            b"testerkit.channel_descriptor": json.dumps(descriptor).encode(),
            b"schema_version": b"0.1",
        },
    )
    table = pa.table({"session_id": ["GOLDEN-SESSION"], "value": [1.0]}, schema=schema)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(table)


_GENERATORS = {
    "runs.parquet": _gen_runs,
    "events.arrow": _gen_events,
    "files.meta.json": _gen_files,
    _CHANNEL_SEGMENT: _gen_channel,
}


@pytest.fixture(scope="session", autouse=True)
def _ensure_golden() -> None:
    """Materialize any missing golden file of the current epoch from the live
    schemas, so the corpus is generated once and committed. Present files are
    never overwritten; the prior-epoch dir is never touched."""
    GOLDEN.mkdir(parents=True, exist_ok=True)
    for name, generate in _GENERATORS.items():
        target = GOLDEN / name
        if not target.exists():
            generate(target)
    v01_channel = GOLDEN_V01 / _CHANNEL_SEGMENT
    if not v01_channel.exists():
        _gen_channel_v0_1(v01_channel)


# ── 0.2 corpus: the current epoch ───────────────────────────────────────────


def test_runs_golden_is_0_2_and_reads_to_current_shape() -> None:
    pf = pq.ParquetFile(str(GOLDEN / "runs.parquet"))
    stamp = stamp_from_arrow_metadata(pf.schema_arrow.metadata)
    assert stamp == "0.2"  # frozen at the 0.2 epoch
    dispatch(SchemaStore.RUNS, stamp)  # current build accepts it (no raise)
    # Golden's columns must still all exist on the live schema — a dropped or
    # renamed column would be the real "breaking change" this drift-pin
    # guards. The reverse is NOT required: the live schema may have GAINED
    # additive nullable columns since golden was frozen (schema_versions.py's
    # "additive nullable column within an epoch" note) — those simply
    # null-fill for this old file via ``union_by_name`` at the real read
    # boundary, so golden is not regenerated for them.
    assert set(pf.schema_arrow.names) <= {f.name for f in RUN_ROW_SCHEMA}


def test_events_golden_carries_the_0_2_catalog_stamp() -> None:
    reader = ipc.open_stream(pa.OSFile(str(GOLDEN / "events.arrow"), "rb"))
    meta = reader.schema.metadata
    envelope = stamp_from_arrow_metadata(meta)
    catalog = stamp_from_arrow_metadata(meta, key=EVENT_CATALOG_VERSION_KEY)
    assert envelope == "0.1"  # the envelope shape did not change at 0.2
    assert catalog == "0.2"
    dispatch(SchemaStore.EVENTS_ENVELOPE, envelope)
    dispatch(SchemaStore.EVENT_CATALOG, catalog)


def test_files_golden_is_0_2() -> None:
    raw = json.loads((GOLDEN / "files.meta.json").read_text())
    assert raw["schema_version"] == "0.2"  # frozen at the 0.2 epoch
    assert "resource" not in raw
    dispatch(SchemaStore.FILES, raw["schema_version"])
    # Re-validates against the current model (shape pin).
    meta = FileArtifactMetadata.model_validate(raw)
    assert meta.schema_version == "0.2"
    assert meta.instrument_resource_name == "GPIB0::22::INSTR"


def test_channel_golden_is_0_2() -> None:
    reader = ipc.open_stream(pa.OSFile(str(GOLDEN / _CHANNEL_SEGMENT), "rb"))
    stamp = stamp_from_arrow_metadata(reader.schema.metadata)
    assert stamp == "0.2"  # frozen at the 0.2 epoch
    dispatch(SchemaStore.CHANNELS, stamp)
    descriptor = ChannelDescriptor.model_validate_json(
        reader.schema.metadata[b"testerkit.channel_descriptor"]
    )
    assert descriptor.instrument_resource_name == "GPIB0::22::INSTR"


# ── 0.1 corpus: the real input to the "refused cleanly" path ────────────────


def _scalar(conn: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = conn.execute(sql).fetchone()
    return row[0] if row else 0


def test_runs_golden_0_1_is_refused() -> None:
    path = GOLDEN_V01 / "runs.parquet"
    stamp = stamp_from_arrow_metadata(pq.ParquetFile(str(path)).schema_arrow.metadata)
    assert stamp == "0.1"
    conn = duckdb.connect()
    try:
        _ensure_runs_schema(conn)
        _ingest_runs_file(conn, path, os.stat(path))
        assert _scalar(conn, "SELECT count(*) FROM runs_materialized") == 0
        rows = conn.execute("SELECT status FROM _ingested WHERE path = ?", [str(path)]).fetchall()
        assert rows == [("quarantined",)]
    finally:
        conn.close()


def test_events_golden_0_1_is_refused() -> None:
    path = GOLDEN_V01 / "events.arrow"
    conn = duckdb.connect()
    try:
        _ensure_events_schema(conn)
        _ingest_events_file(conn, path, os.stat(path))
        assert _scalar(conn, "SELECT count(*) FROM events") == 0
        rows = conn.execute("SELECT status FROM _ingested WHERE path = ?", [str(path)]).fetchall()
        assert rows == [("quarantined",)]
    finally:
        conn.close()


def test_channel_golden_0_1_is_refused(tmp_path: Path) -> None:
    seg_dir = tmp_path / "channels" / "2026-07-02"
    seg_dir.mkdir(parents=True)
    shutil.copy(GOLDEN_V01 / _CHANNEL_SEGMENT, seg_dir / _CHANNEL_SEGMENT)
    index = ChannelIndex(tmp_path / "channels")
    index.open()  # scans the segment; the refusal must not raise
    try:
        db = index._index_db
        assert db is not None
        assert _scalar(db, "SELECT count(*) FROM channel_index") == 0
    finally:
        index.close()


def test_files_golden_0_1_is_refused(tmp_path: Path) -> None:
    sidecar_dir = tmp_path / "2026-07-02" / "GOLDEN-SESSION"
    sidecar_dir.mkdir(parents=True)
    (sidecar_dir / "blob.txt").write_bytes(b"abc")
    shutil.copy(GOLDEN_V01 / "files.meta.json", sidecar_dir / "blob.txt.meta.json")
    conn = duckdb.connect()
    try:
        ensure_schema(conn)
        assert scan_sidecars(conn, tmp_path) == 0
        assert _scalar(conn, "SELECT count(*) FROM file_catalog") == 0
    finally:
        conn.close()
