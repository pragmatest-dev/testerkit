"""Grouped segment ingest leaves the same channel index as one segment at a time (#357).

The same files go through both; any difference in what the index holds is a failure.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.ipc as ipc
import pytest

from testerkit.data.channels import index as index_module
from testerkit.data.channels.index import ChannelIndex
from testerkit.data.channels.models import ChannelDescriptor
from testerkit.data.channels.store import ChannelStore

# Every folder here holds a garbage and a torn segment, which each ingest names.
pytestmark = pytest.mark.filterwarnings("ignore:Channel segment")


def _channel_files(data_dir: Path) -> list[Path]:
    """Real segments of two sessions, with integers that become floats, lists and dicts,
    plus a second copy of one segment (two rows of one sample within a group), a garbage
    file and a torn one."""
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
    shutil.copy(copied, day / f"{copied.stem}_900.arrow")
    (day / "bad_00000000.arrow").write_bytes(b"not an arrow file")
    (day / "torn_00000000.arrow").write_bytes(files[0].read_bytes()[:40])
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


def _not_storable(folder: Path, like: Path) -> Path:
    """A segment that reads and converts, with a value the registry cannot hold."""
    table = ipc.open_stream(pa.OSFile(str(like), "rb")).read_all()
    meta = dict(table.schema.metadata)
    desc = ChannelDescriptor.model_validate_json(meta[b"testerkit.channel_descriptor"])
    huge = desc.model_copy(update={"site_index": 2**70})
    meta[b"testerkit.channel_descriptor"] = huge.model_dump_json().encode()
    table = table.replace_schema_metadata(meta)
    path = folder / "huge_00000000.arrow"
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
            index._ingest_segment(f)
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
    [(None, 0), ("GROUP_ROWS", 1), ("GROUP_ROWS", 3), ("GROUP_FILES", 2)],
)
def test_grouped_ingest_matches_one_at_a_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str | None, value: int
) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    single = _one_at_a_time(channels_dir, files)
    if limit:
        monkeypatch.setattr(index_module._index_epoch, limit, value)
    groups = _record_groups(monkeypatch)
    assert _grouped(channels_dir, files) == single

    assert len(single["ledger"]) == len(files) - 2  # all but the bad and the torn file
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
    # The bad and the torn file sort first and are never ledgered.
    assert _grouped(channels_dir, files, notified=4) == single


@pytest.mark.parametrize("damage", ["not convertible", "not storable"])
def test_a_damaged_file_in_a_group_is_left_out_alone(tmp_path: Path, damage: str) -> None:
    files = _channel_files(tmp_path)
    channels_dir = tmp_path / "channels"
    good = _grouped(channels_dir, files)
    bad = (
        _not_convertible(files[0].parent)
        if damage == "not convertible"
        else _not_storable(files[0].parent, next(f for f in files if f.stem.startswith("volts_")))
    )
    with pytest.warns(UserWarning, match=bad.name):
        assert _grouped(channels_dir, [bad, *files]) == good


class _FailsAtTheLedger:
    """The index connection, failing once the rows are in and the ledger is next."""

    def __init__(self, real: duckdb.DuckDBPyConnection, error: Exception) -> None:
        self._real = real
        self._error = error

    def execute(self, sql: str, *args: Any) -> Any:
        if sql.startswith("INSERT OR IGNORE INTO _ingested"):
            raise self._error
        return self._real.execute(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._real, name)


@pytest.mark.parametrize("error", [duckdb.Error("database gone"), OSError("disk full")])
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
