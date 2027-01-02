"""E3: launch checks: ``keyword``, a list ``test_path`` and the station hostname refusal.

TODO(E3, owner rulings pending): ``live_url`` on the launch result and the run-in-flight
refusal are not built.
"""

from __future__ import annotations

import asyncio
import os
import socket
from pathlib import Path

import pytest

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.serve_state import clear_serve_state, write_serve_state
from tests.test_api.test_runner_agent_launch import _project, _start, launched  # noqa: F401


def _pytest_args(cmd: tuple[str, ...]) -> list[str]:
    return list(cmd[cmd.index("pytest") + 1 :])


def test_keyword_is_one_k_argument_never_split(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    _start(_project(tmp_path), keyword="a and not -x --co", mock_instruments=True)
    args = _pytest_args(launched[0])
    # One token (`-k<expr>`): an expression starting with '-' is never read as an option.
    assert [a for a in args if a.startswith("-k")] == ["-ka and not -x --co"]


def test_test_path_list_gives_each_target(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    _start(_project(tmp_path), test_path=["tests/a.py", "tests/b.py::t"], mock_instruments=True)
    args = _pytest_args(launched[0])
    assert args[:2] == ["tests/a.py", "tests/b.py::t"]


def test_a_string_test_path_still_works(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    _start(_project(tmp_path), test_path="tests/a.py", mock_instruments=True)
    assert _pytest_args(launched[0])[0] == "tests/a.py"


def test_an_option_like_item_in_a_list_is_refused(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    with pytest.raises(ConfigError, match="starts with '-'"):
        _start(_project(tmp_path), test_path=["tests/a.py", "--co"], mock_instruments=True)
    assert launched == []


def _station(project: Path, hostname: str | None) -> None:
    (project / "stations").mkdir(exist_ok=True)
    line = f"hostname: {hostname}\n" if hostname else ""
    (project / "stations" / "bench.yaml").write_text(f"name: Bench\n{line}instruments: {{}}\n")


def test_a_station_for_another_machine_is_refused(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    project = _project(tmp_path)
    _station(project, "not-this-machine-" + socket.gethostname())
    with pytest.raises(ConfigError, match=r"(?s)configured for host .*not-this-machine"):
        _start(project, station_definition="bench", mock_instruments=True)
    assert launched == []


def test_a_station_for_this_machine_runs_case_insensitively(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    project = _project(tmp_path)
    _station(project, socket.gethostname().upper())
    _start(project, station_definition="bench", mock_instruments=True)
    assert len(launched) == 1


def test_a_station_without_hostname_runs(
    tmp_path: Path,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    project = _project(tmp_path)
    _station(project, None)
    _start(project, station_definition="bench", mock_instruments=True)
    assert len(launched) == 1


def test_the_launch_carries_live_url_only_while_serve_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    launched: list[tuple[str, ...]],  # noqa: F811
) -> None:
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    project = _project(tmp_path)

    async def go():
        runner = TestRunner(data_dir=resolve_data_dir())
        answer = await runner.start(LaunchRequest(mock_instruments=True), project)
        await asyncio.gather(*(r.task for r in runner.runs.values() if r.task))
        return answer

    assert asyncio.run(go()).live_url is None
    write_serve_state("0.0.0.0", 8123)
    answer = asyncio.run(go())
    assert answer.live_url == f"http://127.0.0.1:8123/results/{answer.run_id}"
    clear_serve_state()
    assert asyncio.run(go()).live_url is None
    # A file left by a serve that died is ignored.
    write_serve_state("127.0.0.1", 8123)
    state = tmp_path / "home" / "serve.json"
    state.write_text(state.read_text().replace(f'"pid":{os.getpid()}', '"pid":2147483646'))
    assert asyncio.run(go()).live_url is None
