"""One writer (one producing process) per channel file, sample and link (#198).

Two stores with one ``session_id`` are two processes of one session: each has its own
writer id, its own files and its own sample offsets.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data.channels import store as store_module
from testerkit.data.channels.models import WRITER_KEY_METADATA
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.ref import parse_channel_uri


def _files(data_dir: Path) -> list[Path]:
    return sorted((data_dir / "channels").glob("*/*.arrow"))


def _read(path: Path) -> pa.Table:
    return ipc.open_stream(pa.OSFile(str(path), "rb")).read_all()


@pytest.fixture
def two_writers(tmp_path: Path) -> Iterator[tuple[ChannelStore, ChannelStore]]:
    session = uuid4()
    stores = [ChannelStore(tmp_path, session, flush_threshold=5) for _ in range(2)]
    for store in stores:
        store.open()
    yield stores[0], stores[1]
    for store in stores:
        store.close()


@pytest.mark.parametrize("interleaved", [False, True])
def test_two_writers_of_one_stream_keep_all_their_samples(
    tmp_path: Path, two_writers: tuple[ChannelStore, ChannelStore], interleaved: bool
) -> None:
    first, second = two_writers
    order = [(store, i) for i in range(20) for store in two_writers]
    if not interleaved:
        order.sort(key=lambda pair: pair[0] is second)
    for store, i in order:
        store.write("vout", float(i) if store is first else 100.0 + i)
    first.close()
    second.close()

    session8 = str(first.session_id)[:8]
    for store, base in ((first, 0.0), (second, 100.0)):
        stem = f"vout_{session8}-{store.writer_key[:8]}_"
        files = [p for p in _files(tmp_path) if p.name.startswith(stem)]
        assert sorted(p.name for p in files) == sorted(f"{stem}{n}.arrow" for n in range(4))
        tables = [_read(p) for p in sorted(files, key=lambda p: int(p.stem.rsplit("_", 1)[1]))]
        assert {t.schema.metadata[WRITER_KEY_METADATA] for t in tables} == {
            store.writer_key.encode()
        }
        rows = pa.concat_tables(tables)
        assert rows.column("sample_offset").to_pylist() == list(range(20))
        assert rows.column("value").to_pylist() == [base + i for i in range(20)]


def test_a_store_writes_under_the_id_of_its_event_log(tmp_path: Path) -> None:
    session = uuid4()
    log = EventLog(tmp_path / "events", session)
    store = ChannelStore(tmp_path, session, event_log=log)
    store.open()
    try:
        assert store.writer_key == log.writer_key
        uri = store.write("vout", 1.0)
        assert parse_channel_uri(uri).writer_key == log.writer_key[:8]
    finally:
        store.close()
        log.close()


def test_a_taken_file_name_takes_the_next_number(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.open()
    stem = f"vout_{str(store.session_id)[:8]}-{store.writer_key[:8]}"
    day = tmp_path / "channels" / store_module.utc_today()
    day.mkdir(parents=True)
    (day / f"{stem}_0.arrow").write_bytes(b"taken")
    (day / f"{stem}_1.arrow").write_bytes(b"taken too")

    store.write("vout", 1.0)
    store.close()

    assert (day / f"{stem}_0.arrow").read_bytes() == b"taken"
    assert (day / f"{stem}_1.arrow").read_bytes() == b"taken too"
    assert _read(day / f"{stem}_2.arrow").column("value").to_pylist() == [1.0]


def test_a_file_where_the_date_folder_belongs_is_an_error(tmp_path: Path) -> None:
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.open()
    (tmp_path / "channels" / store_module.utc_today()).write_bytes(b"not a folder")
    with pytest.raises(OSError):
        store.write("vout", 1.0)


def test_each_file_goes_in_the_folder_of_its_day_and_never_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    today = "2027-03-01"
    monkeypatch.setattr(store_module, "utc_today", lambda: today)
    store = ChannelStore(tmp_path, uuid4(), flush_threshold=1)
    store.open()
    store.write("vout", 1.0)
    today = "2027-03-02"
    store.write("vout", 2.0)
    today = "2027-02-27"  # a clock set back
    store.write("vout", 3.0)
    store.close()

    assert [(p.parent.name, p.stem.rsplit("_", 1)[1]) for p in _files(tmp_path)] == [
        ("2027-03-01", "0"),
        ("2027-03-02", "1"),
        ("2027-03-02", "2"),
    ]


def test_every_link_a_writer_makes_names_it(
    two_writers: tuple[ChannelStore, ChannelStore],
) -> None:
    first, second = two_writers
    one = first.write("vout", 1.0)
    many = first.write_many("vout", [2.0, 3.0])
    empty = first.write_many("vout", [])
    other = second.write("vout", 4.0)
    for uri in (one, many, empty):
        assert parse_channel_uri(uri).writer_key == first.writer_key[:8]
    assert parse_channel_uri(other).writer_key == second.writer_key[:8]
    assert one != other
    assert first.stream_of(one) is not None
    assert first.stream_of(other) is None


def test_live_rows_carry_their_writer(two_writers: tuple[ChannelStore, ChannelStore]) -> None:
    seen: list[str] = []
    for store in two_writers:
        store.on_batch(None, lambda _, batch: seen.extend(batch.column("writer_key").to_pylist()))
    for store in two_writers:
        store.write("vout", 1.0)
        store.write("trace", [1.0, 2.0])  # a list takes the per-row path
    assert seen == [s.writer_key for s in two_writers for _ in range(2)]
