"""Reading two writers of one channel in one session: index, query, links, 0.7 data."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pytest

from testerkit.data.backends.parquet import load_ref
from testerkit.data.channels import flight_manager
from testerkit.data.channels.client import ChannelClient
from testerkit.data.channels.models import WRITER_KEY_METADATA, ChannelSample
from testerkit.data.channels.store import ChannelStore
from testerkit.data.channels.window import dedup_on_sample_offset
from testerkit.data.data_dir import channels_folder, resolve_data_dir
from testerkit.mcp.tools import channels_query, list_stream_writers
from testerkit.replication import parse_channel_segment_path, read_closed_channel_segments
from tests.test_data.file_per_flush import file_per_flush  # noqa: F401 - the fixture


def _write(data_dir: Path) -> tuple[list[ChannelStore], list[str]]:
    """Two writers of one session, 12 and then 12 samples of ``vout``, and each one's link."""
    session = uuid4()
    stores = [ChannelStore(data_dir, session, flush_threshold=1) for _ in range(2)]
    links = []
    for base, store in zip((0.0, 100.0), stores, strict=True):
        store.open()
        links.append(store.write_many("vout", [base + i for i in range(12)]))
        store.write("vout", base + 12)  # file number 1, after 0
        for i in range(13, 20):
            store.write("vout", base + i)
        store.close()
    return stores, links


def test_a_reader_keeps_both_writers_and_links_name_one(tmp_path: Path) -> None:
    (first, second), links = _write(tmp_path)
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        assert reader.query("vout").num_rows == 40
        assert reader.query("vout", last_n=30).num_rows == 30
        mine = reader.query("vout", writer_key=first.writer_key[:8])
        assert sorted(mine.column("value").to_pylist()) == [float(i) for i in range(20)]
        assert reader.query("vout", writer_key=second.writer_key, last_n=3).num_rows == 3
        assert "writer_key" not in mine.column_names
        keyed = reader.query("vout", keep_wiring=True)
        assert set(keyed.column("writer_key").to_pylist()) == {first.writer_key, second.writer_key}
        for link, base in zip(links, (0.0, 100.0), strict=True):
            rows = load_ref(link, channel_store=reader).column("value").to_pylist()
            assert sorted(rows) == [base + i for i in range(20)]
        one = first.link(next(iter(first.next_offsets())), 3)
        assert load_ref(one, channel_store=reader).column("value").to_pylist() == [3.0]
        # a link without a writer, as TesterKit 0.7 wrote it, reads every writer
        every = load_ref(one.split("&writer_key=")[0], channel_store=reader)
        assert sorted(every.column("value").to_pylist()) == [3.0, 103.0]
    finally:
        reader.close()


def test_an_empty_writer_filter_reads_only_the_data_with_no_writer(tmp_path: Path) -> None:
    """A file with no writer in its metadata, named the new way or not, is writer ``""``,
    as TesterKit 0.7 data; ``writer_key=""`` reads those rows and no filter reads all."""
    (first, second), _ = _write(tmp_path)
    for path in (tmp_path / "channels").glob(f"*/*-{first.writer_key[:8]}_*.arrow"):
        table = pa.ipc.open_stream(pa.BufferReader(path.read_bytes())).read_all()
        metadata = {k: v for k, v in table.schema.metadata.items() if k != WRITER_KEY_METADATA}
        with pa.ipc.new_stream(path, table.schema.with_metadata(metadata)) as out:
            out.write_table(table.replace_schema_metadata(metadata))
    reader = ChannelStore(tmp_path, uuid4(), index=True)
    reader.open()
    try:
        assert reader.query("vout").num_rows == 40
        old = reader.query("vout", writer_key="")
        assert sorted(old.column("value").to_pylist()) == [float(i) for i in range(20)]
        assert reader.query("vout", writer_key="", last_n=3).num_rows == 3
        writers = reader.stream_writers("vout").column("writer_key").to_pylist()
        assert sorted(writers) == sorted(["", second.writer_key])
    finally:
        reader.close()


