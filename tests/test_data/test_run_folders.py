"""Which run files the scans find, in every way a data folder can be laid out (issue #350).

No process is started.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import shutil
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest
from click.testing import CliRunner

from testerkit.cli import data_cmd, main
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data._index_epoch import all_run_files
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.retention import prune_all
from testerkit.replication import read_new_run_artifacts
from tests.test_data.real_run import write_run
from tests.test_read_models import _run_started

_OLD = datetime(2020, 1, 2, 12, 0, tzinfo=UTC)
_OTHER = datetime(2020, 1, 3, 12, 0, tzinfo=UTC)
_NOW = datetime.now(UTC)
_LINK = "file://2020-01-01/s1/x.bin"

needs_permissions = pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a folder it cannot read"
)


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect()
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project's data folder, so that it may be pruned, with a stored file in it."""
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    stored = tmp_path / "data" / "files" / "2020-01-01" / "s1" / "x.bin"
    stored.parent.mkdir(parents=True)
    stored.write_bytes(b"kept")
    return tmp_path / "data"


@pytest.fixture
def locked() -> Iterator[list[Path]]:
    """Folders a test takes the permissions from; given back afterwards."""
    folders: list[Path] = []
    yield folders
    for folder in folders:
        folder.chmod(0o755)


def _run(data: Path, started: datetime = _OLD, link: str = _LINK) -> Path:
    return write_run(data / "runs", {"shot": link}, started=started)


def _to_other_disk(folder: Path, data: Path) -> Path:
    """Move ``folder`` away and leave a link to it in its place."""
    target = data.parent / "disk" / folder.name
    target.parent.mkdir(exist_ok=True)
    shutil.move(folder, target)
    folder.symlink_to(target)
    return target


def _in_subfolder(path: Path) -> Path:
    head = "_".join(path.stem.split("_")[:2])
    old = path.parent / f"{head}_A" / "B.parquet"
    old.parent.mkdir()
    path.rename(old)
    return old


def _scanned(conn: duckdb.DuckDBPyConnection, data: Path) -> int:
    daemon._ingest_parquet_files(conn, data / "runs", threading.Lock(), None)
    return conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]  # type: ignore[index]


def _stored(data: Path) -> Path:
    return data / "files" / "2020-01-01" / "s1" / "x.bin"


def _prune(data: Path, *types: str) -> dict[str, list[Path]]:
    return prune_all(data, "30d", data_types=types)


# ── Links ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("linked", ["date folder", "runs folder"])
def test_every_scan_reads_a_linked_folder(
    conn: duckdb.DuckDBPyConnection, data: Path, linked: str
) -> None:
    run = _run(data)
    folder = run.parent if linked == "date folder" else run.parent.parent
    _to_other_disk(folder, data)

    assert all_run_files(data / "runs") == [run]
    assert data_cmd._store_file_counts(str(data))["runs"][0] == 1
    assert [a.path for a in read_new_run_artifacts(run.parent.parent, set())] == [run]
    assert _scanned(conn, data) == 1


def test_pruning_files_keeps_what_a_run_in_a_linked_folder_uses(data: Path) -> None:
    _to_other_disk(_run(data).parent, data)

    _prune(data, "files")

    assert _stored(data).exists()


def test_pruning_runs_removes_from_a_linked_date_folder(data: Path) -> None:
    run = _run(data)
    target = _to_other_disk(run.parent, data)

    assert _prune(data, "runs")["runs"] == [run]
    assert not run.parent.is_symlink() and target.is_dir() and not list(target.iterdir())
    _prune(data, "files")  # the emptied link does not stop the next prune


# ── What cannot be read ──────────────────────────────────────────────────


def _unreadable(data: Path, run: Path, level: str, locked: list[Path]) -> None:
    folder = run.parent if level == "date folder" else _in_subfolder(run).parent
    folder.chmod(0)
    locked.append(folder)


@needs_permissions
@pytest.mark.parametrize("level", ["date folder", "subfolder"])
def test_a_scan_skips_a_folder_it_cannot_read(
    conn: duckdb.DuckDBPyConnection, data: Path, locked: list[Path], level: str
) -> None:
    _unreadable(data, _run(data), level, locked)
    other = _run(data, _OTHER)

    assert all_run_files(data / "runs") == [other]
    assert _scanned(conn, data) == 1


