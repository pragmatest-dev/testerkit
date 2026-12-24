"""Asset records: three kinds, one schema chosen by the key present (L6-1)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from testerkit import store
from testerkit.config_errors import ConfigError
from testerkit.models.asset import FixtureAsset, InstrumentAsset, StationAsset
from testerkit.schema_export import SCHEMA_MAP
from testerkit.store import (
    asset_file_stem,
    check_assets,
    get_asset,
    list_assets,
    load_asset,
    load_strict,
    save_asset,
    scan_assets,
)
from testerkit.validation import validate_yaml


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _project(tmp_path: Path) -> Path:
    _write(
        tmp_path / "instruments" / "generic_psu.yaml",
        "manufacturer: Generic\nmodel: PSU\ntype: psu\n",
    )
    _write(
        tmp_path / "stations" / "bench.yaml",
        "instruments:\n  psu: {definition: generic_psu, resource_name: 'TCPIP::1::INSTR'}\n",
    )
    _write(tmp_path / "fixtures" / "buck.yaml", "serialized: true\n")
    return tmp_path


INSTRUMENT_ASSET = """\
instrument: generic_psu
serial_number: SIM-PSU-001
cal_due: 2027-01-01
cal_last: 2026-01-01
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
location: Bay 3
"""
STATION_ASSET = """\
station: bench
serial_number: "07"
hostname: FT-PC-07
instruments:
  psu: {resource_name: "TCPIP::10.0.7.11::INSTR"}
