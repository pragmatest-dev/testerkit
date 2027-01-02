"""Channels live-overlay handover and the writer's segment notify.

The combined view (durable index + live overlay) must return every sample exactly
once while a segment moves from "only in the overlay" to "in the index": a live row
is trimmed only after the index holds the same sample, so there is never a gap or a
duplicate. A segment whose notify was lost (daemon down) is caught up from the scan
watermark on the next start; files in older folders wait for an explicit rebuild.
"""

from __future__ import annotations

import os
import shutil
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data.channels.models import (
    WRITER_KEY_METADATA,
    ChannelSample,
    StreamKey,
    sample_to_batch,
)
from testerkit.data.channels.store import ChannelStore
from testerkit.data.channels.window import dedup_on_sample_offset


def _live(
    store: ChannelStore,
    sid: str,
    offsets: range,
    stamps: dict[int, datetime] | None = None,
    writer_key: str = "",
) -> None:
    """Feed live samples; ``stamps`` gives the ones a segment also holds the same
    ``received_at`` the producer stamped on both copies."""
    for off in offsets:
        sample = ChannelSample(
            channel_id="ch",
            received_at=(stamps or {}).get(off, datetime.now(UTC)),
            value=float(off),
            session_id=sid,
            sample_offset=off,
            writer_key=writer_key,
        )
        store.ingest_batch(StreamKey("ch"), sample_to_batch(sample))


def _values(store: ChannelStore, **kw) -> list[float]:
    return [float(v) for v in store.query("ch", **kw).column("value").to_pylist()]


def _overlay_rows(store: ChannelStore) -> int:
    assert store._index is not None and store._index._index_db is not None
    store._index._flush_pending()
    row = store._index._index_db.execute("SELECT count(*) FROM live.channel_live").fetchone()
    assert row is not None
    return int(row[0])


def _segment(tmp_path: Path, values: list[float]) -> tuple[str, Path]:
    producer = ChannelStore(tmp_path, uuid4(), flush_threshold=len(values))
    producer.open()
    producer.write_many("ch", values)
    producer.close()
    return str(producer.session_id), next(tmp_path.glob("channels/*/ch_*.arrow"))


def test_handover_returns_every_sample_exactly_once(tmp_path: Path) -> None:
    sid, segment = _segment(tmp_path, [0.0, 1.0, 2.0])
    segment_copy = segment.with_name("held.arrow")
    shutil.move(segment, segment_copy)  # the segment is not visible yet

    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    held = ipc.open_stream(str(segment_copy)).read_all()
    stamps = dict(enumerate(held.column("received_at").to_pylist()))
    writer = held.schema.metadata[WRITER_KEY_METADATA].decode()
    _live(
        index, sid, range(5), stamps, writer
    )  # the live copies name the same writer  # five live samples; only 0..2 are in a segment
    assert _values(index) == [0.0, 1.0, 2.0, 3.0, 4.0]  # before: all from the overlay

    shutil.move(segment_copy, segment)
    assert index._index is not None
    index._index.ingest_segment(segment)  # the writer's notify

    assert _values(index) == [0.0, 1.0, 2.0, 3.0, 4.0]  # after: each exactly once
    assert _overlay_rows(index) == 2  # 0..2 trimmed, 3..4 still live
    assert _values(index, last_n=4) == [1.0, 2.0, 3.0, 4.0]  # last_n bounded in SQL
    index.close()


def test_trimming_one_writers_rows_keeps_the_other_writers(tmp_path: Path) -> None:
    sid, segment = _segment(tmp_path, [0.0, 1.0, 2.0])
    held = ipc.open_stream(str(segment)).read_all()
    stamps = dict(enumerate(held.column("received_at").to_pylist()))
    stored = held.schema.metadata[WRITER_KEY_METADATA].decode()
    shutil.move(segment, segment.with_name("held.arrow"))

    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    # two writers of one session, both at positions 0..2
    _live(index, sid, range(3), stamps, stored)
    _live(index, sid, range(3), stamps, str(uuid4()))
    shutil.move(segment.with_name("held.arrow"), segment)
    assert index._index is not None
    index._index.ingest_segment(segment)  # only the first writer's file
    index._index.trim_live()
    assert _overlay_rows(index) == 3
    assert len(_values(index)) == 6
    index.close()


def test_a_live_row_is_never_trimmed_before_the_index_has_it(tmp_path: Path) -> None:
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    _live(index, str(uuid4()), range(3))
    assert index._index is not None
    index._index.trim_live()  # nothing in the index yet
    assert _overlay_rows(index) == 3
    assert _values(index) == [0.0, 1.0, 2.0]
    index.close()


