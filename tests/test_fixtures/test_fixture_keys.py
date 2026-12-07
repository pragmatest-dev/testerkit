"""Fixture definition keys (L4-1): ``parts:``, ``instrument_role``, ``base:``, retired keys."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from testerkit.config_errors import ConfigError
from testerkit.data.models import UUT
from testerkit.execution.site_runner import _build_site_env
from testerkit.execution.sites import ResolvedSite
from testerkit.mcp import tools as mcp_tools
from testerkit.models.test_config import FixtureConnection, FixtureDefinition
from testerkit.store import load_fixture


def _fixture(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / "fixtures" / f"{name}.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    # The station definition the fixtures list in ``stations:`` (Y217).
    station = tmp_path / "stations" / "bench_01.yaml"
    station.parent.mkdir(exist_ok=True)
    if not station.exists():
        station.write_text("name: Bench 01\n")
    return path


_BENCH = """\
name: Bench
parts: [buck]
stations: [bench_01]
connections:
  vin:
    uut_pin: TP_VIN
    instrument_role: psu
    instrument_channel: CH1
  vout:
    uut_pin: TP_VOUT
    instrument_role: dmm
    instrument_channel: "1"
"""


class TestNewKeys:
    def test_parts_and_instrument_role_load(self, tmp_path: Path) -> None:
        fixture = load_fixture(_fixture(tmp_path, "bench", _BENCH))

        assert fixture.parts == ["buck"]
        assert fixture.connections["vin"].instrument_role == "psu"

    def test_connection_name_is_the_map_key(self, tmp_path: Path) -> None:
        fixture = load_fixture(_fixture(tmp_path, "bench", _BENCH))

        assert [c.name for c in fixture.connections.values()] == ["vin", "vout"]

    def test_connection_name_is_not_written_back(self, tmp_path: Path) -> None:
        fixture = load_fixture(_fixture(tmp_path, "bench", _BENCH))

        assert "name" not in fixture.model_dump()["connections"]["vin"]

    def test_serialized_manufacturer_model_revision(self, tmp_path: Path) -> None:
        fixture = load_fixture(
            _fixture(
                tmp_path,
                "bench",
                "serialized: true\nmanufacturer: Acme\nmodel: B-1\nrevision: C\n",
            )
        )

        assert fixture.serialized is True
        assert (fixture.manufacturer, fixture.model, fixture.revision) == ("Acme", "B-1", "C")

    def test_serialized_defaults_false(self) -> None:
        assert FixtureDefinition(id="f").serialized is False


class TestRetiredKeys:
    @pytest.mark.parametrize(
        ("old", "new"),
        [
            ("part_id: buck", "parts:"),
            ("part_family: buck", "parts:"),
            ("part_revision: A", "parts:"),
            ("uut_resource: COM3", "uut_resource_name:"),
        ],
    )
    def test_fixture_key_errors_with_the_new_key(self, tmp_path: Path, old: str, new: str) -> None:
        path = _fixture(tmp_path, "bench", f"{old}\n")

        with pytest.raises(ConfigError, match="is no longer a key here") as info:
            load_fixture(path)

        assert new in str(info.value)
        assert info.value.file == path

    def test_site_uut_resource_errors_with_the_new_key(self, tmp_path: Path) -> None:
        path = _fixture(tmp_path, "bench", "sites:\n  - name: left\n    uut_resource: COM3\n")

        with pytest.raises(ConfigError, match="uut_resource_name:"):
            load_fixture(path)

    def test_connection_instrument_errors_with_instrument_role(self, tmp_path: Path) -> None:
        path = _fixture(
            tmp_path, "bench", "connections:\n  vout:\n    uut_pin: V\n    instrument: dmm\n"
        )

        with pytest.raises(ConfigError, match="instrument_role:"):
            load_fixture(path)

    def test_connection_name_key_is_an_error(self, tmp_path: Path) -> None:
        path = _fixture(
            tmp_path,
            "bench",
            "connections:\n  vout:\n    name: vout\n    uut_pin: V\n    instrument_role: dmm\n",
        )

        with pytest.raises(ConfigError, match="the key of the connection is its name") as info:
            load_fixture(path)

        assert info.value.field == "connections.vout.name"

    def test_site_connection_name_key_is_an_error(self, tmp_path: Path) -> None:
        path = _fixture(
            tmp_path,
            "bench",
            "sites:\n  - connections:\n      vout:\n        name: vout\n"
            "        uut_pin: V\n        instrument_role: dmm\n",
        )

        with pytest.raises(ConfigError, match="the key of the connection is its name"):
            load_fixture(path)

    def test_sites_named_for_some_but_not_all_is_a_load_error(self, tmp_path: Path) -> None:
        path = _fixture(tmp_path, "bench", "sites:\n  - name: left\n  - {}\n  - {}\n")

        with pytest.raises(ConfigError, match=r"sites\[1\], sites\[2\]") as info:
            load_fixture(path)

        assert info.value.field == "sites"

    def test_sites_all_named_or_all_unnamed_load(self, tmp_path: Path) -> None:
        named = _fixture(tmp_path, "named", "sites:\n  - name: a\n  - name: b\n")
        unnamed = _fixture(tmp_path, "unnamed", "sites:\n  - {}\n  - {}\n")

        assert len(load_fixture(named).sites) == 2
        assert len(load_fixture(unnamed).sites) == 2

    def test_route_switch_errors_with_switch_role(self, tmp_path: Path) -> None:
        path = _fixture(
            tmp_path,
            "bench",
            "connections:\n  vout:\n    instrument_role: dmm\n    route:\n"
            "      switch: matrix\n      channels: [a]\n",
        )

        with pytest.raises(ConfigError, match="switch_role:"):
            load_fixture(path)

    def test_empty_parts_is_a_load_error(self, tmp_path: Path) -> None:
        path = _fixture(tmp_path, "bench", "parts: []\n")

        with pytest.raises(ConfigError, match="`parts:` is an empty list") as info:
            load_fixture(path)

        assert info.value.file == path


class TestBase:
    def _base(self, tmp_path: Path) -> None:
        _fixture(tmp_path, "bench", _BENCH)

    def test_variant_inherits_connections_and_plain_values(self, tmp_path: Path) -> None:
        self._base(tmp_path)
        path = _fixture(tmp_path, "bench_hv", "base: bench\nname: HV bench\n")

        fixture = load_fixture(path)

        assert fixture.base == "bench"
        assert fixture.name == "HV bench"
        assert fixture.parts == ["buck"]
        assert set(fixture.connections) == {"vin", "vout"}

    def test_same_name_replaces_whole_new_adds_null_removes(self, tmp_path: Path) -> None:
        self._base(tmp_path)
        path = _fixture(
            tmp_path,
            "bench_hv",
            "base: bench\nconnections:\n"
            "  vin:\n    uut_pin: TP_VIN\n    instrument_role: hv_psu\n"
            "  vout: null\n"
            "  vout_hv:\n    uut_pin: TP_VOUT\n    instrument_role: dmm\n",
        )

        fixture = load_fixture(path)

        assert set(fixture.connections) == {"vin", "vout_hv"}
        vin = fixture.connections["vin"]
        assert vin.instrument_role == "hv_psu"
        assert vin.instrument_channel is None  # replaced whole, not merged field by field

    def test_lists_replace_whole(self, tmp_path: Path) -> None:
        self._base(tmp_path)
        path = _fixture(tmp_path, "bench_hv", "base: bench\nparts: [buck_hv]\n")

        assert load_fixture(path).parts == ["buck_hv"]

    def test_removing_a_connection_the_base_lacks_is_an_error(self, tmp_path: Path) -> None:
        self._base(tmp_path)
        path = _fixture(tmp_path, "bench_hv", "base: bench\nconnections:\n  nope: null\n")

        with pytest.raises(ConfigError, match="removes an entry but the base has no 'nope'"):
            load_fixture(path)

    def test_missing_base_names_the_variant(self, tmp_path: Path) -> None:
        path = _fixture(tmp_path, "bench_hv", "base: ghost\n")

        with pytest.raises(ConfigError, match="ghost") as info:
            load_fixture(path)

        assert info.value.file == path

    def test_error_inherited_from_the_base_names_the_base_file(self, tmp_path: Path) -> None:
        base = _fixture(tmp_path, "bench", "connections:\n  vout:\n    uut_pin: V\n    bogus: 1\n")
        path = _fixture(tmp_path, "bench_hv", "base: bench\n")

        with pytest.raises(ConfigError) as info:
            load_fixture(path)

        assert info.value.file == base


class TestUutResourceNameEnv:
    def test_site_env_carries_no_resource_name(self) -> None:
        """A worker reads its own site's ``uut_resource_name`` from the fixture file."""
        site = ResolvedSite(site_index=0, uut_resource_name="/dev/ttyUSB0")

        env = _build_site_env(0, UUT(serial="S1"), site, {})

        assert not [key for key in env if key.startswith("TESTERKIT_UUT_RESOURCE")]


class TestMcpMatchByFixture:
    def test_required_instruments_come_from_the_connections(self, tmp_path: Path) -> None:
        _fixture(tmp_path, "bench", _BENCH)
        stations = tmp_path / "stations"
        (stations / "bench_01.yaml").write_text(
            "instruments:\n  psu:\n    type: psu\n    mock: true\n"
            "  dmm:\n    type: dmm\n    mock: true\n"
        )

        result: dict[str, Any] = mcp_tools.match_tool(
            fixture_definition="bench", project=str(tmp_path)
        )

        assert sorted(result["required_instruments"]) == ["dmm", "psu"]
        assert result["stations"][0]["compatible"] is True


def test_connection_stub_name_is_empty_until_the_definition_fills_it() -> None:
    assert FixtureConnection(instrument_role="dmm").name == ""
