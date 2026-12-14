"""Events index shrink (Y218 (170)): zstd json, primary key only, ``open_dialogs`` at write time.

Drives the daemon's own schema + write path on a scratch index file (no daemon process):
the open-dialogs table must agree with the full-log definition of "open" through
open / answer / cancel (run end) / seal, and the file must hold the payload zstd-compressed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pytest

from testerkit.data import _duckdb_daemon as d
from testerkit.data.events import TYPED_PAYLOAD_COLUMNS

_LEGACY_OPEN_DIALOGS = """
    SELECT o.id FROM events o
    WHERE o.event_type = 'dialog.opened'
      AND NOT EXISTS (SELECT 1 FROM events r
          WHERE r.event_type = 'dialog.responded' AND r.dialog_id = o.dialog_id)
      AND (o.run_id IS NULL OR NOT EXISTS (
          SELECT 1 FROM events e WHERE e.event_type = 'run.ended' AND e.run_id = o.run_id))
      AND NOT EXISTS (SELECT 1 FROM events s
          WHERE s.event_type = 'session.ended' AND s.session_id = o.session_id)
    ORDER BY o.event_number
"""
_NEW_OPEN_DIALOGS = (
    "SELECT o.id FROM open_dialogs d JOIN events o ON o.id = d.id ORDER BY o.event_number"
)


def _batch(*rows: dict) -> pa.Table:
    cols = [
        "id",
        "event_type",
        "session_id",
        "run_id",
        "writer_key",
        "json",
        *TYPED_PAYLOAD_COLUMNS,
    ]
    data: dict[str, list] = {c: [] for c in cols}
    for r in rows:
        for c in cols:
            data[c].append(r.get(c))
    data["occurred_at"] = [r.get("occurred_at") for r in rows]
    import datetime as dt

    data["occurred_at"] = [dt.datetime(2026, 1, 1, tzinfo=dt.UTC)] * len(rows)
    data["event_offset"] = [0] * len(rows)
    data["json"] = [json.dumps({"k": "x" * 200}) for _ in rows]
    schema = {c: pa.string() for c in cols if c not in ("json",)}
    schema.update(
        json=pa.string(), occurred_at=pa.timestamp("us", tz="UTC"), event_offset=pa.int64()
    )
    return pa.table(data, schema=pa.schema(schema))


def _ev(i: str, typ: str, **kw) -> dict:
    return {"id": i, "event_type": typ, **kw}


@pytest.fixture
def conn(tmp_path: Path):
    c, fresh = d._open_index(tmp_path / "_index.test.duckdb")
    assert fresh
    yield c
    c.close()


def _ids(conn, sql):
    return [r[0] for r in conn.execute(sql).fetchall()]


def _apply(conn, *rows):
    d._apply_batch(conn.cursor(), _batch(*rows))
    assert _ids(conn, _NEW_OPEN_DIALOGS) == _ids(conn, _LEGACY_OPEN_DIALOGS)


def test_open_dialogs_through_open_answer_cancel_seal(conn):
    _apply(conn, _ev("s1", "session.started", session_id="S"))
    _apply(
        conn,
        _ev("o1", "dialog.opened", session_id="S", run_id="R", dialog_id="D1"),
        _ev("o2", "dialog.opened", session_id="S", run_id="R", dialog_id="D2"),
        _ev("o3", "dialog.opened", session_id="S", run_id="R2", dialog_id="D3"),
        _ev("o4", "dialog.opened", session_id="S", run_id=None, dialog_id="D4"),
    )
    assert _ids(conn, _NEW_OPEN_DIALOGS) == ["o1", "o2", "o3", "o4"]
    _apply(conn, _ev("r1", "dialog.responded", session_id="S", run_id="R", dialog_id="D1"))
    assert _ids(conn, _NEW_OPEN_DIALOGS) == ["o2", "o3", "o4"]
    _apply(conn, _ev("e1", "run.ended", session_id="S", run_id="R"))
    assert _ids(conn, _NEW_OPEN_DIALOGS) == ["o3", "o4"]
    _apply(conn, _ev("e2", "session.ended", session_id="S"))
    assert _ids(conn, _NEW_OPEN_DIALOGS) == []


def test_open_dialogs_out_of_order_arrival(conn):
    """A dialog.opened landing after its answer / run end / session end is never open."""
    _apply(
        conn,
        _ev("r1", "dialog.responded", session_id="S", run_id="R", dialog_id="D1"),
        _ev("e1", "run.ended", session_id="S", run_id="R9"),
        _ev("e2", "session.ended", session_id="S9"),
    )
    _apply(
        conn,
        _ev("o1", "dialog.opened", session_id="S", run_id="R", dialog_id="D1"),
        _ev("o2", "dialog.opened", session_id="S", run_id="R9", dialog_id="D2"),
        _ev("o3", "dialog.opened", session_id="S9", run_id="R3", dialog_id="D3"),
        _ev("o4", "dialog.opened", session_id="S", run_id="R4", dialog_id="D4"),
    )
    assert _ids(conn, _NEW_OPEN_DIALOGS) == ["o4"]


def test_readers_unchanged_without_secondary_indexes(conn):
    _apply(
        conn,
        _ev("s1", "session.started", session_id="S"),
        _ev("a", "run.started", session_id="S", run_id="R"),
        _ev("b", "run.materialized", session_id="S", run_id="R"),
    )
    assert _ids(conn, "SELECT id FROM events WHERE run_id = 'R' ORDER BY event_number") == [
        "a",
        "b",
    ]
    assert _ids(conn, "SELECT id FROM events WHERE session_id = 'S' ORDER BY event_number") == [
        "s1",
        "a",
        "b",
    ]
    assert _ids(conn, "SELECT run_id FROM unmaterialized_runs") == []
    assert _ids(conn, "SELECT session_id FROM open_sessions") == ["S"]
    assert _ids(conn, "SELECT event_number FROM events WHERE event_number > 1 ORDER BY 1") == [2, 3]


def test_only_primary_key_index_remains(conn):
    assert conn.execute("SELECT count(*) FROM duckdb_indexes()").fetchone() == (0,)
    constraints = conn.execute(
        "SELECT constraint_type FROM duckdb_constraints() WHERE table_name = 'events'"
    ).fetchall()
    assert ("PRIMARY KEY",) in constraints


def test_json_is_zstd_compressed(conn):
    _apply(conn, *[_ev(f"e{i}", "test.x", session_id="S") for i in range(2000)])
    conn.execute("CHECKPOINT")
    comps = {
        r[0]
        for r in conn.execute(
            "SELECT compression FROM pragma_storage_info('events') "
            "WHERE column_name = 'json' AND segment_type = 'VARCHAR'"
        ).fetchall()
    }
    assert "ZSTD" in comps


def test_fingerprint_is_a_new_epoch():
    """The pre-shrink events fingerprint; existing benches must build a fresh index."""
    assert d._projection_fingerprint() != (
        "ccecf638ed2a49fe5011a162d6c3aec1d5dfbbe73adb450c04a1c4df3cef622f"
    )
