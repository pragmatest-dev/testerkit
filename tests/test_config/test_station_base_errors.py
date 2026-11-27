"""Errors in a ``base:`` chain name the file that holds the mistake (L1-9)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.store import load_station


@pytest.fixture
def stations(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "stations"
    folder.mkdir()
    return folder


def test_a_mistake_in_a_base_file_names_the_base_file_and_field_path(stations: Path) -> None:
    (stations / "family.yaml").write_text(
        "name: Family\ninstruments:\n  psu:\n    type: psu\n    mock: true\n    catalog_ref: x\n"
    )
    (stations / "bench_a.yaml").write_text("name: A\nbase: family\n")

    with pytest.raises(ConfigError) as info:
        load_station(stations / "bench_a.yaml")

    assert info.value.file == stations / "family.yaml"
    assert info.value.field is not None
    assert info.value.field.startswith("instruments.psu")
    assert "catalog_ref" in info.value.field


def test_a_mistake_the_child_overrides_names_the_child(stations: Path) -> None:
    (stations / "family.yaml").write_text("name: Family\n")
    (stations / "bench_a.yaml").write_text("name: A\nbase: family\nlocation: [1]\n")

    with pytest.raises(ConfigError) as info:
        load_station(stations / "bench_a.yaml")

    assert info.value.file == stations / "bench_a.yaml"
    assert info.value.field == "location"


def test_a_long_cycle_is_a_config_error_naming_the_chain(stations: Path) -> None:
    count = 8
    for index in range(count):
        (stations / f"s{index}.yaml").write_text(f"name: S\nbase: s{(index + 1) % count}\n")

    with pytest.raises(ConfigError) as info:
        load_station(stations / "s0.yaml")

    assert "s0 -> s1 -> s2 -> s3 -> s4 -> s5 -> s6 -> s7 -> s0" in str(info.value)
