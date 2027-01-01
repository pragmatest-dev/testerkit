"""``testerkit data prune`` keeps the events of a run that has no saved run file (#58).

The tests share one folder and one events service, which the prune starts: it is what knows
which runs are open. So each test looks for its own files only.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunRow
from testerkit.cli import main
from testerkit.config_versions import read_run_config
from testerkit.data import retention
from testerkit.data.backends._event_accumulator import EventAccumulator
from testerkit.data.backends.parquet import materialize_run_to_parquet
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.event_log import EventLog, read_event_file
from testerkit.data.event_store import EventStore
from testerkit.data.events import (
    OutputRecorded,
    RunMaterialized,
    RunStarted,
    SessionStarted,
    StepEnded,
    StepStarted,
)
from testerkit.data.retention import PruneNotes, prune_all
from testerkit.execution.run_config import write_run_config

OLD = (date.today() - timedelta(days=60)).isoformat()
TODAY = datetime.now(UTC).date().isoformat()


pytestmark = pytest.mark.xdist_group("prune-unsaved-runs")


@pytest.fixture(scope="module")
def project(tmp_path_factory: pytest.TempPathFactory):
    folder = tmp_path_factory.mktemp("unsaved")
    (folder / "testerkit.yaml").write_text(f"name: test\ndata_dir: {folder / 'data'}\n")
    yield folder
    DuckDBDaemonManager(folder / "data" / "events").force_restart()


@pytest.fixture
def data(project: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.chdir(project)
    yield project / "data"
    (project / "data" / "events" / "_forward_cursor.json").unlink(missing_ok=True)


def _write(events: Path, *runs: str, saved: tuple[str, ...] = ()) -> Path:
    """One event file with the start of each of *runs*, and the save of those in *saved*."""
    session = uuid4()
    log = EventLog(events, session)
    log.emit(SessionStarted(session_id=session))
    ids = {}
    for name in runs:
        ids[name] = uuid4()
        log.emit(RunStarted(session_id=session, run_id=ids[name], uut_serial_number=name))
    for name in saved:
        log.emit(
            RunMaterialized(
                session_id=session, run_id=ids[name], materializer="parquet", destination="x"
            )
        )
    log.close()
    (written,) = events.glob(f"*/{session}-*.arrow")
    old = events / OLD / written.name
    old.parent.mkdir(exist_ok=True)
    written.rename(old)
    return old


def _read_by_the_service(data: Path) -> None:
    """Events written by a test here reach a running service as a run's do."""
    store = EventStore(_data_dir=data)
    assert store.ingest_files(list((data / "events").glob("*/*.arrow")))
    store.close()


def _mark_sent(events: Path) -> None:
    cursor = {}
    for path in events.glob("*/*.arrow"):
        table, _ = read_event_file(path)
        assert table is not None
        cursor[table.column("writer_key")[0].as_py()] = 1_000
    (events / "_forward_cursor.json").write_text(json.dumps(cursor))


def test_the_events_of_a_run_that_was_not_saved_are_kept(data: Path) -> None:
    events = data / "events"
    not_saved = _write(events, "a")
    saved = _write(events, "b", saved=("b",))
    both = _write(events, "c", "d", saved=("c",))
    _read_by_the_service(data)
    _mark_sent(events)

    dry = prune_all(data, "30d", data_types=("events",), dry_run=True)
    assert saved in dry["events"] and saved.exists()

    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("events",), notes=notes)

    assert saved in result["events"]
    assert not saved.exists() and not_saved.exists() and both.exists()
    assert len(notes.kept_event_folders[retention.KEPT_RUN_NOT_SAVED]) == 1


