"""A configured files backend: the files list and ``testerkit forward`` find every file
there, with no service running when it was written (#194)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest

from testerkit.cli import forward_cmd
from testerkit.data import _index_epoch
from testerkit.data.files import _backend, catalog_manager
from testerkit.data.files.catalog import _open_index, index_fingerprint, scan_sidecars
from testerkit.data.files.catalog_manager import FilesCatalogManager
from testerkit.data.files.store import FileStore
from testerkit.mcp.tools import files_query
from testerkit.replication import FileRecord, read_new_file_records
from testerkit.ui.shared import services


@pytest.fixture
def bench(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The files folder of a data folder whose files are kept in ``tmp_path/shared``."""
    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", (tmp_path / "shared").as_uri())
    monkeypatch.setattr(_backend, "resolve_data_dir", lambda: tmp_path / "bench")
    return tmp_path / "bench" / "files"


def _write(files_dir: Path, name: str) -> str:
    """Save a file in the configured place, as a run does."""
    place = _backend.files_place(files_dir)
    store = FileStore(_data_dir=files_dir.parent, backend_uri=place)
    return store.write(name, b"bytes of " + name.encode(), session_id=str(uuid4()))


def _listed(files_dir: Path, index: Path) -> set[str]:
    conn, _ = _open_index(index)
    try:
        scan_sidecars(conn, files_dir)
        return {row[0] for row in conn.execute("SELECT uri FROM file_catalog").fetchall()}
    finally:
        conn.close()


def test_the_list_has_every_file_after_a_restart_and_a_rebuild(bench: Path, tmp_path: Path) -> None:
    first = _write(bench, "first")
    assert _listed(bench, tmp_path / "index.duckdb") == {first}
    later = _write(bench, "later")  # no service runs
    assert _listed(bench, tmp_path / "index.duckdb") == {first, later}
    assert _listed(bench, tmp_path / "rebuilt.duckdb") == {first, later}


def test_forward_uploads_the_files_of_the_configured_place(
    bench: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    posted: list[str] = []

    def _post(url: str, token: str, record: FileRecord, *, timeout: float) -> dict:
        posted.append(record.uri)
        return {}

    monkeypatch.setattr(forward_cmd, "_post_file_blob", _post)
    marks = bench.parent / "events" / "_forward_watermarks.json"

    def _pass() -> None:
        window = forward_cmd._files_window(bench, marks, use_cursor=True)
        forward_cmd._forward_files_once(
            bench, bench / "_forward_cursor.json", "http://s", "t", timeout=1, window=window
        )
        forward_cmd._advance_files_window(marks, window, bench, None)

    first = _write(bench, "first")
    _pass()
    later = _write(bench, "later")
    _pass()
    assert posted == [first, later]
    assert {r.uri for r in read_new_file_records(bench, set())} == {first, later}


def test_a_service_and_a_list_of_one_place_are_not_used_for_another(
    bench: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    here = FilesCatalogManager(bench)
    state = here._daemon_identity()
    fingerprint = index_fingerprint(bench)
    assert here._can_reuse(state)

    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", (tmp_path / "other").as_uri())
    assert not FilesCatalogManager(bench)._can_reuse(state)
    assert index_fingerprint(bench) != fingerprint
    assert str(tmp_path) not in str(state)  # the address itself is not written down


def test_the_list_of_a_share_that_is_gone_says_so(bench: Path, tmp_path: Path) -> None:
    conn, _ = _open_index(tmp_path / "index.duckdb")
    assert scan_sidecars(conn, bench) == 0  # a new place: no folder yet, no error
    assert _index_epoch.get_scan_watermark(conn) is None
    _write(bench, "first")
    assert scan_sidecars(conn, bench) == 1
    (tmp_path / "shared").rename(tmp_path / "unmounted")
    watermark = _index_epoch.get_scan_watermark(conn)

    with pytest.raises(_backend.FilesPlaceMissing, match="shared"):
        scan_sidecars(conn, bench)
    assert _index_epoch.get_scan_watermark(conn) == watermark


def test_a_linked_data_folder_is_one_place(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.setattr(_backend, "resolve_data_dir", lambda: tmp_path / "link")

    store = FileStore(_data_dir=tmp_path / "link")

    assert store._place == _backend.files_place(tmp_path / "link" / "files")


def test_no_page_and_no_query_needs_the_local_folder(
    bench: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _asked(*_args: object) -> None:
        raise AssertionError("the place was asked")

    monkeypatch.setattr(_backend.BlobBackend, "from_uri", _asked)
    monkeypatch.setattr(services, "resolve_data_dir", lambda: bench.parent)
    monkeypatch.setenv("TESTERKIT_FILES_BACKEND", "s3://no-such-bucket/files")
    assert services.files_dir_exists()

    asked: list[Path] = []

    def _list(files_dir: Path, **_kwargs: object) -> list:
        asked.append(files_dir)
        return []

    monkeypatch.setattr(catalog_manager, "list_artifacts", _list)
    files_query(data_dir=bench.parent)
    assert asked == [bench]


def test_a_new_password_is_not_a_new_place() -> None:
    assert _backend.place_id("s3://key:one@bucket/files") == _backend.place_id(
        "s3://key:two@bucket/files"
    )
    assert _backend.place_id("s3://bucket/files") != _backend.place_id("s3://other/files")
