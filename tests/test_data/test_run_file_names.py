"""Run files of any serial number stay in the results (issue #350).

Real run files from the event pipeline, found by the runs service's scan, which is called
directly: no process is started.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from testerkit.cli import data_cmd
from testerkit.cli.forward_cmd import _forward_runs_once
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._catalog_keys import file_name_part
from testerkit.data._index_epoch import all_run_files
from testerkit.data.files.store import FileStore
from testerkit.data.retention import _scan_run_refs
from testerkit.replication import read_new_run_artifacts
from tests.test_read_models import _Meas, _synthetic_run

_STARTED = datetime(2026, 5, 31, 12, 0, tzinfo=UTC)
_DAY = "2026-05-31"

_SERIALS = [
    "A/B",
    "C\\D",
    "E:F",
    "G*H",
    "J?K",
    "N O",
    ".",
    "..",
    "R/../../S",
    "A.tmp",
    "B.TMP",
    "A/B/C",
    "A.parquet/B",
    "µ-100",
    "x" * 260,
    "y" * 300,
    "€" * 100,
]


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


def _run_file(data: Path, serial: str) -> Path:
    path, _ = _synthetic_run(
        data,
        [_Meas(name="vout", value=3.3, low=3.0, high=3.6)],
        started=_STARTED,
        serial=serial,
    )
    return path


def _serials(conn: duckdb.DuckDBPyConnection) -> list[str]:
    rows = conn.execute("SELECT uut_serial_number FROM runs").fetchall()
    return sorted(r[0] for r in rows)


def _scan(conn: duckdb.DuckDBPyConnection, data: Path, *, every_folder: bool = False) -> None:
    daemon._ingest_parquet_files(
        conn, data / "runs", threading.Lock(), None, every_folder=every_folder
    )


def _as_before(path: Path, serial: str) -> Path:
    """Move a run file to where earlier versions wrote it: the serial as it is in the name."""
    head = "_".join(path.stem.split("_")[:2])
    old = path.parent / f"{head}_{serial}.parquet"
    old.parent.mkdir(parents=True, exist_ok=True)
    path.rename(old)
    return old


@pytest.mark.parametrize("serial", _SERIALS, ids=range(len(_SERIALS)))
def test_a_run_is_saved_and_found_with_its_serial_as_entered(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, serial: str
) -> None:
    path = _run_file(tmp_path, serial)

    assert path.parent == tmp_path / "runs" / "runs" / _DAY
    assert len(path.name.encode()) <= 255
    assert not path.name.lower().endswith(".tmp.parquet")
    _scan(conn, tmp_path)
    assert _serials(conn) == [serial]


@pytest.mark.parametrize("serial", ["SN-1", "A B.2", "lot(7)#3%", "[x]", "CON", "µ"])
def test_an_ordinary_serial_keeps_its_file_name(tmp_path: Path, serial: str) -> None:
    assert _run_file(tmp_path, serial).name.endswith(f"_{serial}.parquet")


@pytest.mark.parametrize("length", [213, 221])
def test_a_serial_that_fitted_keeps_its_file_name(tmp_path: Path, length: int) -> None:
    path = _run_file(tmp_path, "s" * length)

    assert path.name.endswith(f"_{'s' * length}.parquet")
    assert data_cmd._copy_into(path, tmp_path / "copy" / path.name) == "copied"


def test_a_longer_serial_is_cut_to_the_longest_name(tmp_path: Path) -> None:
    assert len(_run_file(tmp_path, "s" * 222).name) == 255


def test_a_stored_file_name_that_fitted_is_kept(tmp_path: Path) -> None:
    store = FileStore(_data_dir=tmp_path)

    uri = store.write("n" * 225, b"one", session_id="s1")

    assert uri.endswith("n" * 225 + ".bin")
    assert len(store.write("n" * 225, b"two", session_id="s1").rsplit("/", 1)[1]) <= 229


def test_two_serials_with_one_file_name_part_keep_their_own_files(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    first, second = _run_file(tmp_path, "A/B"), _run_file(tmp_path, "A_B")

    assert first != second
    _scan(conn, tmp_path)
    assert _serials(conn) == ["A/B", "A_B"]


@pytest.mark.parametrize(
    "serial", [s for s in _SERIALS if "/" in s], ids=lambda s: str(_SERIALS.index(s))
)
def test_a_run_in_a_subfolder_is_found_by_both_scans(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path, serial: str
) -> None:
    old = _as_before(_run_file(tmp_path, serial), serial)

    _scan(conn, tmp_path)  # from nothing
    assert _serials(conn) == [serial]
    assert old.exists()
    conn.execute("DELETE FROM _ingested")
    conn.execute("DELETE FROM runs_materialized")
    _scan(conn, tmp_path)  # catch-up from the watermark
    assert _serials(conn) == [serial]


def test_a_parquet_file_in_a_ref_folder_or_a_temporary_one_is_not_a_run(
    conn: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    path = _run_file(tmp_path, "SN-1")
    nested = _as_before(_run_file(tmp_path, "A/B"), "A/B")
    for folder in (path.with_name(f"{path.stem}_ref"), nested.with_name(f"{nested.stem}_ref")):
        folder.mkdir()
        (folder / "abcd1234_table.parquet").write_bytes(path.read_bytes())
    path.with_name("x.tmp.parquet").write_bytes(b"torn")
    other = path.parent / "notes"
    other.mkdir()
    (other / "table.parquet").write_bytes(path.read_bytes())

    assert sorted(all_run_files(tmp_path / "runs")) == sorted([path, nested])
    _scan(conn, tmp_path)
    assert _serials(conn) == ["A/B", "SN-1"]


def test_pruning_links_and_forwarding_read_the_same_files(tmp_path: Path) -> None:
    nested = _as_before(_run_file(tmp_path, "A/B"), "A/B")

    assert all_run_files(tmp_path / "runs") == [nested]
    assert not _scan_run_refs(tmp_path).unreadable
    artifacts = read_new_run_artifacts(tmp_path / "runs" / "runs", set(), [nested.parent.parent])
    assert [a.path for a in artifacts] == [nested]


def test_forward_records_the_date_folder_of_a_run_in_a_subfolder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _as_before(_run_file(tmp_path, "A/B"), "A/B")
    monkeypatch.setattr(
        "testerkit.cli.forward_cmd._post_run_parquet",
        lambda *a, **k: {"run_id": "r", "disposition": "accepted"},
    )
    runs = tmp_path / "runs" / "runs"
    cursor = runs / "_forward_cursor.json"

    def forward() -> dict | None:
        return _forward_runs_once(runs, cursor, "http://x", "t", timeout=1)

    assert forward() is not None
    assert forward() is None  # not sent again


@pytest.mark.parametrize("name", ["a/b", "a:b", "n" * 300])
def test_stored_files_of_one_name_are_kept_apart(tmp_path: Path, name: str) -> None:
    store = FileStore(_data_dir=tmp_path)

    first = store.write(name, b"one", session_id="s1")
    second = store.write(name, b"two", session_id="s1")

    assert first != second
    assert first.removeprefix("file://").count("/") == 2
    assert (store.read(first), store.read(second)) == (b"one", b"two")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('a<b>c"d|e\x00f', "a_b_c_d_e_f"),
        ("end. ", "end__"),
        ("..", "__"),
        ("NUL", "_NUL"),
        ("com1", "_com1"),
    ],
)
def test_a_whole_file_name(text: str, expected: str) -> None:
    assert file_name_part(text) == expected


def test_a_long_name_is_cut_between_characters() -> None:
    part = file_name_part("€" * 100, suffix=".bin")

    assert part == "€" * 83  # 249 of the 251 bytes left
