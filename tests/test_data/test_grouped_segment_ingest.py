"""Grouped segment ingest leaves the same channel index as one segment at a time (#357).

The same files go through both; any difference in what the index holds is a failure.

The ``_old_*`` functions are the one-file-at-a-time ingest that the groups replaced, kept
as the thing to agree with.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data._append_file import PROCESS_KEY, read_append
from testerkit.data.channels import index as index_module
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.channels.store import ChannelStore
from testerkit.data.index_wait import IndexNotReadyError
from tests.test_data.file_per_flush import file_per_flush  # noqa: F401 - the fixture

# Every folder here holds a garbage and a torn segment, which each ingest names.
pytestmark = [
    pytest.mark.filterwarnings("ignore:Channel segment"),
    pytest.mark.usefixtures("file_per_flush"),
]


def _end_of(path: str) -> int:
    found = read_append(Path(path))
    assert found is not None
    return found.offset


def _old_ingest_segment(index: ChannelIndex, arrow_file: Path) -> bool:
    """Read one closed segment into the index (idempotent via the ledger).

    Returns True when the segment is now in the index. A torn / still-open or
    schema-refused segment is left out of the ledger so a later pass re-reads it.
    """
    path_str = str(arrow_file)
    m = index_module.SEGMENT_STEM_RE.match(arrow_file.stem)
    if not m:
        return False
    try:
        reader = ipc.open_stream(pa.OSFile(path_str, "rb"))
        table = reader.read_all()
    except (pa.ArrowInvalid, OSError) as exc:
        index_module.warn(
            f"Channel segment not read, cut off or damaged: {path_str}: {exc}", stacklevel=2
        )
        return False
    try:
        return _old_index_segment(index, arrow_file, table, m)
    except index_module._index_epoch.NOT_THE_FILE:
        raise  # the disk or the index, not this segment: the scan tries again
    except Exception as exc:  # noqa: BLE001 - one bad segment must not stop the scan
        index_module.warn(f"Channel segment skipped, {path_str}: {exc}", stacklevel=2)
        return False


def _old_index_segment(
    index: ChannelIndex, arrow_file: Path, table: pa.Table, m: re.Match[str]
) -> bool:
    path_str = str(arrow_file)
    try:
        adapter = index_module.dispatch(
            index_module.SchemaStore.CHANNELS,
            index_module.stamp_from_arrow_metadata(table.schema.metadata),
        )
    except index_module.SchemaVersionRefused as exc:
        # Surface it (permanent → warn-once; deferrable → debug), then skip
        # WITHOUT ledgering so a deferrable (newer) segment is re-read next
        # scan and a newer daemon ingests it (#43).
        index_module.report_schema_refusal(exc, path_str)
        return False
    table = adapter(table)
    name = m["name"]
    desc = index.absorb_descriptor(name, table.schema)
    # The descriptor names the wiring; the file's tag is the fallback. An
    # existing role-only file ``{name}_{session8}.arrow`` thereby gets the same
    # tag as new files of that wiring.
    wiring = desc.stream_key.tag if desc is not None else (m["wiring"] or "")
    if desc is not None and "received_at" in table.column_names:
        recv = [t for t in table.column("received_at").to_pylist() if t is not None]
        if recv:
            index.bump_last_updated(desc.stream_key, desc.session_id, max(recv))
    named = (table.schema.metadata or {}).get(index_module.WRITER_KEY_METADATA, b"")
    rows = index._segment_rows_to_index(name, table, wiring, named.decode())
    _old_insert_index_rows(index, rows, "channel_index", ledger_path=path_str)
    return True


def _old_insert_index_rows(
    index: ChannelIndex,
    rows: list[dict[str, Any]],
    table: str,
    *,
    ledger_path: str | None = None,
) -> None:
    """Insert index rows under the write lock (single writer).

    ``table`` is ``channel_index`` (durable, segment-scanned) or
    ``live.channel_live`` (ephemeral overlay). ``ledger_path``, when
    given, records the source segment in ``_ingested`` in the SAME
    transaction as the insert, so a crash can't half-record a segment.
    Column-explicit (not ``SELECT *``), like ``files/catalog.py``'s
    ``_UPSERT_SQL``, so a table carrying an orphaned column from an older
    code version still aligns by name instead of a positional
    column-count ``BinderException``.
    """
    if index._index_db is None:
        return
    if not rows:
        # An empty segment still needs its ledger mark so it isn't
        # re-read on every restart.
        if ledger_path is not None:
            with index._index_lock:
                index._index_db.execute(
                    "INSERT OR IGNORE INTO _ingested VALUES (?, 0, ?, true)",
                    [ledger_path, _end_of(ledger_path)],
                )
        return
    tbl = pa.Table.from_pylist(rows, schema=index._INDEX_ARROW_SCHEMA)
    with index._index_lock:
        # The writer's notify and the catch-up scan can read one segment at once.
        if ledger_path is not None and index_module._index_epoch.known_paths(
            index._index_db, "_ingested", [ledger_path]
        ):
            return
        index._index_db.register("_incoming", tbl)
        index._index_db.execute(
            f"INSERT INTO {table} ({index._INDEX_COLUMN_NAMES}) "
            f"SELECT {index._INDEX_COLUMN_NAMES} FROM _incoming"
        )
        index._index_db.unregister("_incoming")
        if ledger_path is not None:
            index._index_db.execute(
                "INSERT OR IGNORE INTO _ingested VALUES (?, ?, ?, true)",
                [ledger_path, len(rows), _end_of(ledger_path)],
            )


def _numbered(segment: Path, number: int) -> str:
    """The stem of ``segment`` with ``number`` in place of its own."""
    return f"{segment.stem.rsplit('_', 1)[0]}_{number}"


def _without_process(source: Path, target: Path) -> None:
    table = ipc.open_stream(pa.OSFile(str(source), "rb")).read_all()
    meta = {k: v for k, v in table.schema.metadata.items() if k != PROCESS_KEY}
    table = table.replace_schema_metadata(meta)
    with pa.OSFile(str(target), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)


def _channel_files(data_dir: Path) -> list[Path]:
    """Real segments of two sessions, with integers that become floats, lists and dicts,
    plus a second copy of one segment (two rows of one sample within a group), a garbage
    file and two torn ones, cut in the header and in the body."""
    for n in range(2):
        store = ChannelStore(data_dir, uuid4(), flush_threshold=2)
        for i in range(6):
            store.write("volts", float(i), unit="V")
            store.write("trace", [float(i), float(n)], sample_interval_seconds=0.5)
            store.write("volts", float(-i), instrument_role="dmm", uut_pin="TP1")
            store.write("state", {"ready": bool(i % 2), "step": i})
        for value in (1, 2, 3, 4.5, 5.5):
            store.write("count", value)
        store.close()
    files = sorted((data_dir / "channels").glob("*/*.arrow"))
    day = files[0].parent
    copied = next(f for f in files if f.stem.startswith("volts_"))
    shutil.copy(copied, day / f"{_numbered(copied, 900)}.arrow")
    (day / "bad_00000000.arrow").write_bytes(b"not an arrow file")
    (day / "torn_00000000.arrow").write_bytes(files[0].read_bytes()[:40])
    # cut in the body, and with no process entry: a file of TesterKit 0.7
    _without_process(files[0], day / "torn_00000001.arrow")
    (day / "torn_00000001.arrow").write_bytes((day / "torn_00000001.arrow").read_bytes()[:-100])
    return sorted(day.glob("*.arrow"))


def _not_convertible(folder: Path) -> Path:
    """A readable segment whose descriptor is not JSON."""
    path = folder / "broken_00000000.arrow"
    schema = pa.schema(
        [("value", pa.float64())],
        metadata={b"testerkit.channel_descriptor": b"{not json", b"schema_version": b"0.2"},
    )
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(pa.table({"value": [1.0]}, schema=schema))
    return path


def _rewritten(like: Path, name: str, change: dict[str, Any]) -> Path:
    """A copy of ``like`` named ``name`` whose descriptor JSON has ``change`` in it."""
    table = ipc.open_stream(pa.OSFile(str(like), "rb")).read_all()
    meta = dict(table.schema.metadata)
    desc = json.loads(meta[b"testerkit.channel_descriptor"])
    meta[b"testerkit.channel_descriptor"] = json.dumps(desc | change).encode()
    table = table.replace_schema_metadata(meta)
    path = like.parent / name
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, table.schema) as writer:
        writer.write_table(table)
    return path


def _contents(index: ChannelIndex) -> dict[str, Any]:
    assert index._index_db is not None
    db = index._index_db
    return {
        "rows": db.execute("SELECT * FROM channel_index ORDER BY rowid").fetchall(),
        "registry": db.execute("SELECT * FROM channel_registry ORDER BY ALL").fetchall(),
        "ledger": db.execute("SELECT * FROM _ingested ORDER BY ALL").fetchall(),
        "descriptors": index.descriptors(),
        "queries": {
            name: index.query(
                name, session_id=None, start=None, end=None, last_n=None, max_points=None
            ).to_pylist()
            for name in ("volts", "trace", "state", "count")
        },
    }


def _open(channels_dir: Path) -> ChannelIndex:
    for stale in channels_dir.glob("_index*"):
        stale.unlink()
    index = ChannelIndex(channels_dir)
    index.open(scan=False)
    return index


def _one_at_a_time(channels_dir: Path, files: list[Path]) -> dict[str, Any]:
    index = _open(channels_dir)
    try:
        for f in files:
            _old_ingest_segment(index, f)
        return _contents(index)
    finally:
        index.close()


def _grouped(channels_dir: Path, files: list[Path], *, notified: int = 0) -> dict[str, Any]:
    """The index of a catch-up scan's ingest of ``files``; the first ``notified`` of them
    arrive by the writer's notify before the scan reads them again."""
    index = _open(channels_dir)
    try:
        for f in files[:notified]:
            index.ingest_segment(f)
        index._ingest_segments(files)
        return _contents(index)
    finally:
        index.close()


