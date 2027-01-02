"""``testerkit data prune`` on runs (decision 179).

Runs are written by the real writer into both run folders. A bench that never uploads prunes by
age; a bench that uploads deletes only a run it can show reached the server.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable, Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from functools import partial
from pathlib import Path
from uuid import uuid4

import duckdb
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

from testerkit.cli import data_cmd, forward_cmd, main
from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _index_epoch, retention
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._run_refusals import REASON_WORDS, RefusalReason
from testerkit.data._runs_prune import prune_runs_index, stale_run_paths
from testerkit.data.backends.parquet import RunFileUnreadable, extract_refs
from testerkit.data.event_log import EventLog, event_file_may_be_written
from testerkit.data.events import SessionEnded, SessionStarted
from testerkit.data.retention import (
    KEPT_DAMAGED,
    KEPT_SET_ASIDE,
    KEPT_WAITING,
    PruneNotes,
    prune_all,
    request_full_forward_check,
)
from tests.test_data.real_run import write_run

_OLD_DAYS = 60


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project whose data dir is ``<tmp>/data`` (so prune sees it as project-owned)."""
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data"


def _old() -> datetime:
    return datetime.now(UTC) - timedelta(days=_OLD_DAYS)


def _daemon_run(data: Path, started: datetime | None = None) -> Path:
    """A run of pytest as 0.7 saved it: ``<data>/runs/runs/<date>``."""
    return write_run(data / "runs", {}, started=started or _old())


def _client_run(data: Path, started: datetime | None = None) -> Path:
    """A run where new runs are saved: ``<data>/runs/<date>``."""
    return write_run(data, {}, started=started or _old())


def _run_id(path: Path) -> str:
    return str(pq.read_table(path, columns=["run_id"]).column("run_id")[0])


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _uploader_sent(data: Path, *runs: Path) -> None:
    """The uploader's sent list, as it writes it."""
    cursor = {"sent_runs": [[_run_id(r), _hash(r)] for r in runs], "run_dates": {}}
    (data / "runs").mkdir(parents=True, exist_ok=True)
    (data / "runs" / "_forward_cursor.json").write_text(json.dumps(cursor))


def _watermark(data: Path, day: date) -> None:
    (data / "events").mkdir(parents=True, exist_ok=True)
    (data / "events" / "_forward_watermarks.json").write_text(json.dumps({"runs": day.isoformat()}))


def _set_aside(data: Path, run: Path) -> None:
    record = {"ts": "2026-01-01T00:00:00Z", "run_id": _run_id(run), "disposition": "conflict"}
    (data / "runs").mkdir(parents=True, exist_ok=True)
    (data / "runs" / "_forward_conflicts.jsonl").write_text(json.dumps(record) + "\n")


def _full_check(data: Path) -> None:
    request_full_forward_check(data)


def _prune(data: Path) -> tuple[dict[str, list[Path]], PruneNotes]:
    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("runs",), notes=notes)
    return result, notes


def test_a_bench_that_never_uploads_prunes_both_run_folders_by_age(data: Path) -> None:
    old_daemon, old_client = _daemon_run(data), _client_run(data)
    new_daemon = _daemon_run(data, datetime.now(UTC))
    result, notes = _prune(data)
    assert sorted(result["runs"]) == sorted([old_daemon, old_client])
    assert not old_daemon.exists() and not old_client.exists()
    assert new_daemon.exists()
    assert notes.kept_runs == {}


def test_removed_runs_leave_the_runs_index(data: Path) -> None:
    gone, other = _daemon_run(data), _client_run(data, datetime.now(UTC))
    runs_dir = (data / "runs").resolve()
    index_path = runs_dir / _index_epoch.index_file_name(daemon._projection_fingerprint())
    conn, _fresh = daemon._open_index(index_path)
    daemon._create_inflight_tables(conn)
    daemon._create_views(conn)
    daemon._ingest_parquet_files(conn, runs_dir, threading.Lock(), None)
    assert conn.execute("SELECT count(*) FROM runs_materialized").fetchone() == (2,)
    conn.close()

    prune_all(data, "30d", data_types=("runs",))

    assert not gone.exists() and other.exists()
    check = duckdb.connect(str(index_path), read_only=True)
    try:
        assert check.execute("SELECT count(*) FROM runs_materialized").fetchone() == (1,)
        assert check.execute("SELECT count(*) FROM _ingested").fetchone() == (1,)
    finally:
        check.close()


def test_uploading_bench_keeps_a_run_waiting_to_upload(data: Path) -> None:
    waiting = _daemon_run(data)
    _uploader_sent(data)
    result, notes = _prune(data)
    assert result["runs"] == [] and waiting.exists()
    assert notes.kept_runs == {KEPT_WAITING: [waiting]}


def test_uploading_bench_deletes_a_run_in_the_sent_list_with_the_same_hash(data: Path) -> None:
    sent, waiting = _daemon_run(data), _daemon_run(data)
    _uploader_sent(data, sent)
    result, notes = _prune(data)
    assert result["runs"] == [sent]
    assert waiting.exists()
    assert notes.kept_runs == {KEPT_WAITING: [waiting]}


def test_a_sent_run_rewritten_since_is_waiting_again(data: Path) -> None:
    run = _daemon_run(data)
    _uploader_sent(data, run)
    table = pq.read_table(run)
    changed = {**table.schema.metadata, b"changed": b"yes"}
    pq.write_table(table.replace_schema_metadata(changed), run)
    _result, notes = _prune(data)
    assert run.exists() and notes.kept_runs == {KEPT_WAITING: [run]}


