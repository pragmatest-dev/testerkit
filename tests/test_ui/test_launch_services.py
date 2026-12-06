"""The launch page's two server-side computations: the station a run would choose, and the
mock value it would use (Y218 (17), Y203)."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from testerkit.ui.shared.services import launch_mock_default, launch_station_choice

_ROLE = "instruments:\n  dmm: {{type: dmm, resource_name: 'X{n}', mock: true}}\n"


def _station(root: Path, name: str, extra: str = "") -> None:
    (root / "stations").mkdir(exist_ok=True)
    (root / "stations" / f"{name}.yaml").write_text(f"name: {name}\n{extra}" + _ROLE.format(n=name))


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TESTERKIT_MOCK_INSTRUMENTS", raising=False)
    (tmp_path / "testerkit.yaml").write_text("name: demo\n")
    return tmp_path


def test_one_station_file_is_the_only_station(project: Path) -> None:
    _station(project, "a")
    assert launch_station_choice() == ("a", "only station")


def test_default_station_names_itself(project: Path) -> None:
    _station(project, "a")
    _station(project, "b")
    (project / "testerkit.yaml").write_text("name: demo\ndefault_station: b\n")
    assert launch_station_choice() == ("b", "default_station")


def test_a_station_naming_this_computer_matches_it(project: Path) -> None:
    _station(project, "a")
    _station(project, "b", f"hostname: {socket.gethostname()}\n")
    assert launch_station_choice() == ("b", "matches this computer")


def test_two_stations_with_nothing_selecting_one_choose_none(project: Path) -> None:
    _station(project, "a")
    _station(project, "b")
    assert launch_station_choice() is None


def test_the_env_var_wins_the_mock_default(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (project / "testerkit.yaml").write_text("name: demo\nmock_instruments: false\n")
    monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "1")
    assert launch_mock_default(None) is True
    monkeypatch.setenv("TESTERKIT_MOCK_INSTRUMENTS", "0")
    assert launch_mock_default(None) is False


def test_the_selected_profile_beats_the_project_file(project: Path) -> None:
    (project / "testerkit.yaml").write_text("name: demo\nmock_instruments: true\n")
    (project / "profiles").mkdir()
    (project / "profiles" / "p.yaml").write_text("mock_instruments: false\n")
    assert launch_mock_default("p") is False


def test_the_default_profile_applies_when_none_is_selected(project: Path) -> None:
    (project / "testerkit.yaml").write_text(
        "name: demo\nmock_instruments: true\ndefault_profile: p\n"
    )
    (project / "profiles").mkdir()
    (project / "profiles" / "p.yaml").write_text("mock_instruments: false\n")
    assert launch_mock_default(None) is False


def test_the_project_file_then_off(project: Path) -> None:
    assert launch_mock_default(None) is False
    (project / "testerkit.yaml").write_text("name: demo\nmock_instruments: true\n")
    assert launch_mock_default(None) is True
