"""Tests for fixture site resolution."""

import pytest

from testerkit.execution.sites import (
    ResolvedSite,
    detect_shared_instruments,
    format_known_sites,
    resolve_fixture_sites,
    resolve_site_token,
    roles_sharing_resources,
)
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import (
    FixtureConnection,
    FixtureConnectionOverride,
    FixtureDefinition,
    FixtureSite,
)


class TestSingleUUTFixture:
    """Single-UUT fixtures (connections, no sites) produce one implicit site at index 0."""

    def test_single_uut_returns_site_at_index_0(self):
        fc = FixtureDefinition(
            id="simple",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm"),
            },
        )
        sites = resolve_fixture_sites(fc)
        assert len(sites) == 1
        assert sites[0].site_index == 0
        assert "vout" in sites[0].connections

    def test_single_uut_instrument_roles(self):
        fc = FixtureDefinition(
            id="simple",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm"),
                "vin": FixtureConnection(name="vin", uut_pin="VIN", instrument_role="psu"),
            },
        )
        sites = resolve_fixture_sites(fc)
        assert sites[0].instrument_roles == {"dmm", "psu"}

    def test_empty_connections_returns_single_site(self):
        fc = FixtureDefinition(id="bare")
        sites = resolve_fixture_sites(fc)
        assert len(sites) == 1
        assert sites[0].connections == {}


class TestMultiSiteFixture:
    """Multi-site fixtures produce one ResolvedSite per site."""

    def test_two_sites(self):
        fc = FixtureDefinition(
            id="dual",
            sites=[
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout",
                            uut_pin="VOUT",
                            instrument_role="dmm",
                            instrument_channel="1",
                        )
                    },
                ),
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout",
                            uut_pin="VOUT",
                            instrument_role="dmm",
                            instrument_channel="2",
                        )
                    },
                ),
            ],
        )
        sites = resolve_fixture_sites(fc)
        assert len(sites) == 2
        assert sites[0].site_index == 0
        assert sites[1].site_index == 1
        assert sites[0].connections["vout"].instrument_channel == "1"
        assert sites[1].connections["vout"].instrument_channel == "2"

    def test_named_sites(self):
        fc = FixtureDefinition(
            id="dual",
            sites=[
                FixtureSite(name="left"),
                FixtureSite(name="right"),
            ],
        )
        sites = resolve_fixture_sites(fc)
        assert sites[0].site_name == "left"
        assert sites[1].site_name == "right"
        assert sites[0].site_index == 0
        assert sites[1].site_index == 1

    def test_site_instrument_roles(self):
        fc = FixtureDefinition(
            id="dual",
            sites=[
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="dmm"
                        ),
                        "vin": FixtureConnection(
                            name="vin", uut_pin="VIN", instrument_role="psu_left"
                        ),
                    },
                ),
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="dmm"
                        ),
                        "vin": FixtureConnection(
                            name="vin", uut_pin="VIN", instrument_role="psu_right"
                        ),
                    },
                ),
            ],
        )
        sites = resolve_fixture_sites(fc)
        assert sites[0].instrument_roles == {"dmm", "psu_left"}
        assert sites[1].instrument_roles == {"dmm", "psu_right"}

    def test_dedicated_instruments_per_site(self):
        fc = FixtureDefinition(
            id="dedicated",
            sites=[
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="dmm_left"
                        )
                    },
                ),
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="dmm_right"
                        )
                    },
                ),
            ],
        )
        sites = resolve_fixture_sites(fc)
        assert sites[0].instrument_roles == {"dmm_left"}
        assert sites[1].instrument_roles == {"dmm_right"}


