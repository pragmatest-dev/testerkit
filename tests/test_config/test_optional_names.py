"""A definition's ``name:`` is a label: optional, and it defaults to the id (L3c-18, Y167).

The id is the file name. A station and a part used to require a ``name:`` as well.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.store import load_part, load_station


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "stations").mkdir()
    (tmp_path / "parts").mkdir()
    return tmp_path


def test_a_station_without_a_name_is_named_by_its_id(root: Path) -> None:
    path = root / "stations" / "bench_a.yaml"
    path.write_text("location: lab 2\n")

    station = load_station(path)

    assert station.id == "bench_a"
    assert station.name == "bench_a"


def test_a_stations_stated_name_is_kept(root: Path) -> None:
    path = root / "stations" / "bench_a.yaml"
    path.write_text("name: Bench A\n")

    assert load_station(path).name == "Bench A"


def test_a_part_without_a_name_is_named_by_its_id(root: Path) -> None:
    path = root / "parts" / "widget.yaml"
    path.write_text("part_number: PN-1\n")

    part = load_part(path)

    assert part.id == "widget"
    assert part.name == "widget"


def test_a_parts_stated_name_is_kept(root: Path) -> None:
    path = root / "parts" / "widget.yaml"
    path.write_text("name: Widget\npart_number: PN-1\n")

    assert load_part(path).name == "Widget"
