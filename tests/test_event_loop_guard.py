"""The test session leaks no event loop into whichever test the garbage collector reaches.

Runs a throwaway project in a subprocess: an async test (pytest-asyncio parks a loop in the
main thread), then a sync test that calls ``asyncio.run`` (drops the parked loop), then
``gc.collect()``. Without the guard the warning fires; with it the run is clean.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from importlib.metadata import version
from pathlib import Path

import pytest

_TESTS = textwrap.dedent(
    """
    import asyncio
    import gc


    async def test_async_one():
        await asyncio.sleep(0)


    def test_replaces_the_current_loop():
        async def work():
            return 1

        asyncio.run(work())
        gc.collect()
    """
)

_INI = (
    "[pytest]\nasyncio_mode = auto\nasyncio_default_fixture_loop_scope = function\n"
    "filterwarnings =\n    error\n"
)


def _run(project: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:benchmark",
            *extra,
        ],
        cwd=project,
        # The outer run may be an xdist worker; the inner project is an ordinary session.
        env={k: v for k, v in os.environ.items() if not k.startswith("PYTEST_XDIST")},
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.skipif(
    sys.version_info >= (3, 14),
    reason="3.14's asyncio.get_event_loop() creates no loop, so pytest-asyncio parks none to drop",
)
@pytest.mark.skipif(
    tuple(int(part) for part in version("pytest-asyncio").split(".")[:2]) >= (1, 4),
    reason="pytest-asyncio 1.4 no longer calls asyncio.get_event_loop(), so parks no loop to drop",
)
def test_a_dropped_parked_loop_raises_without_the_guard(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text(_INI)
    (tmp_path / "test_loops.py").write_text(_TESTS)

    result = _run(tmp_path)

    assert "unclosed event loop" in result.stdout + result.stderr


def test_the_guard_leaves_nothing_to_collect(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text(_INI)
    (tmp_path / "test_loops.py").write_text(_TESTS)
    guard = Path(__file__).with_name("event_loop_guard.py")
    (tmp_path / "event_loop_guard.py").write_text(guard.read_text())

    result = _run(tmp_path, "-p", "event_loop_guard")

    assert result.returncode == 0, result.stdout + result.stderr
