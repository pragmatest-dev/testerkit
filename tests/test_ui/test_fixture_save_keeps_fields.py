"""Saving a fixture from the Edit page or the Designer keeps every field the file holds (L1-10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import get_fixture
from testerkit.ui.shared import services

_FIXTURE = """\
name: Board fixture
part_id: board
stations:
  - bench
uut_resource: COM3
description: old
connections:
  vout:
    name: vout
    uut_pin: VOUT
    instrument: dmm
"""

_SITES = """\
name: Panel
sites:
  - name: left
    connections:
      vout:
        name: vout
        uut_pin: VOUT
        instrument: dmm
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "board.yaml").write_text(_FIXTURE)
    (tmp_path / "fixtures" / "panel.yaml").write_text(_SITES)
    return tmp_path


def test_edit_page_save_keeps_stations_and_uut_resource(project: Path) -> None:
    config = get_fixture("board")
    assert config is not None
    form = {
        "id": "board",
        "name": "Renamed",
        "description": "new",
        "part_id": "board",
        "part_revision": "",
    }
    connections = {k: v.model_dump() for k, v in config.connections.items()}

    services.save_fixture("board", form, connections)

    saved = get_fixture("board")
    assert saved is not None
    assert saved.name == "Renamed"
    assert saved.description == "new"
    assert saved.stations == ["bench"]
    assert saved.uut_resource == "COM3"
    assert saved.part_revision is None


def test_designer_save_keeps_stations_and_uut_resource(project: Path) -> None:
    services.save_fixture(
        "board",
        {"name": "Board", "part_id": "board"},
        {"vout": {"name": "vout", "uut_pin": "VOUT", "instrument": "psu"}},
    )

    saved = get_fixture("board")
    assert saved is not None
    assert saved.stations == ["bench"]
    assert saved.uut_resource == "COM3"
    assert saved.connections["vout"].instrument == "psu"


def test_save_keeps_the_sites_of_a_multi_site_fixture(project: Path) -> None:
    services.save_fixture("panel", {"name": "Panel 2"}, {})

    saved = get_fixture("panel")
    assert saved is not None
    assert saved.name == "Panel 2"
    assert [s.name for s in saved.sites] == ["left"]
