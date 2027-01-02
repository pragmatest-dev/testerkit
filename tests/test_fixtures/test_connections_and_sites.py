"""One connection per (pin, function); sites state what differs (L4-2, Y121, Y122)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from testerkit.config_errors import ConfigError
from testerkit.execution.sites import resolve_fixture_sites
from testerkit.fixtures.manager import FixtureManager
from testerkit.models.enums import MeasurementFunction
from testerkit.models.test_config import FixtureDefinition


def _fixture(data: dict) -> FixtureDefinition:
    return FixtureDefinition.model_validate({"id": "bench", **data})


_SHARED = {
    "vin": {"uut_pin": "TP_VIN", "instrument_role": "psu", "instrument_channel": "1"},
    "vout": {"uut_pin": "TP_VOUT", "instrument_role": "dmm", "instrument_channel": "1"},
}


class TestSharedAndSites:
    def test_connections_and_sites_load_together(self) -> None:
        fixture = _fixture({"connections": _SHARED, "sites": [{"name": "left"}, {"name": "right"}]})

        assert fixture.site_count == 2
        assert set(fixture.site_connections(0)) == {"vin", "vout"}

    def test_site_changes_only_the_fields_it_names(self) -> None:
        fixture = _fixture(
            {
                "connections": _SHARED,
                "sites": [
                    {"name": "left"},
                    {"name": "right", "connections": {"vout": {"instrument_channel": "2"}}},
                ],
            }
        )

        right = fixture.site_connections(1)["vout"]
        assert right.instrument_channel == "2"
        assert (right.instrument_role, right.uut_pin) == ("dmm", "TP_VOUT")
        assert right.name == "vout"
        assert fixture.site_connections(0)["vout"].instrument_channel == "1"

    def test_a_site_can_override_the_route(self) -> None:
        fixture = _fixture(
            {
                "connections": _SHARED,
                "sites": [
                    {"connections": {"vout": {"route": {"switch_role": "mux", "channels": ["a"]}}}}
                ],
            }
        )

        route = fixture.site_connections(0)["vout"].route
        assert route is not None and route.switch_role == "mux"

    def test_site_only_connection_is_added(self) -> None:
        fixture = _fixture(
            {
                "connections": _SHARED,
                "sites": [
                    {},
                    {"connections": {"extra": {"uut_pin": "TP_X", "instrument_role": "scope"}}},
                ],
            }
        )

        assert "extra" not in fixture.site_connections(0)
        assert fixture.site_connections(1)["extra"].name == "extra"

    def test_incomplete_site_only_connection_names_it(self) -> None:
        with pytest.raises(ValidationError, match=r"sites\[1\]\.connections\.extra") as info:
            _fixture(
                {
                    "connections": _SHARED,
                    "sites": [{}, {"connections": {"extra": {"instrument_channel": "3"}}}],
                }
            )

        assert "instrument_role" in str(info.value)

    def test_site_uut_resource_name_falls_back_to_the_fixture(self) -> None:
        fixture = _fixture(
            {
                "uut_resource_name": "COM1",
                "sites": [{"uut_resource_name": "COM2"}, {}],
            }
        )

        assert fixture.site_uut_resource_name(0) == "COM2"
        assert fixture.site_uut_resource_name(1) == "COM1"

    def test_resolved_sites_use_the_merged_connections(self) -> None:
        fixture = _fixture(
            {
                "connections": _SHARED,
                "sites": [
                    {"connections": {"vout": {"instrument_role": "dmm_left"}}},
                    {"connections": {"vout": {"instrument_role": "dmm_right"}}},
                ],
            }
        )

        sites = resolve_fixture_sites(fixture)

        assert sites[0].instrument_roles == {"psu", "dmm_left"}
        assert sites[1].instrument_roles == {"psu", "dmm_right"}


class TestOneConnectionPerPinAndFunction:
    def test_same_pin_and_function_names_both(self) -> None:
        with pytest.raises(ValidationError, match="`a` and `b` both wire pin `TP_V`") as info:
            _fixture(
                {
                    "connections": {
                        "a": {"uut_pin": "TP_V", "instrument_role": "dmm"},
                        "b": {"uut_pin": "TP_V", "instrument_role": "scope"},
                    }
                }
            )

        assert "add `function:`" in str(info.value)

    def test_same_pin_and_same_function_is_an_error(self) -> None:
        with pytest.raises(ValidationError, match="both wire pin") as info:
            _fixture(
                {
                    "connections": {
                        "a": {"uut_pin": "V", "instrument_role": "dmm", "function": "dc_voltage"},
                        "b": {"uut_pin": "V", "instrument_role": "scope", "function": "dc_voltage"},
                    }
                }
            )

        assert "leave out its `function:`" in str(info.value)

    def test_a_feed_without_function_leaves_the_reading_to_the_meter(self) -> None:
        fixture = _fixture(
            {
                "connections": {
                    "supply": {"uut_pin": "V", "instrument_role": "psu"},
                    "meter": {"uut_pin": "V", "instrument_role": "dmm", "function": "dc_voltage"},
                }
            }
        )

        found = fixture.connection_for_pin("V", MeasurementFunction.DC_VOLTAGE)

        assert found is not None
        assert found.instrument_role == "dmm"

    def test_function_tells_connections_on_one_pin_apart(self) -> None:
        fixture = _fixture(
            {
                "connections": {
                    "dc": {"uut_pin": "V", "instrument_role": "dmm", "function": "dc_voltage"},
                    "ac": {"uut_pin": "V", "instrument_role": "scope", "function": "ac_voltage"},
                }
            }
        )

        assert set(fixture.connections) == {"dc", "ac"}

    def test_a_site_that_duplicates_a_pin_is_an_error(self) -> None:
        with pytest.raises(ValidationError, match="in site 1"):
            _fixture(
                {
                    "connections": _SHARED,
                    "sites": [
                        {},
                        {
                            "connections": {
                                "again": {"uut_pin": "TP_VOUT", "instrument_role": "scope"}
                            }
                        },
                    ],
                }
            )


class TestPicking:
    def _dc_ac(self) -> FixtureDefinition:
        return _fixture(
            {
                "connections": {
                    "dc": {"uut_pin": "V", "instrument_role": "dmm", "function": "dc_voltage"},
                    "ac": {"uut_pin": "V", "instrument_role": "scope", "function": "ac_voltage"},
                }
            }
        )

    def test_exact_function_wins(self) -> None:
        picked = self._dc_ac().connection_for_pin("V", MeasurementFunction.AC_VOLTAGE)

        assert picked is not None and picked.name == "ac"

    def test_no_function_with_two_candidates_names_them(self) -> None:
        with pytest.raises(ConfigError, match="`dc`, `ac`"):
            self._dc_ac().connection_for_pin("V", None)

    def test_two_connections_tying_through_a_net_name_both(self) -> None:
        fixture = _fixture(
            {
                "connections": {
                    "a": {"uut_pin": "P1", "net": "N", "instrument_role": "dmm"},
                    "b": {"uut_pin": "P2", "net": "N", "instrument_role": "scope"},
                }
            }
        )

        with pytest.raises(ConfigError, match="`a`, `b`"):
            fixture.connection_for_pin("P3", None, "N")

    def test_pin_wired_by_nothing_is_none(self) -> None:
        assert self._dc_ac().connection_for_pin("Z", None) is None

    def test_a_none_net_does_not_match_a_connection_without_one(self) -> None:
        fixture = _fixture({"connections": {"a": {"uut_pin": "P1", "instrument_role": "dmm"}}})

        assert fixture.connection_for_pin("P2", None, None) is None


class TestManagerMaps:
    def test_pin_lookup_on_two_connections_is_the_same_error(self) -> None:
        manager = FixtureManager(
            _fixture(
                {
                    "connections": {
                        "dc": {"uut_pin": "V", "instrument_role": "dmm", "function": "dc_voltage"},
                        "ac": {
                            "uut_pin": "V",
                            "instrument_role": "scope",
                            "function": "ac_voltage",
                        },
                    }
                }
            ),
            {},
        )

        with pytest.raises(ConfigError, match="`dc`, `ac`"):
            manager.get_connection_for_pin("V")
        assert manager.list_pins() == ["V"]

    def test_net_lookup_on_two_connections_is_the_same_error(self) -> None:
        manager = FixtureManager(
            _fixture(
                {
                    "connections": {
                        "a": {"uut_pin": "P1", "net": "N", "instrument_role": "dmm"},
                        "b": {"uut_pin": "P2", "net": "N", "instrument_role": "scope"},
                    }
                }
            ),
            {},
        )

        with pytest.raises(ConfigError, match="`a`, `b`"):
            manager.get_connection_for_net("N")

    def test_single_candidate_still_resolves(self) -> None:
        manager = FixtureManager(_fixture({"connections": _SHARED}), {})

        assert manager.get_connection_for_pin("TP_VIN").name == "vin"
