"""Station copies (L6-5): choosing a copy, laying its asset over the definition, run columns.

Order: ``--station-definition`` / ``--station-serial-number``, then a station asset naming this
machine's hostname, then a station file's ``hostname:``, ``default_station``, the only definition.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from testerkit import connect, copies
from testerkit.cli import station as station_cli
from testerkit.config_errors import ConfigError
from testerkit.execution.metadata import build_run_metadata
from testerkit.execution.run_scope import RunScope
from testerkit.models.asset import StationAsset
from testerkit.pytest_plugin.helpers import (
    load_chosen_station,
    select_fixture_copy,
    select_station,
    select_station_copy,
)
from testerkit.store import load_asset, station_address_error

_STATION = (
    "name: Bench\n"
    "manufacturer: Acme\n"
    "model: Bench-9\n"
    "location: Lab A\n"
    "instruments:\n"
    "  dmm:\n"
    "    type: dmm\n"
    "    resource_name: GPIB::1::INSTR\n"
)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TESTERKIT_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(copies.socket, "gethostname", lambda: "this-host")
    return tmp_path


def _config(root: Path, **options: str) -> SimpleNamespace:
    return SimpleNamespace(
        stash=pytest.Stash(),
        getoption=lambda name, default=None: options.get(
            name.lstrip("-").replace("-", "_"), default
        ),
        rootpath=root,
        invocation_params=SimpleNamespace(dir=root),
    )


def _write(root: Path, folder: str, name: str, text: str) -> Path:
    path = root / folder / f"{name}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def _asset(root: Path, name: str, serial: str, *, station: str = "bench", extra: str = "") -> Path:
    return _write(root, "assets", name, f"station: {station}\nserial_number: {serial!r}\n{extra}")


def test_a_serial_alone_names_the_copy_and_its_definition(project):
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\n")
    asset = _asset(project, "bench_02", "02")

    config = _config(project, station_serial_number="02")
    choice = select_station(config)
    assert choice is not None
    path, reason = choice

    assert path.stem == "bench"
    assert reason == "--station-serial-number"
    copy_asset = select_station_copy(config).asset
    assert copy_asset is not None
    assert copy_asset.id == asset.stem
    assert select_station_copy(config).serial_number == "02"


def test_a_serial_of_another_station_is_an_error_naming_both(project):
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\n")
    _asset(project, "bench_02", "02")

    with pytest.raises(ConfigError, match=r"bench_02.*station bench.*not to station 'other'"):
        select_station(_config(project, station_definition="other", station_serial_number="02"))


def test_an_unknown_serial_with_a_station_is_an_error_naming_the_fix(project):
    """No invented "new copy": a copy is a record in assets/ (Y64)."""
    _write(project, "stations", "bench", _STATION)

    with pytest.raises(ConfigError, match=r"(?s)no station asset has serial 'NEW-7'.*add assets/"):
        select_station(_config(project, station_definition="bench", station_serial_number="NEW-7"))


def test_a_serial_matches_exactly_as_written(project):
    _write(project, "stations", "bench", _STATION)
    _asset(project, "bench_ab", "AB1")

    assert (
        select_station_copy(_config(project, station_serial_number=" AB1 ")).serial_number == "AB1"
    )
    with pytest.raises(ConfigError, match="no station asset has serial 'ab1'"):
        select_station(_config(project, station_serial_number="ab1"))


def test_a_serial_with_a_template_name_is_refused_like_a_plain_station_flag(project):
    _write(project, "stations", "family", "name: Family\n")
    _write(project, "stations", "bench", "name: Bench\nbase: family\nhostname: other-host\n")
    _asset(project, "bench_02", "02", station="bench")

    with pytest.raises(ConfigError, match="is a station template"):
        select_station(_config(project, station_definition="family", station_serial_number="02"))


@pytest.mark.parametrize(
    ("setup", "options", "rule", "reason"),
    [
        ("default_station", {}, "default_station", "default_station"),
        ("only", {}, "only_station", "the only station definition"),
        ("hostname", {}, "hostname", "hostname this-host"),
        ("hostname_asset", {}, "hostname", "hostname this-host, asset bench_02"),
        ("only", {"name": "bench"}, "station", "--station-definition"),
    ],
)
def test_each_choice_names_the_rule_that_chose_it(project, setup, options, rule, reason):
    if setup == "default_station":
        (project / "testerkit.yaml").write_text("name: demo\ndefault_station: b\n")
        _write(project, "stations", "a", "name: A\n")
        _write(project, "stations", "b", "name: B\n")
    elif setup == "hostname":
        _write(project, "stations", "a", "name: A\n")
        _write(project, "stations", "b", "name: B\nhostname: this-host\n")
    elif setup == "hostname_asset":
        _write(project, "stations", "bench", "name: Bench\nhostname: this-host\n")
        _asset(project, "bench_02", "02", extra="hostname: this-host\n")
    else:
        _write(project, "stations", "bench", "name: Bench\n")
    files = sorted((project / "stations").glob("*.yaml"))

    def resolve(value: str) -> Path | None:
        return next((f for f in files if f.stem == value), None)

    assets = copies.list_assets() if setup == "hostname_asset" else []
    choice = copies.choose_station(files, resolve, assets=assets, **options)

    assert choice is not None and choice.rule == rule
    assert choice.reason == reason


def test_default_station_naming_a_template_is_refused(project):
    (project / "testerkit.yaml").write_text("name: demo\ndefault_station: ft_bench\n")
    _write(project, "stations", "ft_bench", "name: FT\n")
    _write(project, "stations", "bench_a", "name: A\nbase: ft_bench\nhostname: other-host\n")

    with pytest.raises(ConfigError, match="is a station template") as info:
        select_station(_config(project))

    assert info.value.field == "default_station"


def test_a_station_flag_still_applies_the_asset_naming_this_machine(project):
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\n")
    _asset(
        project,
        "bench_02",
        "02",
        extra="hostname: this-host\ninstruments:\n  dmm: {resource_name: 'GPIB::9::INSTR'}\n",
    )

    config = _config(project, station_definition="bench")
    choice = select_station(config)
    station = load_chosen_station(config)

    assert choice is not None and choice[1] == "--station-definition"
    assert select_station_copy(config).serial_number == "02"
    assert station is not None
    assert station.instruments["dmm"].resource_name == "GPIB::9::INSTR"
    # an asset for another station is not laid over this one
    other = _config(project, station_definition="other")
    assert select_station_copy(other).asset is None


def test_an_asset_and_a_station_file_naming_one_machine_for_different_stations_is_an_error(
    project,
):
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\nhostname: this-host\n")
    _asset(project, "bench_02", "02", extra="hostname: this-host\n")

    with pytest.raises(ConfigError, match=r"asset 'bench_02'.*file 'other.yaml'.*different"):
        select_station(_config(project))


def test_an_asset_and_the_same_stations_file_hostname_agree(project):
    _write(project, "stations", "bench", "name: Bench\nhostname: this-host\n")
    _asset(project, "bench_02", "02", extra="hostname: this-host\n")

    config = _config(project)
    assert select_station(config) is not None
    assert select_station_copy(config).serial_number == "02"


def test_an_unknown_serial_alone_is_an_error(project):
    _write(project, "stations", "bench", _STATION)

    with pytest.raises(ConfigError, match="no station asset has serial 'NEW-7'"):
        select_station(_config(project, station_serial_number="NEW-7"))


def test_a_station_asset_naming_this_hostname_selects_its_definition(project):
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\n")
    _asset(project, "bench_02", "02", extra="hostname: this-host\n")

    config = _config(project)
    choice = select_station(config)
    assert choice is not None
    path, reason = choice

    assert path.stem == "bench"
    assert reason == "hostname this-host, asset bench_02"
    assert select_station_copy(config).serial_number == "02"


def test_two_station_assets_naming_one_hostname_is_a_load_error(project):
    _write(project, "stations", "bench", _STATION)
    _asset(project, "bench_02", "02", extra="hostname: this-host\n")
    _asset(project, "bench_03", "03", extra="hostname: this-host\n")

    with pytest.raises(ConfigError, match="this-host"):
        select_station(_config(project))


def test_a_station_file_hostname_still_selects_without_a_copy(project):
    _write(project, "stations", "bench", "name: Bench\nhostname: this-host\n")

    config = _config(project)
    select_station(config)

    assert select_station_copy(config).serial_number is None


def test_the_asset_lays_its_facts_over_the_definition(project):
    _write(project, "stations", "bench", _STATION)
    _asset(
        project,
        "bench_02",
        "02",
        extra=(
            "location: Lab B\n"
            "instruments:\n"
            "  dmm:\n"
            "    resource_name: GPIB::9::INSTR\n"
            "    serial_number: '555'\n"
        ),
    )

    station = load_chosen_station(_config(project, station_serial_number="02"))

    assert station is not None
    assert station.instruments["dmm"].resource_name == "GPIB::9::INSTR"
    assert station.instruments["dmm"].serial_number == "555"
    assert station.instruments["dmm"].type == "dmm"
    assert station.location == "Lab B"


def test_an_asset_cannot_add_a_role(project):
    _write(project, "stations", "bench", _STATION)
    _asset(
        project,
        "bench_02",
        "02",
        extra="instruments:\n  psu:\n    resource_name: X\n",
    )

    with pytest.raises(ConfigError, match="psu"):
        load_chosen_station(_config(project, station_serial_number="02"))


def test_a_station_with_a_copy_is_not_a_template(project):
    _write(project, "stations", "family", "name: Family\n")
    _write(project, "stations", "bench", "name: Bench\nbase: family\n")
    _asset(project, "family_01", "01", station="family")

    from testerkit.store import station_templates

    paths = [project / "stations" / "family.yaml", project / "stations" / "bench.yaml"]

    assert station_templates(paths) == set()


def test_run_metadata_carries_the_serial_make_and_model(project):
    _write(project, "stations", "bench", _STATION)
    _asset(project, "bench_n7", "NEW-7", extra="instruments:\n  dmm: {resource_name: DMM-N7}\n")
    config = _config(project, station_definition="bench", station_serial_number="NEW-7")
    station = load_chosen_station(config)

    meta = build_run_metadata(
        uut_serial="U1",
        station_definition="bench",
        station_config=station,
        station_serial=select_station_copy(config).serial_number,
        project_dir=project,
    )

    assert meta["station_serial_number"] == "NEW-7"
    assert meta["station_manufacturer"] == "Acme"
    assert meta["station_model"] == "Bench-9"
    assert meta["station_location"] == "Lab A"
    assert RunScope(**_scope_kwargs(meta)).test_run.station_serial_number == "NEW-7"


def _scope_kwargs(meta: dict) -> dict:
    keys = {
        "station_definition",
        "station_serial_number",
        "station_manufacturer",
        "station_model",
        "station_location",
    }
    return {"uut_serial": "U1", **{k: v for k, v in meta.items() if k in keys}}


_TWO_ROLES = (
    "hostname: bench-one\n"
    "instruments:\n"
    "  dmm: {type: dmm, resource_name: DMM-ONE}\n"
    "  psu: {type: psu, resource_name: PSU-ONE}\n"
    "  chamber: {type: other, mock: true}\n"
)


def _second_bench(root: Path, extra: str = "", *, station: str = _TWO_ROLES) -> SimpleNamespace:
    _write(root, "stations", "bench", station)
    _asset(root, "bench_02", "02", extra=extra)
    return _config(root, station_serial_number="02")


def test_a_second_bench_that_leaves_out_a_role_stops_the_run(project):
    config = _second_bench(
        project, "hostname: this-host\ninstruments:\n  dmm: {resource_name: DMM-TWO}\n"
    )

    with pytest.raises(ConfigError) as info:
        load_chosen_station(config)

    assert str(info.value) == (
        f"{project / 'assets' / 'bench_02.yaml'}: no address for `psu`; "
        "the one in stations/bench.yaml belongs to the first bench\n"
        "  Fix: add `resource_name:` for `psu` under `instruments:`. If both benches use "
        "the same entry, such as an alias, repeat it here"
    )


def test_every_missing_role_is_in_one_message_also_when_mocked(project):
    """No ``instruments:`` at all, a role with only a serial number, and mocked roles."""
    mocked = _TWO_ROLES.replace("type: psu,", "type: psu, mock: true,")
    for extra in ("", "instruments:\n  dmm: {serial_number: S1}\n"):
        config = _second_bench(project, extra, station=mocked)
        with pytest.raises(ConfigError, match="no address for `dmm`, `psu`;"):
            load_chosen_station(config)


@pytest.mark.parametrize(
    ("extra", "station"),
    [
        (
            "instruments:\n  dmm: {resource_name: DMM-ONE}\n  psu: {resource_name: PSU-ONE}\n",
            _TWO_ROLES,
        ),
        ("hostname: Bench-One\n", _TWO_ROLES),
    ],
    ids=["same address written", "same hostname"],
)
def test_an_asset_that_may_run_as_it_is(project, extra, station):
    assert load_chosen_station(_second_bench(project, extra, station=station)) is not None


def test_station_check_stops_before_it_connects(project, monkeypatch):
    _second_bench(project, "hostname: this-host\n")
    monkeypatch.setattr(station_cli, "check_roles", lambda _: pytest.fail("connected"))

    result = CliRunner().invoke(station_cli.station, ["check", "bench"])

    assert result.exit_code == 1
    assert "no address for `dmm`, `psu`" in result.output


def test_a_role_the_asset_cannot_name_gets_advice_that_works(project):
    """`child` builds on `bench` and adds a role; the asset is for `bench`."""
    _second_bench(project, "instruments:\n  dmm: {resource_name: D2}\n  psu: {resource_name: P2}\n")
    child = "base: bench\ninstruments:\n  load: {type: other, resource_name: LOAD}\n"
    path = _write(project, "stations", "child", child)
    asset = load_asset(project / "assets" / "bench_02.yaml")
    assert isinstance(asset, StationAsset)

    error = station_address_error(asset, station_file=path)

    assert error is not None
    assert "no address for `load`;" in error.problem
    assert "first add the role to stations/bench.yaml" in (error.fix or "")


# connect() opens no session until it is used, so nothing here starts a service.


def _addresses(name: str | None = None, *, mock: bool = False) -> dict[str, str | None]:
    config = connect(name, mock=mock).config
    return {role: inst.resource_name for role, inst in config.instruments.items()}


def test_connect_uses_the_addresses_of_this_computers_asset(project):
    _write(project, "stations", "bench", _STATION)
    _asset(
        project,
        "bench_02",
        "02",
        extra="hostname: this-host\nlocation: Lab B\n"
        "instruments:\n  dmm: {resource_name: DMM-TWO}\n",
    )

    assert _addresses("bench") == {"dmm": "DMM-TWO"}
    assert connect("bench").config.location == "Lab B"


@pytest.mark.parametrize("mock", [False, True])
def test_connect_stops_when_the_asset_leaves_out_an_address(project, mock):
    _second_bench(project, "hostname: this-host\n")

    with pytest.raises(ConfigError, match="no address for `dmm`, `psu`;"):
        connect("bench", mock=mock)


def test_connect_keeps_the_file_addresses_on_the_station_files_own_computer(project):
    station = _TWO_ROLES.replace("bench-one", "this-host")
    _second_bench(
        project,
        "hostname: this-host\ninstruments:\n  psu: {resource_name: PSU-NEW}\n",
        station=station,
    )

    assert _addresses("bench") == {"dmm": "DMM-ONE", "psu": "PSU-NEW", "chamber": None}


def test_connect_without_a_station_chooses_as_a_run_does(project):
    """The computer's name comes before ``default_station``."""
    _write(project, "stations", "bench", _STATION)
    _write(project, "stations", "other", "name: Other\n")
    (project / "testerkit.yaml").write_text("name: demo\ndefault_station: other\n")
    _asset(
        project,
        "bench_02",
        "02",
        extra="hostname: this-host\ninstruments:\n  dmm: {resource_name: DMM-TWO}\n",
    )

    assert _addresses() == {"dmm": "DMM-TWO"}


