"""The launch form: part required, serial optional, station pre-filled, profile-fixed sequence,
mock box starting where the run would (B7-4/5/6, Y203, Y218 (17), (18))."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.api.models import LaunchRequest
from testerkit.api.runner import TestRunner

_MAIN = Path(__file__).parent / "launch_page_main.py"


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[LaunchRequest]:
    calls: list[LaunchRequest] = []

    async def fake_start(self: TestRunner, request: LaunchRequest) -> str:
        calls.append(request)
        return "run-1"

    monkeypatch.setattr(TestRunner, "start", fake_start)
    return calls


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(tmp_path, "parts/p1.yaml", "name: P1\npart_number: PN1\n")
    _write(
        tmp_path,
        "stations/bench.yaml",
        "name: Bench\ninstruments:\n  dmm: {type: dmm, resource_name: X, mock: true}\n",
    )
    return tmp_path


async def _until(condition: Callable[[], bool], timeout: float = 10.0) -> None:
    """Wait until *condition* holds; fail with a timeout rather than sleep a fixed time."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.02)


def _select_offering(user: Any, option: str) -> ui.select:
    """The select whose options include *option* (the form has several selects)."""
    return next(s for s in user.find(ui.select).elements if option in s.options)


def _mock_box(user: Any) -> ui.checkbox:
    return next(iter(user.find(ui.checkbox).elements))


async def test_two_parts_and_none_chosen_does_not_start(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(project, "parts/p2.yaml", "name: P2\npart_number: PN2\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        user.find(content="Start Test").click()
        await user.should_see("Pick a part", retries=50)
    assert started == []


async def test_the_only_part_is_pre_selected_and_no_serial_is_sent(
    project: Path, started: list[LaunchRequest]
) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "p1").value == "p1"
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert len(started) == 1
    assert started[0].uut_serial_number is None
    assert started[0].uut_part_number == "PN1"


async def test_the_station_the_run_would_choose_is_pre_filled(project: Path) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "bench").value == "bench"


async def test_a_profile_naming_a_sequence_fixes_the_sequence_field(project: Path) -> None:
    _write(project, "sequences/buck.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "sequences/other.yaml", "steps:\n  - {name: a, test: tests/t.py::t}\n")
    _write(project, "profiles/p.yaml", "sequence: buck\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?test_profile=p")
        sequence = _select_offering(user, "buck")
        assert sequence.value == "buck"
        assert set(sequence.options) == {"buck"}
        assert not sequence.enabled


@pytest.mark.parametrize(
    ("query", "project_mock", "expected"),
    [
        ("?mock=0", True, False),
        ("?mock=false", True, False),
        ("?mock=true", False, True),
        ("?mock=1", False, True),
        ("", True, True),
        ("", False, False),
    ],
)
async def test_the_mock_box_starts_at_the_url_choice_else_what_the_run_would_use(
    project: Path, query: str, project_mock: bool, expected: bool
) -> None:
    _write(
        project, "testerkit.yaml", f"name: demo\nmock_instruments: {str(project_mock).lower()}\n"
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/launch{query}")
        assert _mock_box(user).value is expected


async def test_the_mock_box_recomputes_when_the_profile_changes(project: Path) -> None:
    _write(project, "profiles/mocked.yaml", "mock_instruments: true\n")
    _write(project, "profiles/real.yaml", "mock_instruments: false\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        box = _mock_box(user)
        profile = _select_offering(user, "mocked")
        assert box.value is False
        profile.set_value("mocked")
        await _until(lambda: box.value is True)
        profile.set_value("real")
        await _until(lambda: box.value is False)


async def test_an_explicit_mock_choice_stops_the_box_following_the_profile(project: Path) -> None:
    _write(project, "profiles/mocked.yaml", "mock_instruments: true\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch?mock=0")
        box = _mock_box(user)
        _select_offering(user, "mocked").set_value("mocked")
        await asyncio.sleep(0.2)
        assert box.value is False


async def test_a_station_is_required_only_when_the_run_cannot_choose_one(
    project: Path, started: list[LaunchRequest]
) -> None:
    _write(
        project,
        "stations/bench2.yaml",
        "name: Bench 2\ninstruments:\n  dmm: {type: dmm, resource_name: Y, mock: true}\n",
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        assert _select_offering(user, "bench").value in (None, "")
        user.find(content="Start Test").click()
        await user.should_see("Please fill in required fields", retries=50)
        assert started == []
        _select_offering(user, "bench").set_value("bench")
        user.find(content="Start Test").click()
        await _until(lambda: bool(started))
    assert started[0].station_definition == "bench"


async def test_a_definition_that_stops_loading_while_the_page_is_open_shows_the_error_card(
    project: Path,
) -> None:
    _write(project, "profiles/p.yaml", "mock_instruments: true\n")
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        profile = _select_offering(user, "p")
        _write(project, "testerkit.yaml", "name: demo\nmock_instruments: [not, a, bool]\n")
        profile.set_value("p")
        await user.should_see("This definition file did not load", retries=50)
