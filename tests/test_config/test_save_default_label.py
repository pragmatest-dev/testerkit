"""Saving never writes a label that is only the default: ``name`` (and a part's ``part_number``)
default to the id, which is the file name, so a written copy goes stale on a rename (Y167 19c)."""

from __future__ import annotations

from pathlib import Path

from testerkit.models.part import PartDefinition
from testerkit.models.station import StationDefinition
from testerkit.store import get_part, get_station, save_part, save_station


def test_a_saved_station_with_the_default_name_writes_no_name(tmp_path: Path) -> None:
    save_station(StationDefinition(id="bench"), project_root=tmp_path)

    assert "name:" not in (tmp_path / "stations" / "bench.yaml").read_text()
    station = get_station("bench", project_root=tmp_path)
    assert station is not None
    assert station.name == "bench"


def test_a_saved_station_with_its_own_name_keeps_it(tmp_path: Path) -> None:
    save_station(StationDefinition(id="bench", name="Bench One"), project_root=tmp_path)

    assert 'name: "Bench One"' in (tmp_path / "stations" / "bench.yaml").read_text()


def test_a_saved_part_with_default_labels_writes_neither(tmp_path: Path) -> None:
    save_part(PartDefinition(id="widget"), project_root=tmp_path)

    text = (tmp_path / "parts" / "widget.yaml").read_text()
    assert "name:" not in text
    assert "part_number:" not in text
    part = get_part("widget", project_root=tmp_path)
    assert part is not None
    assert (part.name, part.part_number) == ("widget", "widget")
