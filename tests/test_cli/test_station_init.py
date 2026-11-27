"""``testerkit station init`` writes a station file the loader accepts (L1-9)."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.models.instrument import InstrumentInfo
from testerkit.store import load_instrument_asset, load_station, read_yaml


def test_init_writes_the_current_station_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    info = InstrumentInfo(manufacturer="Keysight", model="34465A", serial="MY1")
    monkeypatch.setattr(
        "testerkit.instruments.discovery.discover_and_identify",
        lambda protocols: {"visa": [("TCPIP::1.2.3.4::INSTR", info)]},
    )

    result = CliRunner().invoke(
        main,
        ["station", "init", "--station-id", "bench_01", "--name", "Bench"],
        input="dmm\n\n\n",
    )

    assert result.exit_code == 0, result.output
    data = read_yaml(tmp_path / "stations" / "bench_01.yaml")
    assert data["name"] == "Bench"
    assert not {"id", "station", "resources"} & data.keys()
    assert data["instruments"]["dmm"]["type"] == "dmm"
    assert data["instruments"]["dmm"]["resource_name"] == "TCPIP::1.2.3.4::INSTR"
    station = load_station(tmp_path / "stations" / "bench_01.yaml")
    assert station.instruments["dmm"].resource_name == "TCPIP::1.2.3.4::INSTR"


def test_init_names_the_asset_file_after_the_role_so_it_attaches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    info = InstrumentInfo(manufacturer="Keysight", model="34465A", serial="MY1")
    monkeypatch.setattr(
        "testerkit.instruments.discovery.discover_and_identify",
        lambda protocols: {"visa": [("TCPIP::1.2.3.4::INSTR", info)]},
    )

    result = CliRunner().invoke(
        main,
        ["station", "init", "--station-id", "bench_01", "--name", "Bench"],
        input="dmm\n\n",
    )

    assert result.exit_code == 0, result.output
    assert (tmp_path / "assets" / "dmm.yaml").exists()
    assert not list((tmp_path / "assets").glob("dmm_*"))
    asset = load_instrument_asset(tmp_path / "assets" / "dmm.yaml")
    assert asset.id == "dmm"
    assert asset.info.serial == "MY1"
