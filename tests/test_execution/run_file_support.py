"""Shared helper: find one run's parquet file through the runs index.

Tests that share the project data folder must never walk it (it can hold
tens of thousands of run files). The runs index records each run's
``file_path``; poll it for the run, then read only that file.
"""

from __future__ import annotations

import time
from pathlib import Path

from testerkit.analysis.runs_query import RunsQuery


def wait_for_run_file(
    *, session_id: str | None = None, serial: str | None = None, timeout: float = 30.0
) -> Path:
    """Poll the index until the run's parquet exists on disk; return its path.

    Exactly one of ``session_id`` / ``serial`` selects the run (the newest
    match for a serial). The run is visible from the live overlay before the
    daemon writes its file, so this waits for ``file_path`` to exist.
    """
    assert (session_id is None) != (serial is None), "pass exactly one of session_id / serial"
    deadline = time.monotonic() + timeout
    q = RunsQuery()
    try:
        while time.monotonic() < deadline:
            if session_id is not None:
                runs = q.list_for_session(session_id, include_incomplete=True)
            else:
                runs = q.list_recent(1, include_incomplete=True, uut_serial_number=serial)
            for run in runs:
                if run.file_path and Path(run.file_path).exists():
                    return Path(run.file_path)
            time.sleep(0.2)
    finally:
        q.close()
    raise AssertionError(f"no run file indexed for session={session_id!r} serial={serial!r}")
