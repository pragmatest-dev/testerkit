"""``data promote`` and ``data import`` copy safely and finish after a failure (M2, M3, M4).

Runs come from the real writer; the global store is redirected into ``tmp_path``. Windows
path handling is exercised with Windows-style paths and messages; not run on Windows.
"""

from __future__ import annotations

import importlib
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from testerkit.cli import data_cmd, main
from tests.test_data.real_run import write_run


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    proj = tmp_path / "my proj"  # a space, as a user's folder may have
    proj.mkdir()
    (proj / "testerkit.yaml").write_text("name: p\ndata_dir: data\n")
    monkeypatch.setattr(
        importlib.import_module("testerkit.connect"),
        "_find_project_config",
        lambda: (proj, SimpleNamespace(data_dir="data")),
    )
    monkeypatch.setattr(data_cmd, "global_data_dir", lambda: tmp_path / "global")
    monkeypatch.setattr(data_cmd, "_drop_indexes", lambda *a, **k: None)
    return proj


def _promote():
    return CliRunner().invoke(main, ["data", "promote"])


def test_a_half_copied_destination_is_not_taken_for_already_there(
    project: Path, tmp_path: Path
) -> None:
    run = write_run(project / "data" / "runs", {})
    dst = tmp_path / "global" / "runs" / "runs" / run.parent.name / run.name
    dst.parent.mkdir(parents=True)
    dst.write_bytes(b"x" * 500)  # what a stopped copy leaves under the final name

    result = _promote()

    assert result.exit_code == 0, result.output
    assert "already in global store" not in result.output
    assert "differ from the project's copy" in result.output
    assert dst.stat().st_size == 500  # never overwritten
    assert "delete it yourself" not in result.output
    assert "data_dir" in (project / "testerkit.yaml").read_text()  # nothing switched over


def test_an_interrupted_copy_never_leaves_the_final_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "a.bin"
    src.write_bytes(b"y" * 1000)
    dst = tmp_path / "out" / "a.bin"

    def torn(s: Path, d: Path) -> None:
        Path(d).write_bytes(b"y" * 10)
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copy2", torn)
    with pytest.raises(OSError, match="disk full"):
        data_cmd._copy_into(src, dst)
    assert not dst.exists()


def test_a_rerun_after_a_failed_reindex_still_reindexes_and_removes_data_dir(
    project: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_run(project / "data" / "runs", {})
    calls: list[int] = []

    def flaky(*_a: object, **_k: object) -> None:
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError("index in use")

    monkeypatch.setattr(data_cmd, "_drop_indexes", flaky)

    first = _promote()
    assert first.exit_code != 0
    assert "data_dir" in (project / "testerkit.yaml").read_text()

    second = _promote()

    assert second.exit_code == 0, second.output
    assert "Nothing to promote" not in second.output
    assert len(calls) == 2  # re-indexed on the rerun
    assert "data_dir" not in (project / "testerkit.yaml").read_text()


def test_the_import_hint_quotes_a_folder_with_a_space(project: Path) -> None:
    import pyarrow.parquet as pq

    old = write_run(project / "data" / "runs", {})
    table = pq.read_table(old)
    meta = {**(table.schema.metadata or {}), b"schema_version": b"0.1"}
    pq.write_table(table.replace_schema_metadata(meta), old)

    result = _promote()

    folder = str((project / "data").resolve())
    assert f"testerkit data import '{folder}'" in result.output


def test_paths_are_quoted_for_windows_shells_too() -> None:
    quoted = data_cmd._quote_path(Path("C:/Users/A B/data"), windows=True)
    assert quoted == f'"{Path("C:/Users/A B/data")}"'
    assert data_cmd._quote_path(Path("/tmp/it's here"), windows=False) == "'/tmp/it'\"'\"'s here'"


def test_import_leaves_a_differing_destination_alone_and_says_so(tmp_path: Path) -> None:
    src, dst = tmp_path / "src", tmp_path / "dst"
    (src / "channels" / "2026-01-01").mkdir(parents=True)
    (src / "channels" / "2026-01-01" / "c_abcdef12.arrow").write_bytes(b"whole segment")
    (dst / "channels" / "2026-01-01").mkdir(parents=True)
    (dst / "channels" / "2026-01-01" / "c_abcdef12.arrow").write_bytes(b"whole")
    differing: list[Path] = []

    copied = data_cmd._merge_data_dir(src, dst, differing)

    assert copied == 0
    assert [p.name for p in differing] == ["c_abcdef12.arrow"]
    assert (dst / "channels" / "2026-01-01" / "c_abcdef12.arrow").read_bytes() == b"whole"