def test_a_notify_lost_while_the_daemon_was_down_is_caught_up_on_start(tmp_path: Path) -> None:
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()  # a fresh index: reconciles the (empty) folder, sets the watermark
    index.close()

    _segment(tmp_path, [1.0, 2.0])  # written while no daemon ran: no notify

    again = ChannelStore(tmp_path, uuid4(), index=True)
    again.open()
    assert _values(again) == [1.0, 2.0]
    again.close()


def test_an_older_folder_is_read_when_it_was_written_since(tmp_path: Path) -> None:
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    index.close()
    _, segment = _segment(tmp_path, [9.0])
    old = tmp_path / "channels" / "2020-01-01"
    old.mkdir(parents=True)
    shutil.move(segment, old / segment.name)  # dropped into a long-past folder

    os.utime(old, (0, 0))  # not written since: the catch-up scan does not read it

    again = ChannelStore(tmp_path, uuid4(), index=True)
    again.open()
    assert again.query("ch").num_rows == 0
    again.close()

    os.utime(old)  # a session of several days has written into it
    later = ChannelStore(tmp_path, uuid4(), index=True)
    later.open()
    assert _values(later) == [9.0]
    later.close()


def test_a_written_older_folder_is_listed_again_only_when_it_changed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = ChannelStore(tmp_path, uuid4(), index=True)
    store.open()
    _, segment = _segment(tmp_path, [9.0])
    old = tmp_path / "channels" / "2020-01-01"
    old.mkdir(parents=True)
    shutil.move(segment, old / segment.name)
    written = time.time() - 60
    os.utime(old, (written, written))
    listed: list[Path] = []
    real = Path.glob

    def glob(self: Path, pattern: str, **kwargs):
        listed.append(self)
        return real(self, pattern, **kwargs)

    monkeypatch.setattr(Path, "glob", glob)
    assert store._index is not None
    store._index._scan_disk()
    store._index._scan_disk()
    once = listed.count(old)
    store._index._scan_disk()
    assert listed.count(old) == once

    os.utime(old)
    store._index._scan_disk()
    assert listed.count(old) > once
    assert _values(store) == [9.0]
    store.close()


def test_two_streams_of_one_name_each_keep_their_own_offsets(tmp_path: Path) -> None:
    """Y218 (79): the same (session, sample_offset) in two wirings is two samples."""
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    sid = str(uuid4())
    for pin in ("TP_A", "TP_B"):
        for off in range(3):
            sample = ChannelSample(
                channel_id="ch",
                received_at=datetime.now(UTC),
                value=float(off) + (10.0 if pin == "TP_B" else 0.0),
                session_id=sid,
                sample_offset=off,
            )
            index.ingest_batch(StreamKey("ch", "dmm", "", pin), sample_to_batch(sample))
    assert sorted(_values(index)) == [0.0, 1.0, 2.0, 10.0, 11.0, 12.0]
    index.close()


def test_dedup_keys_by_wiring_when_the_table_carries_it() -> None:
    table = pa.table(
        {
            "wiring": ["a", "b", "a"],
            "session_id": ["s", "s", "s"],
            "sample_offset": [0, 0, 0],
        }
    )
    assert dedup_on_sample_offset(table).num_rows == 2
    assert dedup_on_sample_offset(table.drop_columns(["wiring"])).num_rows == 1


def test_every_fanned_out_batch_names_its_stream(tmp_path: Path) -> None:
    """The daemon stamps the stream's wiring tag on each live batch it fans out (Y218 (90)),
    whatever the producer's batch carried; an unwired stream is the empty tag."""
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    seen: list[list[str]] = []
    index.on_batch(None, lambda _channel, batch: seen.append(batch.column("wiring").to_pylist()))
    sample = ChannelSample(
        channel_id="ch", received_at=datetime.now(UTC), value=1.0, session_id="s", sample_offset=0
    )
    wired = StreamKey("ch", "dmm", "", "TP1")
    index.ingest_batch(wired, sample_to_batch(sample))
    index.ingest_batch(StreamKey("ch"), sample_to_batch(sample, "ignored"))
    assert seen == [[wired.tag], [""]]
    assert wired.tag
    index.close()


def test_live_samples_can_be_read_after_a_trim_that_found_none(tmp_path: Path) -> None:
    """The trim must not leave its query open: the next insert would be refused."""
    index = ChannelStore(tmp_path, uuid4(), index=True)
    index.open()
    assert index._index is not None
    _live(index, str(uuid4()), range(3))
    with index._index._pending_lock:
        waiting, index._index._pending = index._index._pending, []
    index._index.trim_live()  # the overlay is empty
    index._index.extend_pending(waiting)
    assert _values(index) == [0.0, 1.0, 2.0]
    index.close()
