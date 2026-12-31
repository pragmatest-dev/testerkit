"""Fit checks: pins on the part, roles on the station (L4-3, Y69, Y100)."""

from __future__ import annotations

import textwrap
from pathlib import Path
from types import SimpleNamespace

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.site_runner import run_multi_site_session
from testerkit.models.part import PartDefinition
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    check_fixture_fit,
    fixture_parts_to_check,
    load_fixture,
    load_part,
    part_base_chain,
)

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _fixture(**data) -> FixtureDefinition:
    return FixtureDefinition.model_validate(
        {
            "id": "bench",
            "connections": {
                "vout": {"uut_pin": "TP_VOUT", "instrument_role": "dmm"},
                "vin": {"uut_pin": "TP_VIN", "instrument_role": "psu"},
            },
            **data,
        }
    )


def _part(pins: list[str], part_id: str = "buck") -> PartDefinition:
    return PartDefinition.model_validate(
        {"id": part_id, "pins": {pin: {"designator": pin} for pin in pins}}
    )


def _station(*roles: str) -> StationDefinition:
    return StationDefinition.model_validate(
        {"id": "bench_01", "instruments": {r: {"type": "dmm", "mock": True} for r in roles}}
    )


class TestPins:
    def test_every_pin_present_fits(self) -> None:
        check_fixture_fit(_fixture(), [_part(["TP_VOUT", "TP_VIN", "GND"])])

    def test_missing_pin_names_fixture_connection_and_pin(self) -> None:
        with pytest.raises(ConfigError) as info:
            check_fixture_fit(_fixture(), [_part(["TP_VOUT"])])

        text = str(info.value)
        assert "bench" in text and "'vin'" in text and "TP_VIN" in text and "buck" in text

    def test_every_listed_part_is_checked(self) -> None:
        with pytest.raises(ConfigError, match="buck_b"):
            check_fixture_fit(
                _fixture(parts=["buck", "buck_b"]),
                [_part(["TP_VOUT", "TP_VIN"]), _part(["TP_VOUT"], "buck_b")],
            )

    def test_net_only_connection_has_no_pin_to_check(self) -> None:
        fixture = _fixture(
            connections={"v": {"net": "VOUT_3V3", "instrument_role": "dmm"}},
        )

        check_fixture_fit(fixture, [_part([])])

    def test_site_connections_are_checked(self) -> None:
        fixture = _fixture(
            sites=[{}, {"connections": {"extra": {"uut_pin": "TP_X", "instrument_role": "dmm"}}}]
        )

        with pytest.raises(ConfigError, match="TP_X"):
            check_fixture_fit(fixture, [_part(["TP_VOUT", "TP_VIN"])])

    def test_pins_inherited_through_base_count(self, tmp_path: Path) -> None:
        parts = tmp_path / "parts"
        parts.mkdir()
        (parts / "buck.yaml").write_text(
            "pins:\n  TP_VOUT: {designator: J1}\n  TP_VIN: {designator: J2}\n"
        )
        (parts / "buck_hv.yaml").write_text("base: buck\n")

        part = load_part(parts / "buck_hv.yaml")

        check_fixture_fit(_fixture(), [part])
        assert part_base_chain(parts / "buck_hv.yaml") == ["buck_hv", "buck"]


class TestRoles:
    def test_every_role_present_fits(self) -> None:
        check_fixture_fit(_fixture(), [], _station("dmm", "psu", "scope"))

    def test_missing_instrument_role_names_fixture_connection_and_role(self) -> None:
        with pytest.raises(ConfigError) as info:
            check_fixture_fit(_fixture(), [], _station("dmm"))

        text = str(info.value)
        assert "bench" in text and "'vin'" in text and "psu" in text and "bench_01" in text

    def test_switch_role_is_checked(self) -> None:
        fixture = _fixture(
            connections={
                "v": {
                    "uut_pin": "TP_VOUT",
                    "instrument_role": "dmm",
                    "route": {"switch_role": "mux", "channels": ["1"]},
                }
            }
        )

        with pytest.raises(ConfigError, match="route.switch_role: mux"):
            check_fixture_fit(fixture, [], _station("dmm"))

    def test_no_station_skips_the_role_check(self) -> None:
        check_fixture_fit(_fixture(), [])

    def test_role_shared_by_sites_is_checked_once_per_connection(self) -> None:
        fixture = _fixture(sites=[{}, {}])

        check_fixture_fit(fixture, [], _station("dmm", "psu"))


class TestPartLists:
    def test_part_outside_the_list_does_not_fit(self) -> None:
        with pytest.raises(ConfigError, match="not in the `parts:` list"):
            check_fixture_fit(_fixture(parts=["other"]), [], part_chain=["buck"])

    def test_base_child_of_a_listed_part_fits(self) -> None:
        check_fixture_fit(_fixture(parts=["buck"]), [], part_chain=["buck_hv", "buck"])

    def test_omitted_parts_allows_any(self) -> None:
        check_fixture_fit(_fixture(), [], part_chain=["anything"])

    def test_listed_part_with_no_definition_is_an_error(self, tmp_path: Path) -> None:
        with pytest.raises(ConfigError, match="no part definition has that id"):
            fixture_parts_to_check(_fixture(parts=["ghost"]), None, project_root=tmp_path)

    def test_selected_part_is_used_when_parts_is_omitted(self) -> None:
        selected = _part(["TP_VOUT"])

        assert fixture_parts_to_check(_fixture(), selected) == [selected]
        assert fixture_parts_to_check(_fixture(), None) == []


