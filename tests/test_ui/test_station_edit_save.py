"""Saving a station from the edit page keeps a ``base:`` child sparse (L1-9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import get_station, read_yaml
from testerkit.ui.shared import services

_FAMILY = """\
name: Family
location: Lab 1
description: shared roles
instruments:
  psu:
    type: psu
    mock: true
  dmm:
    type: dmm
    mock: true
"""

_CHILD = """\
name: A
base: family
hostname: pc-a
timezone: Europe/Berlin
instruments:
  scope:
    type: oscilloscope
    mock: true
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "family.yaml").write_text(_FAMILY)
    (tmp_path / "stations" / "bench_a.yaml").write_text(_CHILD)
    return tmp_path


def _save_as_the_edit_page_does(station_id: str, **changes: object) -> None:
    config = get_station(station_id)
    assert config is not None
    data = {
        "id": config.id,
        "name": config.name,
        "location": config.location or "",
        "description": config.description or "",
        "base": config.base,
        "hostname": config.hostname,
        "timezone": config.timezone,
    } | changes
    instruments = {k: v.model_dump() for k, v in config.instruments.items()}
    services.save_station(station_id, data, instruments)


def test_save_keeps_the_child_sparse(project: Path) -> None:
    _save_as_the_edit_page_does("bench_a", name="A2")

    own = read_yaml(project / "stations" / "bench_a.yaml")
    assert own["name"] == "A2"
    assert own["base"] == "family"
    assert set(own["instruments"]) == {"scope"}
    assert "location" not in own
    assert "description" not in own
    assert own["hostname"] == "pc-a"
    assert own["timezone"] == "Europe/Berlin"


def test_save_writes_a_changed_inherited_value_and_role(project: Path) -> None:
    config = get_station("bench_a")
    assert config is not None
    instruments = {k: v.model_dump() for k, v in config.instruments.items()}
    instruments["psu"]["resource_name"] = "ASRL1::INSTR"
    services.save_station(
        "bench_a",
        {"id": "bench_a", "name": "A", "base": "family", "location": "Lab 2", "description": ""},
        instruments,
    )

    own = read_yaml(project / "stations" / "bench_a.yaml")
    assert own["location"] == "Lab 2"
    assert set(own["instruments"]) == {"scope", "psu"}
    assert own["instruments"]["psu"]["resource_name"] == "ASRL1::INSTR"
    resolved = get_station("bench_a")
    assert resolved is not None
    assert resolved.instruments["dmm"].type == "dmm"  # still inherited
