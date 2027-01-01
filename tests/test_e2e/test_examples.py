"""End-to-end tests that exercise the bundled example chapters.

Keeps every example chapter honest: if any of them stop passing under
``--mock-instruments`` (and ``TESTERKIT_USE_AUTO_ANSWERS=1`` for the
prompts chapters), the suite fails. They run from inside the example
directory so pytest discovers the local
``stations/`` / ``parts/`` / ``fixtures/`` folders.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from testerkit.analysis.runs_query import RunsQuery
from tests.conftest import _stop_scratch_daemons

EXAMPLES_DIR = Path(__file__).parent.parent.parent / "examples"

CHAPTERS: tuple[str, ...] = (
    "01-vanilla",
    "02-verify",
    "03-inline-limits",
    "04-sequence",
    "05-part-spec",
    "06-station-instruments",
    "07-profiles",
    "08-waveform-evidence",
    "10-artifacts-and-byte-streams",
    "12-parallel-sites",
)


def _chapter(name: str) -> Any:
    """Tests of one chapter share its services: they run one after the other."""
    return pytest.param(name, marks=pytest.mark.xdist_group(f"example-{name}"))


def _run_pytest(cwd: Path, *extra_args: str, session: str = "") -> subprocess.CompletedProcess:
    """Run the chapter's tests under ``--mock-instruments`` with auto-confirm prompts."""
    env = {**os.environ, "TESTERKIT_USE_AUTO_ANSWERS": "1"}
    if session:
        env["_TESTERKIT_SESSION_ID"] = session
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "--mock-instruments",
        "--uut-serial-number=test",
        "--no-cov",
        "-q",
        "--tb=short",
        *extra_args,
    ]
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=180, env=env)


class TestExampleChapters:
    """One test per example chapter — all must pass with mock instruments."""

    @pytest.fixture(autouse=True)
    def _check_examples_exist(self) -> None:
        assert EXAMPLES_DIR.exists(), f"examples/ not found: {EXAMPLES_DIR}"

    @pytest.fixture(autouse=True)
    def _stop_services(self, request: pytest.FixtureRequest) -> Iterator[None]:
        """A chapter has a data folder of its own, so its services serve nothing afterwards."""
        yield
        _stop_scratch_daemons(EXAMPLES_DIR / request.node.callspec.params["chapter"])

    @pytest.mark.parametrize("chapter", [_chapter(name) for name in CHAPTERS])
    def test_chapter(self, chapter: str) -> None:
        """Each example chapter passes end-to-end under mocks."""
        chapter_dir = EXAMPLES_DIR / chapter
        assert chapter_dir.exists(), f"chapter not found: {chapter_dir}"
        session = str(uuid.uuid4())
        result = _run_pytest(chapter_dir, session=session)
        if result.returncode != 0:
            print("STDOUT:", result.stdout)
            print("STDERR:", result.stderr)
        assert result.returncode == 0, f"{chapter} failed:\n{result.stdout}\n{result.stderr}"
        if chapter == "12-parallel-sites":  # each site's run has its serial of addopts (#117)
            with RunsQuery(_data_dir=chapter_dir / "data") as runs:
                saved = runs.list_for_session(session, include_incomplete=True)
            serials = {run.site_name: run.uut_serial_number for run in saved}
            assert serials == {"left": "SN-A", "right": "SN-B"}

    @pytest.mark.parametrize("chapter", [_chapter("04-sequence")])
    def test_sequence_flow(self, chapter: str) -> None:
        """Chapter 04's flow sequence (prompt steps, requires, on_fail, a call) passes."""
        result = _run_pytest(EXAMPLES_DIR / chapter, "--sequence", "flow", "--use-auto-answers")
        if result.returncode != 0:
            print("STDOUT:", result.stdout)
            print("STDERR:", result.stderr)
        assert result.returncode == 0, f"flow failed:\n{result.stdout}\n{result.stderr}"
        assert "10 passed" in result.stdout