def _project(pytester: pytest.Pytester, fixture_yaml: str, station_roles: str) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok="def test_a():\n    pass\n")
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench_01.yaml").write_text(f"instruments:\n{station_roles}")
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "buck.yaml").write_text("pins:\n  TP_VOUT: {designator: J1}\n")
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "bench.yaml").write_text(fixture_yaml)


_DMM = "  dmm: {type: dmm, mock: true}\n"


class TestSessionStart:
    """The two callers pass the station's roles and the part's pins to the check."""

    def test_missing_role_stops_the_run(self, pytester: pytest.Pytester) -> None:
        _project(
            pytester,
            "connections:\n  v: {uut_pin: TP_VOUT, instrument_role: scope}\n",
            _DMM,
        )

        result = pytester.runpytest("--fixture-definition=bench", "--station-definition=bench_01")

        assert result.ret == pytest.ExitCode.USAGE_ERROR
        output = result.stdout.str() + result.stderr.str()
        assert "scope" in output and "bench_01" in output and "Fix:" in output

    def test_missing_pin_stops_the_run(self, pytester: pytest.Pytester) -> None:
        _project(
            pytester,
            "parts: [buck]\nconnections:\n  v: {uut_pin: TP_NOPE, instrument_role: dmm}\n",
            _DMM,
        )

        result = pytester.runpytest("--fixture-definition=bench", "--station-definition=bench_01")

        assert result.ret == pytest.ExitCode.USAGE_ERROR
        assert "TP_NOPE" in result.stdout.str() + result.stderr.str()

    def test_fitting_fixture_runs(self, pytester: pytest.Pytester) -> None:
        _project(
            pytester,
            "parts: [buck]\nconnections:\n  v: {uut_pin: TP_VOUT, instrument_role: dmm}\n",
            _DMM,
        )

        result = pytester.runpytest("--fixture-definition=bench", "--station-definition=bench_01")

        assert result.ret == pytest.ExitCode.OK, result.stdout.str()

    def test_multi_site_run_checks_roles_too(self, pytester: pytest.Pytester) -> None:
        _project(
            pytester,
            "sites:\n  - name: l\n    connections:\n"
            "      v: {uut_pin: TP_VOUT, instrument_role: scope}\n"
            "  - name: r\n    connections:\n"
            "      v: {uut_pin: TP_VOUT, instrument_role: scope}\n",
            _DMM,
        )

        result = pytester.runpytest(
            "--fixture-definition=bench", "--station-definition=bench_01", "--mock-instruments"
        )

        assert result.ret != pytest.ExitCode.OK
        assert "scope" in result.stdout.str() + result.stderr.str()


class _Stop(Exception):
    pass


def test_site_orchestrator_passes_the_station_roles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Dropping the roles argument from the orchestrator's site resolution fails this test."""
    fixture_path = tmp_path / "bench.yaml"
    fixture_path.write_text("sites:\n  - name: l\n  - name: r\n")
    seen: dict[str, object] = {}

    def spy(fixture, station_instruments=None):
        seen["roles"] = station_instruments
        raise _Stop

    monkeypatch.setattr(
        "testerkit.pytest_plugin.helpers.find_fixture_file", lambda _c: fixture_path
    )
    monkeypatch.setattr("testerkit.execution.sites.resolve_fixture_sites", spy)

    with pytest.raises(_Stop):
        run_multi_site_session(SimpleNamespace(config=object()), _station("dmm", "psu"))

    assert seen["roles"] == {"dmm", "psu"}


def _stations_project(root: Path, listed: str) -> Path:
    (root / "stations").mkdir()
    (root / "stations" / "bench_01.yaml").write_text("name: Bench\n")
    (root / "parts").mkdir()
    (root / "parts" / "prod.yaml").write_text("name: Prod\n")
    (root / "fixtures").mkdir()
    path = root / "fixtures" / "fx.yaml"
    path.write_text(f"parts: [prod]\nstations: [{listed}]\n")
    return path


def test_a_fixture_listing_an_unknown_station_does_not_load(tmp_path: Path) -> None:
    path = _stations_project(tmp_path, "bench_10")

    with pytest.raises(ConfigError) as caught:
        load_fixture(path)

    assert "fixture `fx` lists station `bench_10`, but no station definition has that id" in str(
        caught.value
    )


def test_a_fixture_listing_a_station_definition_loads(tmp_path: Path) -> None:
    path = _stations_project(tmp_path, "bench_01")

    assert load_fixture(path).stations == ["bench_01"]