def test_connect_on_a_station_without_assets_is_unchanged(project):
    _write(project, "stations", "bench", _STATION)

    assert _addresses("bench") == {"dmm": "GPIB::1::INSTR"}
    assert _addresses() == {"dmm": "GPIB::1::INSTR"}


def test_connect_keeps_its_error_for_an_unknown_station(project):
    _write(project, "stations", "bench", _STATION)

    with pytest.raises(FileNotFoundError, match="Station 'nope' not found"):
        connect("nope")


def _config_in_subfolder(project, **options):
    config = _config(project, **options)
    (project / "sub").mkdir()
    config.invocation_params = SimpleNamespace(dir=project / "sub")
    return config


def test_a_run_from_a_subfolder_uses_the_second_benchs_addresses(project, monkeypatch):
    _second_bench(
        project,
        "hostname: this-host\ninstruments:\n"
        "  dmm: {resource_name: DMM-TWO}\n  psu: {resource_name: PSU-TWO}\n",
    )
    config = _config_in_subfolder(project)
    monkeypatch.chdir(project / "sub")

    station = load_chosen_station(config)

    assert station is not None
    assert station.instruments["psu"].resource_name == "PSU-TWO"
    assert station.instruments["dmm"].resource_name == "DMM-TWO"


def test_a_run_from_a_subfolder_stops_when_an_address_is_missing(project, monkeypatch):
    _second_bench(project, "hostname: this-host\n")
    config = _config_in_subfolder(project)
    monkeypatch.chdir(project / "sub")

    with pytest.raises(ConfigError, match="no address for `dmm`, `psu`;"):
        load_chosen_station(config)


def test_a_run_from_a_subfolder_finds_the_fixtures_asset(project, monkeypatch):
    _write(project, "fixtures", "jig", "name: Jig\n")
    _write(project, "assets", "jig_07", "fixture: jig\nserial_number: 'FX-07'\n")
    config = _config_in_subfolder(project, fixture_definition="jig", fixture_serial_number="FX-07")
    monkeypatch.chdir(project / "sub")

    copy = select_fixture_copy(config)

    assert copy.asset is not None
    assert copy.asset.id == "jig_07"


def test_the_address_check_reads_the_asset_it_chose(project, monkeypatch):
    """The project folder has an asset with the same file name, for something else."""
    _write(project, "fixtures", "jig", "name: Jig\n")
    _write(project, "assets", "bench_02", "fixture: jig\nserial_number: 'FX-07'\n")
    config = _config_in_subfolder(project)
    _write(project / "sub", "stations", "bench", _TWO_ROLES)
    _asset(project / "sub", "bench_02", "02", extra="hostname: this-host\n")
    monkeypatch.chdir(project / "sub")

    with pytest.raises(ConfigError, match="no address for `dmm`, `psu`;"):
        load_chosen_station(config)
