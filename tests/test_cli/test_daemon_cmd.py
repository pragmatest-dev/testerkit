"""``testerkit daemon``: which services it covers, and the order it stops them in.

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
from testerkit.cli import main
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
    output = CliRunner().invoke(main, ["daemon", "status"]).output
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

    result = CliRunner().invoke(main, ["daemon", "stop", *targets])

    assert result.exit_code == 0, result.output
    assert killed == stopped


# Run in this process, the service closes its index while its own threads may still use it.
@pytest.mark.filterwarnings("ignore:Failed to close DuckDB connection")
def test_the_runs_service_does_not_start_the_events_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The runs service runs in this process and finds the events service gone just as it
    attaches to it, as during ``testerkit daemon stop``."""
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