class TestFixtureConfigValidation:
    """FixtureDefinition rejects invalid combinations."""

    def test_connections_and_sites_load_together(self):
        fc = FixtureDefinition(
            id="both",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm")
            },
            sites=[
                FixtureSite(connections={"vout": FixtureConnectionOverride(instrument_channel="2")})
            ],
        )
        assert fc.site_connections(0)["vout"].instrument_channel == "2"

    def test_site_count_single(self):
        fc = FixtureDefinition(
            id="simple",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm")
            },
        )
        assert fc.site_count == 1
        assert not fc.is_multi_site

    def test_site_count_multi(self):
        fc = FixtureDefinition(
            id="dual",
            sites=[
                FixtureSite(),
                FixtureSite(),
            ],
        )
        assert fc.site_count == 2
        assert fc.is_multi_site

    def test_single_site_not_multi(self):
        fc = FixtureDefinition(
            id="one_site",
            sites=[FixtureSite()],
        )
        assert fc.site_count == 1
        assert not fc.is_multi_site

    def test_duplicate_site_names_raise(self):
        with pytest.raises(ValueError, match="duplicate site name"):
            FixtureDefinition(
                id="dupe",
                sites=[
                    FixtureSite(name="left"),
                    FixtureSite(name="left"),
                ],
            )

    def test_a_bare_dash_says_what_to_write(self):
        said = r"sites\[1\]: the entry is empty\n  Fix: write `- \{\}`"
        with pytest.raises(ValueError, match=said):
            FixtureDefinition.model_validate({"id": "bare", "sites": [{}, None]})

    def test_distinct_site_names_ok(self):
        fc = FixtureDefinition(
            id="ok",
            sites=[FixtureSite(name="left"), FixtureSite(name="right")],
        )
        assert [s.name for s in fc.sites] == ["left", "right"]

    def test_unnamed_sites_do_not_collide(self):
        # None names must not be treated as a "duplicate" pair.
        fc = FixtureDefinition(id="ok", sites=[FixtureSite(), FixtureSite()])
        assert fc.site_count == 2


class TestInstrumentValidation:
    """Site resolution validates instrument references against station."""

    def test_valid_instruments_pass(self):
        fc = FixtureDefinition(
            id="valid",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm")
            },
        )
        # Should not raise
        resolve_fixture_sites(fc, station_instruments={"dmm", "psu"})

    def test_missing_instrument_raises(self):
        fc = FixtureDefinition(
            id="bad_ref",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="scope")
            },
        )
        with pytest.raises(ValueError, match="not in station config.*scope"):
            resolve_fixture_sites(fc, station_instruments={"dmm", "psu"})

    def test_multi_site_missing_instrument_raises(self):
        fc = FixtureDefinition(
            id="bad_multi",
            sites=[
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="dmm"
                        )
                    },
                ),
                FixtureSite(
                    connections={
                        "vout": FixtureConnection(
                            name="vout", uut_pin="VOUT", instrument_role="missing_dmm"
                        )
                    },
                ),
            ],
        )
        with pytest.raises(ValueError, match="site 1.*missing_dmm"):
            resolve_fixture_sites(fc, station_instruments={"dmm"})

    def test_no_station_instruments_skips_validation(self):
        fc = FixtureDefinition(
            id="any",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="anything")
            },
        )
        # Should not raise when station_instruments is None
        resolve_fixture_sites(fc, station_instruments=None)


class TestResolvedSiteModel:
    """ResolvedSite is a proper Pydantic model."""

    def test_resolved_site_fields(self):
        site = ResolvedSite(
            site_index=0,
            site_name="left",
            connections={
                "vout": FixtureConnection(name="vout", uut_pin="VOUT", instrument_role="dmm")
            },
            instrument_roles={"dmm"},
        )
        assert site.site_index == 0
        assert site.site_name == "left"
        assert "vout" in site.connections
        assert "dmm" in site.instrument_roles

    def test_uut_resource_name_defaults_none(self):
        site = ResolvedSite(site_index=0)
        assert site.uut_resource_name is None


class TestDetectSharedInstruments:
    """detect_shared_instruments identifies roles used by 2+ sites."""

    def test_no_shared_when_dedicated(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm_left", "psu_left"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm_right", "psu_right"}),
        ]
        assert detect_shared_instruments(sites) == set()

    def test_shared_dmm(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm", "psu_left"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm", "psu_right"}),
        ]
        assert detect_shared_instruments(sites) == {"dmm"}

    def test_multiple_shared(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm", "matrix"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm", "matrix"}),
        ]
        assert detect_shared_instruments(sites) == {"dmm", "matrix"}

    def test_empty_sites(self):
        assert detect_shared_instruments([]) == set()

    def test_single_site(self):
        sites = [ResolvedSite(site_index=0, instrument_roles={"dmm"})]
        assert detect_shared_instruments(sites) == set()

    def test_three_sites_sharing(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm"}),
            ResolvedSite(site_index=2, instrument_roles={"dmm"}),
        ]
        assert detect_shared_instruments(sites) == {"dmm"}


