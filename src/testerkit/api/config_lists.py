"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path

from testerkit.api.responses import (
    InstrumentAssetsResponse,
    PartsListResponse,
    StationsListResponse,
)
from testerkit.matching.service import summarize_part
from testerkit.store import scan_instrument_assets, scan_parts, scan_stations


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


def list_instrument_assets_response(project_root: Path | None = None) -> InstrumentAssetsResponse:
    """Every instrument asset file: the assets that loaded and the files that did not."""
    scan = scan_instrument_assets(project_root=project_root)
    return InstrumentAssetsResponse(
        assets=[a.model_dump() for a in scan.items], problems=scan.problems
    )
