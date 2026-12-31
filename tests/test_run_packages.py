"""The packages of a run are saved with it, in the run's own data folder (#139).

No daemon: the run row is made here, and the files catalog query of the listing test runs
in this process, over the same sidecars.
"""

from __future__ import annotations

import importlib.metadata
import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

import testerkit.pytest_plugin as plugin
from testerkit.analysis import steps_query
from testerkit.analysis.runs_query import RunRow
from testerkit.cli import main
from testerkit.cli import runs as runs_cli
from testerkit.data import files
from testerkit.data.backends import parquet
from testerkit.data.files import catalog, catalog_manager
from testerkit.environment import EnvironmentSnapshot
from testerkit.execution.run_config import write_package_list
from testerkit.models.run_config import RunConfigManifest
from testerkit.reports import core as reports_core


@pytest.fixture(autouse=True)
def _catalog_in_process(monkeypatch: pytest.MonkeyPatch) -> None:
    def query(files_dir: Path, sql: str) -> list[dict]:
        conn = duckdb.connect()
        catalog.ensure_schema(conn)
        catalog.scan_sidecars(conn, files_dir)
        cursor = conn.execute(sql)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    monkeypatch.setattr(catalog_manager, "query_catalog", query)


def _install(monkeypatch: pytest.MonkeyPatch, **packages: str) -> None:
    found = [SimpleNamespace(metadata={"Name": n, "Version": v}) for n, v in packages.items()]
    monkeypatch.setattr(importlib.metadata, "distributions", lambda: found)


def _saved_run(data: Path, monkeypatch: pytest.MonkeyPatch, run_id: UUID, session_id: UUID) -> None:
    """The parts of a saved run that ``sbom`` and ``show`` read."""
    snapshot = EnvironmentSnapshot(
        python_version="3.13.0",
        os_name="Linux",
        os_version="6.0",
        platform_machine="x86_64",
        testerkit_version="0.8.0",
        dependencies=["alpha>=1.0"],
    )
    data.mkdir(parents=True, exist_ok=True)
    table = pa.table({"x": [1]}).replace_schema_metadata(
        {b"environment_json": snapshot.model_dump_json().encode()}
    )
    pq.write_table(table, data / "run.parquet")
    row = RunRow(
        run_id=str(run_id),
        session_id=str(session_id),
        started_at=datetime.now(UTC),
        file_path=str(data / "run.parquet"),
    )
    monkeypatch.setattr(runs_cli, "_find_run_with_file", lambda *_: row)
    monkeypatch.setattr(runs_cli, "_whole_run_id", lambda given, _: given)
    now = datetime.now(UTC)
    run = SimpleNamespace(
        run_id=str(run_id),
        uut_serial_number="SN",
        station="bench",
        outcome="passed",
        test_phase=None,
        run_rehearsal=False,
        mock_roles=[],
        mock_note=lambda _: "",
        started_at=now,
        ended_at=now,
        total_measurements=0,
        failed_measurements=0,
        measurements=[],
        warnings=[],
    )
    monkeypatch.setattr(reports_core, "load_run_data", lambda *_: run)

    class _NoSteps:
        def __init__(self, **_: object) -> None: ...
        def __enter__(self) -> _NoSteps:
            return self

        def __exit__(self, *_: object) -> None: ...
        def list_for_run(self, *_: object, **__: object) -> list:
            return []

        list_vectors_for_run = list_for_run

    monkeypatch.setattr(steps_query, "StepsQuery", _NoSteps)
    monkeypatch.setattr(
        parquet, "ParquetBackend", lambda **_: SimpleNamespace(get_run_values=lambda _: ({}, {}))
    )


def _cli(data: Path, *args: str):
    return CliRunner().invoke(main, [*args, "--data-dir", str(data)])


