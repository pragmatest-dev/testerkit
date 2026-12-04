"""B4 conformance: config store, station definitions, setup."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from testerkit.config_errors import ConfigError
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from testerkit.store import (
    check_definition_ids,
    dump_yaml,
    find_station_config,
    load_station,
    update_station_in_place,
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "testerkit.yaml").write_text("name: p\n")
    (tmp_path / "stations").mkdir()
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_no_machine_global_station_fallback(
    project: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y62: no machine-wide station file; a global-home station is not found."""
    home = tmp_path_factory.mktemp("home")
    (home / "stations").mkdir()
    (home / "stations" / "only_global.yaml").write_text("name: G\n")
    monkeypatch.setenv("TESTERKIT_HOME", str(home))

    with pytest.raises(FileNotFoundError) as info:
        find_station_config("only_global", project_root=project)

    text = str(info.value)
    assert "stations" in text
    assert str(home) not in text
    assert "machine-global" not in text


def test_duplicate_id_fix_says_rename_not_base(project: Path) -> None:
    """Y171: base: resolves only in the project; the fix is to rename."""
    (project / "instruments").mkdir()
    (project / "instruments" / "sub").mkdir()
    (project / "instruments" / "x.yaml").write_text("name: X\n")
    (project / "instruments" / "sub" / "x.yaml").write_text("name: X\n")

    with pytest.raises(ConfigError) as info:
        check_definition_ids(project)

    assert "rename one of the files" in str(info.value)
    assert "base:" not in str(info.value)


def test_bands_dump_one_flow_row_per_line() -> None:
    """Y22 D5: tools write band lists one keyed flow row per line."""
    data = {
        "specs": {
            "vout": {
                "bands": [
                    {"when": {"temp": 25, "load": "full"}, "min": 4.9, "max": 5.1},
                    {"when": {"temp": 85}, "min": 4.8, "max": 5.2},
                ]
            }
        }
    }
    text = dump_yaml(data)

    band_lines = [ln for ln in text.splitlines() if "min" in ln]
    assert len(band_lines) == 2
    assert all(ln.strip().startswith("- {") and ln.rstrip().endswith("}") for ln in band_lines)
    assert text.count("bands:") == 1
    assert yaml.safe_load(text) == data


def _write(project: Path, rel: str, text: str) -> Path:
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_role_definition_must_name_a_project_definition(project: Path) -> None:
    """B4-5 (Y41, Y171): a named-but-missing definition is a load error."""
    path = _write(
        project,
        "stations/s.yaml",
        "instruments:\n  dmm:\n    type: dmm\n    definition: nope\n    mock: true\n",
    )

    with pytest.raises(ConfigError) as info:
        load_station(path)

    assert info.value.file == path
    assert info.value.field == "instruments.dmm.definition"
    assert "nope" in str(info.value)


def test_role_definition_in_project_loads(project: Path) -> None:
    _write(project, "instruments/mydmm.yaml", "type: dmm\nmanufacturer: A\nmodel: B\n")
    path = _write(
        project,
        "stations/s.yaml",
        "instruments:\n  dmm:\n    definition: mydmm\n    mock: true\n",
    )

    assert load_station(path).instruments["dmm"].definition == "mydmm"


def test_update_station_in_place_changes_only_the_changed_line(project: Path) -> None:
    """B4-4 (Y68): re-run writes only the differences; comments and layout stay."""
    text = (
        "# Bench one\n"
        "hostname: lab-pc  # the bench PC\n"
        "instruments:\n"
        "  # the meter\n"
        "  dmm:\n"
        "    type: dmm\n"
        "    resource_name: GPIB::1::INSTR  # front panel\n"
        "  psu:\n"
        "    type: psu\n"
        "    resource_name: GPIB::2::INSTR\n"
    )
    path = _write(project, "stations/bench.yaml", text)
    station = load_station(path)
    roles = dict(station.instruments)
    roles["dmm"] = roles["dmm"].model_copy(update={"resource_name": "GPIB::9::INSTR"})

    assert update_station_in_place(station.model_copy(update={"instruments": roles}))

    after = path.read_text()
    assert after == text.replace("GPIB::1::INSTR", "GPIB::9::INSTR")
    assert load_station(path).instruments["dmm"].resource_name == "GPIB::9::INSTR"


def test_update_station_in_place_adds_a_role_without_touching_the_rest(project: Path) -> None:
    text = "# keep me\ninstruments:\n  dmm:\n    type: dmm\n    mock: true\n"
    path = _write(project, "stations/bench.yaml", text)
    station = load_station(path)
    roles = dict(station.instruments)
    roles["psu"] = StationInstrumentConfig(type="psu", resource_name="GPIB::2::INSTR")

    update_station_in_place(station.model_copy(update={"instruments": roles}))

    after = path.read_text()
    assert after.startswith(text)
    assert "\nname:" not in after and "mock_config" not in after
    assert load_station(path).instruments["psu"].resource_name == "GPIB::2::INSTR"


def test_update_station_in_place_reports_a_missing_file(project: Path) -> None:
    assert not update_station_in_place(StationDefinition(id="nobody"))
