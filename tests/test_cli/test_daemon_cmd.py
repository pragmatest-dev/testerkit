"""``testerkit service``: which services it covers, and the order it stops them in.

No service is started as a process: the managers only read the (empty) folders they are
given.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

import testerkit
from testerkit.cli import main, serve_cmd
from testerkit.config_errors import ConfigError
from testerkit.data import _runs_duckdb_daemon as runs_daemon
from testerkit.data import duckdb_manager
from testerkit.data._daemon_lifecycle import DaemonManager
from testerkit.data._services import service_managers
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text(f"name: test\ndata_dir: {tmp_path / 'data'}\n")
    monkeypatch.chdir(tmp_path)
    for name in ("events", "runs", "channels", "files"):
        (tmp_path / "data" / name).mkdir(parents=True)
    return tmp_path / "data"


def test_every_service_is_in_the_one_list() -> None:
    sources = Path(testerkit.__file__).parent.rglob("*.py")
    declared = {
        name
        for source in sources
        for name in re.findall(r"^class (\w+)\(DaemonManager\)", source.read_text(), re.M)
    }
    assert declared == {manager.__name__ for manager in service_managers().values()}


def test_status_lists_every_service(data: Path) -> None:
    output = CliRunner().invoke(main, ["service", "status"]).output
    assert [line.split()[0] for line in output.splitlines()[2:]] == list(service_managers())


@pytest.mark.parametrize(
    "targets, stopped",
    [([], ["runs", "events", "channels", "files"]), (["events", "runs"], ["runs", "events"])],
)
def test_stop_ends_a_service_before_the_one_it_uses(
    data: Path, monkeypatch: pytest.MonkeyPatch, targets: list[str], stopped: list[str]
) -> None:
    """The runs service reads events: stopped after them, it starts them again."""
    killed: list[str] = []
    monkeypatch.setattr(
        DaemonManager, "running", lambda self: SimpleNamespace(pid=1, store=self._dir.name)
    )
    monkeypatch.setattr(
        DaemonManager, "_kill_daemon", staticmethod(lambda service: killed.append(service.store))
    )

    result = CliRunner().invoke(main, ["service", "stop", *targets])

    assert result.exit_code == 0, result.output
    assert killed == stopped
    assert result.output.count("starts again by itself") == 1


def test_stop_with_nothing_running_says_nothing_about_starting_again(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(DaemonManager, "running", lambda self: None)

    result = CliRunner().invoke(main, ["service", "stop"])

    assert result.exit_code == 0, result.output
    assert "starts again" not in result.output


# Run in this process, the service closes its index while its own threads may still use it.
@pytest.mark.filterwarnings("ignore:Failed to close DuckDB connection")
def test_the_runs_service_does_not_start_the_events_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runs service runs in this process and finds the events service gone just as it
    attaches to it, as during ``testerkit service stop``."""
    started: list[str] = []
    attached = threading.Event()

    def spawn(self: DuckDBDaemonManager) -> None:
        started.append("events")
        attached.set()
        raise RuntimeError("no service is started by this test")

    only_running = duckdb_manager.acquire_running

    def acquire_running(events_dir: Path) -> str:
        attached.set()
        return only_running(events_dir)

    monkeypatch.setattr(DuckDBDaemonManager, "_spawn", spawn)
    monkeypatch.setattr(duckdb_manager, "acquire_running", acquire_running)
    monkeypatch.setattr(runs_daemon, "_events_daemon_alive", lambda events_dir: True)
    # Stands for the service's life: it ends once it has tried to attach.
    monkeypatch.setattr(
        RunsDuckDBManager, "monitor_refs", lambda self, **kwargs: attached.wait(timeout=20)
    )
    # The folder holds no runs: without the scan, no thread outlives the index it reads.
    monkeypatch.setattr(runs_daemon, "_ingest_parquet_files", lambda *args, **kwargs: None)
    (tmp_path / "runs").mkdir()

    runs_daemon.daemon_run(tmp_path / "runs")
    for thread in threading.enumerate():
        if thread.name.startswith("runs-"):
            thread.join(timeout=10)

    assert attached.is_set()
    assert started == []


@pytest.mark.parametrize(
    ("typed", "new"),
    [
        (["daemon"], "testerkit service"),
        (["daemon", "stop", "runs", "--all"], "testerkit service stop runs --all"),
        (["daemon", "status", "--help"], "testerkit service status --help"),
        (["daemon", "restart"], "testerkit service stop"),
        (["daemon", "restart", "runs"], "testerkit service stop runs"),
        (["service", "restart", "runs", "--all"], "testerkit service stop runs --all"),
    ],
)
def test_the_old_command_gives_the_new_one(typed: list[str], new: str) -> None:
    result = CliRunner().invoke(main, typed)

    assert result.exit_code == 2
    assert f"is now: {new}\n" in result.stderr
    assert "daemon " not in CliRunner().invoke(main, ["--help"]).output.lower()


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("TESTERKIT_DAEMON_IDLE_TIMEOUT", "TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS"),
        ("TESTERKIT_DAEMON_SPAWN_TIMEOUT", "TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS"),
        ("TESTERKIT_DAEMON_CPU_CAP", "TESTERKIT_SERVICE_CPU_CAP"),
        ("TESTERKIT_RUN_ORPHAN_TIMEOUT", "TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS"),
    ],
)
def test_the_old_variable_stops_a_program_before_it_starts_a_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, old: str, new: str
) -> None:
    def spawn(self: DaemonManager) -> None:
        raise AssertionError("a service was started")

    monkeypatch.setattr(DaemonManager, "_spawn", spawn)
    monkeypatch.setenv(old, "30")

    with pytest.raises(ConfigError, match=f"{old} is now {new}"):
        DuckDBDaemonManager(tmp_path / "events").acquire()


def test_serve_refuses_the_old_variable_before_it_starts(monkeypatch: pytest.MonkeyPatch) -> None:
    def started(*args: object) -> None:
        raise AssertionError("serve started")

    monkeypatch.setattr(serve_cmd, "_run_server", started)
    monkeypatch.setattr(serve_cmd, "write_serve_state", started)
    monkeypatch.setenv("TESTERKIT_DAEMON_IDLE_TIMEOUT", "30")

    result = CliRunner().invoke(main, ["serve"])

    assert result.exit_code == 1
    assert "set TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS instead" in result.stderr