def test_sbom_and_show_list_what_the_run_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id, session_id = uuid4(), uuid4()
    _saved_run(tmp_path, monkeypatch, run_id, session_id)
    _install(monkeypatch, alpha="1.0", gone="3.0")
    write_package_list(run_id=run_id, session_id=session_id, data_dir=tmp_path)
    _install(monkeypatch, alpha="2.0", added="1.0")

    sbom = _cli(tmp_path, "sbom", str(run_id))
    shown = _cli(tmp_path, "show", str(run_id), "--env")

    assert sbom.exit_code == 0, sbom.output
    listed = {c["name"]: c["version"] for c in json.loads(sbom.output)["components"]}
    assert listed == {"alpha": "1.0", "gone": "3.0"}
    assert shown.exit_code == 0, shown.output
    assert "    alpha 1.0\n" in shown.output
    assert "Packages:  2" in shown.output
    assert "2.0" not in shown.output.split("Environment:")[1]


def test_a_run_without_a_package_list_says_so_and_lists_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_id = uuid4()
    _saved_run(tmp_path, monkeypatch, run_id, uuid4())
    output = tmp_path / "sbom.json"

    sbom = _cli(tmp_path, "sbom", str(run_id), "-o", str(output))
    shown = _cli(tmp_path, "show", str(run_id), "--env")

    assert sbom.exit_code == 1
    assert sbom.stderr == "No package list was saved with this run.\n"
    assert not output.exists()
    assert shown.exit_code == 0, shown.output
    assert "Python:    3.13.0" in shown.output
    assert "No package list was saved with this run." in shown.output
    assert "alpha" not in shown.output


def test_sbom_finds_the_list_in_a_configured_files_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second run of one session, its list in ``files.backend`` and not in the data folder."""
    backend = tmp_path / "elsewhere"
    backend.mkdir()
    (tmp_path / "testerkit.yaml").write_text(
        f"name: test\ndata_dir: data\nfiles:\n  backend: {backend.as_uri()}\n"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TESTERKIT_FILES_BACKEND", raising=False)
    files._reset_for_tests()
    data = tmp_path / "data"
    run_id, session_id = uuid4(), uuid4()
    _saved_run(data, monkeypatch, run_id, session_id)
    _install(monkeypatch, alpha="1.0")
    write_package_list(run_id=uuid4(), session_id=session_id, data_dir=data)
    _install(monkeypatch, alpha="1.5")
    write_package_list(run_id=run_id, session_id=session_id, data_dir=data)

    sbom = _cli(data, "sbom", str(run_id))

    assert not list(data.rglob("packages*.json"))
    assert sorted(p.name for p in backend.rglob("packages*.json") if ".meta" not in p.name) == [
        "packages.json",
        "packages_2.json",
    ]
    assert sbom.exit_code == 0, sbom.output
    assert [c["version"] for c in json.loads(sbom.output)["components"]] == ["1.5"]


def test_a_run_writes_its_files_into_its_data_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What ``pytest --data-dir`` gives the run is where its run files go."""
    data = tmp_path / "given"
    given: list[Path] = []

    def build_config(_config: object, _get: object, data_dir: Path) -> RunConfigManifest:
        given.append(data_dir)
        return RunConfigManifest()

    monkeypatch.setattr(
        plugin,
        "_build_run_metadata",
        lambda *_: {"uut_serial": "SN", "station_definition": None, "data_dir": str(data)},
    )
    monkeypatch.setattr(plugin, "_build_run_config", build_config)
    monkeypatch.setattr(plugin, "phase_rules", lambda _: SimpleNamespace(committed=False))
    for name in ("record_required_inputs", "_emit_run_start_events", "set_current_run_scope"):
        monkeypatch.setattr(plugin, name, lambda *_: None)
    no_warnings = SimpleNamespace(start=lambda _: None)
    monkeypatch.setattr(plugin.saved_warnings, "run_warnings_of", lambda _: no_warnings)
    config = SimpleNamespace(stash=pytest.Stash())
    config.stash[plugin.PROJECT_KEY] = None
    session = SimpleNamespace(config=config, stash=pytest.Stash())
    session.stash[plugin.SESSION_ID_KEY] = uuid4()
    session.stash[plugin.SESSION_SCOPE_KEY] = SimpleNamespace(machine_id="m", event_log=None)

    scope = plugin._open_run(session, lambda _: None)  # type: ignore[arg-type]

    assert given == [data]
    rows = catalog_manager.list_artifacts(data / "files", run_id=str(scope.test_run.run_id))
    assert sorted(row["name"] for row in rows) == ["packages.json", "run_config.json"]
