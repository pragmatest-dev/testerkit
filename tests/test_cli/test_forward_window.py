"""The forwarder reads a window of recent date folders, not the whole history.

A pass costs the recent days: folders are looked up by name from a per-store
watermark, files in older folders are not opened, and a cursor entry older than the
window is dropped so the cursor file stays bounded.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

from testerkit import replication
from testerkit.cli import forward_cmd
from testerkit.replication import read_new_file_records, read_new_run_artifacts
from tests.test_cli.test_forward_runs import _materialize_one_run


def _day(offset: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def test_first_pass_reads_everything_then_only_the_window(tmp_path: Path, monkeypatch) -> None:
    runs_dir = tmp_path / "runs" / "runs"
    old = _materialize_one_run(runs_dir, run_id=uuid.uuid4(), session_id=uuid.uuid4())
    # Move the old run's file into a date folder far in the past.
    old_dir = runs_dir / _day(-30)
    old_dir.mkdir(parents=True, exist_ok=True)
    old = old.rename(old_dir / old.name)
    new_dir = runs_dir / _day(0)
    new_dir.mkdir(parents=True, exist_ok=True)
    new = _materialize_one_run(runs_dir, run_id=uuid.uuid4(), session_id=uuid.uuid4())
    new = new.rename(new_dir / new.name)

    posted: list[Path] = []

    def _post(url, token, art, *, timeout):
        posted.append(art.path)
        return {"disposition": "accepted", "run_id": art.run_id}

    monkeypatch.setattr(forward_cmd, "_post_run_parquet", _post)
    cursor = tmp_path / "runs-cursor.json"
    marks = tmp_path / forward_cmd._WATERMARKS_FILE

    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    assert win.folders is None  # no watermark: a full reconcile
    forward_cmd._forward_runs_once(runs_dir, cursor, "http://x", "t", timeout=5, window=win)
    forward_cmd._advance_window(marks, "runs", win, runs_dir)
    assert {p.name for p in posted} == {old.name, new.name}

    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    assert win.folders is not None
    assert old_dir not in win.folders and new_dir in win.folders
    # The old day's file is no longer even looked at.
    assert read_new_run_artifacts(runs_dir, set(), win.folders)
    assert all(
        a.path.parent == new_dir for a in read_new_run_artifacts(runs_dir, set(), win.folders)
    )


def test_cursor_drops_entries_older_than_the_window(tmp_path: Path, monkeypatch) -> None:
    runs_dir = tmp_path / "runs" / "runs"
    new_dir = runs_dir / _day(0)
    new_dir.mkdir(parents=True)
    path = _materialize_one_run(runs_dir, run_id=uuid.uuid4(), session_id=uuid.uuid4())
    path.rename(new_dir / path.name)
    cursor = tmp_path / "runs-cursor.json"
    forward_cmd._save_runs_cursor(
        cursor, {("ancient", "h1"), ("legacy", "h2")}, {"ancient": _day(-40)}
    )
    monkeypatch.setattr(
        forward_cmd, "_post_run_parquet", lambda *a, **k: {"disposition": "accepted"}
    )
    marks = tmp_path / forward_cmd._WATERMARKS_FILE
    marks.write_text(f'{{"runs": "{_day(0)}"}}')
    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    forward_cmd._forward_runs_once(runs_dir, cursor, "http://x", "t", timeout=5, window=win)
    kept = {r for r, _ in forward_cmd._load_runs_cursor(cursor)}
    assert "ancient" not in kept  # older than the window: forgotten
    assert "legacy" in kept  # no recorded date: kept, never guessed


def test_file_records_limited_to_window_folders(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        replication.FileArtifactMetadata, "model_validate_json", lambda _raw: object()
    )
    files_dir = tmp_path / "files"
    for offset in (-30, 0):
        d = files_dir / _day(offset) / "sess"
        d.mkdir(parents=True)
        (d / "a.bin").write_bytes(b"x")
        (d / "a.bin.meta.json").write_text("{}")
    everything = read_new_file_records(files_dir, set())
    windowed = read_new_file_records(files_dir, set(), [files_dir / _day(0)])
    assert len(everything) == 2
    assert [r.uri for r in windowed] == [f"file://{_day(0)}/sess/a.bin"]