@needs_permissions
@pytest.mark.parametrize("level", ["date folder", "subfolder"])
@pytest.mark.parametrize("store", ["files", "runs"])
def test_prune_deletes_nothing_when_it_cannot_read_a_folder(
    data: Path, locked: list[Path], level: str, store: str
) -> None:
    unread = _run(data)
    other = _run(data, _OTHER, link="file://none")
    events = data / "events" / "2020-01-01" / "s1.arrow"
    events.parent.mkdir(parents=True)
    events.write_bytes(b"old")
    _unreadable(data, unread, level, locked)

    with pytest.raises(PermissionError, match="Nothing was pruned"):
        _prune(data, "events", store)

    assert _stored(data).exists() and other.exists() and events.exists()


@needs_permissions
def test_a_runs_folder_that_cannot_be_read_does_not_stop_the_service(
    conn: duckdb.DuckDBPyConnection, data: Path, locked: list[Path]
) -> None:
    run = _run(data)
    run.parent.parent.chmod(0)
    locked.append(run.parent.parent)

    assert _scanned(conn, data) == 0


@pytest.mark.parametrize("case", ["disk not there", "link to itself", "link below a date folder"])
def test_prune_deletes_nothing_at_a_link_it_cannot_follow(
    conn: duckdb.DuckDBPyConnection, data: Path, case: str
) -> None:
    run = _run(data)
    other = _run(data, _OTHER, link="file://none")
    if case == "disk not there":
        shutil.rmtree(_to_other_disk(run.parent, data))
    elif case == "link to itself":
        run.unlink()
        run.parent.rmdir()
        run.parent.symlink_to(run.parent)
    else:
        (_in_subfolder(run).parent / "again").symlink_to(run.parent)

    for store in ("files", "runs"):
        with pytest.raises(PermissionError, match="Nothing was pruned"):
            _prune(data, store)

    assert _stored(data).exists() and other.exists()
    assert _scanned(conn, data) == (2 if case == "link below a date folder" else 1)


# ── A stored file that a run uses ───────────────────────────────────────


@needs_permissions
@pytest.mark.parametrize("dry_run", [True, False], ids=["dry run", "real"])
@pytest.mark.parametrize(
    "case",
    [
        "as it is",
        "linked",
        "linked, run in a subfolder",
        "linked, subfolder not readable",
        "linked, target not readable",
        "linked, disk not readable",
        "date folder listed but not entered",
        "run file not readable",
    ],
)
def test_prune_keeps_a_stored_file_that_a_run_uses(
    data: Path, locked: list[Path], case: str, dry_run: bool
) -> None:
    run = _run(data)
    folder = run.parent
    if "subfolder" in case:
        run = _in_subfolder(run)
    target = _to_other_disk(folder, data) if case.startswith("linked") else folder
    if case == "linked, subfolder not readable":
        locked.append(run.parent)
    elif case == "linked, target not readable":
        locked.append(target)
    elif case == "linked, disk not readable":
        locked.append(target.parent)
    elif case == "date folder listed but not entered":
        locked.append(folder)
    elif case == "run file not readable":
        locked.append(run)
    for path in locked:
        path.chmod(0o600 if "not entered" in case else 0)

    with contextlib.suppress(PermissionError):
        prune_all(data, "30d", dry_run=dry_run)  # the default stores, files among them
    with contextlib.suppress(PermissionError):
        removed = prune_all(data, "30d", data_types=("files",), dry_run=dry_run)["files"]
        assert _stored(data) not in removed

    assert _stored(data).exists()


# ── Counting ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("layout", ["subfolder", "linked date folder"])
def test_runs_are_counted_wherever_the_scans_find_them(data: Path, layout: str) -> None:
    run = _run(data)
    if layout == "subfolder":
        _in_subfolder(run)
    else:
        _to_other_disk(run.parent, data)
    _run(data, _OTHER)

    assert data_cmd._store_file_counts(str(data))["runs"] == (2, "parquet file")


# ── Links to a disk that is not there ───────────────────────────────────


@pytest.mark.parametrize("name", ["runs/runs/2020-01-02", "runs/runs/2020-01-05"])
def test_prune_names_a_link_that_leads_nowhere(data: Path, name: str) -> None:
    _run(data, _OTHER, link="file://none")
    link = data / name
    link.symlink_to(data.parent / "gone")

    with pytest.raises(PermissionError, match=f"{link} is a link that leads nowhere"):
        _prune(data, "files")


