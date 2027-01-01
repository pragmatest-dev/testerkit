"""The forwarder reads a window of recent date folders, not the whole history.

A pass costs the recent days: folders are looked up by name from a per-store
watermark, files in older folders are not opened, and a cursor entry older than the
window is dropped so the cursor file stays bounded.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from testerkit import replication
from testerkit.cli import forward_cmd
from testerkit.data.retention import request_full_forward_check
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
    forward_cmd._advance_window(marks, "runs", win, runs_dir, None)
    assert {p.name for p in posted} == {old.name, new.name}

    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    assert win.folders is not None
    assert old_dir not in win.folders and new_dir in win.folders
    # The old day's file is no longer even looked at.
    assert read_new_run_artifacts(runs_dir, set(), win.folders)
    assert all(
        a.path.parent == new_dir for a in read_new_run_artifacts(runs_dir, set(), win.folders)
    )


def test_runs_cursor_keeps_entries_past_the_window_and_drops_them_when_the_folder_is_gone(
    tmp_path: Path, monkeypatch
) -> None:
    runs_dir = tmp_path / "runs" / "runs"
    new_dir = runs_dir / _day(0)
    new_dir.mkdir(parents=True)
    path = _materialize_one_run(runs_dir, run_id=uuid.uuid4(), session_id=uuid.uuid4())
    path.rename(new_dir / path.name)
    (runs_dir / _day(-40)).mkdir()  # an old folder that still exists
    cursor = tmp_path / "runs-cursor.json"
    forward_cmd._save_runs_cursor(
        cursor,
        {("old-kept", "h1"), ("old-gone", "h2"), ("legacy", "h3")},
        {"old-kept": _day(-40), "old-gone": _day(-41)},
    )
    monkeypatch.setattr(
        forward_cmd, "_post_run_parquet", lambda *a, **k: {"disposition": "accepted"}
    )
    marks = tmp_path / forward_cmd._WATERMARKS_FILE
    marks.write_text(f'{{"runs": "{_day(0)}"}}')
    win = forward_cmd._window(runs_dir, marks, "runs", use_cursor=True)
    forward_cmd._forward_runs_once(runs_dir, cursor, "http://x", "t", timeout=5, window=win)
    kept = {r for r, _ in forward_cmd._load_runs_cursor(cursor)}
    assert "old-kept" in kept  # past the window, folder still there: kept
    assert "old-gone" not in kept  # folder gone: forgotten
    assert "legacy" in kept  # no recorded date: kept, never guessed


def test_files_cursor_keeps_entries_past_the_window_and_drops_them_when_the_folder_is_gone(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        replication.FileArtifactMetadata, "model_validate_json", lambda _raw: object()
    )
    files_dir = tmp_path / "files"
    (files_dir / _day(-40)).mkdir(parents=True)
    d = files_dir / _day(0) / "sess"
    d.mkdir(parents=True)
    (d / "a.bin").write_bytes(b"x")
    (d / "a.bin.meta.json").write_text("{}")
    cursor = tmp_path / "files-cursor.json"
    forward_cmd._save_files_cursor(
        cursor, {f"file://{_day(-40)}/s/a", f"file://{_day(-41)}/s/b", "odd"}
    )
    monkeypatch.setattr(forward_cmd, "_post_file_blob", lambda *a, **k: {})
    win = forward_cmd._Window([files_dir / _day(0)])
    forward_cmd._forward_files_once(files_dir, cursor, "http://x", "t", timeout=5, window=win)
    kept = forward_cmd._load_files_cursor(cursor)
    assert f"file://{_day(-40)}/s/a" in kept
    assert f"file://{_day(-41)}/s/b" not in kept
    assert "odd" in kept  # no date: stays
    assert f"file://{_day(0)}/sess/a.bin" in kept


def test_a_pass_does_not_write_its_watermark_after_a_full_check_was_requested(
    tmp_path: Path,
) -> None:
    store = tmp_path / "runs" / "runs"
    (store / _day(0)).mkdir(parents=True)
    marks = tmp_path / "events" / forward_cmd._WATERMARKS_FILE
    # A first-ever pass: no watermark, no token.
    token = forward_cmd._check_token(marks)
    win = forward_cmd._window(store, marks, "runs", use_cursor=True)
    request_full_forward_check(tmp_path)  # an import lands meanwhile
    forward_cmd._advance_window(marks, "runs", win, store, token)
    assert "runs" not in json.loads(marks.read_text())  # the copied folders stay unread-able
    # The next pass takes the new token and may advance.
    token = forward_cmd._check_token(marks)
    win = forward_cmd._window(store, marks, "runs", use_cursor=True)
    assert win.folders is None
    forward_cmd._advance_window(marks, "runs", win, store, token)
    assert json.loads(marks.read_text())["runs"] == _day(0)


def test_a_full_check_clears_marks_but_keeps_the_keys_and_the_sent_lists(tmp_path: Path) -> None:
    marks = tmp_path / "events" / forward_cmd._WATERMARKS_FILE
    marks.parent.mkdir(parents=True)
    marks.write_text(json.dumps({"events": _day(0), "runs": _day(0)}))
    cursor = tmp_path / "runs" / "_forward_cursor.json"
    forward_cmd._save_runs_cursor(cursor, {("r", "h")}, {"r": _day(0)})
    request_full_forward_check(tmp_path)
    after = json.loads(marks.read_text())
    assert after["events"] is None and after["runs"] is None
    assert forward_cmd._load_runs_cursor(cursor) == {("r", "h")}  # the check sends only unlisted
    win = forward_cmd._window(tmp_path / "runs" / "runs", marks, "runs", use_cursor=True)
    assert win.folders is None


def test_a_full_check_on_a_bench_with_no_marks_writes_only_the_token(tmp_path: Path) -> None:
    request_full_forward_check(tmp_path)
    saved = json.loads((tmp_path / "events" / forward_cmd._WATERMARKS_FILE).read_text())
    assert set(saved) == {"check_token"}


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


def test_files_list_is_saved_once_per_pass_and_when_the_second_of_three_posts_fails(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        replication.FileArtifactMetadata, "model_validate_json", lambda _raw: object()
    )
    files_dir = tmp_path / "files"
    d = files_dir / _day(0) / "sess"
    d.mkdir(parents=True)
    for name in ("a", "b", "c"):
        (d / f"{name}.bin").write_bytes(b"x")
        (d / f"{name}.bin.meta.json").write_text("{}")
    saves: list[int] = []
    real_save = forward_cmd._save_files_cursor
    monkeypatch.setattr(
        forward_cmd,
        "_save_files_cursor",
        lambda path, sent, *checked: (saves.append(len(sent)), real_save(path, sent, *checked)),
    )
    posts: list[str] = []

    def post(url, token, rec, *, timeout):
        posts.append(rec.uri)
        if len(posts) == 2:
            raise OSError("network down")
        return {}

    monkeypatch.setattr(forward_cmd, "_post_file_blob", post)
    cursor = tmp_path / "files-cursor.json"
    with pytest.raises(OSError):
        forward_cmd._forward_files_once(files_dir, cursor, "http://x", "t", timeout=5)
    assert saves == [1]
    assert len(forward_cmd._load_files_cursor(cursor)) == 1
    # Nothing sent, nothing saved.
    saves.clear()
    nothing = tmp_path / "other-cursor.json"
    monkeypatch.setattr(forward_cmd, "_post_file_blob", lambda *a, **k: {})
    forward_cmd._forward_files_once(
        files_dir, nothing, "http://x", "t", timeout=5, use_cursor=False
    )
    assert saves == [] and not nothing.exists()