@pytest.mark.parametrize("writer", [True, False])
def test_the_same_position_of_two_writers_is_two_samples(writer: bool) -> None:
    columns = {"session_id": ["s", "s", "s"], "sample_offset": [0, 0, 0]}
    if writer:
        columns["writer_key"] = ["a", "b", "a"]
    assert dedup_on_sample_offset(pa.table(columns)).num_rows == (2 if writer else 1)


@pytest.mark.usefixtures("file_per_flush")
def test_files_are_ordered_by_their_number_and_each_writer_is_a_stream(tmp_path: Path) -> None:
    (first, second), _ = _write(tmp_path)  # 9 files each: 12 samples in one, then 8
    for store in (first, second):
        store_files = sorted((tmp_path / "channels").glob(f"*/*-{store.writer_key[:8]}_*.arrow"))
        assert len(store_files) == 9
    more = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    more.open()
    for i in range(12):
        more.write("iout", float(i))
    more.close()

    segments = read_closed_channel_segments(tmp_path / "channels", sent=set())
    numbers = [
        parse_channel_segment_path(s.rel_path)[2]  # type: ignore[index]
        for s in segments
        if s.channel_id == "iout"
    ]
    assert numbers == list(range(12))  # 10 after 9, not after 1
    streams = {
        parse_channel_segment_path(s.rel_path)[1]  # type: ignore[index]
        for s in segments
        if s.channel_id == "vout"
    }
    assert len(streams) == 2


def test_http_and_mcp_rows_name_their_writer() -> None:
    """Also two ``ChannelClient`` writers of one session, through the channels service."""
    name = f"writers.{uuid4().hex[:8]}"
    session = str(uuid4())
    data_dir = resolve_data_dir()
    service = ChannelStore(data_dir, uuid4(), serve=True)
    service.open()
    clients = [ChannelClient(flight_manager.acquire(channels_folder(data_dir))) for _ in range(2)]
    try:
        for i, client in enumerate(clients):
            client.write(name, float(i), session_id=session)
        rows = channels_query(name, data_dir=data_dir)["data"]
        assert sorted(r["value"] for r in rows) == [0.0, 1.0]
        assert [r["sample_offset"] for r in rows] == [0, 0]
        writers = {r["writer_key"] for r in rows}
        assert len(writers) == 2 and {len(w) for w in writers} == {8}
        one = channels_query(name, writer_key=rows[0]["writer_key"], data_dir=data_dir)["data"]
        assert one == [rows[0]]
        assert "wiring" not in rows[0]
        assert not channels_query(name, writer_key="", data_dir=data_dir).get("data")
        assert list_stream_writers(name, str(uuid4()), data_dir=data_dir) == []
        wrote = list_stream_writers(name, session, data_dir=data_dir)
        assert {(sid, w[:8]) for sid, _tag, w in wrote} == {(session, w) for w in writers}
    finally:
        for client in clients:
            client.close()
        service.close()


def test_a_query_waits_for_the_rows_another_query_is_moving(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two queries at once: the second answered without the newest samples while the first
    had taken them from the buffer and not yet put them into the index."""
    store = ChannelStore(tmp_path, uuid4(), index=True)
    store.open()
    try:
        index = store._index
        assert index is not None
        moving, go_on = threading.Event(), threading.Event()
        insert = index._insert_index_rows

        def slow_insert(rows: list[dict[str, Any]], table: str) -> None:
            moving.set()
            assert go_on.wait(10)
            insert(rows, table)

        sample = ChannelSample(
            channel_id="vout", received_at=datetime.now(UTC), value=1.5, session_id="s"
        )
        index.extend_pending([index.index_row("vout", sample, "")])
        monkeypatch.setattr(index, "_insert_index_rows", slow_insert)
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(index.sql_arrow, "SELECT value FROM live.channel_live")
            assert moving.wait(10)
            second = pool.submit(index.sql_arrow, "SELECT value FROM live.channel_live")
            time.sleep(0.2)
            assert not second.done()
            go_on.set()
            assert first.result(10).num_rows == second.result(10).num_rows == 1
    finally:
        store.close()