@pytest.mark.parametrize("linked", ["runs", "runs/runs", "runs/runs/2020-01-02"])
def test_prune_deletes_nothing_at_a_link_to_an_empty_folder(data: Path, linked: str) -> None:
    _run(data)
    folder = data / linked
    empty = data.parent / "mount point"
    empty.mkdir()
    shutil.rmtree(folder)
    folder.symlink_to(empty)

    with pytest.raises(PermissionError, match=f"{folder} is a link to an empty folder"):
        _prune(data, "files")

    assert _stored(data).exists()


# ── Subfolders ───────────────────────────────────────────────────────────


def test_prune_removes_a_run_in_a_subfolder_with_its_date_folder(data: Path) -> None:
    run = _in_subfolder(_run(data))

    _prune(data, "files")
    assert _stored(data).exists()
    assert _prune(data, "runs")["runs"] == [run]
    assert not run.parent.parent.exists()


@pytest.mark.parametrize("layout", ["subfolder", "linked date folder"])
def test_promote_copies_runs_wherever_the_scans_find_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, layout: str
) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "testerkit.yaml").write_text("name: p\ndata_dir: data\n")
    monkeypatch.setattr(
        importlib.import_module("testerkit.connect"),
        "_find_project_config",
        lambda: (project, SimpleNamespace(data_dir="data")),
    )
    monkeypatch.setattr(data_cmd, "global_data_dir", lambda: tmp_path / "global")
    monkeypatch.setattr(data_cmd, "_drop_indexes", lambda *a, **k: None)
    run = _run(project / "data", link="file://none")
    if layout == "subfolder":
        run = _in_subfolder(run)
    else:
        _to_other_disk(run.parent, project / "data")

    result = CliRunner().invoke(main, ["data", "promote"])

    assert result.exit_code == 0, result.output
    assert (tmp_path / "global" / run.relative_to(project / "data")).exists()


def test_a_ref_folder_is_told_from_an_old_subfolder(data: Path) -> None:
    run = _run(data)
    head = "_".join(run.stem.split("_")[:2])
    beside = run.with_name(f"{run.stem}_ref") / "abcd1234_table.parquet"
    left_over = run.parent / f"{head}_gone_ref" / "abcd1234_table.parquet"
    old = run.parent / f"{head}_q_ref" / "z.parquet"
    for path in (beside, left_over, old):
        path.parent.mkdir()
        path.write_bytes(run.read_bytes())

    assert sorted(all_run_files(data / "runs")) == sorted([run, old])


# ── Writing a run again ──────────────────────────────────────────────────


def _events(serial: str) -> EventAccumulator:
    """A run as the service holds it when no "run materialized" event tells it of a file."""
    acc = EventAccumulator()
    started = _run_started(__import__("uuid").uuid4(), __import__("uuid").uuid4())
    acc.on_event(started.model_copy(update={"uut_serial_number": serial, "occurred_at": _NOW}))
    return acc


def _write(acc: EventAccumulator, data: Path) -> Path:
    path = materialize_run_to_parquet(acc, data / "runs", outcome="passed")
    assert path is not None
    return path


def _as_before(path: Path, serial: str) -> Path:
    head = "_".join(path.stem.split("_")[:2])
    old = path.parent / f"{head}_{serial}.parquet"
    old.parent.mkdir(parents=True, exist_ok=True)
    path.rename(old)
    return Path(os.path.normpath(old))


@pytest.mark.parametrize("serial", ["A/B", "A:B"])
def test_a_run_written_again_goes_to_its_old_file(
    conn: duckdb.DuckDBPyConnection, data: Path, serial: str
) -> None:
    acc = _events(serial)
    old = _as_before(_write(acc, data), serial)

    assert _write(acc, data) == old
    assert all_run_files(data / "runs") == [old]
    assert _scanned(conn, data) == 1


def test_the_old_name_of_another_run_is_not_written_to(data: Path) -> None:
    acc = _events("A/B")
    old = _as_before(_write(acc, data), "A/B")
    old.write_bytes(write_run(data.parent / "elsewhere", {}).read_bytes())

    assert _write(acc, data) != old
    assert len(all_run_files(data / "runs")) == 2