def test_a_run_in_a_folder_the_uploader_has_passed_is_kept_unless_it_is_listed(
    data: Path,
) -> None:
    late = _daemon_run(data, datetime.now(UTC) - timedelta(days=50))
    _watermark(data, date.today() - timedelta(days=5))  # the uploader is far past the folder
    result, notes = _prune(data)
    assert result["runs"] == [] and late.exists()
    assert notes.kept_runs == {KEPT_WAITING: [late]}


def test_a_watermark_alone_marks_the_bench_as_uploading(data: Path) -> None:
    run = _daemon_run(data)
    _watermark(data, date.today() - timedelta(days=_OLD_DAYS))  # the run's folder is not finished
    _result, notes = _prune(data)
    assert run.exists() and notes.kept_runs == {KEPT_WAITING: [run]}


def test_a_run_the_server_set_aside_is_kept_even_though_the_sent_list_holds_it(
    data: Path,
) -> None:
    aside = _daemon_run(data)
    _uploader_sent(data, aside)
    _set_aside(data, aside)
    result, notes = _prune(data)
    assert result["runs"] == [] and aside.exists()
    assert notes.kept_runs == {KEPT_SET_ASIDE: [aside]}


def test_a_set_aside_run_is_kept_in_a_finished_folder_too(data: Path) -> None:
    aside = _daemon_run(data)
    _watermark(data, date.today())
    _set_aside(data, aside)
    _result, notes = _prune(data)
    assert aside.exists() and notes.kept_runs == {KEPT_SET_ASIDE: [aside]}


@pytest.mark.parametrize("saved", [_client_run, _daemon_run], ids=["new folder", "old folder"])
def test_uploading_bench_deletes_an_uploaded_client_run_and_keeps_a_waiting_one(
    data: Path, saved: Callable[[Path], Path]
) -> None:
    sent, waiting = saved(data), saved(data)  # written without events, as TesterKitClient does
    _uploader_sent(data, sent)
    _watermark(data, date.today())
    result, notes = _prune(data)
    assert result["runs"] == [sent] and waiting.exists()
    assert notes.kept_runs == {KEPT_WAITING: [waiting]}


def test_uploading_bench_keeps_a_damaged_run_file(data: Path) -> None:
    damaged = _daemon_run(data)
    damaged.write_bytes(b"not a parquet file")
    _uploader_sent(data)
    _watermark(data, date.today())
    result, notes = _prune(data)
    assert result["runs"] == [] and damaged.exists()
    assert notes.refused_runs == {RefusalReason.DAMAGED_FILE: [damaged]}


def test_extract_refs_reports_an_unreadable_run(data: Path) -> None:
    damaged = _daemon_run(data)
    damaged.write_bytes(b"not a parquet file")
    with pytest.raises(RunFileUnreadable) as err:
        extract_refs(damaged)
    assert err.value.path == damaged


def test_an_unreadable_run_file_stops_files_pruning_and_is_named(data: Path) -> None:
    old = (date.today() - timedelta(days=_OLD_DAYS)).isoformat()
    orphan = data / "files" / old / "sess" / "orphan.bin"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"x")
    damaged = _daemon_run(data, datetime.now(UTC))
    damaged.write_bytes(b"not a parquet file")

    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("files",), notes=notes)

    assert orphan.exists() and result["files"] == []
    assert notes.unreadable_runs == [damaged]


def test_files_pruning_without_a_damaged_run_still_deletes_unreferenced_files(
    data: Path,
) -> None:
    old = (date.today() - timedelta(days=_OLD_DAYS)).isoformat()
    orphan = data / "files" / old / "sess" / "orphan.bin"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"x")
    _daemon_run(data, datetime.now(UTC))
    result = prune_all(data, "30d", data_types=("files",))
    assert result["files"] == [orphan] and not orphan.exists()


def test_cli_prints_what_it_kept_and_names_unreadable_runs(data: Path) -> None:
    orphan = data / "files" / (date.today() - timedelta(days=_OLD_DAYS)).isoformat() / "s" / "o.bin"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"x")
    waiting = _daemon_run(data)
    client = _client_run(data)
    _uploader_sent(data)
    damaged = _daemon_run(data, datetime.now(UTC))
    damaged.write_bytes(b"not a parquet file")

    result = CliRunner().invoke(
        main,
        ["data", "prune", "--older-than", "30d", "--store", "runs", "--store", "files"]
        + ["--data-dir", str(data)],
    )

    assert result.exit_code == 0, result.output
    assert f"Kept 2 run(s) older than 30d: {KEPT_WAITING}." in result.output
    assert "Files and channels were not pruned: 1 run file(s) cannot be read" in result.output
    assert str(damaged) in result.output
    assert waiting.exists() and client.exists() and orphan.exists()


def test_cli_says_which_event_folders_it_kept_and_why(data: Path) -> None:
    """A date folder holding events not yet uploaded is kept; the command says so."""
    day = data / "events" / (date.today() - timedelta(days=_OLD_DAYS)).isoformat()
    day.mkdir(parents=True)
    table = pa.table({"id": ["e1"], "writer_key": ["w0"], "event_offset": [1]})
    with pa.OSFile(str(day / "w0.arrow"), "wb") as sink, pa.ipc.new_stream(sink, table.schema) as w:
        w.write_table(table)

    result = CliRunner().invoke(
        main,
        ["data", "prune", "--older-than", "30d", "--store", "events", "--dry-run"]
        + ["--data-dir", str(data)],
    )

    assert result.exit_code == 0, result.output
    assert "Nothing to prune." in result.output
    assert (
        "Kept 1 event folder(s) older than 30d: they hold events that `testerkit forward` "
        "has not sent." in result.output
    )
    assert day.exists()


