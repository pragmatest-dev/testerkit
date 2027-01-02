"""Layer 1 — frozen golden corpus, one dir per shipped schema epoch.

One artifact per store, committed as bytes under ``golden/schema_v<epoch>/``
(``schema_v0_1`` is the first baseline, ``schema_v0_2`` the current one). A new
``golden/schema_v<epoch>/`` is frozen each time the schema epoch bumps; prior
epoch dirs are kept, not regenerated. Two jobs:

- **Drift-pin (current epoch):** the current build reads each golden file, it
  still carries this epoch's stamp, and its shape — top-level columns, the field
  names nested inside the run row's list/struct columns (measurements, instruments,
  inputs, outputs), the event payload keys, the descriptor and sidecar keys — still
  exists in the live schemas. A rename or removal at any depth fails HERE, now —
  before it ships.
- **Break-safe apparatus fixture (prior epoch):** the frozen prior-epoch
  artifact is the input proving a new-epoch daemon meeting old-epoch bytes
  refuses it cleanly (a quarantine or a skipped scan, never a crash-loop). This is
  the crash-safety the epoch strategy exists to battle-test
  (``docs/_internal/explorations/pre-1.0-epoch-strategy.md``).

Provenance:

- ``schema_v0_2`` — frozen from a REAL run, never regenerated. ``runs.parquet`` and
  ``events.arrow`` (the run's event segment: session, run, steps, vectors,
  measurements, both instrument emissions, channel and reservation events) and the
  channel segment ``dmm.dc_voltage_bd3f7188.arrow`` come from
  ``examples/06-station-instruments`` (``pytest`` with ``--uut-serial-number=GOLDEN-SN-0002``,
  mock instruments, ``TESTERKIT_AUTO_CONFIRM=1``). Re-frozen once, before the 0.2
  release, when L3c-6 removed ``custom_metadata`` from the ``run.started`` event;
``files.meta.json`` is the sidecar of ``burn_log.jsonl`` from
  ``examples/10-artifacts-and-byte-streams``.
- ``schema_v0_1`` — all four files are GENERATED, none frozen from a real run:
  ``runs.parquet``, ``events.arrow`` and ``files.meta.json`` were generated from the
  live 0.1 schemas when the 0.1 baseline was set (one all-NULL run row, one
  ``RunStarted`` event); ``golden_abcd1234.arrow`` was written by
  :func:`_gen_channel_v0_1` when the 0.2 epoch bumped (a 0.1-shaped descriptor that
  still names the address ``resource``). They stay as committed bytes.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq

from testerkit.data._duckdb_daemon import _ensure_schema as _ensure_events_schema
from testerkit.data._duckdb_daemon import _ingest_one_file as _ingest_events_file
from testerkit.data._event_json import read_event_json
from testerkit.data._runs_duckdb_daemon import _ensure_schema as _ensure_runs_schema
from testerkit.data._runs_duckdb_daemon import _ingest_one_file as _ingest_runs_file
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.event_log import _IPC_SCHEMA
from testerkit.data.events import ALL_EVENTS, EVENT_CATALOG_VERSION_KEY
from testerkit.data.files.catalog import ensure_schema, scan_sidecars
from testerkit.data.files.models import FileArtifactMetadata
from testerkit.data.old_names import upgrade_event_table
from testerkit.data.schema_dispatch import dispatch, stamp_from_arrow_metadata
from testerkit.data.schema_versions import SchemaStore
from testerkit.data.schemas import RUN_ROW_SCHEMA

GOLDEN_ROOT = Path(__file__).parent / "golden"
GOLDEN = GOLDEN_ROOT / "schema_v0_2"
GOLDEN_V01 = GOLDEN_ROOT / "schema_v0_1"
GOLDEN_EVENTS = GOLDEN_ROOT / "schema_v0_3" / "events.arrow"  # events are at 0.3

_CHANNEL_SEGMENT = "golden_abcd1234.arrow"  # the 0.1 segment
_CHANNEL_SEGMENT_V02 = "dmm.dc_voltage_bd3f7188.arrow"


def _gen_channel_v0_1(path: Path) -> None:
    """How ``schema_v0_1/golden_abcd1234.arrow`` was written: the 0.1 channel segment,
    whose descriptor still named the instrument's address ``resource``. Kept as the
    record of that file's provenance; the test suite never calls it."""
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


