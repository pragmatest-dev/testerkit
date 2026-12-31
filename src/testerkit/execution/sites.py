"""Fixture site resolution for multi-UUT testing.

Resolves fixture sites against a station config to validate that all
referenced instrument roles exist. Single-UUT fixtures (using
``connections`` instead of ``sites``) are normalized to a single
implicit site at index 0.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from pydantic import BaseModel, Field

from testerkit.config_errors import ConfigError
from testerkit.models.station import StationInstrumentConfig
from testerkit.models.test_config import FixtureConnection, FixtureDefinition


class ResolvedSite(BaseModel):
    """A fixture site with validated instrument references.

    Attributes:
        site_index: 0-based position of this site in the fixture's sites list.
        site_name: Optional human label (e.g. "left"), frozen at run time.
        connections: FixtureConnection mappings for this site's UUT.
        instrument_roles: Set of station instrument roles this site needs.
        uut_resource_name: Per-site UUT connection string (e.g., COM3, /dev/ttyUSB0).
    """

    site_index: int
    site_name: str | None = None
    connections: dict[str, FixtureConnection] = Field(default_factory=dict)
    instrument_roles: set[str] = Field(default_factory=set)
    uut_resource_name: str | None = None


def resolve_fixture_sites(
    fixture_config: FixtureDefinition,
    station_instruments: set[str] | None = None,
) -> list[ResolvedSite]:
    """Resolve fixture sites and validate instrument references.

    For single-UUT fixtures (``connections``), returns one site at index 0.
    For multi-UUT fixtures (``sites``), returns one site per entry.

    Args:
        fixture_config: Fixture configuration with connections or sites.
        station_instruments: Set of instrument role names from station config.
            If provided, validates that all fixture connection instrument
            references exist in the station.

    Returns:
        List of ResolvedSite ordered by site_index.

    Raises:
        ValueError: If a fixture connection references an instrument
            role not present in the station config.
    """
    if fixture_config.sites:
        sites = [
            _build_resolved_site(
                site_index,
                site.name,
                fixture_config.site_connections(site_index),
                uut_resource_name=fixture_config.site_uut_resource_name(site_index),
            )
            for site_index, site in enumerate(fixture_config.sites)
        ]
    else:
        sites = [
            _build_resolved_site(
                0,
                None,
                fixture_config.connections,
                uut_resource_name=fixture_config.uut_resource_name,
            )
        ]

    if station_instruments is not None:
        _validate_instrument_refs(sites, station_instruments, fixture_config.id)

    return sites


def _build_resolved_site(
    site_index: int,
    site_name: str | None,
    connections: dict[str, FixtureConnection],
    *,
    uut_resource_name: str | None = None,
) -> ResolvedSite:
    """Build a ResolvedSite from fixture connections."""
    roles = {conn.instrument_role for conn in connections.values()}
    for conn in connections.values():
        if conn.route is not None:
            roles.add(conn.route.switch_role)
    return ResolvedSite(
        site_index=site_index,
        site_name=site_name,
        connections=connections,
        instrument_roles=roles,
        uut_resource_name=uut_resource_name,
    )


def site_label(name: str | None, index: int | None) -> str:
    """How a site is named wherever it must match: its fixture name, else its index.

    The one rule for a run's site (the live page) and a stream's site (channel identity):
    renaming a site starts a new stream, since the label is part of the stream's identity.
    """
    return name or str(index or 0)


def format_known_sites(sites: list[ResolvedSite]) -> str:
    """Format a fixture's site list for "known sites" error messages.

    Bare (unnamed) sites render as a bracketed index (``[1]``); named
    sites render by name. Shared by every caller that needs to tell an
    operator which ``--site`` / ``--uut-serial-numbers`` tokens are valid. An
    empty ``sites`` list (no fixture loaded, or a name token resolved
    against zero sites) renders a dedicated message instead of an empty
    string, so callers don't produce a confusing "(known: )." tail.
    """
    if not sites:
        return "(no fixture sites loaded)"
    return ", ".join(s.site_name or f"[{s.site_index}]" for s in sites)


def resolve_site_token(token: str, sites: list[ResolvedSite]) -> int:
    """Resolve a ``--site`` / ``--uut-serial-numbers`` key token to a concrete site_index.

    ``token`` is tried as a decimal ``site_index`` first; if that
    fails, it's matched against ``sites`` by name. The single resolver
    behind both the CLI ``--site`` flag (``hooks._resolve_and_install_site``)
    and ``--uut-serial-numbers`` keyed parsing (``CLIUUTProvider.parse_serials``).

    Integer tokens are validated against ``sites`` only when ``sites``
    is non-empty — bringup / single-site runs (no multi-site fixture
    loaded) accept any numeric ``--site`` value permissively, matching
    the pre-existing single-process behavior. Name tokens always
    require a match; an empty ``sites`` list means "no such name."

    Raises:
        ValueError: ``token`` doesn't resolve to a known site.
    """
    try:
        site_index = int(token)
    except ValueError:
        matched = [s for s in sites if s.site_name == token]
        if not matched:
            raise ValueError(
                f"{token!r} not in fixture's site list (known: {format_known_sites(sites)})."
            ) from None
        return matched[0].site_index

    if sites and site_index not in {s.site_index for s in sites}:
        raise ValueError(
            f"{token!r} not in fixture's site list (known: {format_known_sites(sites)})."
        )
    return site_index


def detect_shared_instruments(sites: list[ResolvedSite]) -> set[str]:
    """Detect instrument roles shared by multiple sites.

    An instrument role is "shared" when two or more sites reference it.

    Args:
        sites: Resolved fixture sites.

    Returns:
        Set of instrument role names that appear in 2+ sites.
    """
    counts: Counter[str] = Counter()
    for site in sites:
        counts.update(site.instrument_roles)
    return {role for role, count in counts.items() if count >= 2}


def roles_to_serve(
    shared: set[str], station_instruments: Mapping[str, StationInstrumentConfig]
) -> set[str]:
    """*shared* plus every station role at the address of one of them: an address is reached
    through the instrument server by all its roles or by none."""
    served = {
        config.resource_name
        for role in shared
        if (config := station_instruments.get(role)) and config.resource_name and not config.mock
    }
    return shared | {
        role
        for role, config in station_instruments.items()
        if config.resource_name in served and not config.mock
    }


def roles_sharing_resources(
    sites: list[ResolvedSite], station_instruments: Mapping[str, StationInstrumentConfig]
) -> set[str]:
    """Roles whose instrument more than one site reaches, under any role names.

    Two sites share an instrument when their roles name the same ``resource_name``, even if the
    roles are called differently; a role no other site uses by that name is still included.
    This is wider than :func:`detect_shared_instruments`, which is by role name and decides
    which instruments are served.
    """
    users: dict[str, dict[str, set[int]]] = {}
    for site in sites:
        for role in site.instrument_roles:
            config = station_instruments.get(role)
            if config is not None and config.resource_name:
                users.setdefault(config.resource_name, {}).setdefault(role, set()).add(
                    site.site_index
                )
    shared: set[str] = set()
    for roles in users.values():
        if len(set().union(*roles.values())) >= 2:
            shared |= set(roles)
    return shared


def _validate_instrument_refs(
    sites: list[ResolvedSite],
    station_instruments: set[str],
    fixture_id: str,
) -> None:
    """Validate that every fixture connection's roles exist on the station."""
    for site in sites:
        for key, connection in site.connections.items():
            wanted = [connection.instrument_role]
            if connection.route is not None:
                wanted.append(connection.route.switch_role)
            for role in wanted:
                if role not in station_instruments:
                    raise ConfigError(
                        field=f"fixture {fixture_id!r} site {site.site_index} connection {key!r}",
                        problem=(
                            f"instrument role not in station config: {role} "
                            f"(the station's roles: {', '.join(sorted(station_instruments))})"
                        ),
                        fix="use one of the station's roles, or add the role to the station",
                    )
