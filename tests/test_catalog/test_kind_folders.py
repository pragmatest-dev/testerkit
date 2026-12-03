"""Kind folders: definitions in ``instruments/``, asset files in ``assets/``."""

from pathlib import Path

import testerkit
from testerkit.store import (
    detect_file_type,
    find_catalog_dirs,
    get_asset,
    get_catalog_entry,
    instrument_templates,
    list_assets,
    list_catalog_entries,
    scan_catalog_entries,
)
from testerkit.utils.paths import get_asset_paths

_DEFINITION = "manufacturer: Acme\nmodel: M1\nname: Acme M1\ntype: dmm\ncapabilities: []\n"
_ASSET = "instrument: acme_m1\nserial_number: S1\n"


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_shipped_templates_live_in_the_package_instruments_folder():
    shipped = Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml"
    assert shipped.exists()
    assert set(instrument_templates()) >= {"generic_dmm", "generic_psu"}


def test_a_shipped_template_does_not_resolve_in_a_project(tmp_path):
    assert get_catalog_entry("generic_dmm", project_root=tmp_path) is None


def test_the_only_definition_root_is_the_project_instruments_folder(tmp_path):
    assert find_catalog_dirs(project_root=tmp_path) == []
    _write(tmp_path, "instruments/acme_m1.yaml", _DEFINITION)
    assert find_catalog_dirs(project_root=tmp_path) == [tmp_path / "instruments"]
    assert [e.id for e in list_catalog_entries(project_root=tmp_path)] == ["acme_m1"]


def test_yaml_under_a_code_subfolder_is_not_loaded(tmp_path):
    _write(tmp_path, "instruments/acme_m1.yaml", _DEFINITION)
    _write(tmp_path, "instruments/drivers/__init__.py", "")
    _write(tmp_path, "instruments/drivers/acme_m2.yaml", _DEFINITION)
    ids = {e.id for e in scan_catalog_entries(project_root=tmp_path).items}
    assert "acme_m1" in ids
    assert "acme_m2" not in ids


def test_asset_files_are_read_from_assets_not_instruments(tmp_path):
    _write(tmp_path, "instruments/acme_m1.yaml", _DEFINITION)
    _write(tmp_path, "assets/dmm_1.yaml", _ASSET)
    _write(tmp_path, "instruments/dmm_2.yaml", _DEFINITION)
    assert get_asset_paths(tmp_path) == [tmp_path / "assets"]
    assert [a.id for a in list_assets(project_root=tmp_path)] == ["dmm_1"]
    assert get_asset("dmm_1", project_root=tmp_path) is not None
    assert get_asset("dmm_2", project_root=tmp_path) is None


def test_detect_file_type_decides_by_the_folder_under_the_project_root(tmp_path):
    definition = _write(tmp_path, "instruments/acme_dmm.yaml", "name: Acme\n")
    nested = _write(tmp_path, "instruments/acme/acme_dmm2.yaml", "name: A\n")
    asset = _write(tmp_path, "assets/dmm_1.yaml", "name: A\n")
    assert detect_file_type(definition, project_root=tmp_path) == "instrument"
    assert detect_file_type(nested, project_root=tmp_path) == "instrument"
    assert detect_file_type(asset, project_root=tmp_path) == "asset"


def test_detect_file_type_ignores_content_and_returns_none_outside_kind_folders(tmp_path):
    station_shaped = _write(tmp_path, "parts/s.yaml", "instruments: {}\n")
    loose = _write(tmp_path, "loose.yaml", "instruments: {}\n")
    project = _write(tmp_path, "testerkit.yaml", "name: p\n")
    assert detect_file_type(station_shaped, project_root=tmp_path) == "part"
    assert detect_file_type(loose, project_root=tmp_path) is None
    assert detect_file_type(project, project_root=tmp_path) == "project"