def _unsaved_run(data: Path, *, told: bool = True) -> tuple[RunStarted, Path, Path]:
    """A run that started and was never saved, with its configuration, an attached file and a
    recording, all in an old date folder."""
    session_id, run_id = uuid4(), uuid4()
    write_run_config(
        {"testerkit.yaml": "name: test\n"}, run_id=run_id, session_id=session_id, data_dir=data
    )
    old = data / "files" / OLD
    old.mkdir(parents=True, exist_ok=True)
    (data / "files" / TODAY / str(session_id)).rename(old / str(session_id))
    (old / str(session_id) / "shot.bin").write_bytes(b"x")
    (old / str(session_id) / "shot.bin.meta.json").write_text("{}")
    recording = data / "channels" / OLD / f"dmm.v_{str(session_id)[:8]}.arrow"
    recording.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"value": [1.0]})
    with ipc.new_stream(str(recording), table.schema) as writer:
        writer.write_table(table)
    started = RunStarted(
        session_id=session_id,
        run_id=run_id,
        uut_serial_number="SN1",
        station_hostname="host-1",
        run_config_uri=f"file://{OLD}/{session_id}/run_config.yaml",
    )
    log = EventLog(data / "events", session_id)
    log.emit(started)
    log.close()
    (written,) = (data / "events").glob(f"*/{session_id}-*.arrow")
    (data / "events" / OLD).mkdir(parents=True, exist_ok=True)
    written.rename(data / "events" / OLD / written.name)
    if told:
        _read_by_the_service(data)
    return started, old / str(session_id), recording


def _another_sessions_file(data: Path) -> Path:
    other = data / "files" / OLD / str(uuid4()) / "other.bin"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_bytes(b"x")
    return other


def test_what_a_run_that_was_not_saved_holds_is_kept_until_it_is_saved(data: Path) -> None:
    started, session_files, recording = _unsaved_run(data)
    other = _another_sessions_file(data)

    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("files", "channels"), notes=notes)

    own = {session_files / "run_config.yaml", session_files / "shot.bin"}
    assert other in result["files"] and not own & set(result["files"])
    assert recording not in result["channels"] and recording.exists()
    assert own <= set(notes.kept_files[retention.KEPT_RUN_NOT_SAVED])
    assert recording in notes.kept_channels[retention.KEPT_RUN_NOT_SAVED]

    # Saved from its events, as the runs service does once the disk has room again.
    saved = EventAccumulator()
    saved.on_event(started)
    step = {"step_name": "t", "step_index": 0, "step_path": "t"}
    ids = {"session_id": started.session_id, "run_id": started.run_id}
    saved.on_event(StepStarted(**ids, **step, step_type="test", step_target="t"))
    saved.on_event(StepEnded(**ids, **step, outcome="passed"))
    assert materialize_run_to_parquet(saved, data) is not None
    row = RunRow(run_id=str(started.run_id), run_config_uri=started.run_config_uri)
    assert read_run_config(row, data) == {"testerkit.yaml": "name: test\n"}


