"""End-to-end tests for the script/demo example chapters.

A few example chapters ship runnable scripts instead of a pytest suite
(``09-instrument-streaming``, ``11-querying-data``). The companion
``test_examples.py`` runs the pytest-suite chapters; this harness runs each
script chapter's entrypoint(s) in order and asserts a clean exit, so a
refactor that breaks an example's imports or runtime fails the suite.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.conftest import _stop_scratch_daemons

EXAMPLES_DIR = Path(__file__).parent.parent.parent / "examples"

# chapter -> ordered ``((script_relpath, env_overrides), ...)``. Order matters:
# ``11`` seeds the data its second script then queries; ``09`` streams a 1 s
# slice via ``TESTERKIT_STREAM_SECONDS`` instead of the demo's 60 s default, which
# still exercises the full connect -> instrument -> stream -> write path.
SCRIPT_CHAPTERS: dict[str, tuple[tuple[str, dict[str, str]], ...]] = {
    "11-querying-data": (
        ("scripts/seed_runs.py", {}),
        ("scripts/analyze.py", {}),
    ),
    "09-instrument-streaming": (
        ("scripts/live_dmm_monitor.py", {"TESTERKIT_STREAM_SECONDS": "1"}),
    ),
}


# Chapters whose README shows Python to run on the data their scripts made.
README_CHAPTERS = {"11-querying-data"}

_PYTHON_FENCE = re.compile(r"^```python\n(.*?)^```", re.MULTILINE | re.DOTALL)

# Starts and stops the station of ``interactive_station.py``, without its web page.
_START_STATION = """
import importlib.util
import sys

from nicegui import ui

ui.run = lambda *args, **kwargs: None
spec = importlib.util.spec_from_file_location("interactive_station", "../interactive_station.py")
page = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = page
spec.loader.exec_module(page)
page._init_station()
print(sorted(page._get_station().config.instruments))
page._shutdown_station()
"""


def _run_python(
    cwd: Path, args: list[str], env_overrides: dict[str, str]
) -> subprocess.CompletedProcess:
    """Run Python in an example folder and capture the result."""
    env = {**os.environ, **env_overrides}
    return subprocess.run(
        [sys.executable, *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=180,
        env=env,
    )


class TestExampleScripts:
    """One test per script-based example chapter — every entrypoint exits 0."""

    @pytest.fixture(autouse=True)
    def _check_examples_exist(self) -> None:
        assert EXAMPLES_DIR.exists(), f"examples/ not found: {EXAMPLES_DIR}"

    @pytest.fixture(autouse=True)
    def _stop_services(self, request: pytest.FixtureRequest) -> Iterator[None]:
        """A chapter has a data folder of its own, so its services serve nothing afterwards."""
        yield
        chapter = request.node.funcargs.get("chapter", "06-station-instruments")
        _stop_scratch_daemons(EXAMPLES_DIR / chapter)

    @pytest.mark.xdist_group("example-scripts")
    @pytest.mark.parametrize("chapter", list(SCRIPT_CHAPTERS))
    def test_script_chapter(self, chapter: str) -> None:
        """Each script chapter's entrypoint(s) run end-to-end and exit 0."""
        chapter_dir = EXAMPLES_DIR / chapter
        assert chapter_dir.exists(), f"chapter not found: {chapter_dir}"
        for rel, env_overrides in SCRIPT_CHAPTERS[chapter]:
            result = _run_python(chapter_dir, [rel], env_overrides)
            if result.returncode != 0:
                print("STDOUT:", result.stdout)
                print("STDERR:", result.stderr)
            assert result.returncode == 0, (
                f"{chapter}/{rel} failed:\n{result.stdout}\n{result.stderr}"
            )
        if chapter in README_CHAPTERS:
            snippets = _PYTHON_FENCE.findall((chapter_dir / "README.md").read_text())
            assert snippets, f"{chapter}/README.md shows no Python"
            for snippet in snippets:
                result = _run_python(chapter_dir, ["-c", snippet], {})
                assert result.returncode == 0, f"{snippet}\n{result.stdout}\n{result.stderr}"

    @pytest.mark.xdist_group("example-06-station-instruments")  # its services, as test_examples
    def test_interactive_station_starts_in_its_documented_folder(self) -> None:
        """The folder named in the script's own instructions has a station it can start."""
        text = (EXAMPLES_DIR / "interactive_station.py").read_text()
        command = re.search(
            r"cd examples/(\S+) && uv run python \.\./interactive_station\.py", text
        )
        assert command, "interactive_station.py does not say where to run it"
        result = _run_python(EXAMPLES_DIR / command[1], ["-c", _START_STATION], {})
        assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
        assert result.stdout.splitlines()[-1] == "['dmm', 'psu']"
