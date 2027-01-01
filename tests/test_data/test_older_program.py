"""An older program never stops a newer service (#207, Y421)."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import psutil
import pytest
from click.testing import CliRunner

from testerkit import __version__
from testerkit.cli import main
from testerkit.data import _daemon_lifecycle, runs_duckdb_manager
from testerkit.data._daemon_lifecycle import TesterKitUpdatedError, write_state_atomic
from testerkit.data.channels.flight_manager import FlightDaemonManager
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.event_store import EventStore
from testerkit.data.files.catalog_manager import FilesCatalogManager, is_running
from testerkit.data.retention import prune_all
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager
from testerkit.pytest_plugin import hooks

_MANAGERS = [DuckDBDaemonManager, RunsDuckDBManager, FlightDaemonManager, FilesCatalogManager]


@pytest.fixture(autouse=True)
def _no_notice_left(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refusal here must not end the test run with the message."""
    monkeypatch.setattr(_daemon_lifecycle, "_update_notice", None)


def _running(manager, monkeypatch: pytest.MonkeyPatch, **differs: str) -> list[object]:
    """Let *manager*'s folder have a running service that differs from this program's.
    Returns what gets stopped."""
    state = {"pid": 1, "refs": [], **manager._daemon_identity(), **differs}
    manager._dir.mkdir(parents=True, exist_ok=True)
    write_state_atomic(manager._dir / manager._state_name, state)
    stopped: list[object] = []
    service = psutil.Process()
    monkeypatch.setattr(manager, "_service", lambda data: service)
    monkeypatch.setattr(manager, "_serves_this_folder", lambda data: True)
    monkeypatch.setattr(manager, "_kill_daemon", stopped.append)

    def _spawn() -> None:
        raise RuntimeError("a new service would start")

    monkeypatch.setattr(manager, "_spawn", _spawn)
    return stopped


def _other(manager_class: type) -> dict[str, str]:
    """A difference that stops this program from using the service."""
    if manager_class in (DuckDBDaemonManager, RunsDuckDBManager):
        return {"fingerprint": "another"}
    return {"schema_version": "99.0"}


@pytest.mark.parametrize("manager_class", _MANAGERS)
def test_an_older_program_leaves_a_newer_service_running(
    manager_class: type, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = manager_class(tmp_path)
    stopped = _running(manager, monkeypatch, testerkit_version="999.0", **_other(manager_class))
    for _ in range(2):
        with pytest.raises(TesterKitUpdatedError, match="Restart this program"):
            manager.acquire()
    with pytest.raises(TesterKitUpdatedError):
        manager.acquire_running("the")
    assert stopped == []


@pytest.mark.parametrize("manager_class", _MANAGERS)
def test_a_newer_program_replaces_an_older_service(
    manager_class: type, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager = manager_class(tmp_path)
    assert __version__ > "0.0.1"
    stopped = _running(manager, monkeypatch, testerkit_version="0.0.1", **_other(manager_class))
    with pytest.raises(RuntimeError, match="a new service would start"):
        manager.acquire()
    assert len(stopped) == 1


def test_nothing_is_sent_to_a_newer_files_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    newer = {**FilesCatalogManager(tmp_path)._daemon_identity(), "testerkit_version": "999.0"}
    newer["schema_version"] = "99.0"
    monkeypatch.setattr(FilesCatalogManager, "running", lambda self: psutil.Process())
    monkeypatch.setattr(FilesCatalogManager, "read_state", lambda self: newer)
    assert not is_running(tmp_path)


def test_an_older_program_cannot_force_a_newer_service_to_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``data reindex``, ``index build --rebuild`` and ``data prune`` use this."""
    manager = RunsDuckDBManager(tmp_path)
    stopped = _running(manager, monkeypatch, testerkit_version="999.0")
    with pytest.raises(TesterKitUpdatedError):
        manager.force_restart()
    assert stopped == []


def test_the_message_fits_how_long_the_program_has_run(tmp_path: Path) -> None:
    manager = RunsDuckDBManager(tmp_path)
    newer = {"testerkit_version": "999.0"}
    just_started: Any = SimpleNamespace(create_time=lambda: 0.0)  # the service is the older process
    already_running: Any = SimpleNamespace(create_time=lambda: time.time() + 60)
    with pytest.raises(TesterKitUpdatedError, match="Update TesterKit in this environment"):
        manager._refuse_newer(newer, just_started)
    with pytest.raises(TesterKitUpdatedError, match="Restart this program"):
        manager._refuse_newer(newer, already_running)


def test_a_command_and_pytest_say_it_without_a_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _refused(*_args: object, **_kwargs: object) -> None:
        raise TesterKitUpdatedError("Update TesterKit in this environment")

    monkeypatch.setattr(runs_duckdb_manager, "acquire", _refused)
    result = CliRunner().invoke(main, ["runs"])
    assert (result.exit_code, result.output.strip()) == (1, "Update TesterKit in this environment")

    monkeypatch.setattr(hooks, "_open_session_for_pytest", _refused)
    for name in ("_install_termination_handler", "phase_rules", "_resolve_and_install_site"):
        monkeypatch.setattr(hooks, name, lambda *a: None)
    monkeypatch.setattr(hooks, "_disconnect_unit", lambda config: None)
    monkeypatch.setattr(hooks.xdist_workers, "write_down_worker", lambda config: None)
    monkeypatch.setattr(hooks, "clear_answers", lambda: None)
    config: Any = SimpleNamespace(getoption=lambda *a, **k: False)
    with pytest.raises(pytest.UsageError, match="Update TesterKit"):
        hooks.pytest_sessionstart(SimpleNamespace(config=config))


@pytest.mark.filterwarnings("error")
def test_the_message_fails_no_test_that_turns_warnings_into_errors() -> None:
    def _refused(_batch: object) -> None:
        raise TesterKitUpdatedError("TesterKit was updated")

    store = SimpleNamespace(_put_stream=SimpleNamespace(write=_refused))
    EventStore._flight_put(store, None)  # type: ignore[arg-type]


@pytest.mark.parametrize("store", ["events", "runs"])
def test_an_older_program_prunes_nothing_beside_a_newer_service(
    store: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    manager_class = DuckDBDaemonManager if store == "events" else RunsDuckDBManager
    newer = {**manager_class(tmp_path)._daemon_identity(), "testerkit_version": "999.0"}
    monkeypatch.setattr(manager_class, "read_state", lambda self: newer)
    monkeypatch.setattr(manager_class, "_service", lambda self, state: psutil.Process())
    old = tmp_path / "data" / store / "2000-01-01"
    old.mkdir(parents=True)

    with pytest.raises(TesterKitUpdatedError):
        prune_all(tmp_path / "data", "30d", data_types=(store,))
    assert old.is_dir()


def test_pytest_ends_with_the_program_to_restart(monkeypatch: pytest.MonkeyPatch) -> None:
    manager = RunsDuckDBManager(Path("unused"))
    later: Any = SimpleNamespace(create_time=lambda: time.time() + 60)
    with pytest.raises(TesterKitUpdatedError):
        manager._refuse_newer({"testerkit_version": "999.0"}, later)
    written: list[str] = []
    config: Any = SimpleNamespace(option=SimpleNamespace(collectonly=True))

    hooks.pytest_terminal_summary(SimpleNamespace(write_line=written.append), config)

    [line] = written
    assert "TesterKit was updated" in line and "Restart this program" in line
