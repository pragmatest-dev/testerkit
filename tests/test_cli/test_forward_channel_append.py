"""``testerkit forward`` reading channel files as they grow (#199): it sends a file in parts,
from a byte position in its cursor. The HTTP POST is replaced by a server that keeps, for each
stream, the rows past the highest ``sample_offset`` it holds."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pytest
from pydantic import BaseModel, Field

from testerkit import replication
from testerkit.cli import forward_cmd
from testerkit.cli.forward_cmd import ChannelsCursor, ForwardBatchPolicy
from testerkit.data._append_file import PROCESS_KEY, AppendWriter, WritingProcess
from testerkit.data.channels import store as store_module
from testerkit.data.channels.store import ChannelStore
from testerkit.data.retention import (
    FORWARD_CHANNELS_MARK,
    KEPT_NOT_SENT,
    PruneNotes,
    prune_all,
)


class Server:
    def __init__(self) -> None:
        self.posts: list[tuple[str, list[int]]] = []  # (range, offsets offered)
        self.stored: list[int] = []
        self._top: dict[str, int] = {}
        self.metadata: list[dict[bytes, bytes]] = []

    def post(self, url, token, channel_id, table, *, rel_path, timeout):
        offsets = table.column("sample_offset").to_pylist()
        self.posts.append((rel_path.rsplit("_", 1)[1].removesuffix(".arrow"), offsets))
        self.metadata.append(table.schema.metadata)
        stream = rel_path.rsplit("_", 1)[0]
        kept = [o for o in offsets if o > self._top.get(stream, -1)]
        self._top[stream] = max([self._top.get(stream, -1), *kept])
        self.stored.extend(kept)
        return {"row_count": len(kept)}

    @property
    def ranges(self) -> list[str]:
        return [name for name, _ in self.posts]


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Server:
    fake = Server()
    monkeypatch.setattr(forward_cmd, "_post_channel_segment", fake.post)
    return fake


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data" / "channels").mkdir(parents=True)
    return tmp_path / "data"


@pytest.fixture
def store(data: Path) -> Iterator[ChannelStore]:
    opened = ChannelStore(data, uuid4(), flush_threshold=100)
    opened.open()
    yield opened
    opened.close()


def _write(store: ChannelStore, first: int, count: int) -> None:
    """``count`` samples in batches of 50, written to the file at once."""
    for start in range(first, first + count, 50):
        store.write_many("vout", [float(i) for i in range(start, start + 50)])
    for writer in store._writers.values():
        writer._timer_flush()


def _cursor_path(data: Path) -> Path:
    return data / "channels" / "_forward_cursor.json"


def _forward(data: Path, **kwargs) -> dict | None:
    kwargs.setdefault("flush_all", True)
    return forward_cmd._forward_channels_once(
        data / "channels", _cursor_path(data), "http://x", "tk", timeout=5.0, **kwargs
    )


def _cursor(data: Path) -> ChannelsCursor:
    return forward_cmd._load_channels_cursor(_cursor_path(data))


def test_a_growing_file_is_sent_in_parts_from_the_saved_position(
    data: Path, store: ChannelStore, server: Server
) -> None:
    _write(store, 0, 100)
    _forward(data)
    ((stream, hwm),) = _cursor(data).streams.items()
    assert hwm == -1 and _cursor(data).positions[stream] > 0

    _write(store, 100, 100)
    _forward(data)
    assert server.ranges == ["000000-000099", "000100-000199"]
    assert PROCESS_KEY not in server.metadata[0]

    store.close()
    _forward(data)  # nothing but the end marker is left
    assert server.ranges == ["000000-000099", "000100-000199"]
    assert _cursor(data).streams == {stream: 0}
    assert _cursor(data).positions == {}


def test_a_forwarder_that_dies_before_saving_sends_the_grown_range(
    data: Path, store: ChannelStore, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(store, 0, 100)
    with monkeypatch.context() as patched:

        def dies(path: Path, cursor: ChannelsCursor) -> None:
            raise OSError("switched off")

        patched.setattr(forward_cmd, "_save_channels_cursor", dies)
        with pytest.raises(OSError):
            _forward(data)
    assert not _cursor_path(data).exists()

    _write(store, 100, 50)
    _forward(data)
    assert server.ranges == ["000000-000099", "000000-000149"]
    assert server.stored == list(range(150))


class _CursorBefore(BaseModel):
    """The cursor model of the version before this one."""

    version: int = 2
    streams: dict[str, int] = Field(default_factory=dict)


def test_the_cursor_is_read_both_ways(data: Path, store: ChannelStore, server: Server) -> None:
    _write(store, 0, 100)
    store.close()
    _forward(data)
    ((stream, _),) = _cursor(data).streams.items()
    # written before: no positions
    _cursor_path(data).write_text(json.dumps({"version": 2, "streams": {stream: 0}}))
    assert _cursor(data).positions == {}
    assert _forward(data) is None

    again = ChannelStore(data, uuid4(), flush_threshold=100)
    again.open()
    _write(again, 0, 100)
    _forward(data)
    old = _CursorBefore.model_validate_json(_cursor_path(data).read_bytes())
    (growing,) = set(old.streams) - {stream}
    assert old.streams == {stream: 0, growing: -1}  # it sends the growing file again, whole
    again.close()


def test_a_large_file_is_cut_between_batches(
    data: Path, store: ChannelStore, server: Server
) -> None:
    _write(store, 0, 300)
    store.close()
    _forward(data, policy=ForwardBatchPolicy(channel_flush_bytes=1))
    assert server.ranges == [f"{n:06d}-{n + 99:06d}" for n in range(0, 300, 100)]  # 100 a write
    assert server.stored == list(range(300))
    assert _cursor(data).positions == {}


def test_a_slow_growing_file_is_due_by_the_age_of_its_oldest_sample(
    data: Path, store: ChannelStore, server: Server
) -> None:
    _write(store, 0, 50)
    (path,) = (data / "channels").glob("*/*.arrow")
    later = time.time() + 120
    os.utime(path, (later, later))  # just written to, as far as the clock below knows
    policy = ForwardBatchPolicy(channel_flush_age_seconds=200)
    assert _forward(data, flush_all=False, clock=lambda: later, policy=policy) is None
    assert _forward(data, flush_all=False, clock=lambda: later) is not None
    assert server.stored == list(range(50))


def test_the_scanner_sees_a_file_grow_in_an_unchanged_folder(
    data: Path, store: ChannelStore
) -> None:
    _write(store, 0, 50)
    (path,) = (data / "channels").glob("*/*.arrow")
    old = time.time() - 3600
    os.utime(path.parent, (old, old))
    scanner = replication.ChannelScanner()
    ((first,),) = scanner.streams(data / "channels").values()
    _write(store, 50, 50)
    ((second,),) = scanner.streams(data / "channels").values()
    assert second.size > first.size


def test_a_new_day_and_floats_are_each_sent(
    data: Path, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "utc_today", lambda: "2027-03-01")
    store = ChannelStore(data, uuid4(), flush_threshold=1)
    store.open()
    store.write("vout", 1)
    store.write("vout", 2.5)
    monkeypatch.setattr(store_module, "utc_today", lambda: "2027-03-02")
    store.write("vout", 3.5)
    _forward(data)
    assert sorted(server.stored) == [0, 1, 2]
    assert [len(offsets) for _, offsets in server.posts] == [1, 1, 1]
    cursor = _cursor(data)
    # day one: files 0 and 1 are done; day two: file 2 is partly sent
    assert sorted(cursor.streams.values()) == [1, 1]
    assert len(cursor.positions) == 1
    store.close()


def _dead_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """New files name a process that is not running."""
    gone = WritingProcess(pid=999_999_999, started_at=datetime.now(UTC))
    header = {PROCESS_KEY: gone.model_dump_json().encode()}
    monkeypatch.setattr(store_module, "_process_header", lambda: header)


def test_a_writer_judged_gone_is_not_left_behind(
    data: Path, store: ChannelStore, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _dead_process(monkeypatch)
    _write(store, 0, 100)
    _forward(data)
    ((stream, hwm),) = _cursor(data).streams.items()
    assert hwm == -1 and _cursor(data).positions[stream] > 0
    _write(store, 100, 100)
    _forward(data)
    assert server.stored == list(range(200))
    store.close()
    _forward(data)
    assert _cursor(data).streams == {stream: 0}


def test_a_torn_file_with_a_later_one_is_sent_as_far_as_it_reads(
    data: Path,
    store: ChannelStore,
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _write(store, 0, 100)
    _tear(store, 100, monkeypatch)
    with caplog.at_level("WARNING", logger="testerkit.forward"):
        _forward(data)
        _forward(data)

    assert server.stored == list(range(200))
    said = [r for r in caplog.records if "cannot be read to its end" in r.getMessage()]
    assert len(said) == 1
    assert list(_cursor(data).streams.values()) == [0]  # the later file is still open
    passed = (data / "channels" / "_forward_passed_over.json").read_text()
    assert list(json.loads(passed)["skipped"].values()) == [[0]]


def test_prune_deletes_a_dead_writers_file_once_all_of_it_is_sent(
    data: Path, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    (data / "events").mkdir()
    (data / "events" / "_forward_watermarks.json").write_text('{"events": "2026-01-01"}')
    old = (date.today() - timedelta(days=60)).isoformat()
    monkeypatch.setattr(store_module, "utc_today", lambda: old)
    _dead_process(monkeypatch)
    store = ChannelStore(data, uuid4(), flush_threshold=100)
    store.open()
    _write(store, 0, 100)
    (path,) = (data / "channels").glob("*/*.arrow")

    notes = PruneNotes()
    assert prune_all(data, "30d", data_types=("channels",), notes=notes)["channels"] == []
    assert notes.kept_channels == {KEPT_NOT_SENT: [path]}
    _forward(data)
    assert prune_all(data, "30d", data_types=("channels",))["channels"] == [path]


def test_prune_keeps_a_partly_sent_file_and_deletes_one_all_sent(
    data: Path, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    (data / "events").mkdir()
    (data / "events" / "_forward_watermarks.json").write_text('{"events": "2026-01-01"}')
    old = (date.today() - timedelta(days=60)).isoformat()
    monkeypatch.setattr(store_module, "utc_today", lambda: old)
    store = ChannelStore(data, uuid4(), flush_threshold=100)
    store.open()
    _write(store, 0, 100)
    _forward(data)
    _write(store, 100, 100)
    store.close()
    (path,) = (data / "channels").glob("*/*.arrow")

    notes = PruneNotes()
    assert prune_all(data, "30d", data_types=("channels",), notes=notes)["channels"] == []
    assert notes.kept_channels == {KEPT_NOT_SENT: [path]}

    _forward(data)
    assert prune_all(data, "30d", data_types=("channels",))["channels"] == [path]
    assert server.stored == list(range(200))


def test_batches_are_read_from_a_byte_position(data: Path, store: ChannelStore) -> None:
    _write(store, 0, 100)
    _write(store, 100, 100)
    ((file,),) = replication.ChannelScanner().streams(data / "channels").values()
    whole = replication.read_channel_file(file)
    assert whole is not None
    rest = replication.read_channel_file(file, whole.offsets[0])
    assert rest is not None
    assert rest.table().column("sample_offset").to_pylist() == list(range(100, 200))
    assert pa.concat_tables([whole.table().slice(100)]).equals(rest.table())


def test_the_folder_of_a_file_sent_in_part_is_read_again(
    data: Path, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = (date.today() - timedelta(days=60)).isoformat()
    monkeypatch.setattr(store_module, "utc_today", lambda: old)
    store = ChannelStore(data, uuid4(), flush_threshold=100)
    store.open()
    _write(store, 0, 100)
    _forward(data)
    marks = data / "events" / "_forward_watermarks.json"
    marks.parent.mkdir(exist_ok=True)
    later = date.today() + timedelta(days=3)
    marks.write_text(json.dumps({FORWARD_CHANNELS_MARK: later.isoformat()}))
    window = forward_cmd._channels_window(
        data / "channels", marks, _cursor_path(data), use_cursor=True
    )
    assert window.folders == [data / "channels" / old]
    store.close()


def _tear(store: ChannelStore, first: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """A write that fails with a part of it in the file: the samples go into the next one."""
    real = AppendWriter.write_batch

    def torn(self: AppendWriter, batch: pa.RecordBatch) -> None:
        self._sink.write(b"\xff\xff\xff\xff\x40\x01\x00\x00half")
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr(AppendWriter, "write_batch", torn)
        with pytest.raises(OSError):
            store.write_many("vout", [float(i) for i in range(first, first + 100)])
    assert AppendWriter.write_batch is real
    for writer in store._writers.values():
        writer._timer_flush()


def test_a_noted_torn_file_is_read_again_only_when_it_changed(
    data: Path, store: ChannelStore, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write(store, 0, 100)
    _tear(store, 100, monkeypatch)
    _forward(data)
    reads: list[int] = []
    real = forward_cmd.read_channel_file

    def counted(file, start=0, *, max_bytes=None):
        reads.append(file.seq)
        return real(file, start, max_bytes=max_bytes)

    monkeypatch.setattr(forward_cmd, "read_channel_file", counted)
    _forward(data)
    assert 0 in reads
    reads.clear()
    _forward(data)
    _forward(data)
    assert 0 not in reads
    (path,) = (data / "channels").glob("*/*_0.arrow")
    os.utime(path, (time.time() + 5, time.time() + 5))
    _forward(data)
    assert 0 in reads


def test_a_noted_file_is_sent_in_parts(
    data: Path, store: ChannelStore, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    for start in (0, 100):
        store.write_many("vout", list(range(start, start + 100)))
    store.write_many("vout", [float(i) + 0.5 for i in range(200, 300)])  # the next file
    real = forward_cmd.read_channel_file

    def unreadable(file, start=0, *, max_bytes=None):
        return None if file.seq == 0 else real(file, start, max_bytes=max_bytes)

    with monkeypatch.context() as patched:
        patched.setattr(forward_cmd, "read_channel_file", unreadable)
        _forward(data, clock=lambda: time.time() + 3600)
    assert server.ranges == ["000200-000299"]
    server.posts.clear()
    _forward(data, policy=ForwardBatchPolicy(channel_flush_bytes=1))
    assert server.ranges == ["000000-000099", "000100-000199"]
    passed = json.loads((data / "channels" / "_forward_passed_over.json").read_text())
    assert not any(passed["skipped"].values())
