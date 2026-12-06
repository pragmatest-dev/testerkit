"""Saving a fixture from the Edit page or the Designer keeps every field the file holds (L1-10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import get_fixture
from testerkit.ui.shared import services

_FIXTURE = """\
name: Board fixture
parts: [board]
stations:
  - bench
uut_resource_name: COM3
description: old
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
"""

_SITES = """\
name: Panel
sites:
  - name: left
    connections:
      vout:
        uut_pin: VOUT
        instrument_role: dmm
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "bench.yaml").write_text("name: Bench\n")
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "board.yaml").write_text(_FIXTURE)
    (tmp_path / "fixtures" / "panel.yaml").write_text(_SITES)
    return tmp_path


def test_edit_page_save_keeps_stations_and_uut_resource_name(project: Path) -> None:
    config = get_fixture("board")
    assert config is not None
    form = {
        "id": "board",
        "name": "Renamed",
        "description": "new",
        "parts": ["board", "board_b"],
    }
    connections = {k: v.model_dump() for k, v in config.connections.items()}

    services.save_fixture("board", form, connections)

    saved = get_fixture("board")
    assert saved is not None
    assert saved.name == "Renamed"
    assert saved.description == "new"
    assert saved.stations == ["bench"]
    assert saved.uut_resource_name == "COM3"
    assert saved.parts == ["board", "board_b"]


def test_designer_save_keeps_stations_and_uut_resource_name(project: Path) -> None:
    services.save_fixture(
        "board",
        {"name": "Board", "parts": ["board"]},
        {"vout": {"uut_pin": "VOUT", "instrument_role": "psu"}},
    )

    saved = get_fixture("board")
    assert saved is not None
    assert saved.stations == ["bench"]
    assert saved.uut_resource_name == "COM3"
    assert saved.connections["vout"].instrument_role == "psu"


def test_save_keeps_the_sites_of_a_multi_site_fixture(project: Path) -> None:
    services.save_fixture("panel", {"name": "Panel 2"}, {})

    saved = get_fixture("panel")
    assert saved is not None
    assert saved.name == "Panel 2"
    assert [s.name for s in saved.sites] == ["left"]
