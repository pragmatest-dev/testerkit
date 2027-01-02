"""One growing file for each channel stream, session and writer (#199): how it ends, and
how the index, ``query`` and ``data prune`` read it while it grows."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data import _append_file
from testerkit.data._append_file import (
    PROCESS_KEY,
    AppendWriter,
    WritingProcess,
    append_file_may_be_written,
    read_append,
)
from testerkit.data.channels import index as index_module
from testerkit.data.channels import store as store_module
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.models import CHANNEL_SCHEMA_VERSION
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog, event_file_may_be_written
from testerkit.data.retention import KEPT_HALF_WRITTEN, PruneNotes, prune_all
from testerkit.replication import read_closed_channel_segments


def _files(data_dir: Path) -> list[Path]:
    return sorted(
        (data_dir / "channels").glob("*/*.arrow"),
        key=lambda p: (p.parent.name, int(p.stem.rsplit("_", 1)[1])),
    )


def _store(data_dir: Path, **kwargs) -> ChannelStore:
    store = ChannelStore(data_dir, kwargs.pop("session_id", None) or uuid4(), **kwargs)
    store.open()
    return store


@pytest.fixture
def index(tmp_path: Path) -> Iterator[ChannelIndex]:
    (tmp_path / "channels").mkdir()
    opened = ChannelIndex(tmp_path / "channels")
    opened.open()
    yield opened
    opened.close()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    return tmp_path / "data"


def _rows(index: ChannelIndex, channel: str = "vout") -> pa.Table:
    return index.query(channel, session_id=None, start=None, end=None, last_n=None, max_points=None)


def _offsets(index: ChannelIndex) -> list[int]:
    return sorted(_rows(index).column("sample_offset").to_pylist())


def _ledger(index: ChannelIndex) -> list[tuple[str, int, bool]]:
    assert index._index_db is not None
    rows = index._index_db.execute(
        "SELECT path, row_count, finished FROM _ingested ORDER BY path"
    ).fetchall()
    return [(Path(p).name.rsplit("_", 1)[1], n, done) for p, n, done in rows]


def test_a_stream_makes_one_file_per_writer_and_day(tmp_path: Path) -> None:
    store = _store(tmp_path, flush_threshold=100)
    for i in range(10):
        store.write_many("vout", [float(i * 100 + j) for j in range(100)])
    store.close()

    (path,) = _files(tmp_path)
    assert path.name.endswith("_0.arrow")
    found = read_append(path)
    assert found is not None and found.closed and len(found.batches) == 10
    assert found.table().column("sample_offset").to_pylist() == list(range(1000))


def test_an_open_channel_file_names_its_process(tmp_path: Path) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 1.0)
    (path,) = _files(tmp_path)
    found = read_append(path)
    assert found is not None and not found.closed and len(found.batches) == 1
    process = WritingProcess.model_validate_json(found.schema.metadata[PROCESS_KEY])
    assert process.pid == os.getpid()
    assert append_file_may_be_written(path)
    store.close()
    assert not append_file_may_be_written(path)


def _crashed_writer(data_dir: Path, session: UUID) -> Path:
    """Three samples and half a batch, of a process that is gone: its header names a
    process id no process has, and the file is never ended."""
    gone = WritingProcess(pid=999_999_999, started_at=datetime.now(UTC))
    with pytest.MonkeyPatch.context() as patched:
        header = {PROCESS_KEY: gone.model_dump_json().encode()}
        patched.setattr(store_module, "_process_header", lambda: header)
        store = _store(data_dir, session_id=session, flush_threshold=1)
        for i in range(3):
            store.write("vout", float(i))
    (path,) = _files(data_dir)
    with path.open("ab") as f:  # a batch half written
        f.write(b"\xff\xff\xff\xff\x40\x01\x00\x00half")
    return path


def test_a_crashed_writers_file_is_read_as_far_as_it_got(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = uuid4()
    path = _crashed_writer(project, session)
    assert not append_file_may_be_written(path)

    index = ChannelIndex(project / "channels")
    with pytest.warns(UserWarning, match="cut off or damaged"):
        index.open()
    assert _offsets(index) == [0, 1, 2]
    assert _ledger(index) == [("0.arrow", 3, False)]  # read, and not finished for good
    index.close()
    assert read_closed_channel_segments(project / "channels", set()) == []

    again = _store(project, session_id=session, flush_threshold=1)
    again.write("vout", 9.0)
    again.close()
    assert [p.name.rsplit("_", 1)[1] for p in _files(project)] == ["0.arrow", "0.arrow"]

    # by age, as any finished file
    old = project / "channels" / (date.today() - timedelta(days=60)).isoformat()
    path.parent.rename(old)
    removed = prune_all(project, "30d", data_types=("channels",))["channels"]
    assert old / path.name in removed


def test_a_reused_process_id_is_not_the_writer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 1.0)
    (path,) = _files(tmp_path)
    monkeypatch.setattr(_append_file, "_may_be_writer", lambda pid, path: False)
    assert not append_file_may_be_written(path)
    # not enough to take the file as finished: it can be a writer after all
    assert read_closed_channel_segments(tmp_path / "channels", set()) == []
    store.close()
    (segment,) = read_closed_channel_segments(tmp_path / "channels", set())
    assert segment.table.num_rows == 1


def test_the_same_writer_opening_the_stream_again_takes_the_next_number(tmp_path: Path) -> None:
    session = uuid4()
    log = EventLog(tmp_path / "events", session)
    for value in (1.0, 2.0):
        store = _store(tmp_path, session_id=session, event_log=log)
        store.write("vout", value)
        store.close()
    log.close()
    assert [p.name.rsplit("_", 1)[1] for p in _files(tmp_path)] == ["0.arrow", "1.arrow"]


def test_the_date_change_ends_the_file_and_the_next_is_in_the_new_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: ChannelIndex
) -> None:
    today = datetime.now(UTC).date()
    first, second = (today - timedelta(days=60)).isoformat(), today.isoformat()
    monkeypatch.setattr(store_module, "utc_today", lambda: first)
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 1.0)
    index._scan_disk()
    monkeypatch.setattr(store_module, "utc_today", lambda: second)
    store.write("vout", 2.0)

    old, new = _files(tmp_path)
    assert (old.parent.name, old.name.rsplit("_", 1)[1]) == (first, "0.arrow")
    assert (new.parent.name, new.name.rsplit("_", 1)[1]) == (second, "1.arrow")
    assert read_append(old).closed and not read_append(new).closed  # type: ignore[union-attr]
    index._scan_disk()
    assert _offsets(index) == [0, 1]
    assert _ledger(index) == [("0.arrow", 1, True), ("1.arrow", 1, False)]
    store.close()


def test_floats_after_integers_start_the_next_file(tmp_path: Path, index: ChannelIndex) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 1)
    store.write("vout", 2.5)
    assert store.query("vout").column("value").to_pylist() == [1.0, 2.5]
    store.close()
    ints, floats = (read_append(p) for p in _files(tmp_path))
    assert ints is not None and floats is not None and ints.closed and floats.closed
    assert ints.schema.field("value").type == pa.int64()
    assert floats.schema.field("value").type == pa.float64()
    index._scan_disk()
    assert _offsets(index) == [0, 1]


def test_a_new_record_field_starts_the_next_file(tmp_path: Path) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("state", {"a": 1.0})
    store.write("state", {"a": 2.0, "b": 3.0})
    first, second = (read_append(p) for p in _files(tmp_path))
    assert first is not None and second is not None and first.closed
    assert first.schema.field("value").type.names == ["a"]
    assert second.schema.field("value").type.names == ["a", "b"]
    store.close()


def test_a_failed_write_continues_in_the_next_file_without_repeats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: ChannelIndex
) -> None:
    store = _store(tmp_path, flush_threshold=2)
    store.write("vout", 0.0)
    store.write("vout", 1.0)
    real = AppendWriter.write_batch

    def torn(self: AppendWriter, batch: pa.RecordBatch) -> None:
        self._sink.write(b"\xff\xff\xff\xff\x40\x01\x00\x00half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(AppendWriter, "write_batch", torn)
    store.write("vout", 2.0)
    with pytest.raises(OSError):
        store.write("vout", 3.0)
    monkeypatch.setattr(AppendWriter, "write_batch", real)
    store.write("vout", 4.0)
    assert store.query("vout").column("sample_offset").to_pylist() == [0, 1, 2, 3, 4]
    store.close()

    assert [p.name.rsplit("_", 1)[1] for p in _files(tmp_path)] == ["0.arrow", "1.arrow"]
    assert not append_file_may_be_written(_files(tmp_path)[0])  # a later file exists
    with pytest.warns(UserWarning, match="cut off or damaged"):
        index._scan_disk()
    assert _offsets(index) == [0, 1, 2, 3, 4]


def test_every_cut_of_the_last_batch_gives_only_complete_batches(tmp_path: Path) -> None:
    store = _store(tmp_path, flush_threshold=2)
    store.write_many("vout", [0.0, 1.0])
    store.write_many("vout", [2.0, 3.0])
    (path,) = _files(tmp_path)
    data = path.read_bytes()
    found = read_append(path)
    assert found is not None and len(found.offsets) == 2
    cut = tmp_path / "cut.arrow"
    for size in range(found.offsets[0], found.offsets[1]):
        cut.write_bytes(data[:size])
        part = read_append(cut)
        assert part is not None and part.table().num_rows == 2 and not part.closed
        assert part.offset == found.offsets[0]
    store.close()


def test_readers_racing_the_writer_see_each_sample_once(
    tmp_path: Path, index: ChannelIndex
) -> None:
    store = _store(tmp_path, flush_threshold=3)
    done = threading.Event()
    seen: list[list[int]] = []
    failures: list[BaseException] = []

    def _notify() -> None:
        while not done.is_set():
            for path in _files(tmp_path):
                index.ingest_segment(path)

    def _scan() -> None:
        while not done.is_set():
            index._scan_disk()

    def _query() -> None:
        while not done.is_set():
            seen.append(store.query("vout").column("sample_offset").to_pylist())

    def _guarded(work) -> None:
        try:
            work()
        except BaseException as exc:  # noqa: BLE001 - reported by the test
            failures.append(exc)

    store.write("vout", 0.0)
    threads = [threading.Thread(target=_guarded, args=(w,)) for w in (_notify, _scan, _query)]
    for thread in threads:
        thread.start()
    for i in range(1, 200):
        store.write("vout", float(i))
    done.set()
    for thread in threads:
        thread.join()
    store.close()

    assert failures == []
    assert all(offsets == list(range(len(offsets))) for offsets in seen)
    index._scan_disk()
    assert _offsets(index) == list(range(200))


def test_reading_on_by_byte_position_matches_a_cold_rebuild(tmp_path: Path) -> None:
    channels = tmp_path / "channels"
    channels.mkdir()
    store = _store(tmp_path, flush_threshold=2)
    warm = ChannelIndex(channels)
    warm.open()
    for i in range(6):
        store.write("vout", float(i))
        for path in _files(tmp_path):
            warm.ingest_segment(path)
    warm.close()  # restarted in the middle of the file
    warm = ChannelIndex(channels)
    warm.open()
    for i in range(6, 10):
        store.write("vout", float(i))
    store.close()
    warm._scan_disk()
    columns = ["sample_offset", "value", "received_at"]
    read_on = _rows(warm).select(columns).to_pylist()
    registry = warm.query_registry().drop_columns(["last_updated_at"]).to_pylist()
    warm.close()

    for built in channels.glob("_index*"):
        built.unlink()
    cold = ChannelIndex(channels)
    cold.open()
    assert _rows(cold).select(columns).to_pylist() == read_on
    assert cold.query_registry().drop_columns(["last_updated_at"]).to_pylist() == registry
    assert [r["sample_offset"] for r in read_on] == list(range(10))
    cold.close()


def _per_flush_file(data_dir: Path, offsets: list[int], *, number: int, cut: int = 0) -> Path:
    """A file as 0.7 wrote it: no process entry, written and closed at once."""
    day = data_dir / "channels" / "2026-10-02"
    day.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    table = pa.table(
        {
            "received_at": pa.array([now] * len(offsets), pa.timestamp("us", tz="UTC")),
            "value": [float(o) for o in offsets],
            "session_id": ["0123abcd"] * len(offsets),
            "sample_offset": pa.array(offsets, pa.int64()),
        }
    ).replace_schema_metadata({b"schema_version": CHANNEL_SCHEMA_VERSION.encode()})
    path = day / f"vout_0123abcd_{number}.arrow"
    with ipc.new_stream(str(path), table.schema) as writer:
        writer.write_table(table)
    if cut:
        path.write_bytes(path.read_bytes()[:-cut])
    return path


def test_a_cut_off_file_without_a_process_entry_is_left_for_later(
    tmp_path: Path, index: ChannelIndex
) -> None:
    whole = _per_flush_file(tmp_path, [0, 1], number=0)
    _per_flush_file(tmp_path, [2, 3], number=1, cut=40)
    with pytest.warns(UserWarning, match="cut off or damaged"):
        index._scan_disk()
    assert _ledger(index) == [("0.arrow", 2, True)]
    assert not append_file_may_be_written(whole)
    assert [s.rel_path for s in read_closed_channel_segments(tmp_path / "channels", set())] == [
        "2026-10-02/vout_0123abcd_0.arrow"
    ]
    _per_flush_file(tmp_path, [2, 3], number=1)  # its writer finished it
    index._scan_disk()
    assert _offsets(index) == [0, 1, 2, 3]


def test_a_file_the_system_cannot_read_is_retried_not_taken_as_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = EventLog(tmp_path / "events", uuid4())
    log.flush()
    path = next((tmp_path / "events").glob("*/*.arrow"), None) or log.path
    real = pa.OSFile

    def refuse(name: str, mode: str = "r"):
        if name.endswith(".arrow"):
            raise PermissionError(13, "Permission denied", name)
        return real(name, mode)

    monkeypatch.setattr(pa, "OSFile", refuse)
    with pytest.raises(PermissionError):
        read_append(path)
    assert event_file_may_be_written(path)
    assert append_file_may_be_written(path)
    monkeypatch.setattr(pa, "OSFile", real)
    log.close()


@pytest.mark.parametrize("uploads", [False, True])
def test_prune_keeps_a_file_that_may_be_written(
    project: Path, monkeypatch: pytest.MonkeyPatch, uploads: bool
) -> None:
    if uploads:
        (project / "events").mkdir(parents=True)
        (project / "events" / "_forward_watermarks.json").write_text('{"events": "2026-01-01"}')
    old = (date.today() - timedelta(days=60)).isoformat()
    monkeypatch.setattr(store_module, "utc_today", lambda: old)
    store = _store(project, flush_threshold=1)
    store.write("vout", 1.0)
    (path,) = _files(project)

    notes = PruneNotes()
    result = prune_all(project, "30d", data_types=("channels",), notes=notes)
    assert path.exists() and result["channels"] == []
    assert notes.kept_channels == {KEPT_HALF_WRITTEN: [path]}
    store.close()


def test_a_long_file_is_indexed_in_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: ChannelIndex
) -> None:
    store = _store(tmp_path, flush_threshold=1)
    for i in range(5):
        store.write("vout", float(i))
    (path,) = _files(tmp_path)
    part = read_append(path, max_bytes=1)
    assert part is not None and part.cut and len(part.batches) == 1
    store.close()
    monkeypatch.setattr(index_module, "_GROUP_BYTES", 1)
    index._scan_disk()
    assert _offsets(index) == list(range(5))
    assert _ledger(index) == [("0.arrow", 5, True)]


def test_a_damaged_batch_leaves_the_ones_before_it(tmp_path: Path) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("label", "good")
    store.write("label", "spoiled")
    (path,) = _files(tmp_path)
    path.write_bytes(path.read_bytes().replace(b"spoiled", b"\xff\xfeoiled"))
    found = read_append(path)
    assert found is not None and found.table().column("value").to_pylist() == ["good"]
    store.close()


def test_an_unreadable_0_7_event_segment_with_a_later_one_is_not_being_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "session-999999999_0001.arrow"
    first.write_bytes(b"x")
    (tmp_path / "session-999999999_0002.arrow").write_bytes(b"x")

    def refuse(name: str, mode: str = "r"):
        raise PermissionError(13, "Permission denied", name)

    monkeypatch.setattr(pa, "OSFile", refuse)
    assert not event_file_may_be_written(first)


def test_a_failed_first_write_leaves_no_file_and_keeps_the_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path, flush_threshold=1)
    real = AppendWriter.write_batch

    def full(self: AppendWriter, batch: pa.RecordBatch) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(AppendWriter, "write_batch", full)
    for i in range(3):
        with pytest.raises(OSError):
            store.write("vout", float(i))
        assert _files(tmp_path) == []
    monkeypatch.setattr(AppendWriter, "write_batch", real)
    store.write("vout", 3.0)
    assert store.query("vout").column("sample_offset").to_pylist() == [0, 1, 2, 3]
    store.close()
    assert [p.name.rsplit("_", 1)[1] for p in _files(tmp_path)] == ["0.arrow"]


def test_a_deleted_open_file_is_not_looked_at_again(tmp_path: Path, index: ChannelIndex) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 1.0)
    index._scan_disk()
    assert _ledger(index) == [("0.arrow", 1, False)]
    (path,) = _files(tmp_path)
    path.rename(tmp_path / "moved")
    index._scan_disk()
    assert _ledger(index) == [("0.arrow", 1, True)]
    store.close()


def test_a_later_file_is_looked_for_from_the_files_own_day_on(tmp_path: Path) -> None:
    def touch(day: str, number: int) -> Path:
        (tmp_path / day).mkdir(exist_ok=True)
        path = tmp_path / day / f"vout_0123abcd_{number}.arrow"
        path.touch()
        return path

    first = touch("2027-03-02", 0)
    earlier = touch("2027-03-01", 1)
    assert not _append_file.has_later_file(first)
    earlier.rename(touch("2027-03-03", 1))
    assert _append_file.has_later_file(first)


def _dead_process(patched: pytest.MonkeyPatch) -> None:
    """New files name a process that is not running, though their writer goes on: what a
    clock set forward, or a look from another computer, makes of a live writer."""
    gone = WritingProcess(pid=999_999_999, started_at=datetime.now(UTC))
    header = {PROCESS_KEY: gone.model_dump_json().encode()}
    patched.setattr(store_module, "_process_header", lambda: header)


def test_a_writer_judged_gone_has_what_it_writes_later_indexed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, index: ChannelIndex
) -> None:
    _dead_process(monkeypatch)
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 0.0)
    index._scan_disk()
    assert _ledger(index) == [("0.arrow", 1, False)]
    store.write("vout", 1.0)
    index._scan_disk()
    assert _offsets(index) == [0, 1]
    store.close()
    index._scan_disk()
    assert _ledger(index) == [("0.arrow", 2, True)]


def test_a_flush_is_one_batch_also_when_its_write_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _store(tmp_path, flush_threshold=4)

    def write(first: int) -> None:
        store.write_many("vout", [float(first), float(first + 1)])

    write(0)
    write(2)
    write(4)
    real = AppendWriter.write_batch

    def torn(self: AppendWriter, batch: pa.RecordBatch) -> None:
        self._sink.write(b"\xff\xff\xff\xff\x40\x01\x00\x00half")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(AppendWriter, "write_batch", torn)
    with pytest.raises(OSError):
        write(6)
    monkeypatch.setattr(AppendWriter, "write_batch", real)
    write(8)
    store.close()

    found = [read_append(path) for path in _files(tmp_path)]
    values = [[b.column("value").to_pylist() for b in f.batches] for f in found if f]
    assert values == [[[0.0, 1.0, 2.0, 3.0]], [[4.0, 5.0, 6.0, 7.0, 8.0, 9.0]]]


def test_a_write_does_not_wait_for_a_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = _store(tmp_path, flush_threshold=1)
    store.write("vout", 0.0)
    store.write("vout", 1.0)
    reading, written = threading.Event(), threading.Event()
    real = store_module.read_append

    def waiting(path: Path, *args):
        reading.set()
        written.wait(10)
        return real(path, *args)

    monkeypatch.setattr(store_module, "read_append", waiting)
    (writer,) = store._writers.values()
    tables: list[pa.Table] = []
    reader = threading.Thread(target=lambda: tables.extend(writer.read_tables()))
    reader.start()
    assert reading.wait(5)
    other = threading.Thread(target=lambda: store.write("vout", 2.0))
    other.start()
    other.join(5)
    held = other.is_alive()
    written.set()
    reader.join(5)
    other.join(5)
    store.close()
    assert not held
    # what was written while it read is left out
    assert [v for t in tables for v in t.column("sample_offset").to_pylist()] == [0, 1]


def test_the_may_be_written_check_reads_no_batch_of_a_dead_writers_file(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _crashed_writer(project, uuid4())

    def read(*args, **kwargs):
        raise AssertionError("the file was read")

    monkeypatch.setattr(_append_file, "read_append", read)
    assert not append_file_may_be_written(path)
