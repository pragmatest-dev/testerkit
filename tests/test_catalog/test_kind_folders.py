"""Kind folders: definitions in ``instruments/``, asset files in ``assets/``."""

from pathlib import Path

import pytest

import testerkit
from testerkit.config_errors import ConfigError
from testerkit.instruments.loader import find_instruments_dir
from testerkit.store import (
    detect_file_type,
    find_catalog_dirs,
    get_catalog_entry,
    get_instrument_asset,
    list_catalog_entries,
    list_instrument_assets,
    scan_catalog_entries,
)
from testerkit.utils.paths import get_asset_paths, get_instrument_paths

_DEFINITION = "manufacturer: Acme\nmodel: M1\nname: Acme M1\ntype: dmm\ncapabilities: []\n"
_ASSET = "id: dmm_1\nprotocol: visa\ndriver: testerkit.instruments.visa.VisaInstrument\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_shipped_definitions_live_in_the_package_instruments_folder():
    shipped = Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml"
    assert shipped.exists()


def test_shipped_definition_resolves_without_a_project_instruments_folder(tmp_path):
    assert not (tmp_path / "instruments").exists()
    entry = get_catalog_entry("generic_dmm", project_root=tmp_path)
    assert entry is not None
    assert entry.id == "generic_dmm"


def test_definition_roots_are_project_instruments_then_the_package(tmp_path):
    _write(tmp_path, "instruments/acme_m1.yaml", _DEFINITION)
    dirs = find_catalog_dirs(project_root=tmp_path)
    assert dirs[0] == tmp_path / "instruments"
    assert dirs[-1] == Path(testerkit.__file__).parent / "instruments"
    assert get_instrument_paths(tmp_path) == [tmp_path / "instruments"]
    assert "acme_m1" in {e.id for e in list_catalog_entries(project_root=tmp_path)}


def test_project_file_named_like_a_shipped_definition_is_the_duplicate_error(tmp_path):
    shadow = _write(tmp_path, "instruments/generic_dmm.yaml", _DEFINITION)
    with pytest.raises(ConfigError) as err:
        get_catalog_entry("generic_dmm", project_root=tmp_path)
    assert str(shadow) in str(err.value)


def test_yaml_under_a_code_subfolder_is_not_loaded(tmp_path):
    _write(tmp_path, "instruments/acme_m1.yaml", _DEFINITION)
    _write(tmp_path, "instruments/drivers/__init__.py", "")
    _write(tmp_path, "instruments/drivers/acme_m2.yaml", _DEFINITION)
    ids = {e.id for e in scan_catalog_entries(project_root=tmp_path).items}
    assert "acme_m1" in ids
    assert "acme_m2" not in ids


def test_shipped_package_subfolders_are_not_walked():
    root = Path(testerkit.__file__).parent / "instruments"
    scanned = {p.name for p in find_catalog_dirs() if p == root}
    assert scanned == {"instruments"}


def test_asset_files_are_read_from_assets_not_instruments(tmp_path):
    _write(tmp_path, "assets/dmm_1.yaml", _ASSET)
    _write(tmp_path, "instruments/dmm_2.yaml", _ASSET.replace("dmm_1", "dmm_2"))
    assert get_asset_paths(tmp_path) == [tmp_path / "assets"]
    assert [a.id for a in list_instrument_assets(project_root=tmp_path)] == ["dmm_1"]
    assert get_instrument_asset("dmm_1", project_root=tmp_path) is not None
    assert get_instrument_asset("dmm_2", project_root=tmp_path) is None


def test_find_instruments_dir_finds_the_assets_folder(tmp_path):
    _write(tmp_path, "assets/dmm_1.yaml", _ASSET)
    assert find_instruments_dir(tmp_path) == tmp_path / "assets"


def test_detect_file_type_decides_by_the_nearest_kind_folder(tmp_path):
    definition = _write(tmp_path, "instruments/acme_dmm.yaml", "name: Acme\n")
    nested = _write(tmp_path, "instruments/acme/acme_dmm2.yaml", "name: A\n")
    asset = _write(tmp_path, "assets/dmm_1.yaml", "name: A\n")
    assert detect_file_type(definition) == "instrument"
    assert detect_file_type(nested) == "instrument"
    assert detect_file_type(asset) == "asset"


def test_detect_file_type_nearest_folder_beats_an_outer_one(tmp_path):
    part = _write(tmp_path, "instruments/project/parts/widget.yaml", "name: Widget\n")
    assert detect_file_type(part) == "part"


def test_detect_file_type_ignores_content_and_returns_none_outside_kind_folders(tmp_path):
    station_shaped = _write(tmp_path, "parts/s.yaml", "instruments: {}\n")
    loose = _write(tmp_path, "loose.yaml", "instruments: {}\n")
    project = _write(tmp_path, "testerkit.yaml", "name: p\n")
    assert detect_file_type(station_shaped) == "part"
    assert detect_file_type(loose) is None
    assert detect_file_type(project) == "project"