class TestRolesSharingResources:
    """Sites share an instrument when their roles name one resource, whatever the roles are."""

    @staticmethod
    def _station(**resources: str) -> dict[str, StationInstrumentConfig]:
        return {
            role: StationInstrumentConfig(type="dmm", driver="x.Y", resource_name=resource)
            for role, resource in resources.items()
        }

    def test_two_names_for_one_resource_are_shared(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm_l"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm_r"}),
        ]
        station = self._station(dmm_l="GPIB::1", dmm_r="GPIB::1")
        assert detect_shared_instruments(sites) == set()
        assert roles_sharing_resources(sites, station) == {"dmm_l", "dmm_r"}

    def test_different_resources_are_not_shared(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm_l"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm_r"}),
        ]
        assert roles_sharing_resources(sites, self._station(dmm_l="A", dmm_r="B")) == set()

    def test_two_roles_of_one_resource_in_one_site_are_not_shared(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"mux_a", "mux_b"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm"}),
        ]
        station = self._station(mux_a="M1", mux_b="M1", dmm="D1")
        assert roles_sharing_resources(sites, station) == set()

    def test_a_role_without_a_resource_is_never_shared(self):
        sites = [
            ResolvedSite(site_index=0, instrument_roles={"dmm"}),
            ResolvedSite(site_index=1, instrument_roles={"dmm"}),
        ]
        station = {"dmm": StationInstrumentConfig(type="dmm", driver="x.Y", mock=True)}
        assert roles_sharing_resources(sites, station) == set()


class TestFormatKnownSites:
    """format_known_sites brackets bare indices, names named sites."""

    def test_all_named(self):
        sites = [
            ResolvedSite(site_index=0, site_name="left"),
            ResolvedSite(site_index=1, site_name="right"),
        ]
        assert format_known_sites(sites) == "left, right"

    def test_all_bare(self):
        sites = [ResolvedSite(site_index=0), ResolvedSite(site_index=1)]
        assert format_known_sites(sites) == "[0], [1]"

    def test_mixed(self):
        sites = [ResolvedSite(site_index=0, site_name="left"), ResolvedSite(site_index=1)]
        assert format_known_sites(sites) == "left, [1]"

    def test_empty(self):
        assert format_known_sites([]) == "(no fixture sites loaded)"


class TestResolveSiteToken:
    """resolve_site_token — the shared int-parse-first resolver.

    Unifies what used to be duplicated (with diverging error text)
    between ``uut_provider.parse_serials`` and
    ``hooks._resolve_and_install_site``.
    """

    def test_index_token_resolves(self):
        sites = [ResolvedSite(site_index=0), ResolvedSite(site_index=1)]
        assert resolve_site_token("1", sites) == 1

    def test_name_token_resolves(self):
        sites = [
            ResolvedSite(site_index=0, site_name="left"),
            ResolvedSite(site_index=1, site_name="right"),
        ]
        assert resolve_site_token("right", sites) == 1

    def test_unknown_index_against_known_sites_raises(self):
        sites = [ResolvedSite(site_index=0), ResolvedSite(site_index=1)]
        with pytest.raises(ValueError, match=r"not in fixture's site list"):
            resolve_site_token("5", sites)

    def test_unknown_name_raises(self):
        sites = [ResolvedSite(site_index=0, site_name="left")]
        with pytest.raises(ValueError, match=r"not in fixture's site list"):
            resolve_site_token("bogus", sites)

    def test_index_token_permissive_when_no_sites_loaded(self):
        # Bringup / single-site: no multi-site fixture, any numeric
        # --site value is accepted (matches pre-existing behavior).
        assert resolve_site_token("7", []) == 7

    def test_name_token_always_requires_match_even_with_no_sites(self):
        with pytest.raises(
            ValueError,
            match=r"not in fixture's site list \(known: \(no fixture sites loaded\)\)",
        ):
            resolve_site_token("left", [])
