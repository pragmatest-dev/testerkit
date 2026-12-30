"""A lock conflict on the index file is never treated as corruption (the file is kept)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import duckdb
import pytest

from testerkit.data import _index_epoch


def _make_index(path: Path) -> None:
    c = duckdb.connect(str(path))
    c.execute("CREATE TABLE _index_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
    c.execute("INSERT INTO _index_meta VALUES ('built_at', 'x')")
    c.execute("CREATE TABLE t (x INTEGER)")
    c.execute("INSERT INTO t VALUES (1)")
    _index_epoch._stamp_folder(c, path.parent)
    c.close()


def _hold(path: Path, seconds: float) -> subprocess.Popen[str]:
    code = (
        "import duckdb, sys, time\n"
        f"c = duckdb.connect({str(path)!r})\n"
        "print('held', flush=True)\n"
        f"time.sleep({seconds})\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    assert proc.stdout is not None and proc.stdout.readline().strip() == "held"
    return proc


def _release(proc: subprocess.Popen[str]) -> None:
    proc.wait()
    assert proc.stdout is not None
    proc.stdout.close()


def _open(path: Path) -> tuple[duckdb.DuckDBPyConnection, bool]:
    return _index_epoch.open_index(
        path,
        ensure_schema=lambda c: None,
        stamp_meta=lambda c: None,
        index_file_is_the_cause=lambda d: True,  # would discard, were the lock misread
    )


def test_lock_conflict_raises_and_keeps_the_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idx = tmp_path / "idx.duckdb"
    _make_index(idx)
    monkeypatch.setattr(_index_epoch, "LOCK_RETRY_SECONDS", 0.5)
    proc = _hold(idx, 6)
    try:
        with pytest.raises(duckdb.IOException):
            _open(idx)
    finally:
        proc.kill()  # the holder has served; do not wait out its sleep
        _release(proc)
    c = duckdb.connect(str(idx))
    assert c.execute("SELECT count(*) FROM t").fetchone() == (1,)


def test_lock_released_within_the_wait_opens_normally(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idx = tmp_path / "idx.duckdb"
    _make_index(idx)
    monkeypatch.setattr(_index_epoch, "LOCK_RETRY_SECONDS", 20)
    proc = _hold(idx, 2)
    try:
        conn, fresh = _open(idx)
    finally:
        _release(proc)
    assert fresh is False
    assert conn.execute("SELECT count(*) FROM t").fetchone() == (1,)
