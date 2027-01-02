"""The events index keeps the same derived state with one statement for a batch as it did
row by row (#357). The same files go through both; any difference in what the index holds is
a failure.

The ``_old_*`` functions are the row-by-row ones that the statements replaced, kept as the
thing to agree with.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.ipc as ipc
import pytest

from testerkit.data import _duckdb_daemon as daemon
from testerkit.data.event_log import _IPC_SCHEMA, EVENT_LOG_SCHEMA_VERSION
from testerkit.data.events import EVENT_CATALOG_VERSION, EVENT_CATALOG_VERSION_KEY

_START = datetime(2026, 7, 2, 12, tzinfo=UTC)
_SCHEMA = _IPC_SCHEMA.with_metadata(
    {
        EVENT_CATALOG_VERSION_KEY: EVENT_CATALOG_VERSION.encode(),
        b"schema_version": EVENT_LOG_SCHEMA_VERSION.encode(),
    }
)


def _old_maintain_open_runs(
    cur: duckdb.DuckDBPyConnection, started: list[str], marked: list[str]
) -> None:
    """Keep ``unmaterialized_runs`` for the runs one batch started or marked. A run is open
    until a mark closes it, and an ``unsaved`` mark opens it again (a run saved as aborted
    whose real end could not be written)."""
    ids = sorted({*started, *marked})
    if not ids:
        return
    ph = ",".join("?" * len(ids))
    latest = dict(
        cur.execute(daemon._LATEST_MARKS.format(where=f" AND run_id IN ({ph})"), ids).fetchall()
    )
    new, seen = set(started), set(marked)
    opened = [
        [r]
        for r in ids
        if (r in new and latest.get(r, daemon.UNSAVED) in daemon.KEEPS_RUN_OPEN)
        or (r in seen and latest.get(r) == daemon.UNSAVED)
    ]
    daemon._many(cur, "INSERT INTO unmaterialized_runs VALUES (?) ON CONFLICT DO NOTHING", opened)
    closed = [[r] for r in ids if r in latest and latest[r] not in daemon.KEEPS_RUN_OPEN]
    daemon._many(cur, "DELETE FROM unmaterialized_runs WHERE run_id = ?", closed)


def _old_maintain_derived_state(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Fold one inserted batch into ``open_sessions`` / ``sealed_sessions`` /
    ``unmaterialized_runs`` / ``open_prompts``. Cost follows the batch, never the history."""
    if table.num_rows == 0:
        return
    ets = table.column("event_type")

    def _ids(event_type: str, col: str) -> list[str]:
        sel = table.filter(pc.equal(ets, event_type)).column(col)  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return [s for s in pc.unique(sel).to_pylist() if s]  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these

    ends = daemon._ends_in(table)
    ended = list(ends)
    daemon._many(
        cur,
        "INSERT INTO sealed_sessions VALUES (?, ?, ?, ?) ON CONFLICT (session_id) DO UPDATE "
        "SET ended_us=excluded.ended_us, writer_key=excluded.writer_key, "
        "event_offset=excluded.event_offset WHERE excluded.ended_us IS NOT NULL AND "
        "(sealed_sessions.ended_us IS NULL OR "
        "(excluded.ended_us, excluded.writer_key, excluded.event_offset) < "
        "(sealed_sessions.ended_us, sealed_sessions.writer_key, sealed_sessions.event_offset))",
        [[sid, *(end or (None, None, None))] for sid, end in ends.items()],
    )
    started = table.filter(pc.equal(ets, "session.started")).select(  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        ["session_id", "occurred_at", "json"]
    )
    if started.num_rows:
        sealed = daemon._members(
            cur,
            "SELECT session_id FROM sealed_sessions WHERE session_id IN ({ph})",
            [s for s in pc.unique(started.column("session_id")).to_pylist() if s],  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        )
        for sid, at, payload in zip(
            started.column("session_id").to_pylist(),
            started.column("occurred_at").to_pylist(),
            started.column("json").to_pylist(),
            strict=True,
        ):
            if not sid or sid in sealed:
                continue
            lease, grace, reason = daemon._will_of(payload)
            cur.execute(
                "INSERT INTO open_sessions VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id) DO UPDATE SET lease=excluded.lease, "
                "grace=excluded.grace, reason=excluded.reason",
                [sid, lease, grace, reason, at],
            )
    latest = table.group_by("session_id").aggregate([("occurred_at", "max")])
    daemon._many(
        cur,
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
    if ended:
        daemon._many(cur, "DELETE FROM open_sessions WHERE session_id = ?", [[s] for s in ended])

    _old_maintain_open_runs(cur, _ids("run.started", "run_id"), _ids("run.materialized", "run_id"))

    _old_maintain_open_prompts(cur, table)


def _old_maintain_open_prompts(cur: duckdb.DuckDBPyConnection, table: pa.Table) -> None:
    """Fold one batch into ``open_prompts``: add each ``prompt.opened`` that is not already
    answered or ended (judged against the whole log, so an out-of-order arrival is still
    right), then drop the prompts this batch answers or whose run / session it ends."""
    ets = table.column("event_type")

    def _rows(event_type: str, *cols: str) -> list[tuple[Any, ...]]:
        sel = table.filter(pc.equal(ets, event_type)).select(list(cols))  # type: ignore[attr-defined]  # pyarrow.compute stubs omit these
        return list(zip(*(sel.column(c).to_pylist() for c in cols), strict=True))

    opened = _rows("prompt.opened", "id", "prompt_id", "session_id", "run_id")
    if opened:
        prompt_ids = [d for _, d, _, _ in opened if d]
        run_ids = [r for _, _, _, r in opened if r]
        session_ids = [s for _, _, s, _ in opened if s]
        answered = daemon._members(
            cur,
            "SELECT prompt_id FROM events WHERE event_type = 'prompt.answered' "
            "AND prompt_id IN ({ph})",
            prompt_ids,
        )
        run_ended = daemon._members(
            cur,
            "SELECT run_id FROM events WHERE event_type = 'run.ended' AND run_id IN ({ph})",
            run_ids,
        )
        session_ended = daemon._members(
            cur,
            "SELECT session_id FROM events WHERE event_type = 'session.ended' "
            "AND session_id IN ({ph})",
            session_ids,
        )
        daemon._many(
            cur,
            "INSERT INTO open_prompts VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
            [
                [i, d, s, r]
                for i, d, s, r in opened
                if d not in answered and r not in run_ended and s not in session_ended
            ],
        )
    daemon._many(
        cur,
        "DELETE FROM open_prompts WHERE prompt_id = ?",
        [[d] for (d,) in _rows("prompt.answered", "prompt_id") if d],
    )
    daemon._many(
        cur,
        "DELETE FROM open_prompts WHERE run_id = ?",
        [[r] for (r,) in _rows("run.ended", "run_id") if r],
    )
    daemon._many(
        cur,
        "DELETE FROM open_prompts WHERE session_id = ?",
        [[x] for (x,) in _rows("session.ended", "session_id") if x],
    )


def _old_delete_rows(cur: duckdb.DuckDBPyConnection, rows: list[tuple[str, str, str, Any]]) -> None:
    """Remove the rows ``(id, session_id, event_type, run_id)`` from the index and from the
    derived state. Only the index changes: the event files keep them."""
    for i in range(0, len(rows), daemon._LOOKUP_CHUNK):
        chunk = [r[0] for r in rows[i : i + daemon._LOOKUP_CHUNK]]
        marks = ",".join("?" * len(chunk))
        cur.execute(f"DELETE FROM events WHERE id IN ({marks})", chunk)
        cur.execute(f"DELETE FROM open_prompts WHERE id IN ({marks})", chunk)
    # A run whose start was removed waits for no file.
    daemon._many(
        cur,
        "DELETE FROM unmaterialized_runs WHERE run_id = ? AND run_id NOT IN "
        "(SELECT run_id FROM events WHERE event_type = 'run.started' AND run_id IS NOT NULL)",
        [[r[3]] for r in rows if r[2] == "run.started"],
    )


def _event(
    event_type: str,
    second: int,
    session: str,
    *,
    run: str | None = None,
    prompt: str | None = None,
    event_id: str | None = None,
    writer: str = "w",
    **payload: Any,
) -> dict[str, Any]:
    row: dict[str, Any] = dict.fromkeys(_SCHEMA.names)
    row.update(
        id=event_id or str(uuid4()),
        event_type=event_type,
        occurred_at=_START + timedelta(seconds=second),
        received_at=_START + timedelta(seconds=second),
        session_id=session,
        run_id=run,
        writer_key=writer,
        event_offset=second,
        json=json.dumps(payload),
        prompt_id=prompt,
    )
    return row


def _files_of_events() -> list[list[dict[str, Any]]]:
    opened, twice = str(uuid4()), str(uuid4())
    first = [
        # still open at the end: two rows with one key in one batch
        _event("session.started", 4, "stays", idle_lease_seconds=1000, abandon_reason="one"),
        _event("session.started", 5, "stays", idle_lease_seconds=2000, abandon_reason="two"),
        _event("prompt.opened", 6, "stays", prompt="p7", event_id=twice),
        _event("prompt.opened", 7, "stays", prompt="p8", event_id=twice),
        # one session started twice in one batch: the last will wins, the first dates it
        _event("session.started", 50, "a", idle_lease_seconds=1000, abandon_reason="one"),
        _event("session.started", 3, "a", idle_lease_seconds=2000, abandon_reason="two"),
        _event("session.started", 1, "b"),
        _event("session.started", 1, "gone"),
        _event("session.ended", 2, "gone"),
        _event("session.started", 1, "reaped"),
        _event("session.ended", 40, "reaped", derived=True),
        _event("run.started", 6, "a", run="r1"),
        _event("run.started", 6, "a", run="r1"),
        _event("run.started", 7, "b", run="r2"),
        _event("run.materialized", 8, "b", run="r2", materializer="live"),
        _event("run.started", 7, "b", run="r4"),
        _event("run.materialized", 8, "b", run="r4", materializer="unsaved"),
        # one prompt opened twice under one event id: the first row stays
        _event("prompt.opened", 9, "a", run="r1", prompt="p1", event_id=opened),
        _event("prompt.opened", 10, "b", run="r2", prompt="p2", event_id=opened),
        _event("prompt.opened", 11, "b", run="r2", prompt="p3"),
        _event("prompt.opened", 11, "a", run="r1", prompt="p4"),
        _event("prompt.answered", 12, "a", run="r1", prompt="p4"),
        _event("prompt.opened", 13, "a", run="r1", prompt="p5"),
        # indexed before the end of their session, which makes them late (file two)
        _event("session.started", 1, "late"),
        _event("run.started", 70, "late", run="r9"),
        _event("prompt.opened", 71, "late", run="r9", prompt="p9"),
    ]
    second = [
        _event("session.started", 20, "a", idle_lease_seconds=3000, abandon_reason="three"),
        _event("session.started", 21, "gone"),
        _event("run.ended", 22, "b", run="r2"),
        _event("run.materialized", 23, "a", run="r1", materializer="live"),
        _event("run.started", 24, "a", run="r2"),
        _event("run.started", 25, "a", run="r3"),
        _event("session.ended", 26, "b"),
        _event("session.ended", 30, "late"),
        # still open at the end, with a prompt that waits
        _event("session.started", 60, "open"),
        _event("prompt.opened", 61, "open", prompt="p6"),
        _event("measurement.recorded", 65, "open"),
    ]
    third = [
        # an earlier real end replaces a later one, and one replaces the reaper's none
        _event("session.ended", 25, "b", writer="v"),
        _event("session.ended", 45, "reaped"),
        _event("session.ended", 90, "a"),
    ]
    return [first, second, third]


def _write(folder: Path) -> list[tuple[Path, Any]]:
    day = folder / "events" / "2026-07-02"
    day.mkdir(parents=True)
    paths = []
    for n, rows in enumerate(_files_of_events()):
        paths.append(day / f"{n}.arrow")
        with pa.OSFile(str(paths[-1]), "wb") as sink, ipc.new_stream(sink, _SCHEMA) as stream:
            stream.write_table(pa.Table.from_pylist(rows, schema=_SCHEMA))
    damaged = day / "1a.arrow"
    damaged.write_bytes(b"not an arrow file")
    paths.insert(1, damaged)
    return [(p, p.stat()) for p in paths]


_TABLES = {
    "events": "id, event_type, session_id, run_id",
    "open_sessions": "*",
    "sealed_sessions": "*",
    "unmaterialized_runs": "*",
    "open_prompts": "*",
    "_ingested": "path, row_count, status",
}


def _index_of(
    files: list[tuple[Path, Any]], *, one_group: bool
) -> dict[str, list[tuple[Any, ...]]]:
    conn = duckdb.connect()
    try:
        daemon._ensure_schema(conn)
        groups = [files] if one_group else [[f] for f in files]
        for group in groups:
            daemon._ingest_new_files(conn, group, threading.Lock())
        return {
            name: conn.execute(f"SELECT {cols} FROM {name} ORDER BY ALL").fetchall()
            for name, cols in _TABLES.items()
        }
    finally:
        conn.close()


@pytest.mark.filterwarnings("ignore:Skipping unreadable IPC file")
@pytest.mark.parametrize("one_group", [False, True])
def test_one_statement_for_a_batch_keeps_what_row_by_row_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, one_group: bool
) -> None:
    files = _write(tmp_path)
    new = _index_of(files, one_group=one_group)
    monkeypatch.setattr(daemon, "_maintain_derived_state", _old_maintain_derived_state)
    monkeypatch.setattr(daemon, "_delete_rows", _old_delete_rows)
    assert new == _index_of(files, one_group=one_group)
    assert all(new.values()), new  # every table is exercised
    assert ("quarantined",) in {(row[2],) for row in new["_ingested"]}
