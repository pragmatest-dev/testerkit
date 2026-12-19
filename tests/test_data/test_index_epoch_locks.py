"""Lock-conflict detection and folder prefixes in the derived-index helpers (M6, M7).

Windows messages and paths are written out as DuckDB and Windows produce them; these tests
were not run on Windows.
"""

from __future__ import annotations

from pathlib import PureWindowsPath

import duckdb
import pytest

from testerkit.data import _index_epoch


@pytest.mark.parametrize(
    "message",
    [
        'IO Error: Could not set lock on file "/data/runs/_index.abc.duckdb": '
        "Conflicting lock is held in /usr/bin/python3 (PID 4242) by user ryan.",
        'IO Error: Cannot open file "C:\\data\\runs\\_index.abc.duckdb": '
        "The process cannot access the file because it is being used by another process.",
    ],
)
def test_a_real_lock_message_is_a_lock_conflict(message: str) -> None:
    assert _index_epoch._is_lock_conflict(duckdb.IOException(message))


@pytest.mark.parametrize(
    "message",
    [
        'IO Error: Failure while replaying WAL file "/home/u/clock-bench/runs/_index.duckdb.wal": '
        "Catalog Error: table x does not exist",
        "IO Error: Could not read enough bytes from file '/mnt/unlocked/_index.duckdb'",
    ],
)
def test_a_damaged_index_under_a_folder_named_lock_is_not_a_lock_conflict(message: str) -> None:
    assert not _index_epoch._is_lock_conflict(duckdb.IOException(message))


def test_a_folder_prefix_ends_with_the_paths_own_separator() -> None:
    win = PureWindowsPath("C:\\data\\runs\\2026-01-01")
    assert _index_epoch.folder_prefix(win) == "C:\\data\\runs\\2026-01-01\\"
    assert str(win / "r.parquet").startswith(_index_epoch.folder_prefix(win))
