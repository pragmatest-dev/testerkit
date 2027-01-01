"""``testerkit data prune`` keeps the events index in step with the files it removes.

Every test works on a DuckDB index FILE under ``tmp_path`` (no daemon process is
spawned); the in-process Flight server is one server thread on that file, the same
object the daemon runs.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import duckdb
import psutil
import pyarrow as pa
import pytest
from pyarrow import flight

from testerkit.data import _events_prune, retention
from testerkit.data._daemon_lifecycle import read_maintenance
from testerkit.data._duckdb_daemon import _open_index, _projection_fingerprint
from testerkit.data._duckdb_flight_server import DuckDBFlightServer
from testerkit.data._events_prune import (
    PRUNE_ACTION,
    compact_index,
    delete_sessions,
    event_file_order,
    prune_events_index,
    run_prune_action,
    session_id_of,
)
from testerkit.data._index_epoch import index_file_name

KEPT = str(uuid.uuid4())
GONE = str(uuid.uuid4())
SPAN = str(uuid.uuid4())  # one file in a pruned date dir, one in a kept one


def _put(conn: duckdb.DuckDBPyConnection, session: str, n: int, *, ended: bool = True) -> None:
    run = str(uuid.uuid4())
    conn.execute(
        "INSERT INTO events (id, event_type, event_number, occurred_at, session_id, run_id, json) "
        "SELECT ?||i, 'measurement.recorded', nextval('event_seq'), now(), ?, ?, repeat('x', 400) "
        "FROM range(?) t(i)",
        [session[:8], session, run, n],
    )
    conn.execute(
        "INSERT INTO events (id, event_type, event_number, occurred_at, session_id, run_id, "
        "prompt_id, json) VALUES (?, 'prompt.opened', nextval('event_seq'), now(), ?, ?, ?, '{}')",
        [f"dlg-{session}", session, run, f"d-{session}"],
    )
    conn.execute("INSERT INTO unmaterialized_runs VALUES (?)", [run])
    conn.execute(
        "INSERT INTO open_prompts VALUES (?, ?, ?, ?)",
        [f"dlg-{session}", f"d-{session}", session, run],
    )
    if ended:
        conn.execute("INSERT INTO sealed_sessions (session_id) VALUES (?)", [session])
    else:
        conn.execute("INSERT INTO open_sessions VALUES (?, 60, 60, 'x', now())", [session])


def _events_file(events_dir: Path, day: date, session: str, pid: int = 1) -> Path:
    path = events_dir / day.isoformat() / f"{session}-{pid}.arrow"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def _unforwarded_file(events_dir: Path, day: date, session: str) -> Path:
    """A real segment holding one event the forwarder has not sent (no cursor file)."""
    from testerkit.replication import EVENT_WAL_SCHEMA

    data: dict[str, list] = {name: [None] for name in EVENT_WAL_SCHEMA.names}
    data.update(id=["e1"], event_type=["x"], session_id=[session], writer_key=["w"])
    data.update(event_offset=[0], json=["{}"])
    path = events_dir / day.isoformat() / f"{session}-1.arrow"
    path.parent.mkdir(parents=True, exist_ok=True)
    with pa.OSFile(str(path), "wb") as sink, pa.ipc.new_stream(sink, EVENT_WAL_SCHEMA) as w:
        w.write_table(pa.table(data, schema=EVENT_WAL_SCHEMA))
    return path


def _ledger(conn: duckdb.DuckDBPyConnection, path: Path) -> None:
    conn.execute("INSERT INTO _ingested (path, mtime, size) VALUES (?, 0, 0)", [str(path)])


def _count(conn: duckdb.DuckDBPyConnection, sql: str, *args: object) -> int:
    row = conn.execute(sql, list(args)).fetchone()
    assert row is not None
    return int(row[0])


@pytest.fixture()
def index(tmp_path: Path) -> Iterator[tuple[duckdb.DuckDBPyConnection, Path]]:
    path = tmp_path / index_file_name(_projection_fingerprint())
    conn, _ = _open_index(path)
    yield conn, path
    try:
        conn.close()
    except duckdb.Error:
        pass


@pytest.fixture()
def served(index) -> Iterator[tuple[str, duckdb.DuckDBPyConnection, DuckDBFlightServer]]:
    conn, _ = index
    srv = DuckDBFlightServer("grpc://127.0.0.1:0", parallel=True)
    srv.register("events", conn)
    sub_schema = conn.sql("SELECT * FROM events LIMIT 0").to_arrow_table().schema
    srv.register_subscribe_schema(
        "events",
        sub_schema,
        replay_sql="SELECT * FROM events WHERE event_number > {cursor} ORDER BY event_number",
    )
    srv.register_action(PRUNE_ACTION, lambda body: run_prune_action(conn.cursor(), body))
    threading.Thread(target=srv.serve, daemon=True).start()
    yield f"grpc://127.0.0.1:{srv.port}", conn, srv
    srv.shutdown()


def _query(location: str, sql: str) -> pa.Table:
    client = flight.connect(location)
    try:
        return client.do_get(flight.Ticket(f"events\0{sql}".encode())).read_all()
    finally:
        client.close()


def _replay_session_ids(srv: DuckDBFlightServer, conn: duckdb.DuckDBPyConnection) -> set[str]:
    """Session ids a ``__SUBSCRIBE__`` replay from cursor 0 would stream: the server's
    registered replay query, run on the index."""
    sql = srv._subscribe_replay["events"].format(cursor=0)
    return {r[0] for r in conn.execute(f"SELECT DISTINCT session_id FROM ({sql})").fetchall()}


def test_session_id_parsed_from_file_names() -> None:
    assert session_id_of(Path(f"2026-01-01/{KEPT}-4242.arrow")) == KEPT
    assert session_id_of(Path(f"2026-01-01/{KEPT}-4242_0003.arrow")) == KEPT
    assert session_id_of(Path("2026-01-01/seg-w1.arrow")) is None
    # Named by writer; a writer whose 8 characters are all digits is no different (Y362).
    assert session_id_of(Path(f"2026-01-01/{KEPT}-9c1b7e22_0.arrow")) == KEPT
    assert session_id_of(Path(f"2026-01-01/{KEPT}-12345678_0.arrow")) == KEPT


@pytest.mark.parametrize("writer", ["9c1b7e22", "12345678"])
def test_a_writers_files_are_ordered_by_number(writer: str) -> None:
    files = [Path(f"2026-01-01/{KEPT}-{writer}_{n}.arrow") for n in (10, 2, 0)]
    assert [f.stem.rpartition("_")[2] for f in sorted(files, key=event_file_order)] == [
        "0",
        "2",
        "10",
    ]


def test_delete_sessions_removes_rows_and_derived_state(index) -> None:
    conn, _ = index
    _put(conn, KEPT, 5)
    _put(conn, GONE, 5, ended=False)
    gone_file = Path(f"/x/{GONE}-1.arrow")
    _ledger(conn, gone_file)
    _ledger(conn, Path(f"/x/{KEPT}-1.arrow"))

    removed = delete_sessions(conn, {GONE}, [str(gone_file)])

    assert removed == 6
    assert _count(conn, "SELECT count(*) FROM events WHERE session_id = ?", GONE) == 0
    assert _count(conn, "SELECT count(*) FROM events WHERE session_id = ?", KEPT) == 6
    assert _count(conn, "SELECT count(*) FROM open_sessions") == 0
    assert _count(conn, "SELECT count(*) FROM sealed_sessions") == 1
    assert _count(conn, "SELECT count(*) FROM unmaterialized_runs") == 1
    assert _count(conn, "SELECT count(*) FROM open_prompts") == 1  # the kept session's only
    assert _count(conn, "SELECT count(*) FROM _ingested") == 1


def test_pruned_sessions_vanish_from_every_reader(served) -> None:
    location, conn, srv = served
    _put(conn, KEPT, 5)
    _put(conn, GONE, 5, ended=False)  # open: its prompt counts as open until deleted
    open_prompts = (
        "SELECT count(*) AS n FROM events o WHERE o.event_type = 'prompt.opened' "
        "AND NOT EXISTS (SELECT 1 FROM events s WHERE s.event_type = 'session.ended' "
        "AND s.session_id = o.session_id) AND o.session_id = '{}'"
    )
    assert _query(location, open_prompts.format(GONE)).column("n")[0].as_py() == 1
    assert GONE in _replay_session_ids(srv, conn)

    client = flight.connect(location)
    body = json.dumps({"session_ids": [GONE], "paths": []}).encode()
    result = list(client.do_action(flight.Action(PRUNE_ACTION, pa.py_buffer(body))))
    assert json.loads(result[0].body.to_pybytes()) == {"events_removed": 6, "sessions": 1}
    client.close()

    by_session = _query(location, f"SELECT * FROM events WHERE session_id = '{GONE}'")
    assert by_session.num_rows == 0
    sessions = _query(location, "SELECT DISTINCT session_id FROM events").column("session_id")
    assert sessions.to_pylist() == [KEPT]
    assert _query(location, open_prompts.format(GONE)).column("n")[0].as_py() == 0
    replayed = _replay_session_ids(srv, conn)
    assert GONE not in replayed
    assert KEPT in replayed


def test_unknown_action_is_refused(served) -> None:
    location, _, _ = served
    client = flight.connect(location)
    with pytest.raises(flight.FlightError, match="Unknown action"):
        list(client.do_action(flight.Action("nope", pa.py_buffer(b""))))
    client.close()


def test_compact_shrinks_the_file_and_keeps_everything_else(index) -> None:
    conn, path = index
    _put(conn, KEPT, 50)
    _put(conn, GONE, 20000)
    conn.execute("CHECKPOINT")
    big = os.path.getsize(path)
    delete_sessions(conn, {GONE}, [])
    conn.execute("CHECKPOINT")
    deleted = os.path.getsize(path)
    assert deleted > big * 0.8  # a DELETE alone does not give the space back
    top = _count(conn, "SELECT max(event_number) FROM events")
    meta_before = conn.execute("SELECT * FROM _index_meta ORDER BY 1").fetchall()
    conn.close()

    compact_index(path)

    assert os.path.getsize(path) < deleted * 0.8
    assert not Path(f"{path}.compact").exists()
    reopened, fresh = _open_index(path)  # a complete index: it opens as is, no rebuild
    try:
        assert fresh is False
        assert _count(reopened, "SELECT count(*) FROM events") == 51
        assert reopened.execute("SELECT * FROM _index_meta ORDER BY 1").fetchall() == meta_before
        # event numbers keep rising, so a subscriber's cursor stays valid
        assert _count(reopened, "SELECT nextval('event_seq')") > top
        # the rebuilt file keeps the compressed payload column (Y218 170)
        compressions = {
            r[0]
            for r in reopened.execute(
                "SELECT compression FROM pragma_storage_info('events') "
                "WHERE column_name = 'json' AND segment_type = 'VARCHAR'"
            ).fetchall()
        }
        assert "ZSTD" in compressions
    finally:
        reopened.close()


def test_prune_events_index_end_to_end_without_daemon(index, tmp_path: Path) -> None:
    conn, path = index
    events_dir = tmp_path
    old, recent = date.today() - timedelta(days=90), date.today() - timedelta(days=2)
    gone_file = _events_file(events_dir, old, GONE)
    span_old = _events_file(events_dir, old, SPAN)
    _events_file(events_dir, recent, SPAN, pid=2)  # SPAN still has a file at rest
    kept_file = _events_file(events_dir, recent, KEPT)
    _put(conn, GONE, 60000)
    _put(conn, SPAN, 5)
    _put(conn, KEPT, 5)
    for f in (gone_file, span_old, kept_file):
        _ledger(conn, f)
    conn.execute("CHECKPOINT")
    before = os.path.getsize(path)
    conn.close()
    gone_file.unlink()  # what prune_date_dirs did before asking the index to follow
    span_old.unlink()

    prune_events_index(events_dir, [gone_file, span_old])

    after = duckdb.connect(str(path), read_only=True)
    try:
        ids = {r[0] for r in after.execute("SELECT DISTINCT session_id FROM events").fetchall()}
        assert ids == {SPAN, KEPT}
        assert _count(after, "SELECT count(*) FROM sealed_sessions WHERE session_id = ?", GONE) == 0
        ledger = {r[0] for r in after.execute("SELECT path FROM _ingested").fetchall()}
        assert str(gone_file.resolve()) not in ledger
        assert str(kept_file.resolve()) in ledger
    finally:
        after.close()
    assert os.path.getsize(path) < before * 0.8


def test_nothing_to_drop_leaves_the_index_alone(index, tmp_path: Path) -> None:
    conn, path = index
    _put(conn, SPAN, 5)
    conn.close()
    _events_file(tmp_path, date.today(), SPAN)  # still at rest
    stamp = path.stat().st_mtime_ns

    prune_events_index(tmp_path, [tmp_path / "2020-01-01" / f"{SPAN}-1.arrow"])

    assert path.stat().st_mtime_ns == stamp


def test_ask_daemon_deletes_through_the_action(
    served, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    location, conn, _ = served
    _put(conn, GONE, 3)
    state = {"pid": os.getpid(), "location": location}
    mgr = _events_prune.DuckDBDaemonManager(tmp_path)
    (tmp_path / mgr._state_name).write_text(json.dumps(state))
    command = ["testerkit.data._duckdb_daemon", str(tmp_path)]
    monkeypatch.setattr(psutil.Process, "cmdline", lambda self: command)

    _events_prune._ask_daemon_to_delete(mgr, {GONE}, [])

    assert _count(conn, "SELECT count(*) FROM events WHERE session_id = ?", GONE) == 0


class TestPruneAllUsesTheSamePinnedSet:
    def test_a_failed_deletion_still_reports_what_was_removed(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[list[Path]] = []
        monkeypatch.setattr(retention, "prune_events_index", lambda d, files: calls.append(files))
        monkeypatch.setattr(retention, "_why_events_kept", lambda *_: None)
        events = project_dir / "events"
        first = _events_file(events, date.today() - timedelta(days=91), GONE)
        second = _events_file(events, date.today() - timedelta(days=90), SPAN)
        real_rmtree = retention.shutil.rmtree

        def flaky(path: Path) -> None:
            if Path(path).name == second.parent.name:
                raise PermissionError("file in use")
            real_rmtree(path)

        monkeypatch.setattr(retention.shutil, "rmtree", flaky)

        with pytest.raises(PermissionError, match="file in use"):
            retention.prune_all(project_dir, "30d", data_types=("events",))

        assert not first.exists() and second.exists()
        assert len(calls) == 1 and first in calls[0]

    @pytest.fixture()
    def project_dir(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
        (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
        monkeypatch.chdir(tmp_path)
        return tmp_path / "data"

    def test_unforwarded_dir_is_pinned_and_never_reaches_the_index(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[list[Path]] = []
        monkeypatch.setattr(retention, "prune_events_index", lambda d, files: calls.append(files))
        events = project_dir / "events"
        old = date.today() - timedelta(days=90)
        pinned = _unforwarded_file(events, old, GONE)  # no forwarder cursor: pinned

        retention.prune_all(project_dir, "30d", data_types=("events",))

        assert pinned.exists()
        assert calls == [[]]  # nothing removed, but the index is still reconciled

    def test_pruned_files_are_handed_to_the_index_and_dry_run_is_not(
        self, project_dir: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[list[Path]] = []
        monkeypatch.setattr(retention, "prune_events_index", lambda d, files: calls.append(files))
        monkeypatch.setattr(retention, "_why_events_kept", lambda *_: None)
        events = project_dir / "events"
        old = date.today() - timedelta(days=90)
        gone = _events_file(events, old, GONE)

        retention.prune_all(project_dir, "30d", data_types=("events",), dry_run=True)
        assert calls == []
        retention.prune_all(project_dir, "30d", data_types=("events",))

        assert calls == [[gone]]
        assert not gone.exists()


def test_a_prune_drops_rows_for_files_an_earlier_killed_prune_removed(
    index, tmp_path: Path
) -> None:
    conn, path = index
    old, recent = date.today() - timedelta(days=90), date.today() - timedelta(days=2)
    gone_file = tmp_path / old.isoformat() / f"{GONE}-1.arrow"  # deleted, index never told
    span_gone = tmp_path / old.isoformat() / f"{SPAN}-1.arrow"
    span_kept = _events_file(tmp_path, recent, SPAN, pid=2)
    replicated = tmp_path / "_replicated" / f"{KEPT}-1.arrow"
    replicated.parent.mkdir()
    replicated.write_bytes(b"")
    for f in (gone_file, span_gone, span_kept, replicated):
        _ledger(conn, f)
    for sid in (GONE, SPAN, KEPT):
        _put(conn, sid, 3)
    conn.close()

    prune_events_index(tmp_path, [])  # this prune removed nothing itself

    after = duckdb.connect(str(path), read_only=True)
    try:
        ids = {r[0] for r in after.execute("SELECT DISTINCT session_id FROM events").fetchall()}
        assert ids == {SPAN, KEPT}  # a session with any file at rest, _replicated too, stays
        ledger = {r[0] for r in after.execute("SELECT path FROM _ingested").fetchall()}
        assert str(gone_file) not in ledger and str(span_kept) in ledger
    finally:
        after.close()
    assert span_kept.exists() and replicated.exists()  # only index rows are ever removed


def test_a_missing_store_folder_drops_nothing(index, tmp_path: Path) -> None:
    conn, _ = index
    _put(conn, GONE, 3)
    _ledger(conn, tmp_path / "2020-01-01" / f"{GONE}-1.arrow")
    assert _events_prune.stale_sessions(conn, tmp_path / "not-there") == (set(), [])
    assert _events_prune.stale_sessions(conn, tmp_path)[0] == {GONE}  # present folder: dropped


def test_the_daemon_action_also_drops_rows_for_files_gone_from_the_folder(
    index, tmp_path: Path
) -> None:
    conn, _ = index
    _put(conn, GONE, 3)
    _ledger(conn, tmp_path / "2020-01-01" / f"{GONE}-1.arrow")
    body = json.dumps({"session_ids": [], "paths": [], "events_dir": str(tmp_path)}).encode()
    reply = json.loads(run_prune_action(conn, body))
    assert reply["sessions"] == 1
    assert _count(conn, "SELECT count(*) FROM events WHERE session_id = ?", GONE) == 0


def test_the_rebuild_leaves_a_marker_clients_can_wait_on(index, tmp_path: Path) -> None:
    conn, path = index
    _put(conn, GONE, 3)
    _ledger(conn, tmp_path / "2020-01-01" / f"{GONE}-1.arrow")
    conn.close()
    seen: list[dict | None] = []
    real = _events_prune.compact_index

    def spy(p: Path) -> None:
        seen.append(read_maintenance(tmp_path))
        real(p)

    _events_prune.compact_index = spy
    try:
        prune_events_index(tmp_path, [])
    finally:
        _events_prune.compact_index = real
    assert seen and seen[0] is not None and seen[0]["pid"] == os.getpid()
    assert read_maintenance(tmp_path) is None  # removed afterwards


def test_compact_works_in_a_folder_with_an_apostrophe(tmp_path: Path) -> None:
    folder = tmp_path / "O'Brien"
    folder.mkdir()
    path = folder / index_file_name(_projection_fingerprint())
    conn, _ = _open_index(path)
    _put(conn, KEPT, 5)
    conn.close()

    compact_index(path)

    reopened, fresh = _open_index(path)
    try:
        assert fresh is False
        assert _count(reopened, "SELECT count(*) FROM events") == 6
    finally:
        reopened.close()
