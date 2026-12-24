"""The set-based and grouped ingest paths leave the same index as the row-by-row ones.

The same files go through both; any difference in what the index holds is a failure.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pytest

from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import _IPC_SCHEMA

_T0 = datetime(2026, 1, 1, tzinfo=UTC)

# ── events: _maintain_derived_state ─────────────────────────────────


def _reference_maintain(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """The row-by-row fold the set-based one replaced, kept as the thing to agree with."""
    members = events_daemon._members

    def many(sql: str, rows: list[list[Any]]) -> None:
        if rows:
            cur.executemany(sql, rows)

    if table.num_rows == 0:
        return
    ets = table.column("event_type")

    def ids(event_type: str, col: str) -> list[str]:
        sel = table.filter(pc.equal(ets, event_type)).column(col)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return [s for s in pc.unique(sel).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these

    def rows_of(event_type: str, *cols: str) -> list[tuple[Any, ...]]:
        sel = table.filter(pc.equal(ets, event_type)).select(list(cols))  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return list(zip(*(sel.column(c).to_pylist() for c in cols), strict=True))

    ended = ids("session.ended", "session_id")
    many("INSERT INTO sealed_sessions VALUES (?) ON CONFLICT DO NOTHING", [[s] for s in ended])
    started = rows_of("session.started", "session_id", "occurred_at", "json")
    if started:
        sealed = members(
            cur,
            "SELECT session_id FROM sealed_sessions WHERE session_id IN ({ph})",
            sorted({s for s, _, _ in started if s}),
        )
        for sid, at, payload in started:
            if not sid or sid in sealed:
                continue
            lease, grace, reason = events_daemon._will_of(payload)
            cur.execute(
                "INSERT INTO open_sessions VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id) DO UPDATE SET lease=excluded.lease, "
                "grace=excluded.grace, reason=excluded.reason",
                [sid, lease, grace, reason, at],
            )
    latest = table.group_by("session_id").aggregate([("occurred_at", "max")])
    many(
        "UPDATE open_sessions SET last_event = greatest(last_event, ?) WHERE session_id = ?",
        [
            [at, sid]
            for sid, at in zip(
                latest.column("session_id").to_pylist(),
                latest.column("occurred_at_max").to_pylist(),
                strict=True,
            )
            if sid
        ],
    )
    many("DELETE FROM open_sessions WHERE session_id = ?", [[s] for s in ended])
    materialized = ids("run.materialized", "run_id")
    new_runs = ids("run.started", "run_id")
    if new_runs:
        done = members(
            cur,
            "SELECT run_id FROM events WHERE event_type = 'run.materialized' AND run_id IN ({ph})",
            new_runs,
        )
        many(
            "INSERT INTO unmaterialized_runs VALUES (?) ON CONFLICT DO NOTHING",
            [[r] for r in new_runs if r not in done and r not in materialized],
        )
    many("DELETE FROM unmaterialized_runs WHERE run_id = ?", [[r] for r in materialized])

    opened = rows_of("dialog.opened", "id", "dialog_id", "session_id", "run_id")
    if opened:
        answered = members(
            cur,
            "SELECT dialog_id FROM events WHERE event_type = 'dialog.responded' "
            "AND dialog_id IN ({ph})",
            [d for _, d, _, _ in opened if d],
        )
        run_ended = members(
            cur,
            "SELECT run_id FROM events WHERE event_type = 'run.ended' AND run_id IN ({ph})",
            [r for _, _, _, r in opened if r],
        )
        session_ended = members(
            cur,
            "SELECT session_id FROM events WHERE event_type = 'session.ended' "
            "AND session_id IN ({ph})",
            [s for _, _, s, _ in opened if s],
        )
        many(
            "INSERT INTO open_dialogs VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            [
                [i, d, s, r]
                for i, d, s, r in opened
                if d not in answered and r not in run_ended and s not in session_ended
            ],
        )
    for event_type, column in (
        ("dialog.responded", "dialog_id"),
        ("run.ended", "run_id"),
        ("session.ended", "session_id"),
    ):
        many(
            f"DELETE FROM open_dialogs WHERE {column} = ?",
            [[k] for (k,) in rows_of(event_type, column) if k],
        )


def _event(
    event_type: str,
    second: int,
    session: str,
    *,
    run: str | None = None,
    dialog: str | None = None,
    event_id: str | None = None,
    **payload: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(_IPC_SCHEMA.names)
    row.update(
        id=event_id or str(uuid4()),
        event_type=event_type,
        occurred_at=_T0 + timedelta(seconds=second),
        received_at=_T0 + timedelta(seconds=second),
        session_id=session,
        run_id=run,
        writer_key="w",
        event_offset=second,
        json=json.dumps(payload),
    )
    if dialog:
        row["dialog_id"] = dialog
    return row


def _event_batches() -> list[list[dict[str, Any]]]:
    opened_id = str(uuid4())
    first = [
        # one session, started twice in one batch: the last will wins, the first dates it
        _event("session.started", 5, "a", idle_lease_seconds=1000, abandon_reason="one"),
        _event("session.started", 3, "a", idle_lease_seconds=2000, abandon_reason="two"),
        _event("session.started", 1, "b"),
        _event("session.started", 1, "gone"),
        _event("session.ended", 2, "gone"),
        _event("run.started", 6, "a", run="r1"),
        _event("run.started", 6, "a", run="r1"),
        _event("run.started", 7, "b", run="r2"),
        _event("run.materialized", 8, "b", run="r2"),
        # one dialog, opened twice under one event id: the first row stays
        _event("dialog.opened", 9, "a", run="r1", dialog="d1", event_id=opened_id),
        _event("dialog.opened", 10, "b", run="r2", dialog="d2", event_id=opened_id),
        _event("dialog.opened", 11, "b", run="r2", dialog="d3"),
        _event("dialog.opened", 11, "a", run="r1", dialog="d4"),
        _event("dialog.responded", 12, "a", run="r1", dialog="d4"),
    ]
    second = [
        _event("session.started", 20, "a", idle_lease_seconds=3000, abandon_reason="three"),
        _event("session.started", 21, "gone"),
        _event("run.ended", 22, "b", run="r2"),
        _event("run.materialized", 23, "a", run="r1"),
        _event("run.started", 24, "a", run="r2"),
        _event("run.started", 25, "a", run="r3"),
        _event("session.ended", 26, "b"),
    ]
    return [first, second]


def _write_events(folder: Path, name: str, rows: list[dict[str, Any]]) -> Path:
    path = folder / name
    table = pa.Table.from_pylist(rows, schema=_IPC_SCHEMA)
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, _IPC_SCHEMA) as writer:
        writer.write_table(table)
    return path


_DERIVED = {
    "events": "id, event_type, session_id, run_id, event_number",
    "open_sessions": "*",
    "sealed_sessions": "*",
    "unmaterialized_runs": "*",
    "open_dialogs": "*",
}


def _events_index(files: list[Path], *, one_batch: bool) -> dict[str, list[tuple[Any, ...]]]:
    conn = duckdb.connect()
    try:
        events_daemon._ensure_schema(conn)
        if one_batch:
            tables = [events_daemon._read_event_file(conn, f, f.stat()) for f in files]
            events_daemon._apply_batch(conn, pa.concat_tables([t for t in tables if t is not None]))
        else:
            for f in files:
                events_daemon._ingest_one_file(conn, f, f.stat())
        return {
            name: conn.execute(f"SELECT {cols} FROM {name} ORDER BY ALL").fetchall()
            for name, cols in _DERIVED.items()
        }
    finally:
        conn.close()


@pytest.mark.parametrize("one_batch", [False, True])
def test_set_based_derived_state_matches_row_by_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one_batch: bool
) -> None:
    files = [_write_events(tmp_path, f"{i}.arrow", rows) for i, rows in enumerate(_event_batches())]
    new = _events_index(files, one_batch=one_batch)
    monkeypatch.setattr(events_daemon, "_maintain_derived_state", _reference_maintain)
    assert new == _events_index(files, one_batch=one_batch)
    assert all(new.values()), new  # every derived table is exercised


# ── channels: grouped segment ingest ────────────────────────────────


def _channel_files(data_dir: Path) -> list[Path]:
    """Real segments, plus a second copy of one (duplicate keys within one group), a
    garbage file and a torn one."""
    for n in range(2):
        store = ChannelStore(data_dir, uuid4(), flush_threshold=2)
        for i in range(6):
            store.write("volts", float(i), unit="V")
            store.write("trace", [float(i), float(n)], sample_interval=0.5)
            store.write("volts", float(-i), instrument_role="dmm", uut_pin="TP1")
        store.close()
    files = sorted((data_dir / "channels").glob("*/*.arrow"))
    day = files[0].parent
    shutil.copy(files[-1], day / f"{files[-1].stem.rsplit('_', 1)[0]}_900.arrow")
    (day / "bad_00000000.arrow").write_bytes(b"not an arrow file")
    (day / "torn_00000000.arrow").write_bytes(files[0].read_bytes()[:40])
    return sorted(day.glob("*.arrow"))


def _channel_index(channels_dir: Path, files: list[Path], *, grouped: bool) -> dict[str, Any]:
    for stale in channels_dir.glob("_index*"):
        stale.unlink()
    index = ChannelIndex(channels_dir)
    index.open(scan=False)
    try:
        if grouped:
            index._ingest_segments(files)
        else:
            for f in files:
                index._ingest_segment(f)
        assert index._index_db is not None
        return {
            "rows": index._index_db.execute(
                "SELECT * FROM channel_index ORDER BY rowid"
            ).fetchall(),
            "registry": index._index_db.execute(
                "SELECT * FROM channel_registry ORDER BY ALL"
            ).fetchall(),
            "ledger": index._index_db.execute("SELECT * FROM _ingested ORDER BY ALL").fetchall(),
            "descriptors": index.descriptors(),
        }
    finally:
        index.close()


@pytest.mark.parametrize("group_fails", [False, True])
def test_grouped_segment_ingest_matches_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, group_fails: bool
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    single = _channel_index(channels_dir, files, grouped=False)
    if group_fails:

        def _fail(self: ChannelIndex, group: list[Any]) -> None:
            raise duckdb.Error("group insert failed")

        monkeypatch.setattr(ChannelIndex, "_ingest_group", _fail)
    assert _channel_index(channels_dir, files, grouped=True) == single
    assert len(single["ledger"]) == len(files) - 2  # the bad and the torn file only
    assert single["rows"]


def test_a_segment_that_cannot_be_converted_fails_alone(tmp_path: Path) -> None:
    files = _channel_files(tmp_path)
    bad = files[0].with_name("broken_00000000.arrow")
    schema = pa.schema(
        [("value", pa.float64())], metadata={b"testerkit.channel_descriptor": b"{not json"}
    )
    schema = schema.with_metadata({**schema.metadata, b"schema_version": b"0.2"})
    with pa.OSFile(str(bad), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(pa.table({"value": [1.0]}, schema=schema))
    channels_dir = tmp_path / "channels"
    good = _channel_index(channels_dir, files, grouped=True)
    with pytest.warns(UserWarning, match="Ingest skipped"):
        assert _channel_index(channels_dir, [bad, *files], grouped=True) == good
