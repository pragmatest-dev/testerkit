"""End-to-end tests for ``testerkit init`` tiers.

Each case scaffolds a tier into a fresh directory, then runs ``pytest`` in it
as a subprocess the way ``test_examples.py`` runs a chapter. Every tier's
``testerkit.yaml`` carries ``data_dir: data``, which wins over the
``TESTERKIT_HOME`` fallback, so the subprocess's run files and store daemons
stay inside the scaffold and nothing reaches the global store. The daemons the
subprocess leaves behind are stopped when the case ends.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from testerkit.init import init_project


@pytest.fixture
def scaffold(tmp_path: Path) -> Iterator[Path]:
    """A fresh project directory; stops any store daemon started inside it."""
    project = tmp_path / "proj"
    project.mkdir()
    yield project
    for pid_file in (project / "data").rglob("*_pid"):
        try:
            os.kill(int(pid_file.read_text().strip()), signal.SIGTERM)
        except (ValueError, OSError):
            pass


def _run_pytest(cwd: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "pytest", "--no-cov", "-q", "--tb=short"]
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180)


def test_bringup_scaffold_passes_and_keeps_runs_local(scaffold: Path) -> None:
    """A fresh bringup scaffold passes ``pytest`` and writes its runs to ``<scaffold>/data/``."""
    init_project(scaffold, git=False, tier="bringup", name="proj")
    assert "data_dir" in (scaffold / "testerkit.yaml").read_text()

    result = _run_pytest(scaffold)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    run_files = list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert run_files, "the run's files should appear under <scaffold>/data/runs"
