"""One ``--store`` option across the ``testerkit data`` commands (decision 180).

``--store runs|events|channels|files|all`` (repeatable) names which stores a command acts on.
Left out it means all four, except ``data prune`` and ``data index build --rebuild``, where it
is required.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import data_cmd, main
from tests.test_cli.test_data_index import (
    _OTHER_FP12,
    _events_fixture,
    _rebuild_fixture,
    _store_epochs_fixture,
)

_STORES = ("runs", "events", "channels", "files")


def _run(*args: str):
    return CliRunner().invoke(main, ["data", *args])


# ── data reindex ──


@pytest.mark.parametrize("store", _STORES)
def test_reindex_store_drops_only_that_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, store: str
) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    from testerkit.data.channels.flight_manager import FlightDaemonManager
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.files.catalog_manager import FilesCatalogManager

    for cls in (FlightDaemonManager, DuckDBDaemonManager, FilesCatalogManager):
        monkeypatch.setattr(cls, "force_restart", lambda self: None)
    result = _run("reindex", "--store", store, "--data-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    for name, path in current.items():
        assert path.exists() is (name != store)


def test_reindex_store_is_repeatable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    from testerkit.data.channels.flight_manager import FlightDaemonManager
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.files.catalog_manager import FilesCatalogManager

    for cls in (FlightDaemonManager, DuckDBDaemonManager, FilesCatalogManager):
        monkeypatch.setattr(cls, "force_restart", lambda self: None)
    result = _run("reindex", "--store", "events", "--store", "files", "--data-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert {name for name, path in current.items() if not path.exists()} == {"events", "files"}


# ── data index list / prune ──


def test_index_list_store_shows_only_that_store(tmp_path: Path) -> None:
    _events_fixture(tmp_path)
    _store_epochs_fixture(tmp_path, "channels")
    result = _run("index", "list", "--store", "events", "--data-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert "events" in result.output
    assert "channels" not in result.output


def test_index_list_without_store_shows_all(tmp_path: Path) -> None:
    _events_fixture(tmp_path)
    _store_epochs_fixture(tmp_path, "channels")
    result = _run("index", "list", "--data-dir", str(tmp_path))
    assert "events" in result.output and "channels" in result.output


def test_index_prune_store_leaves_other_stores_alone(tmp_path: Path) -> None:
    events_dir, _cur = _events_fixture(tmp_path)
    channels_dir, _ccur = _store_epochs_fixture(tmp_path, "channels")
    result = _run(
        "index", "prune", "--store", "channels", "--keep-last", "0", "--data-dir", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    assert not (channels_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    assert (events_dir / f"_index.{_OTHER_FP12}.duckdb").exists()  # 90d old, but not selected


# ── data index build ──


def _record_starts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    started: list[str] = []
    monkeypatch.setattr(
        data_cmd._IndexStore,
        "start_daemon",
        lambda self, store_dir: started.append(self.name) or True,
    )
    return started


def test_plain_build_starts_all_four_stores(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _rebuild_fixture(monkeypatch, tmp_path)
    started = _record_starts(monkeypatch)
    result = _run("index", "build", "--background", "--data-dir", str(tmp_path))
    assert result.exit_code == 0, result.output
    assert sorted(started) == sorted(["events", "channels", "files"])  # runs via its own acquire
    assert "Index build started in the background" in result.output


def test_build_store_builds_only_that_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _rebuild_fixture(monkeypatch, tmp_path)
    started = _record_starts(monkeypatch)
    result = _run(
        "index", "build", "--background", "--store", "channels", "--data-dir", str(tmp_path)
    )
    assert result.exit_code == 0, result.output
    assert started == ["channels"]
    assert "Index build started in the background" not in result.output  # runs not selected


# ── data prune ──


def test_prune_type_is_renamed_to_store(tmp_path: Path) -> None:
    base = ["prune", "--older-than", "30d", "--data-dir", str(tmp_path)]
    old = _run(*base, "--type", "all")
    assert old.exit_code != 0 and "No such option" in old.output
    missing = _run(*base)
    assert missing.exit_code != 0 and "--store" in missing.output


# ── no store option where a partial copy would be wrong ──


@pytest.mark.parametrize(
    "args",
    [["import", "."], ["promote"], ["index", "rm", "abc"]],
    ids=["import", "promote", "index-rm"],
)
def test_no_store_option_on_import_promote_and_index_rm(args: list[str]) -> None:
    result = _run(*args, "--store", "runs")
    assert result.exit_code != 0
    # click 8.5 writes "No such option '--store'", earlier versions "No such option: --store"
    assert "No such option" in result.output and "--store" in result.output