def _event_file(data: Path, ids: list[str]) -> Path:
    """An event file in an old date folder: one writer, one batch for each event."""
    day = data / "events" / (date.today() - timedelta(days=_OLD_DAYS)).isoformat()
    day.mkdir(parents=True)
    batches = [
        pa.record_batch(
            {"writer_key": ["w0"], "event_offset": [n], "id": [i], "occurred_at": [_old()]}
        )
        for n, i in enumerate(ids)
    ]
    with pa.OSFile(str(day / "w0.arrow"), "wb") as sink:
        with pa.ipc.new_stream(sink, batches[0].schema) as writer:
            for batch in batches:
                writer.write_batch(batch)
    return day / "w0.arrow"


def _events_prune(data: Path, *flags: str) -> str:
    result = CliRunner().invoke(
        main,
        ["data", "prune", "--older-than", "30d", "--store", "events", *flags]
        + ["--data-dir", str(data)],
    )
    assert result.exit_code == 0, result.output
    return result.output


def _overwrite(path: Path, at: float, filler: bytes) -> None:
    body = path.read_bytes()
    start = int(len(body) * at)
    path.write_bytes(body[:start] + filler + body[start + len(filler) :])


@pytest.mark.parametrize(
    "damage",
    [
        lambda f: f.chmod(0),
        lambda f: _overwrite(f, 0, bytes(8)),
        lambda f: _overwrite(f, 0.5, b"\xff" * 64),
        lambda f: _overwrite(f, 0.5, bytes(64)),
        lambda f: f.write_bytes(f.read_bytes()[: f.stat().st_size // 2]),
    ],
    ids=["no-permission", "start-damaged", "middle-ff", "middle-zero", "cut-short"],
)
def test_an_event_file_that_cannot_be_read_to_its_end_keeps_its_folder(
    data: Path, damage: Callable[[Path], object]
) -> None:
    events = _event_file(data, [str(n) for n in range(20)])
    (data / "events" / "_forward_cursor.json").write_text(json.dumps({"w0": 19}))  # all sent
    damage(events)

    try:
        for flags in (["--dry-run"], []):
            output = _events_prune(data, *flags)
            assert "Nothing to prune." in output
            assert (
                "Kept 1 event folder(s) older than 30d: they hold a file that cannot be read "
                "to its end; waiting does not help." in output
            )
            assert events.exists()
    finally:
        events.chmod(0o644)


def test_a_rejected_event_keeps_its_folder_after_the_cursor_passes_it(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = _event_file(data, ["a", "b", "c"])
    monkeypatch.setattr(forward_cmd, "_post_ingest", lambda *a, **k: {"rejected_ids": ["b"]})
    cursor = data / "events" / "_forward_cursor.json"
    forward = partial(
        forward_cmd._forward_once,
        data / "events",
        cursor,
        "http://server.invalid",
        "token",
        timeout=1,
        flush_all=True,
    )
    forward()
    assert json.loads(cursor.read_text()) == {"w0": 2}  # past the rejected event
    cursor.write_text(json.dumps({"w0": 0}))  # sent again, rejected again
    forward()
    log = (data / "runs" / "_forward_conflicts.jsonl").read_text().splitlines()
    assert [json.loads(line)["event_id"] for line in log] == ["b"]

    for flags in (["--dry-run"], []):
        output = _events_prune(data, *flags)
        assert (
            "Kept 1 event folder(s) older than 30d: they hold events the server rejected" in output
        )
        assert events.exists()


def _wal(day: Path, name: str, offsets: Iterable[int]) -> Path:
    """An event file of one writer, one batch for each event."""
    day.mkdir(parents=True, exist_ok=True)
    batches = [
        pa.record_batch(
            {"writer_key": ["w0"], "event_offset": [n], "id": [str(n)], "occurred_at": [_old()]}
        )
        for n in offsets
    ]
    with pa.OSFile(str(day / name), "wb") as sink:
        with pa.ipc.new_stream(sink, batches[0].schema) as writer:
            for batch in batches:
                writer.write_batch(batch)
    return day / name


class _Server:
    """A stand-in for ``/ingest/events``. It drops repeats by event id; with *late_rows*
    false it also drops, as the hosted server does, any row at or below the writer's
    highest offset, and calls that a repeat too."""

    def __init__(self, *, late_rows: bool) -> None:
        self.late_rows = late_rows
        self.stored: set[str] = set()
        self.highest: dict[str, int] = {}
        self.posted = 0

    def __call__(self, url: str, token: str, body: bytes, *, timeout: float) -> dict:
        rows = pa.ipc.open_stream(body).read_all().to_pylist()
        highest = dict(self.highest)
        inserted = 0
        for row in rows:
            writer, offset = row["writer_key"], row["event_offset"]
            late = offset <= highest.get(writer, -1)
            if row["id"] not in self.stored and (self.late_rows or not late):
                self.stored.add(row["id"])
                inserted += 1
            self.highest[writer] = max(self.highest.get(writer, -1), offset)
        self.posted += len(rows)
        return {"inserted": inserted, "deduped": len(rows) - inserted, "rejected_ids": []}


class _Bench:
    """Two event date folders of one writer: rows 0-9 in ``bad``, rows 10-12 in a later one."""

    def __init__(self, data: Path, monkeypatch: pytest.MonkeyPatch, *, late_rows: bool) -> None:
        self.data = data
        self.events = data / "events"
        self.day = self.events / (date.today() - timedelta(days=_OLD_DAYS)).isoformat()
        self.bad = _wal(self.day, "a.arrow", range(10))
        later = self.events / (date.today() - timedelta(days=_OLD_DAYS - 1)).isoformat()
        _wal(later, "b.arrow", range(10, 13))
        self.whole = self.bad.read_bytes()
        self.server = _Server(late_rows=late_rows)
        monkeypatch.setattr(forward_cmd, "_post_ingest", self.server)
        self.forward = partial(
            forward_cmd._forward_once,
            self.events,
            self.events / "_forward_cursor.json",
            "http://server.invalid",
            "token",
            timeout=1,
            flush_all=True,
            scanner=forward_cmd.WalScanner(),
        )

    def missing(self) -> list[int]:
        # The test run itself may log its own session into this data dir; those ids are not numbers.
        return sorted(set(range(13)) - {int(i) for i in self.server.stored if i.isdigit()})

    def assert_kept(self, reason: str) -> None:
        output = _events_prune(self.data)
        assert f"Kept 1 event folder(s) older than 30d: they {reason}" in output
        assert f"  {self.day.name}/" in output  # the folder, and the file if it can be listed
        assert "waiting does not help" in output
        assert self.day.exists()

    def assert_removed(self) -> None:
        assert "Kept" not in _events_prune(self.data)
        assert not self.day.exists()


_UNCONFIRMED = "had a file `testerkit forward` could not read"


@pytest.mark.parametrize("locked", ["file", "folder"])
def test_what_the_forwarder_could_not_read_is_sent_once_it_can_be(
    data: Path, monkeypatch: pytest.MonkeyPatch, locked: str
) -> None:
    """One bad file does not stop the files after it; the offsets move past it, and it is
    still sent, and its folder kept until then."""
    bench = _Bench(data, monkeypatch, late_rows=True)
    target = bench.bad if locked == "file" else bench.day
    mode = target.stat().st_mode
    target.chmod(0)
    try:
        bench.forward()
        assert bench.missing() == list(range(10))  # the later file is not blocked
    finally:
        target.chmod(mode)
    bench.assert_kept(_UNCONFIRMED)

    bench.forward()

    bench.forward()  # unchanged since the pass before

    assert bench.missing() == []
    bench.assert_removed()


@pytest.mark.parametrize("damage", ["no-permission", "middle"])
def test_a_folder_is_kept_when_the_server_does_not_take_late_events(
    data: Path, monkeypatch: pytest.MonkeyPatch, damage: str
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=False)
    if damage == "middle":
        _overwrite(bench.bad, 0.5, b"\xff" * 64)
    else:
        bench.bad.chmod(0)
    bench.forward()
    bench.bad.chmod(0o644)
    bench.bad.write_bytes(bench.whole)

    bench.forward()
    bench.forward()

    assert bench.missing()  # the server dropped them and called them repeats
    bench.assert_kept(_UNCONFIRMED)


@pytest.mark.parametrize("gone", ["file", "folder"])
def test_a_file_moved_away_and_back_is_still_sent(
    data: Path, monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    bench.bad.chmod(0)
    bench.forward()
    source = bench.bad if gone == "file" else bench.day
    away = data.parent / "away"
    source.rename(away)
    bench.forward()
    away.rename(source)
    bench.bad.chmod(0o644)

    bench.forward()

    bench.forward()  # unchanged since the pass before

    assert bench.missing() == []
    bench.assert_removed()


@pytest.mark.parametrize(
    "rows",
    [range(6, 10), [*range(6, 10), *range(6)]],
    ids=["recovered-tail", "other-order"],
)
def test_a_replaced_file_is_sent_whole(
    data: Path, monkeypatch: pytest.MonkeyPatch, rows: Iterable[int]
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    _overwrite(bench.bad, 0.5, b"\xff" * 64)
    bench.forward()
    posted = bench.server.posted
    bench.forward()
    assert bench.server.posted == posted  # an unchanged file is not sent again and again
    wanted = set(rows) & set(bench.missing())

    _wal(bench.day, "a.arrow", rows)
    bench.forward()

    assert wanted and not wanted & set(bench.missing())


@pytest.mark.parametrize(
    "old, new",
    [(b"occurred_at", b"Xccurred_at"), (b"UTC", b"U\xffC")],
    ids=["column-name", "not-text"],
)
def test_a_file_with_a_damaged_header_does_not_block_the_others(
    data: Path, monkeypatch: pytest.MonkeyPatch, old: bytes, new: bytes
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    assert old in bench.whole
    bench.bad.write_bytes(bench.whole.replace(old, new, 1))

    bench.forward()

    assert bench.missing() == list(range(10))
    bench.assert_kept("hold a file that cannot be read to its end")


def test_a_file_read_while_it_was_being_written_is_not_kept_for_good(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=False)
    (bench.events / (date.today() - timedelta(days=_OLD_DAYS - 1)).isoformat() / "b.arrow").unlink()
    bench.server.stored.update({"10", "11", "12"})  # there is no later file here
    bench.bad.write_bytes(bench.whole[: int(len(bench.whole) * 0.55)])
    bench.forward()

    bench.bad.write_bytes(bench.whole)
    bench.forward()

    bench.forward()  # unchanged since the pass before

    assert bench.missing() == []
    bench.assert_removed()


def _writing(events: Path, flushes: int) -> Iterator[None]:
    """A real event log that stops twice in each flush: with half of it on disk, then all."""
    session = uuid4()
    log = EventLog(events, session, flush_threshold=1)
    size = 0
    for _ in range(flushes):
        log.emit(SessionEnded(session_id=session))
        whole = log.path.read_bytes()
        with log.path.open("r+b") as half:
            half.truncate(size + (len(whole) - size) // 2)
        yield
        with log.path.open("r+b") as rest:
            rest.write(whole)
        size = len(whole)
        yield
    log.close()


def test_a_file_being_written_is_read_again_and_then_pruned(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    events = data / "events"
    server = _Server(late_rows=False)
    monkeypatch.setattr(forward_cmd, "_post_ingest", server)
    forward = partial(
        forward_cmd._forward_once,
        events,
        events / "_forward_cursor.json",
        "http://server.invalid",
        "token",
        timeout=1,
        flush_all=True,
        scanner=forward_cmd.WalScanner(),
    )
    for _ in _writing(events, 5):
        forward()
    forward()

    assert server.posted == len(server.stored) == 5
    (day,) = [p for p in events.iterdir() if p.is_dir()]
    day.rename(events / (date.today() - timedelta(days=_OLD_DAYS)).isoformat())
    assert "Kept" not in _events_prune(data)
    assert not list(events.glob("*/*.arrow"))


def test_a_file_is_being_written_only_while_its_process_runs(tmp_path: Path) -> None:
    running = tmp_path / f"session-{os.getpid()}.arrow"
    assert event_file_may_be_written(running)
    assert not event_file_may_be_written(tmp_path / "session-999999999.arrow")
    assert not event_file_may_be_written(tmp_path / "notes.arrow")
    running.with_name(f"{running.stem}_0001.arrow").touch()
    assert not event_file_may_be_written(running)  # its writer has moved on


def test_a_repaired_file_needs_confirming_only_for_what_was_passed_over(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    _overwrite(bench.bad, 0.5, b"\xff" * 64)
    bench.forward()
    bench.bad.write_bytes(bench.whole)

    bench.forward(scanner=forward_cmd.WalScanner())  # as after a restart

    bench.forward(scanner=forward_cmd.WalScanner())  # unchanged since the pass before

    assert bench.missing() == []
    bench.assert_removed()


def test_an_older_versions_event_file_is_sent_and_pruned(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=False)
    table = pa.ipc.open_stream(bench.whole).read_all()
    for column in ["slot_id", "uut_serial", "instrument_id", "node_id", "fixture_id", "station_id"]:
        table = table.append_column(column, pa.array(["x"] * table.num_rows, pa.string()))
    with pa.OSFile(str(bench.bad), "wb") as sink:
        with pa.ipc.new_stream(sink, table.schema) as writer:
            writer.write_table(table)

    bench.forward()

    assert bench.missing() == []
    bench.assert_removed()


def test_a_flipped_bit_that_asks_for_too_much_memory_blocks_nothing(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    _flip_until_out_of_memory(bench.bad)

    bench.forward()

    assert {"10", "11", "12"} <= bench.server.stored
    bench.assert_kept("hold a file that cannot be read to its end")


def _flip_until_out_of_memory(path: Path, start: int = 0) -> None:
    """Flip the one bit of *path* that makes pyarrow ask for more memory than there is."""
    whole = path.read_bytes()
    for at in range(start, len(whole)):
        path.write_bytes(whole[:at] + bytes([whole[at] ^ 0x80]) + whole[at + 1 :])
        try:
            with pa.OSFile(str(path), "rb") as source:
                pa.ipc.open_stream(source).read_all()
        except pa.ArrowMemoryError:
            return
        except (OSError, ValueError, KeyError, pa.ArrowException):
            pass  # some other damage
    pytest.fail("no flipped bit makes pyarrow run out of memory")


def test_a_half_written_file_sends_its_complete_events_and_keeps_its_folder(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=False)
    bench.bad.write_bytes(bench.whole[: int(len(bench.whole) * 0.55)])
    readable: list[int] = []
    try:
        for batch in pa.ipc.open_stream(bench.bad.read_bytes()):
            readable.extend(int(i) for i in batch.column("id").to_pylist())
    except (pa.ArrowInvalid, OSError):
        pass

    bench.forward()

    assert 0 < len(readable) < 10
    assert bench.missing() == sorted(set(range(10)) - set(readable))
    bench.assert_kept("hold a file that cannot be read to its end")


def test_the_events_index_keeps_the_events_before_a_damaged_batch(tmp_path: Path) -> None:
    session = uuid4()
    log = EventLog(tmp_path / "events", session, flush_threshold=1)
    for _ in range(3):
        log.emit(SessionStarted(session_id=session))
    path = log.path
    log.close()
    _flip_until_out_of_memory(path, start=path.stat().st_size * 2 // 3)

    conn = duckdb.connect()
    events_daemon._ensure_schema(conn)
    events_daemon._ingest_named_files(conn, [path])

    assert conn.execute("SELECT count(*) FROM events").fetchone() == (2,)


@pytest.mark.parametrize("name", ["s-123456789012", "s-000000000000"])
def test_a_number_that_is_no_process_id_means_not_running(tmp_path: Path, name: str) -> None:
    assert not event_file_may_be_written(tmp_path / f"{name}.arrow")


def test_a_file_older_than_the_process_with_its_id_is_not_being_written(tmp_path: Path) -> None:
    path = tmp_path / f"session-{os.getpid()}.arrow"
    path.touch()
    assert event_file_may_be_written(path)
    before_it_started = psutil.Process().create_time() - 60
    os.utime(path, (before_it_started, before_it_started))

    assert not event_file_may_be_written(path)


def test_a_runs_dry_run_deletes_nothing(data: Path) -> None:
    old = _daemon_run(data)
    result = CliRunner().invoke(
        main,
        ["data", "prune", "--older-than", "30d", "--store", "runs", "--dry-run"]
        + ["--data-dir", str(data)],
    )
    assert result.exit_code == 0, result.output
    assert old.exists() and f"[dry-run] Removed runs/{old.name}" in result.output


def test_the_daemon_action_deletes_the_named_runs_from_its_index(data: Path) -> None:
    gone, other = _daemon_run(data), _client_run(data, datetime.now(UTC))
    runs_dir = (data / "runs").resolve()
    conn = duckdb.connect()
    daemon._ensure_schema(conn)
    daemon._create_inflight_tables(conn)
    daemon._create_views(conn)
    daemon._ingest_parquet_files(conn, runs_dir, threading.Lock(), None)
    assert conn.execute("SELECT count(*) FROM runs_materialized").fetchone() == (2,)

    body = json.dumps({"paths": [str(gone.resolve())]}).encode()
    reply = json.loads(daemon._run_prune_action(conn, threading.Lock(), body))

    assert reply == {"runs_removed": 1}
    rows = conn.execute("SELECT file_path FROM runs_materialized").fetchall()
    assert rows == [(str(other.resolve()),)]
    conn.close()


def _index_runs(data: Path) -> Path:
    runs_dir = (data / "runs").resolve()
    index_path = runs_dir / _index_epoch.index_file_name(daemon._projection_fingerprint())
    conn, _fresh = daemon._open_index(index_path)
    daemon._create_inflight_tables(conn)
    daemon._create_views(conn)
    daemon._ingest_parquet_files(conn, runs_dir, threading.Lock(), None)
    conn.close()
    return index_path


def _listed(index_path: Path) -> int:
    check = duckdb.connect(str(index_path), read_only=True)
    try:
        row = check.execute("SELECT count(*) FROM runs_materialized").fetchone()
        assert row is not None
        return int(row[0])
    finally:
        check.close()


def test_a_prune_drops_index_rows_for_runs_an_earlier_killed_prune_deleted(data: Path) -> None:
    killed, kept = _daemon_run(data), _client_run(data, datetime.now(UTC))
    index_path = _index_runs(data)
    assert _listed(index_path) == 2
    killed.unlink()  # the earlier prune deleted the file, then died before the index step

    result, _ = _prune(data)  # this prune finds nothing to delete

    assert result["runs"] == [] and kept.exists()
    assert _listed(index_path) == 1


def test_a_missing_runs_folder_drops_no_index_rows(data: Path) -> None:
    _daemon_run(data)
    index_path = _index_runs(data)
    conn = duckdb.connect(str(index_path))
    try:
        assert stale_run_paths(conn, data / "elsewhere") == []
        assert len(stale_run_paths(conn, (data / "runs").resolve())) == 0
    finally:
        conn.close()


def test_a_failed_deletion_still_tells_the_index_what_was_removed(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _daemon_run(data, datetime.now(UTC) - timedelta(days=90))
    second = _daemon_run(data, datetime.now(UTC) - timedelta(days=80))
    calls: list[list[Path]] = []
    monkeypatch.setattr(retention, "prune_runs_index", lambda d, files: calls.append(list(files)))
    real_unlink = Path.unlink

    def flaky(self: Path, missing_ok: bool = False) -> None:
        if self == second:
            raise PermissionError("file in use")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", flaky)

    with pytest.raises(PermissionError, match="file in use"):
        _prune(data)

    assert not first.exists() and second.exists()
    assert calls == [[first]]


def test_a_bench_that_never_uploads_keeps_a_damaged_run(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    damaged, good = _daemon_run(data), _client_run(data)
    damaged.write_bytes(b"not a parquet file")

    result, notes = _prune(data)

    assert damaged.exists() and not good.exists()
    assert result["runs"] == [good]
    assert notes.kept_runs == {}
    assert notes.refused_runs == {RefusalReason.DAMAGED_FILE: [damaged]}


def _restamp(run: Path, version: str) -> None:
    """The run as another data-format version would have stamped it."""
    table = pq.read_table(run)
    metadata = {**table.schema.metadata, b"schema_version": version.encode()}
    pq.write_table(table.replace_schema_metadata(metadata), run)


def _old_runs_of_every_kind(data: Path) -> tuple[Path, dict[RefusalReason, Path]]:
    """One run this version shows, and one refused for each reason that leaves a file."""
    good = _daemon_run(data)
    older, newer, damaged = _daemon_run(data), _daemon_run(data), _daemon_run(data)
    _restamp(older, "0.0")
    _restamp(newer, "99.0")
    damaged.write_bytes(b"not a parquet file")
    # A second file with the run id of a stored one is "not added". The stored one is new, so
    # prune keeps it; a second copy of a run that prune deletes would go with it.
    stored = _client_run(data, datetime.now(UTC))
    _index_runs(data)
    duplicate = data / "runs" / "runs" / good.parent.name / stored.name
    duplicate.write_bytes(stored.read_bytes())
    _index_runs(data)
    return good, {
        RefusalReason.OLDER_FORMAT: older,
        RefusalReason.NEWER_FORMAT: newer,
        RefusalReason.DAMAGED_FILE: damaged,
        RefusalReason.OTHER: duplicate,
    }


@pytest.mark.parametrize("refused", [False, True])
def test_prune_keeps_refused_runs_unless_asked_for_them(data: Path, refused: bool) -> None:
    good, by_reason = _old_runs_of_every_kind(data)
    command = ["data", "prune", "--store", "runs", "--older-than", "30d", "--data-dir", str(data)]
    command += ["--refused"] if refused else []

    dry = CliRunner().invoke(main, [*command, "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert good.exists() and all(run.exists() for run in by_reason.values())
    done = CliRunner().invoke(main, command)
    assert done.exit_code == 0, done.output

    for output in (dry.output, done.output):
        kept = [line for line in output.splitlines() if line.startswith(("Kept", "To "))]
        if refused:
            assert kept == []
            continue
        assert sorted(kept[:4]) == sorted(
            f"Kept 1 run older than 30d that this version can't show ({word})."
            for word in REASON_WORDS.values()
        )
        assert kept[4:] == [
            f"To see them: testerkit runs --refused --data-dir {data}",
            "To delete them: testerkit data prune --store runs --older-than 30d --refused "
            f"--data-dir {data}",
        ]
    assert good.exists() is refused
    assert [run.exists() for run in by_reason.values()] == [not refused] * 4


def test_refused_does_not_delete_a_run_that_has_not_arrived(data: Path) -> None:
    damaged = _daemon_run(data)
    damaged.write_bytes(b"not a parquet file")
    _uploader_sent(data)
    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("runs",), notes=notes, refused=True)
    assert result["runs"] == [] and damaged.exists()
    assert notes.kept_runs == {KEPT_DAMAGED: [damaged]}


def test_refused_keeps_a_run_that_only_this_read_failed_on(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = _daemon_run(data)
    failed = (RefusalReason.DAMAGED_FILE, "the drive is away")
    monkeypatch.setattr(retention, "unreadable_run", lambda _path: failed)
    result = prune_all(data, "30d", data_types=("runs",), refused=True)
    assert result["runs"] == [] and run.exists()


@pytest.mark.parametrize("stores", [["channels"], ["all"], ["runs", "files"]])
def test_refused_applies_to_runs_only(data: Path, stores: list[str]) -> None:
    command = ["data", "prune", "--older-than", "30d", "--refused"]
    result = CliRunner().invoke(main, command + [a for s in stores for a in ("--store", s)])
    assert result.exit_code == 2
    assert "--refused applies to runs only" in result.output


@pytest.mark.parametrize(
    "uploader_file",
    [
        "events/_forward_cursor.json",
        "channels/_forward_cursor.json",
        "files/_forward_cursor.json",
        "runs/_forward_conflicts.jsonl",
    ],
)
def test_any_uploader_file_means_the_bench_uploads_so_a_waiting_run_is_kept(
    data: Path, uploader_file: str
) -> None:
    waiting = _daemon_run(data)
    path = data / uploader_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}" if path.suffix == ".json" else "")
    result, notes = _prune(data)
    assert result["runs"] == [] and waiting.exists()
    assert notes.kept_runs == {KEPT_WAITING: [waiting]}


def _duplicate_pair(data: Path) -> tuple[Path, Path]:
    """The same run in both run folders, indexed: one copy stored, the other refused as a
    duplicate. Returns (stored copy, refused copy)."""
    first = _daemon_run(data)
    second = data / "runs" / first.parent.name / first.name
    second.parent.mkdir(parents=True, exist_ok=True)
    second.write_bytes(first.read_bytes())
    index_path = _index_runs(data)
    check = duckdb.connect(str(index_path), read_only=True)
    try:
        row = check.execute("SELECT file_path FROM runs_materialized").fetchone()
        assert row is not None
        stored = Path(row[0])
    finally:
        check.close()
    return stored, (second if stored == first.resolve() else first)


def test_the_daemon_action_gives_the_refused_duplicate_its_turn(data: Path) -> None:
    stored, other = _duplicate_pair(data)
    index_path = _index_runs(data)
    conn = duckdb.connect(str(index_path))
    daemon._create_inflight_tables(conn)
    daemon._create_views(conn)
    stored.unlink()
    body = json.dumps({"paths": [str(stored)]}).encode()

    daemon._run_prune_action(conn, threading.Lock(), body)

    rows = conn.execute("SELECT file_path FROM runs_materialized").fetchall()
    conn.close()
    assert rows == [(str(other.resolve()),)]


def test_the_offline_prune_gives_the_refused_duplicate_its_turn(data: Path) -> None:
    stored, other = _duplicate_pair(data)
    stored.unlink()

    prune_runs_index((data / "runs").resolve(), [stored])

    check = duckdb.connect(
        str(
            (data / "runs").resolve()
            / _index_epoch.index_file_name(daemon._projection_fingerprint())
        ),
        read_only=True,
    )
    try:
        rows = check.execute("SELECT file_path FROM runs_materialized").fetchall()
    finally:
        check.close()
    assert rows == [(str(other.resolve()),)]


def test_a_bench_with_watermarks_but_no_cursor_still_uploads_after_a_full_check(
    data: Path,
) -> None:
    run = _daemon_run(data)
    _watermark(data, date.today())
    _full_check(data)
    _result, notes = _prune(data)
    assert run.exists() and notes.kept_runs == {KEPT_WAITING: [run]}


def test_a_full_check_does_not_make_a_never_uploaded_bench_an_uploading_one(data: Path) -> None:
    run = _daemon_run(data)
    _full_check(data)
    result, notes = _prune(data)
    assert result["runs"] == [run] and not run.exists()
    assert notes.kept_runs == {}


def _import(data: Path, source: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(data_cmd, "_drop_indexes", lambda *a, **k: None)
    return CliRunner().invoke(main, ["data", "import", str(source)])


def _pass_once(data: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """One runs pass as the forwarder takes it; returns the run ids it posts."""
    runs_dir = data / "runs" / "runs"
    cursor = data / "runs" / "_forward_cursor.json"
    marks = data / "events" / forward_cmd._WATERMARKS_FILE
    posted: list[str] = []
    monkeypatch.setattr(
        forward_cmd,
        "_post_run_parquet",
        lambda url, token, art, *, timeout: (
            posted.append(art.run_id) or {"disposition": "accepted"}
        ),
    )
    token = forward_cmd._check_token(marks)
    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    forward_cmd._forward_runs_once(runs_dir, cursor, "http://x", "t", timeout=5, window=win)
    forward_cmd._advance_window(marks, "runs", win, runs_dir, token)
    return posted


def test_a_late_run_copied_in_by_import_is_sent_by_the_next_pass_then_prune_may_delete_it(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    listed = _daemon_run(data)
    _pass_once(data, monkeypatch)  # lists it and moves the watermark to today
    source = tmp_path / "src"
    late = _daemon_run(source)  # same old date folder
    assert _import(data, source, monkeypatch).exit_code == 0
    copied = data / "runs" / "runs" / late.parent.name / late.name
    assert copied.exists()

    first, notes = _prune(data)
    assert first["runs"] == [listed]  # listed: deleted
    assert notes.kept_runs == {KEPT_WAITING: [copied]}  # not listed yet: kept, never guessed

    assert _pass_once(data, monkeypatch) == [_run_id(late)]  # only what is not listed
    assert _pass_once(data, monkeypatch) == []
    result, _notes = _prune(data)
    assert result["runs"] == [copied]


def test_a_pass_running_during_the_import_does_not_hide_the_copied_runs(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs_dir = data / "runs" / "runs"
    marks = data / "events" / forward_cmd._WATERMARKS_FILE
    first = _daemon_run(data)
    # A first-ever pass takes its window (no watermark yet), then the import lands.
    token = forward_cmd._check_token(marks)
    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    source = tmp_path / "src"
    _daemon_run(source)
    assert _import(data, source, monkeypatch).exit_code == 0
    forward_cmd._advance_window(marks, "runs", win, runs_dir, token)
    assert first.exists()
    assert forward_cmd._window(runs_dir, marks, "runs", use_cursor=True).folders is None


def test_import_does_not_copy_the_sources_uploader_records_or_start_an_upload_record(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "src"
    run = _daemon_run(source)
    _uploader_sent(source, run)
    _watermark(source, date.today())
    _set_aside(source, run)
    for store in ("events", "channels", "files"):
        (source / store).mkdir(exist_ok=True)
        (source / store / "_forward_cursor.json").write_text("{}")
        (source / store / "._fwd-abc.json").write_text("{}")
    (source / "events" / "_forward_watermarks.json.lock").write_text("source")
    assert _import(data, source, monkeypatch).exit_code == 0

    names = {p.name for p in data.rglob("*") if p.is_file()}
    assert "_forward_cursor.json" not in names and "_forward_conflicts.jsonl" not in names
    assert "._fwd-abc.json" not in names
    # The destination may have a lock file of its own (newer filelock leaves it behind).
    lock = data / "events" / "_forward_watermarks.json.lock"
    assert not lock.exists() or lock.read_text() != "source"
    assert (data / "runs" / "runs" / run.parent.name / run.name).exists()  # data is copied
    # The destination never uploaded, so it still prunes by age.
    result, notes = _prune(data)
    assert len(result["runs"]) == 1 and notes.kept_runs == {}


def test_a_dry_run_promote_does_not_ask_for_a_full_check(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[Path] = []
    monkeypatch.setattr(data_cmd, "request_full_forward_check", asked.append)
    monkeypatch.setattr(data_cmd, "global_data_dir", lambda: tmp_path / "global")
    _daemon_run(data)
    result = CliRunner().invoke(main, ["data", "promote", "--dry-run"])
    assert result.exit_code == 0, result.output
    assert asked == []


def _copied_so_far(data: Path, rows: int) -> bytes:
    """The bytes of a copy of ``bad`` that has reached the end of its first *rows* batches."""
    if not rows:
        return b""
    end_of_stream = 8
    return _wal(data / "partial", "a.arrow", range(rows)).read_bytes()[:-end_of_stream]


@pytest.mark.parametrize("new_process", [False, True], ids=["standing", "once"])
@pytest.mark.parametrize("copied", [0, 6], ids=["empty", "between-batches"])
def test_a_repair_read_while_it_is_being_copied_loses_nothing(
    data: Path, monkeypatch: pytest.MonkeyPatch, copied: int, new_process: bool
) -> None:
    bench = _Bench(data, monkeypatch, late_rows=True)
    partial_copy = _copied_so_far(data, copied)

    def forward() -> None:
        if new_process:
            bench.forward(scanner=forward_cmd.WalScanner())
        else:
            bench.forward()

    bench.bad.chmod(0)
    forward()
    bench.bad.chmod(0o644)

    bench.bad.write_bytes(partial_copy)
    forward()
    bench.assert_kept("had a file `testerkit forward` could not read")
    bench.bad.write_bytes(bench.whole)
    forward()
    forward()

    assert bench.missing() == []
    bench.assert_removed()


@pytest.mark.parametrize("uploads", [False, True])
def test_a_run_with_a_file_in_both_folders_goes_in_one_prune(data: Path, uploads: bool) -> None:
    new = _client_run(data)
    old = data / "runs" / "runs" / new.parent.name / new.name
    old.parent.mkdir(parents=True)
    old.write_bytes(new.read_bytes())
    if uploads:
        _uploader_sent(data, new)

    result, notes = _prune(data)

    assert sorted(result["runs"]) == sorted([new, old])
    assert notes.refused_runs == {}
    assert not new.exists() and not old.exists()