def _volts(files: list[Path]) -> Path:
    return next(f for f in files if f.stem.startswith("volts_"))


def _record_groups(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    groups: list[list[str]] = []
    real = ChannelIndex._write_group

    def record(self: ChannelIndex, group: list[Any]) -> None:
        groups.append([s.path.name for s in group])
        real(self, group)

    monkeypatch.setattr(ChannelIndex, "_write_group", record)
    return groups


@pytest.mark.parametrize(
    ("limit", "value"),
    [(None, 0), ("_GROUP_BYTES", 1), ("_GROUP_BYTES", 300), ("GROUP_FILES", 2)],
)
def test_grouped_ingest_matches_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str | None, value: int
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    single = _one_at_a_time(channels_dir, files)
    if limit:
        where = index_module if limit == "_GROUP_BYTES" else index_module._index_epoch
        monkeypatch.setattr(where, limit, value)
    groups = _record_groups(monkeypatch)
    assert _grouped(channels_dir, files) == single

    assert len(single["ledger"]) == len(files) - 3  # all but the bad and the torn files
    assert sum(row[1] for row in single["ledger"]) == len(single["rows"])
    assert any("float" in row for row in single["registry"])
    assert [r["value"] for r in single["queries"]["count"]].count(4.5) == 2
    if limit:
        # the limit cuts groups, also between one session's integers and its floats
        counts = [g for g in groups if any(name.startswith("count_") for name in g)]
        assert len(counts) > 2
        assert limit != "GROUP_FILES" or max(map(len, groups)) == value
    else:
        assert len(groups) == 1


def test_a_segment_the_notify_already_ingested_is_not_ingested_again(tmp_path: Path) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    single = _one_at_a_time(channels_dir, files)
    # The first four are the garbage file, which is never ledgered, and three segments.
    assert _grouped(channels_dir, files, notified=4) == single


@pytest.mark.parametrize("damage", ["not convertible", "not storable"])
def test_a_damaged_file_in_a_group_is_left_out_alone(tmp_path: Path, damage: str) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    good = _grouped(channels_dir, files)
    bad = (
        _not_convertible(files[0].parent)
        if damage == "not convertible"
        else _rewritten(_volts(files), "huge_00000000.arrow", {"site_index": 2**70})
    )
    with pytest.warns(UserWarning, match=bad.name):
        assert _grouped(channels_dir, [bad, *files]) == good


def test_a_saved_time_without_an_offset_does_not_stop_the_scan(tmp_path: Path) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    volts = _volts(files)
    naive = _rewritten(
        volts, f"{_numbered(volts, 950)}.arrow", {"first_seen_at": "2999-01-01T00:00:00"}
    )
    files = sorted([*files, naive])
    old = _one_at_a_time(channels_dir, files)
    assert _grouped(channels_dir, files) == old
    assert str(naive) in [row[0] for row in old["ledger"]]
    assert len(old["ledger"]) == len(files) - 3


def test_a_file_that_fails_inside_the_group_write_is_left_out_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    good = _one_at_a_time(channels_dir, files)
    volts = _volts(files)
    bad = _rewritten(volts, f"{_numbered(volts, 960)}.arrow", {"unit": "boom"})
    real = ChannelIndex._list_descriptor

    def refuse(self: ChannelIndex, desc: ChannelDescriptor) -> None:
        if desc.unit == "boom":
            raise TypeError("cannot compare")
        real(self, desc)

    monkeypatch.setattr(ChannelIndex, "_list_descriptor", refuse)
    with pytest.warns(UserWarning, match=bad.name):
        assert _grouped(channels_dir, sorted([*files, bad])) == good


def test_a_group_of_large_samples_is_cut_by_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    for i in range(6):
        store.write("wave", [i + 0.5] * 10_000)
    store.close()
    files = sorted((tmp_path / "channels").glob("*/*.arrow"))
    index = _open(tmp_path / "channels")
    try:
        segment = index._read_segment(files[0])
        assert segment is not None
        size = segment.rows.nbytes
        assert size > 10_000
        monkeypatch.setattr(index_module, "_GROUP_BYTES", int(2.5 * size))
        groups = _record_groups(monkeypatch)
        index._ingest_segments(files)
        assert [len(g) for g in groups] == [2, 2, 2]
    finally:
        index.close()


def test_a_missing_file_is_left_out(tmp_path: Path) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    good = _grouped(channels_dir, files)
    gone = files[0].with_name("gone_00000000.arrow")
    with pytest.warns(UserWarning, match=gone.name):
        assert _grouped(channels_dir, [gone, *files]) == good


@pytest.mark.parametrize("code", [errno.EACCES, errno.EIO, errno.EMFILE])
def test_a_file_the_system_cannot_read_is_passed_and_tried_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    good = _one_at_a_time(channels_dir, files)
    locked = next(f for f in files if f.stem.startswith("trace_"))
    real = pa.OSFile

    def refuse(path: str, mode: str) -> Any:
        if path == str(locked):
            raise OSError(code, "refused")
        return real(path, mode)

    index = _open(channels_dir)
    try:
        with monkeypatch.context() as patched:
            patched.setattr(pa, "OSFile", refuse)
            index._scan_disk()
        assert index.build.status.built
        assert str(locked) in index.build.status.unreadable
        read = {row[0] for row in _contents(index)["ledger"]}
        assert read == {row[0] for row in good["ledger"]} - {str(locked)}
        index._scan_disk()
        assert index.build.status.unreadable == ""
        assert sorted(_contents(index)["ledger"]) == good["ledger"]
        assert len(_contents(index)["rows"]) == len(good["rows"])
    finally:
        index.close()


def test_a_notify_for_a_file_the_system_cannot_read_does_not_raise(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = _channel_files(tmp_path)
    locked = _volts(files)

    def refuse(path: str, mode: str) -> Any:
        raise OSError(errno.EACCES, "refused")

    index = _open(tmp_path / "channels")
    try:
        with monkeypatch.context() as patched:
            patched.setattr(pa, "OSFile", refuse)
            index.ingest_segment(locked)
        assert _contents(index)["ledger"] == []
        index._scan_disk()
        assert str(locked) in {row[0] for row in _contents(index)["ledger"]}
    finally:
        index.close()


@pytest.mark.skipif(
    sys.platform == "win32" or os.geteuid() == 0, reason="needs a file its owner cannot read"
)
def test_an_unreadable_file_in_an_old_folder_holds_the_watermark_not_the_scan(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    files = _channel_files(tmp_path)
    today = files[0].parent
    old = today.with_name((datetime.now(UTC).date() - timedelta(days=3)).isoformat())
    old.mkdir()
    locked = next(f for f in files if f.stem.startswith("trace_"))
    locked = locked.rename(old / locked.name)
    locked.chmod(0)
    index = _open(tmp_path / "channels")
    try:
        assert index._index_db is not None
        with caplog.at_level(logging.WARNING, logger=index_module.__name__):
            index.ingest_segment(locked)  # the writer's notify does not raise
            index._scan_disk()
            index._scan_disk()

        def named() -> list[str]:
            return [r.getMessage() for r in caplog.records if str(locked) in r.getMessage()]

        assert len(named()) == 1  # when it first cannot be read, not at every scan
        assert "Permission denied" in named()[0]
        later = {str(f) for f in today.glob("*.arrow") if not f.name.startswith(("bad_", "torn_"))}
        assert later == {row[0] for row in _contents(index)["ledger"]}
        assert index_module._index_epoch.get_scan_watermark(index._index_db) == old.name
        status = index.build.status
        assert status.built
        assert str(locked) in status.unreadable and "Permission denied" in status.unreadable
        message = str(IndexNotReadyError("channels", status._replace(built=False)))
        assert str(locked) in message and "permissions" in message
        assert "service stop" not in message

        locked.chmod(0o644)
        with caplog.at_level(logging.WARNING, logger=index_module.__name__):
            index._scan_disk()
            index._scan_disk()
        assert len(named()) == 2 and "read again" in named()[1]
        assert index.build.status.unreadable == ""
        assert str(locked) in {row[0] for row in _contents(index)["ledger"]}
        assert index_module._index_epoch.get_scan_watermark(index._index_db) == today.name
    finally:
        locked.chmod(0o644)
        index.close()


class _FailsAtTheLedger:
    """The index connection, failing once the rows are in and the ledger is next."""

    def __init__(self, real: duckdb.DuckDBPyConnection, error: Exception) -> None:
        self._real = real
        self._error = error

    def execute(self, sql: str, *args: Any) -> Any:
        if sql.startswith("INSERT INTO _ingested"):
            raise self._error
        return self._real.execute(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


@pytest.mark.parametrize(
    "error",
    [duckdb.Error("database gone"), OSError("disk full"), MemoryError(), pa.ArrowMemoryError()],
)
def test_a_group_that_fails_after_its_rows_leaves_nothing_and_is_scanned_again(
    tmp_path: Path, error: Exception
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    single = _one_at_a_time(channels_dir, files)
    index = _open(channels_dir)
    try:
        real = index._index_db
        assert real is not None
        index._index_db = _FailsAtTheLedger(real, error)  # type: ignore[assignment]
        with pytest.raises(type(error)):
            index._scan_disk()
        with pytest.raises(type(error)):
            index.ingest_segment(next(f for f in files if f.stem.startswith("volts_")))
        index._index_db = real
        assert real.execute("SELECT count(*) FROM channel_index").fetchall() == [(0,)]
        assert real.execute("SELECT count(*) FROM _ingested").fetchall() == [(0,)]
        assert index_module._index_epoch.get_scan_watermark(real) is None
        index._scan_disk()
        assert _contents(index) == single
    finally:
        index.close()
