"""End-to-end tests for ``testerkit init`` tiers.

Each case scaffolds a tier into a fresh directory, then runs ``pytest`` in it
as a subprocess the way ``test_examples.py`` runs a chapter. Bringup and bench
``testerkit.yaml`` files carry ``data_dir: data``, which wins over the
``TESTERKIT_HOME`` fallback, so the subprocess's run files and store daemons
stay inside the scaffold. The subprocess gets an empty ``TESTERKIT_HOME`` so
a run that escaped to the global store would show up there. The daemons the
subprocess leaves behind are stopped when the case ends.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from testerkit.init import init_project


@pytest.fixture
def scaffold(tmp_path: Path, stop_scratch_project_daemons: None) -> Path:
    """A fresh project directory; daemons started inside it stop at teardown."""
    project = tmp_path / "proj"
    project.mkdir()
    return project


def _run_pytest(cwd: Path, home: Path) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, "-m", "pytest", "--no-cov", "-q", "--tb=short"]
    env = {**os.environ, "TESTERKIT_HOME": str(home)}
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=180)


def test_bringup_scaffold_passes_and_keeps_runs_local(scaffold: Path, tmp_path: Path) -> None:
    """A fresh bringup scaffold passes ``pytest`` and writes its runs to ``<scaffold>/data/``."""
    init_project(scaffold, git=False, tier="bringup", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    run_files = list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert run_files, "the run's files should appear under <scaffold>/data/runs"
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"


def test_bench_scaffold_passes_with_the_only_station(scaffold: Path, tmp_path: Path) -> None:
    """A fresh bench scaffold passes ``pytest`` with no flags, names its station in the header
    and keeps its runs in ``<scaffold>/data/``."""
    init_project(scaffold, git=False, tier="bench", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert "station:  starter   (the only station definition)" in result.stdout
    assert "part:  example_part   (the only part definition)" in result.stdout
    assert "sequence:  example   (default_sequence)" in result.stdout
    assert list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"


def test_factory_scaffold_passes_and_prints_the_profile_tip(scaffold: Path, tmp_path: Path) -> None:
    """A fresh factory scaffold passes bare ``pytest``; no profile is selected, so the header
    names the two profiles and how to pick one."""
    init_project(scaffold, git=False, tier="factory", name="proj")
    global_home = tmp_path / "global_home"
    global_home.mkdir()

    result = _run_pytest(scaffold, global_home)

    assert result.returncode == 0, f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    assert "no profile (available:" in result.stdout
    assert "--test-profile <name>" in result.stdout
    assert list((scaffold / "data" / "runs").rglob("*.parquet"))
    assert not list(global_home.rglob("*.parquet")), "no run should reach the global store"
