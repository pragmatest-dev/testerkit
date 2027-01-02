"""``testerkit forward`` uploads every saved run once: new runs, and the ones 0.7 saved.

No daemon, no network: run files are written to a tmp dir and the HTTP POST is replaced.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from testerkit.cli import forward_cmd
from testerkit.client import TesterKitClient
from testerkit.data.backends.parquet import run_file_path
from testerkit.data.data_dir import events_folder, runs_folder


def _save_client_run(data_dir: Path, serial: str = "SN1") -> str:
    run = TesterKitClient(data_dir=data_dir).start_run(
        uut_serial_number=serial, station_definition="st"
    )
    return str(run.finish().run_id)


def _forward(data_dir: Path, monkeypatch) -> list[str]:
    posted, result = _invoke(data_dir, monkeypatch)
    assert result.exit_code == 0, result.output
    return posted


def _invoke(data_dir: Path, monkeypatch) -> tuple[list[str], Result]:
    posted: list[str] = []

    def _post(url, token, artifact, *, timeout):
        posted.append(artifact.run_id)
        return {"disposition": "accepted"}

    monkeypatch.setattr(forward_cmd, "_post_run_parquet", _post)
    result = CliRunner().invoke(
        forward_cmd.forward,
        ["--once", "--url", "http://x", "--token", "t", "--data-dir", str(data_dir)],
    )
    return posted, result


def test_a_run_saved_by_the_client_is_uploaded(tmp_path: Path, monkeypatch) -> None:
    run_id = _save_client_run(tmp_path)

    assert _forward(tmp_path, monkeypatch) == [run_id]


def _save_as_0_7(data_dir: Path, serial: str) -> str:
    """A run of pytest as 0.7 saved it: ``<data_dir>/runs/runs/<date>/``."""
    run_id = _save_client_run(data_dir, serial)
    [path] = runs_folder(data_dir).glob(f"*/*_{serial}.parquet")
    old = runs_folder(data_dir) / "runs" / path.parent.name / path.name
    old.parent.mkdir(parents=True)
    path.rename(old)
    return run_id


def test_both_folders_are_uploaded_each_run_once(tmp_path: Path, monkeypatch) -> None:
    old = _save_as_0_7(tmp_path, "OLD")
    new = _save_client_run(tmp_path, "NEW")

    assert sorted(_forward(tmp_path, monkeypatch)) == sorted([old, new])
    assert _forward(tmp_path, monkeypatch) == []


def test_the_upload_records_of_0_7_still_hold(tmp_path: Path, monkeypatch) -> None:
    """0.7 listed what it sent with the date folder, and marked how far it had read the old
    folder. Nothing on the list is sent again, and a client run older than that mark is sent."""
    sent_by_0_7 = _save_as_0_7(tmp_path, "SENT")
    never_sent = _save_client_run(tmp_path, "CLIENT")
    [path] = (runs_folder(tmp_path) / "runs").glob("*/*.parquet")
    content_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    forward_cmd._save_runs_cursor(
        runs_folder(tmp_path) / "_forward_cursor.json",
        {(sent_by_0_7, content_hash)},
        {sent_by_0_7: path.parent.name},
    )
    marks = events_folder(tmp_path) / "_forward_watermarks.json"
    marks.parent.mkdir(parents=True, exist_ok=True)
    marks.write_text(json.dumps({"runs": "2999-01-01"}))

    assert _forward(tmp_path, monkeypatch) == [never_sent]
    assert _forward(tmp_path, monkeypatch) == []


@pytest.mark.skipif(
    not hasattr(os, "geteuid") or os.geteuid() == 0, reason="needs a folder that can't be listed"
)
@pytest.mark.parametrize("uploaded_before", [False, True])
def test_a_run_folder_that_cannot_be_read_is_sent_later(
    tmp_path: Path, monkeypatch, uploaded_before: bool
) -> None:
    if uploaded_before:  # the pass reads only the recent date folders
        _save_client_run(tmp_path, "FIRST")
        _forward(tmp_path, monkeypatch)
    old = _save_as_0_7(tmp_path, "OLD")
    new = _save_client_run(tmp_path, "NEW")
    old_folder = runs_folder(tmp_path) / "runs"
    old_folder.chmod(0)
    try:
        posted, result = _invoke(tmp_path, monkeypatch)
    finally:
        old_folder.chmod(0o755)

    assert result.exit_code != 0
    assert "cannot be read" in result.output
    assert posted == [new]
    assert _forward(tmp_path, monkeypatch) == [old]


def test_the_first_pass_after_an_upgrade_says_that_client_runs_are_sent(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    _save_client_run(tmp_path)
    marks = events_folder(tmp_path) / "_forward_watermarks.json"
    marks.parent.mkdir(parents=True, exist_ok=True)
    marks.write_text(json.dumps({"runs": "2999-01-01"}))

    with caplog.at_level(logging.INFO):
        _forward(tmp_path, monkeypatch)
        _forward(tmp_path, monkeypatch)

    assert caplog.text.count("are uploaded too") == 1


def test_a_run_with_a_file_in_the_old_folder_is_written_there_again(tmp_path: Path) -> None:
    started = datetime(2026, 9, 21, 10, 0, tzinfo=UTC)
    runs = runs_folder(tmp_path)
    new = run_file_path(runs, started, "abcdef12-0000", "SN1")
    assert new.parent == runs / "2026-09-21"
    old = runs / "runs" / "2026-09-21" / new.name
    old.parent.mkdir(parents=True)
    old.touch()

    assert run_file_path(runs, started, "abcdef12-0000", "SN1") == old


def test_a_run_that_started_before_the_recent_days_is_uploaded_when_it_ends(
    tmp_path: Path, monkeypatch
) -> None:
    """A run file is filed under the day its run started, which for a long run is days ago."""
    _save_client_run(tmp_path, "FIRST")
    _forward(tmp_path, monkeypatch)
    long_run = _save_client_run(tmp_path, "LONG")
    [path] = runs_folder(tmp_path).glob("*/*_LONG.parquet")
    started = datetime.now(UTC).date() - timedelta(days=3)
    earlier = runs_folder(tmp_path) / started.isoformat()
    earlier.mkdir()
    path.rename(earlier / path.name)

    assert _forward(tmp_path, monkeypatch) == [long_run]