def _gen_events_v0_3(path: Path) -> None:
    """How ``schema_v0_3/events.arrow`` was written: the frozen 0.2 run, under the 0.3
    column names. It holds no prompt, so only the names and the stamps differ. Kept as the
    record of that file's provenance; the test suite never calls it."""
    table = ipc.open_stream(pa.OSFile(str(GOLDEN / "events.arrow"), "rb")).read_all()
    table = table.rename_columns([field.name for field in _IPC_SCHEMA])
    table = table.replace_schema_metadata(_IPC_SCHEMA.metadata)
    path.parent.mkdir(exist_ok=True)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)


def _nested_names(dtype: pa.DataType) -> dict[str, Any]:
    """Field names at every depth of a list / struct type: ``{name: nested}``."""
    if pa.types.is_list(dtype) or pa.types.is_large_list(dtype):
        return _nested_names(dtype.value_type)
    if pa.types.is_struct(dtype):
        return {f.name: _nested_names(f.type) for f in dtype}
    return {}


def _assert_names_survive(golden: dict[str, Any], live: dict[str, Any], where: str) -> None:
    """Every field name in ``golden`` exists in ``live`` at the same depth. ``live`` may
    have gained additive nullable fields since the golden was frozen."""
    for name, sub in golden.items():
        assert name in live, f"{where}.{name} is in the golden but not in the live schema"
        _assert_names_survive(sub, live[name], f"{where}.{name}")


# ── 0.2 corpus: the current epoch ───────────────────────────────────────────


def test_runs_golden_is_0_2_and_reads_to_current_shape() -> None:
    pf = pq.ParquetFile(str(GOLDEN / "runs.parquet"))
    stamp = stamp_from_arrow_metadata(pf.schema_arrow.metadata)
    assert stamp == "0.2"  # frozen at the 0.2 epoch
    dispatch(SchemaStore.RUNS, stamp)  # current build accepts it (no raise)
    # Every golden column, and every field nested inside its list / struct columns
    # (measurement, instrument and IO structs), must still exist on the live schema —
    # a dropped or renamed field at any depth is the real "breaking change" this
    # drift-pin guards. The reverse is NOT required: the live schema may have GAINED
    # additive nullable fields since golden was frozen (schema_versions.py's
    # "additive nullable column within an epoch" note).
    upgraded = dispatch(SchemaStore.RUNS, stamp)(pf.read())
    golden = {f.name: _nested_names(f.type) for f in upgraded.schema}
    live = {f.name: _nested_names(f.type) for f in RUN_ROW_SCHEMA}
    _assert_names_survive(golden, live, "runs")


def test_runs_golden_is_a_real_run() -> None:
    rows = pq.read_table(GOLDEN / "runs.parquet").to_pylist()
    kinds = {r["record_type"] for r in rows}
    assert {"run", "step", "vector"} <= kinds
    run = next(r for r in rows if r["record_type"] == "run")
    assert [i["role"] for i in run["instruments"]] == ["psu", "dmm"]
    assert all(
        i["definition"] and i["resource_name"] and i["connected"] for i in run["instruments"]
    )
    assert any(r["measurements"] for r in rows)
    steps = [r for r in rows if r["record_type"] == "step"]
    assert all(r["step_target"] for r in steps if r["step_type"] == "test")


# Saved empty by earlier releases and never filled; removed since (Y325).
_REMOVED_FIELDS = {"row_counts", "site_names"}


def _event_models() -> dict[str, type]:
    return {cls.model_fields["event_type"].default: cls for cls in ALL_EVENTS}


def test_events_golden_carries_the_0_3_stamps() -> None:
    reader = ipc.open_stream(pa.OSFile(str(GOLDEN_EVENTS), "rb"))
    meta = reader.schema.metadata
    envelope = stamp_from_arrow_metadata(meta)
    catalog = stamp_from_arrow_metadata(meta, key=EVENT_CATALOG_VERSION_KEY)
    assert envelope == "0.3"
    assert catalog == "0.3"
    dispatch(SchemaStore.EVENTS_ENVELOPE, envelope)
    dispatch(SchemaStore.EVENT_CATALOG, catalog)
    # The envelope's column names and types are the live ones, apart from the retired ``role``.
    assert [n for n in reader.schema.names if n != "role"] == _IPC_SCHEMA.names