"""
FIXTURE_ASSET = """\
fixture: buck
serial_number: FX-0007
location: Cabinet B
uut_resource_name: COM5
"""


def test_three_kinds_load_and_validate(tmp_path):
    root = _project(tmp_path)
    inst = _write(root / "assets" / "any_name.yaml", INSTRUMENT_ASSET)
    stn = _write(root / "assets" / "bench_07.yaml", STATION_ASSET)
    fix = _write(root / "assets" / "buck_FX-0007.yaml", FIXTURE_ASSET)
    loaded = load_asset(inst)
    assert isinstance(loaded, InstrumentAsset)
    assert loaded.cal_due == date(2027, 1, 1)
    assert isinstance(load_asset(stn), StationAsset)
    assert load_asset(stn).serial_number == "07"
    assert isinstance(load_asset(fix), FixtureAsset)
    for path in (inst, stn, fix):
        assert validate_yaml(path, file_type="asset") == []
    assert len(list_assets(project_root=root)) == 3
    check_assets(root)


def test_the_file_name_is_free_and_is_the_id(tmp_path):
    root = _project(tmp_path)
    path = _write(root / "assets" / "whatever.yaml", INSTRUMENT_ASSET)
    assert load_asset(path).id == "whatever"


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("instrument: generic_psu\nserial_number: X\nresource_name: A\n", "resource_name"),
        ("instrument: generic_psu\nserial_number: X\nhostname: h\n", "a station asset"),
        ("instrument: generic_psu\nserial_number: X\nmodel: Y\n", "instrument definition"),
        ("station: bench\nserial_number: X\ncal_due: 2027-01-01\n", "an instrument asset"),
        ("fixture: buck\nserial_number: X\nhostname: h\n", "a station asset"),
        ("instrument: a\nstation: b\nserial_number: X\n", "one thing"),
        ("serial_number: X\n", "must name what it is a copy of"),
        ("id: psu\nprotocol: visa\ninfo: {serial: X}\n", "old asset format"),
        ("instrument: generic_psu\nserial_number: 07\n", "quote it"),
        ("station: bench\nserial_number: X\ninstruments:\n  psu: {driver: a.B}\n", "driver"),
    ],
)
def test_a_wrong_field_names_where_it_belongs(tmp_path, text, fragment):
    path = _write(tmp_path / "assets" / "bad.yaml", text)
    with pytest.raises(ConfigError) as exc:
        load_strict(load_asset, path)
    assert fragment in str(exc.value)


def test_resource_name_error_names_the_station_role(tmp_path):
    path = _write(
        tmp_path / "assets" / "bad.yaml",
        "instrument: generic_psu\nserial_number: X\nresource_name: A\n",
    )
    with pytest.raises(ConfigError, match="station role"):
        load_strict(load_asset, path)


def test_cross_file_definition_must_exist(tmp_path):
    root = _project(tmp_path)
    _write(root / "assets" / "a.yaml", "instrument: nope\nserial_number: X\n")
    with pytest.raises(ConfigError, match="no instrument definition 'nope'"):
        check_assets(root)
    _write(root / "assets" / "a.yaml", "station: nope\nserial_number: X\n")
    with pytest.raises(ConfigError, match="no station definition"):
        check_assets(root)
    _write(root / "assets" / "a.yaml", "fixture: nope\nserial_number: X\n")
    with pytest.raises(ConfigError, match="no fixture definition"):
        check_assets(root)


def test_definition_plus_serial_is_unique(tmp_path):
    root = _project(tmp_path)
    _write(root / "assets" / "one.yaml", INSTRUMENT_ASSET)
    _write(
        root / "assets" / "two.yaml", "instrument: generic_psu\nserial_number: ' SIM-PSU-001 '\n"
    )
    with pytest.raises(ConfigError, match="is also in"):
        check_assets(root)
    scan = scan_assets(project_root=root)
    assert any("is also in" in p.problem for p in scan.problems)


def test_serials_compare_as_written_not_case_folded(tmp_path):
    """A serial is free text (Y64): `ab1` and `AB1` are two copies; only whitespace is trimmed."""
    root = _project(tmp_path)
    _write(root / "assets" / "one.yaml", "instrument: generic_psu\nserial_number: AB1\n")
    _write(root / "assets" / "two.yaml", "instrument: generic_psu\nserial_number: ab1\n")
    check_assets(root)
    assert len(list_assets(project_root=root)) == 2


def test_a_fixture_asset_carries_calibration(tmp_path):
    root = _project(tmp_path)
    path = _write(
        root / "assets" / "buck_cal.yaml",
        "fixture: buck\nserial_number: FX-1\ncal_due: 2027-02-02\ncal_last: 2026-02-02\n"
        "cal_certificate: C-9\ncal_lab: Acme Cal\n",
    )
    asset = load_asset(path)
    assert isinstance(asset, FixtureAsset)
    assert (asset.cal_due, asset.cal_last) == (date(2027, 2, 2), date(2026, 2, 2))
    assert (asset.cal_certificate, asset.cal_lab) == ("C-9", "Acme Cal")
    assert validate_yaml(path, file_type="asset") == []
    check_assets(root)


def test_calibration_on_a_station_asset_names_the_kinds_that_have_it(tmp_path):
    path = _write(
        tmp_path / "assets" / "bad.yaml", "station: bench\nserial_number: X\ncal_lab: L\n"
    )
    with pytest.raises(ConfigError, match="instrument asset or a fixture asset"):
        load_strict(load_asset, path)


def test_resource_name_only_on_a_fixture_whose_definition_has_a_driver(tmp_path):
    root = _project(tmp_path)
    _write(
        root / "assets" / "buck_9.yaml",
        "fixture: buck\nserial_number: FX-9\nresource_name: COM7\n",
    )
    with pytest.raises(ConfigError, match="no `driver:`"):
        check_assets(root)
    _write(
        root / "fixtures" / "buck.yaml",
        "serialized: true\ndriver: my.Controller\nresource_name: COM1\n",
    )
    check_assets(root)


def test_assets_are_loaded_once_while_no_file_changes(tmp_path, monkeypatch):
    root = _project(tmp_path)
    _write(root / "assets" / "psu_a.yaml", INSTRUMENT_ASSET)
    monkeypatch.setattr(store, "_ASSET_CACHE_SETTLE_NS", 0)
    loads: list[Path] = []
    real = store.load_asset
    monkeypatch.setattr(store, "load_asset", lambda path: loads.append(path) or real(path))

    first = list_assets(project_root=root)
    list_assets(project_root=root)
    list_assets(project_root=root)

    assert len(loads) == 1
    # a returned asset is a copy: changing it does not change what the next call sees
    asset = first[0]
    assert isinstance(asset, InstrumentAsset)
    asset.cal_lab = "changed"
    again = list_assets(project_root=root)[0]
    assert isinstance(again, InstrumentAsset)
    assert again.cal_lab == "In-house"
    # a file written after the set was loaded is seen
    _write(root / "assets" / "psu_b.yaml", "instrument: generic_psu\nserial_number: B2\n")
    assert len(list_assets(project_root=root)) == 2


def test_same_serial_on_different_definitions_is_fine(tmp_path):
    root = _project(tmp_path)
    _write(root / "assets" / "one.yaml", "instrument: generic_psu\nserial_number: '1'\n")
    _write(root / "assets" / "two.yaml", "station: bench\nserial_number: '1'\n")
    check_assets(root)


def test_station_asset_roles_are_roles_of_the_station(tmp_path):
    root = _project(tmp_path)
    _write(
        root / "assets" / "b.yaml",
        "station: bench\nserial_number: '7'\ninstruments:\n  dmm: {resource_name: A}\n",
    )
    with pytest.raises(ConfigError, match="not a role of station 'bench'"):
        check_assets(root)


def test_one_hostname_one_station_asset(tmp_path):
    root = _project(tmp_path)
    _write(root / "assets" / "a.yaml", "station: bench\nserial_number: '1'\nhostname: pc\n")
    _write(root / "assets" / "b.yaml", "station: bench\nserial_number: '2'\nhostname: pc\n")
    with pytest.raises(ConfigError, match="hostname 'pc'"):
        check_assets(root)


def test_get_asset_by_id_then_unique_serial(tmp_path):
    root = _project(tmp_path)
    _write(root / "assets" / "psu_a.yaml", INSTRUMENT_ASSET)
    _write(root / "assets" / "bench_07.yaml", STATION_ASSET)
    by_id = get_asset("psu_a", project_root=root)
    by_serial = get_asset("SIM-PSU-001", project_root=root)
    assert by_id is not None and by_id.serial_number == "SIM-PSU-001"
    assert by_serial is not None and by_serial.id == "psu_a"
    assert get_asset("missing", project_root=root) is None
    _write(root / "assets" / "psu_b.yaml", "station: bench\nserial_number: SIM-PSU-001\n")
    with pytest.raises(ConfigError, match="psu_a.*psu_b|psu_b.*psu_a"):
        get_asset("SIM-PSU-001", project_root=root)


def test_save_asset_updates_the_existing_file_in_place(tmp_path):
    root = _project(tmp_path)
    existing = _write(root / "assets" / "named_freely.yaml", INSTRUMENT_ASSET)
    asset = load_asset(existing)
    assert isinstance(asset, InstrumentAsset)
    asset.cal_lab = "Lab B"
    assert save_asset(asset, project_root=root).path == existing
    reloaded = load_asset(existing)
    assert isinstance(reloaded, InstrumentAsset) and reloaded.cal_lab == "Lab B"
    new = InstrumentAsset(
        id=asset_file_stem("generic_psu", "A/9"), instrument="generic_psu", serial_number="A/9"
    )
    written = save_asset(new, project_root=root).path
    assert written.name == "generic_psu_A_9.yaml"
    assert load_asset(written).serial_number == "A/9"


def test_json_schema_has_the_three_kinds():
    schema = SCHEMA_MAP["asset"].model_json_schema()
    assert "oneOf" in schema or "anyOf" in schema