def test_everything_is_kept_when_the_events_service_cannot_say(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, session_files, recording = _unsaved_run(data)
    other = _another_sessions_file(data)
    _mark_sent(data / "events")  # else the events are kept as not sent
    monkeypatch.setattr(EventStore, "caught_up", lambda self: False)
    monkeypatch.setattr(retention, "_EVENTS_WAIT_SECONDS", 0.0)

    notes = PruneNotes()
    result = prune_all(data, "30d", data_types=("files", "channels", "events"), notes=notes)

    assert result == {"files": [], "channels": [], "events": []}
    assert other.exists() and recording.exists() and session_files.exists()
    assert other in notes.kept_files[retention.KEPT_NOT_KNOWN]
    assert recording in notes.kept_channels[retention.KEPT_NOT_KNOWN]
    assert notes.kept_event_folders[retention.KEPT_NOT_KNOWN]
    assert retention.KEPT_RUN_NOT_SAVED not in {*notes.kept_files, *notes.kept_event_folders}


def test_a_run_saved_while_prune_runs_keeps_its_files(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run files are read before its file is there, and the service is asked after it is."""
    started, session_files, recording = _unsaved_run(data)
    read_run_files = retention._scan_run_refs

    def saved_meanwhile(data_dir: Path):
        refs = read_run_files(data_dir)
        store = EventStore(_data_dir=data)
        store.emit(
            RunMaterialized(
                session_id=started.session_id,
                run_id=started.run_id,
                materializer="parquet",
                destination="x",
            )
        )
        store.close()
        return refs

    monkeypatch.setattr(retention, "_scan_run_refs", saved_meanwhile)

    result = prune_all(data, "30d", data_types=("files", "channels"))

    assert session_files / "shot.bin" not in result["files"]
    assert recording not in result["channels"]
    assert (session_files / "shot.bin").exists() and recording.exists()


def test_a_file_of_another_session_that_an_unsaved_run_links_is_kept(data: Path) -> None:
    started, _, _ = _unsaved_run(data)
    linked, not_linked = _another_sessions_file(data), _another_sessions_file(data)
    log = EventLog(data / "events", started.session_id)
    log.emit(
        OutputRecorded(
            session_id=started.session_id,
            run_id=started.run_id,
            name="capture",
            value=f"file://{linked.relative_to(data / 'files').as_posix()}",
        )
    )
    log.close()
    _read_by_the_service(data)

    result = prune_all(data, "30d", data_types=("files",))

    assert not_linked in result["files"] and linked.exists()


@pytest.mark.parametrize("store", ["files", "channels"])
def test_an_event_that_never_reached_the_running_service_still_counts(
    data: Path, store: str
) -> None:
    """A failed send leaves the event in its file only."""
    _read_by_the_service(data)  # the service is running before the event is written
    _, session_files, recording = _unsaved_run(data, told=False)

    result = prune_all(data, "30d", data_types=(store,))

    own = session_files / "shot.bin" if store == "files" else recording
    assert own not in result[store] and own.exists()


needs_permissions = pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="chmod 0 does not stop a read here"
)


@contextmanager
def _unreadable(events: Path, session_id: object) -> Iterator[Path]:
    (path,) = (events / OLD).glob(f"{session_id}-*.arrow")
    path.chmod(0)
    try:
        yield path
    finally:
        path.chmod(0o644)


@needs_permissions
def test_a_file_the_service_once_could_not_read_is_read_again(data: Path) -> None:
    started, session_files, _ = _unsaved_run(data, told=False)
    with _unreadable(data / "events", started.session_id) as event_file:
        store = EventStore(_data_dir=data)
        store.ingest_files([event_file])
        store.close()
    _mark_sent(data / "events")

    prune_all(data, "30d", data_types=("files", "events"))

    assert event_file.exists() and (session_files / "shot.bin").exists()


@needs_permissions
def test_what_is_of_an_unreadable_event_files_session_is_kept(data: Path) -> None:
    started, session_files, recording = _unsaved_run(data, told=False)
    other = _another_sessions_file(data)
    notes = PruneNotes()

    with _unreadable(data / "events", started.session_id):
        result = prune_all(data, "30d", data_types=("files", "channels"), notes=notes)

    assert (session_files / "shot.bin").exists() and recording.exists()
    assert session_files / "shot.bin" in notes.kept_files[retention.KEPT_NOT_KNOWN]
    assert recording in notes.kept_channels[retention.KEPT_NOT_KNOWN]
    assert other in result["files"]  # one such file does not stop the rest


def test_the_service_is_asked_once_for_all_stores(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _unsaved_run(data)
    asked = []
    ask = EventStore._unsaved_runs

    def counted(store: EventStore):
        asked.append(1)
        return ask(store)

    monkeypatch.setattr(EventStore, "_unsaved_runs", counted)

    prune_all(data, "30d", data_types=("files", "channels", "events"), dry_run=True)

    assert len(asked) == 1


def test_prune_names_the_next_step(data: Path) -> None:
    _unsaved_run(data)

    shown = CliRunner().invoke(main, ["data", "prune", "--older-than", "30d", "--store", "files"])

    assert shown.exit_code == 0, shown.output
    assert "testerkit runs --refused" in shown.output
    assert "testerkit runs add-again" in shown.output