def test_events_golden_payload_keys_exist_on_the_live_event_models() -> None:
    table = upgrade_event_table(ipc.open_stream(pa.OSFile(str(GOLDEN_EVENTS), "rb")).read_all())
    models = _event_models()
    seen: set[str] = set()
    for row in table.to_pylist():
        event_type = row["event_type"]
        seen.add(event_type)
        assert event_type in models, f"golden event type {event_type!r} is not in the catalog"
        payload = json.loads(row["json"])
        extra = set(payload) - set(models[event_type].model_fields) - _REMOVED_FIELDS
        assert not extra, f"{event_type}: payload keys {sorted(extra)} are not event fields"
        models[event_type].model_validate(payload)
    # A real run: the events this epoch renamed are present.
    assert {
        "run.started",
        "step.started",
        "measurement.recorded",
        "instrument.connected",
        "channel.started",
    } <= seen


def test_files_golden_is_0_2() -> None:
    raw = json.loads((GOLDEN / "files.meta.json").read_text())
    assert raw["schema_version"] == "0.2"  # frozen at the 0.2 epoch
    assert "resource" not in raw
    assert set(raw) <= set(FileArtifactMetadata.model_fields)
    dispatch(SchemaStore.FILES, raw["schema_version"])
    # Re-validates against the current model (shape pin).
    meta = FileArtifactMetadata.model_validate(raw)
    assert meta.schema_version == "0.2"
    assert meta.instrument_resource_name is None  # no instrument source: null, not ""


def test_channel_golden_0_2_is_read_under_the_current_names() -> None:
    reader = ipc.open_stream(pa.OSFile(str(GOLDEN / _CHANNEL_SEGMENT_V02), "rb"))
    stamp = stamp_from_arrow_metadata(reader.schema.metadata)
    assert stamp == "0.2"  # frozen at the 0.2 epoch
    table = dispatch(SchemaStore.CHANNELS, stamp)(reader.read_all())
    raw = json.loads(table.schema.metadata[b"testerkit.channel_descriptor"])
    assert set(raw) <= set(ChannelDescriptor.model_fields)
    descriptor = ChannelDescriptor.model_validate(raw)
    assert descriptor.instrument_role == "dmm"
    assert descriptor.instrument_resource_name == "TCPIP::192.168.1.102::INSTR"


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


def test_events_golden_0_2_is_read_under_the_current_names() -> None:
    path = GOLDEN / "events.arrow"
    conn = duckdb.connect()
    try:
        _ensure_events_schema(conn)
        _ingest_events_file(conn, path, os.stat(path))
        assert _scalar(conn, "SELECT count(*) FROM events") == 93
        assert _scalar(conn, "SELECT count(prompt_id) FROM events") == 0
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


def test_event_file_with_retired_events_and_fields_opens(tmp_path: Path) -> None:
    """A 0.7.x file with ``sync.arrived`` and a removed field is read, not refused (Y325)."""
    golden = ipc.open_stream(pa.OSFile(str(GOLDEN / "events.arrow"), "rb")).read_all()
    row = golden.slice(0, 1).to_pylist()[0]
    payload = json.loads(row["json"])
    payload.update(event_type="sync.arrived", site_index=0, name="soak", site_names=[])
    row.update(id="retired-1", event_type="sync.arrived", json=json.dumps(payload))
    path = tmp_path / "events.arrow"
    table = pa.Table.from_pylist([row], schema=golden.schema)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    conn = duckdb.connect()
    try:
        _ensure_events_schema(conn)
        _ingest_events_file(conn, path, os.stat(path))
        stored = conn.execute("SELECT event_type, json FROM events").fetchall()
    finally:
        conn.close()
    assert [kind for kind, _ in stored] == ["sync.arrived"]
    assert read_event_json(stored[0][1])["name"] == "soak"
