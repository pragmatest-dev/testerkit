"""``testerkit data promote`` leaves runs it cannot read in the project folder (decision 183).

Runs come from the real writer. The global store is redirected into ``tmp_path`` and the
project config is faked, so nothing touches the real data dir.
"""

from __future__ import annotations

import importlib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

from testerkit.cli import data_cmd, main
from testerkit.data.channels.store import ChannelStore
from testerkit.data.event_log import EventLog
from testerkit.data.events import SessionStarted
from testerkit.data.retention import KEPT_EVENTS_BEING_WRITTEN, KEPT_HALF_WRITTEN
from tests.test_data.real_run import write_run

_SID = "abcdef1234567890"  # the session id real_run writes under; short = abcdef12
_DATE = datetime.now(UTC).date().isoformat()


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "testerkit.yaml").write_text("name: p\ndata_dir: data\n")
    monkeypatch.setattr(
        importlib.import_module("testerkit.connect"),
        "_find_project_config",
        lambda: (proj, SimpleNamespace(data_dir="data")),
    )
    monkeypatch.setattr(data_cmd, "global_data_dir", lambda: tmp_path / "global")
    return proj


def _stamp(path: Path, version: str) -> None:
    """Rewrite a real run's schema stamp, as an older or newer TesterKit would have left it."""
    table = pq.read_table(path)
    metadata = {**(table.schema.metadata or {}), b"schema_version": version.encode()}
    pq.write_table(table.replace_schema_metadata(metadata), path)


def _promote(*args: str):
    return CliRunner().invoke(main, ["data", "promote", *args])


def _file(project: Path, name: str) -> Path:
    path = project / "data" / "files" / _DATE / _SID / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"blob")
    return path


def _run_with_file(project: Path, name: str) -> Path:
    """A real daemon-layout run referencing ``files/<date>/<sid>/<name>``."""
    _file(project, name)
    return write_run(project / "data" / "runs", {"capture": f"file://{_DATE}/{_SID}/{name}"})


def test_an_older_format_run_is_left_behind_with_count_and_reason(
    project: Path, tmp_path: Path
) -> None:
    old = write_run(project / "data" / "runs", {})
    _stamp(old, "0.1")
    ok = write_run(project / "data" / "runs", {})

    result = _promote()

    assert result.exit_code == 0, result.output
    assert "1 run(s) left behind" in result.output
    assert "1 older format" in result.output
    assert (tmp_path / "global" / "runs" / "runs" / ok.parent.name / ok.name).exists()
    assert not (tmp_path / "global" / "runs" / "runs" / old.parent.name / old.name).exists()


def test_a_newer_format_run_is_left_behind_with_its_reason(project: Path) -> None:
    newer = write_run(project / "data" / "runs", {})
    _stamp(newer, "99.0")
    result = _promote("--dry-run")
    assert result.exit_code == 0, result.output
    assert "1 newer format" in result.output


def test_a_damaged_run_file_does_not_stop_promote(project: Path, tmp_path: Path) -> None:
    damaged = write_run(project / "data" / "runs", {})
    damaged.write_bytes(b"not a parquet file")
    ok = write_run(project / "data" / "runs", {})

    result = _promote()

    assert result.exit_code == 0, result.output
    assert "1 damaged" in result.output
    assert (tmp_path / "global" / "runs" / "runs" / ok.parent.name / ok.name).exists()
    assert not (tmp_path / "global" / "runs" / "runs" / damaged.parent.name / damaged.name).exists()


def test_data_only_an_unreadable_run_uses_stays_in_the_project_folder(
    project: Path, tmp_path: Path
) -> None:
    unreadable = _run_with_file(project, "only_old.bin")
    _stamp(unreadable, "0.1")
    _run_with_file(project, "shared.bin")  # a readable run uses this one

    result = _promote()

    assert result.exit_code == 0, result.output
    carried = tmp_path / "global" / "files" / _DATE / _SID
    assert (carried / "shared.bin").exists()
    assert not (carried / "only_old.bin").exists()


def test_runs_saved_through_the_python_client_are_carried(project: Path, tmp_path: Path) -> None:
    client = write_run(project / "data", {})
    assert client.parent.parent == project / "data" / "runs"

    result = _promote()

    assert result.exit_code == 0, result.output
    assert (tmp_path / "global" / "runs" / client.parent.name / client.name).exists()


def test_no_folder_deletion_is_suggested_while_unreadable_runs_remain(project: Path) -> None:
    old = write_run(project / "data" / "runs", {})
    _stamp(old, "0.1")
    write_run(project / "data" / "runs", {})

    result = _promote()

    assert "rm -rf" not in result.output
    assert "remove it" not in result.output


def test_the_closing_message_names_the_folder_and_how_to_bring_the_runs_in_later(
    project: Path,
) -> None:
    old = write_run(project / "data" / "runs", {})
    _stamp(old, "0.1")

    result = _promote()

    folder = str((project / "data").resolve())
    assert f"testerkit data import {folder}" in result.output
    assert "starter runs" in result.output
    assert "whole folder" in result.output


def test_the_folder_is_still_named_for_removal_when_every_run_was_readable(
    project: Path,
) -> None:
    write_run(project / "data" / "runs", {})
    result = _promote()
    assert result.exit_code == 0, result.output
    assert "rm -rf" not in result.output  # the folder is named, with no shell command
    assert "delete it yourself" in result.output


def test_the_global_store_re_indexes_after_the_copy(project: Path, tmp_path: Path) -> None:
    runs = tmp_path / "global" / "runs"
    runs.mkdir(parents=True)
    stale = runs / "_index.0123456789ab.duckdb"
    stale.write_bytes(b"old index")
    write_run(project / "data" / "runs", {})

    result = _promote()

    assert result.exit_code == 0, result.output
    assert not stale.exists()
    assert "rebuild" in result.output


def test_help_does_not_claim_promote_can_be_re_run() -> None:
    result = CliRunner().invoke(main, ["data", "promote", "--help"])
    assert "Idempotent" not in result.output
    assert "Re-running" not in result.output


def test_a_file_that_is_still_written_stays_in_the_project(project: Path, tmp_path: Path) -> None:
    channels = ChannelStore(project / "data", uuid4(), flush_threshold=1)
    channels.open()
    channels.write("done", 1.0)
    channels.close()
    channels = ChannelStore(project / "data", uuid4(), flush_threshold=1)
    channels.open()
    channels.write("growing", 1.0)
    events = EventLog(project / "data" / "events", uuid4())
    events.emit(SessionStarted(session_id=events.session_id))
    events.flush()

    result = _promote()
    channels.close()
    events.close()

    assert result.exit_code == 0, result.output
    assert f": {KEPT_HALF_WRITTEN}" in result.output
    assert f": {KEPT_EVENTS_BEING_WRITTEN}" in result.output
    copied = sorted((tmp_path / "global").glob("channels/*/*.arrow"))
    assert [p.name.split("_")[0] for p in copied] == ["done"]
    assert list((tmp_path / "global").glob("events/*/*.arrow")) == []
