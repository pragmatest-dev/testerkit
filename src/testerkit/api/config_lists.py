"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from testerkit.api.responses import (
    AssetsResponse,
    FixturesListResponse,
    FixtureSummary,
    InstrumentsListResponse,
    InstrumentSummary,
    PartsListResponse,
    ProfilesListResponse,
    SequencesListResponse,
    SequenceSummary,
    StationsListResponse,
)
from testerkit.config_errors import ConfigError
from testerkit.matching.service import summarize_part
from testerkit.models.asset import Asset, kind_of_asset
from testerkit.models.project import ProfileEntry
from testerkit.models.sequence import SequenceConfig
from testerkit.store import (
    scan_assets,
    scan_catalog_entries,
    scan_fixtures,
    scan_parts,
    scan_profiles,
    scan_sequences,
    scan_stations,
)


def sequence_interface(sequence: SequenceConfig) -> str:
    """The sequence's id with its params and defaults, e.g. ``buck(temp=25, vin=5.0)``."""
    params = ", ".join(f"{name}={value}" for name, value in sequence.params.items())
    return f"{sequence.id}({params})"


def list_sequences_response(project_root: Path | None = None) -> SequencesListResponse:
    """Every sequence file: the sequences that loaded and the files that did not."""
    scan = scan_sequences(project_root=project_root)
    return SequencesListResponse(
        sequences=[
            SequenceSummary(id=s.id, interface=sequence_interface(s))
            for s in sorted(scan.items, key=lambda s: s.id)
        ],
        problems=scan.problems,
    )


def list_parts_response(project_root: Path | None = None) -> PartsListResponse:
    """Every part file: the parts that loaded and the files that did not."""
    scan = scan_parts(project_root=project_root)
    return PartsListResponse(parts=[summarize_part(p) for p in scan.items], problems=scan.problems)


def list_stations_response(project_root: Path | None = None) -> StationsListResponse:
    """Every station file: the stations that loaded and the files that did not."""
    scan = scan_stations(project_root=project_root)
    return StationsListResponse(
        stations=[{"id": s.id, **s.model_dump()} for s in scan.items], problems=scan.problems
    )


def list_fixtures_response(project_root: Path | None = None) -> FixturesListResponse:
    """Every fixture file: the fixtures that loaded and the files that did not."""
    scan = scan_fixtures(project_root=project_root)
    return FixturesListResponse(
        fixtures=[
            FixtureSummary(
                id=f.id, name=f.name or f.id, parts=f.parts, connection_count=len(f.connections)
            )
            for f in scan.items
        ],
        problems=scan.problems,
    )


def list_instruments_response(project_root: Path | None = None) -> InstrumentsListResponse:
    """Every instrument definition in the project, plus the files that did not load."""
    scan = scan_catalog_entries(project_root=project_root)
    return InstrumentsListResponse(
        instruments=[InstrumentSummary(id=e.id, type=e.type, name=e.name) for e in scan.items],
        problems=scan.problems,
    )


def list_profiles_response(project_root: Path | None = None) -> ProfilesListResponse:
    """Every profile: the profiles that loaded and the ones that did not."""
    scan = scan_profiles(project_root=project_root)
    return ProfilesListResponse(profiles=scan.items, problems=scan.problems)


def get_profile_entry(profile_id: str, project_root: Path | None = None) -> ProfileEntry | None:
    """One profile by id, ``None`` when there is none; a profile that did not load raises."""
    scan = scan_profiles(project_root=project_root)
    for entry in scan.items:
        if entry.id == profile_id:
            return entry
    for problem in scan.problems:
        if problem.id == profile_id:
            raise ConfigError(
                problem=problem.problem,
                file=Path(problem.file),
                line=problem.line,
                field=problem.field,
                fix=problem.fix,
            )
    return None


def asset_payload(asset: Asset) -> dict[str, Any]:
    """An asset as HTTP and MCP return it: its fields plus ``id`` and ``kind``."""
    return {
        "id": asset.id,
        "kind": kind_of_asset(asset),
        **asset.model_dump(mode="json", exclude_none=True),
    }


def list_assets_response(project_root: Path | None = None) -> AssetsResponse:
    """Every asset file: the assets that loaded and the files that did not."""
    scan = scan_assets(project_root=project_root)
    return AssetsResponse(assets=[asset_payload(a) for a in scan.items], problems=scan.problems)
