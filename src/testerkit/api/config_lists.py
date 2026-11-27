"""Config list responses shared by the HTTP routes and the MCP list tool (Y144).

Each function scans every definition file of one kind and returns the entries that
loaded plus a ``problems`` entry for each file that did not.
"""

from __future__ import annotations

from pathlib import Path

from testerkit.api.responses import (
    InstrumentAssetsResponse,
    PartsListResponse,
    SequencesListResponse,
    SequenceSummary,
    StationsListResponse,
)
from testerkit.matching.service import summarize_part
from testerkit.models.sequence import SequenceConfig
from testerkit.store import scan_instrument_assets, scan_parts, scan_sequences, scan_stations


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


def list_instrument_assets_response(project_root: Path | None = None) -> InstrumentAssetsResponse:
    """Every instrument asset file: the assets that loaded and the files that did not."""
    scan = scan_instrument_assets(project_root=project_root)
    return InstrumentAssetsResponse(
        assets=[a.model_dump() for a in scan.items], problems=scan.problems
    )
