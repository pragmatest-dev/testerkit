"""Runner-neutral run-metadata assembly.

:class:`RunScope` takes a fat kwargs dict — UUT serial, station
identity, part identity, fixture id, environment capture, project
name, profile name + facets, session inputs, instrument records, etc.
The dict is the same regardless of which runner is driving; only the
*sources* differ (pytest reads CLI options + session fixtures, OpenHTF
reads its config object, etc.).

This module owns the assembly: :func:`build_run_metadata` takes
already-resolved inputs and returns the kwargs dict ready to hand to
:class:`RunScope`. Each runner's plugin gathers the inputs in its
own way and calls in.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from testerkit.environment import capture_environment
from testerkit.execution._git import get_project_name
from testerkit.execution.value_sources import SourceWord


def build_run_metadata(
    *,
    uut_serial: str | None,
    uut_reported: bool = False,
    uut_serial_entered: bool = False,
    value_sources: Mapping[str, SourceWord] | None = None,
    uut_part_number: str | None = None,
    uut_revision: str | None = None,
    uut_lot_number: str | None = None,
    station_definition: str | None = None,
    station_config: Any | None = None,
    fixture_config: Any | None = None,
    part: Any | None = None,
    operator_id: str | None = None,
    project_dir: Path,
    data_dir: str | None = None,
    test_phase: str | None = None,
    run_rehearsal: bool | None = None,
    sequence_id: str | None = None,
    profile_name: str | None = None,
    session_inputs: dict[str, str] | None = None,
    instrument_records: dict[str, Any] | None = None,
    station_serial: str | None = None,
    fixture_serial: str | None = None,
) -> dict[str, Any]:
    """Build the kwargs dict :class:`RunScope` expects.

    Resolves derived fields (part info from the active ``part``,
    station fields from ``station_config``, environment capture, git
    project name) so the runner's plugin doesn't have to. ``uut_part_number``
    and ``uut_revision`` fall back to the active part when not
    supplied explicitly. *value_sources* names the values an agent's launch sent, by name.
    """
    # Part identity from the active Part
    part_definition = part_name = part_revision = None
    if part is not None:
        part_definition = part.id
        part_name = part.name
        part_revision = part.revision

    # Fixture id
    fixture_definition = fixture_manufacturer = fixture_model = None
    if fixture_config is not None:
        fixture_definition = getattr(fixture_config, "id", None) or getattr(
            fixture_config, "name", None
        )
        fixture_manufacturer = getattr(fixture_config, "manufacturer", None)
        fixture_model = getattr(fixture_config, "model", None)

    # Station info
    station_name = station_location = station_timezone = None
    station_manufacturer = station_model = None
    if station_config is not None:
        station_manufacturer = station_config.manufacturer
        station_model = station_config.model
        station_timezone = station_config.timezone
        station_name = station_config.name
        station_location = station_config.location

    # The part number is recorded in the part file's spelling. ``entered``: the flag gave
    # the part number; ``config``: it was copied from the only part file.
    uut_identity_source = None
    if part is not None:
        uut_identity_source = "entered" if uut_part_number is not None else "config"
        uut_part_number = part.part_number
        if uut_revision is None:
            uut_revision = part.revision
    elif uut_part_number is not None:
        uut_identity_source = "entered"
    # An entered serial counts as entered even when the part number was copied from the part
    # file; anything the unit's own driver reported makes the identity ``reported`` unless the
    # serial (the traceability key) was typed: then it is ``entered``.
    # A serial or part number that an agent's launch sent is the agent's, not ``entered``.
    sent = value_sources or {}
    if uut_serial_entered:
        uut_identity_source = (
            sent.get("uut_serial_number") or sent.get("uut_serial_numbers") or "entered"
        )
    elif uut_reported:
        uut_identity_source = "reported"
    elif uut_identity_source == "entered":
        uut_identity_source = sent.get("uut_part_number", "entered")

    return {
        # A serial nobody gave stays empty; it is never filled with a made-up one.
        "uut_serial": uut_serial or "",
        "uut_part_number": uut_part_number,
        "uut_revision": uut_revision,
        "uut_lot_number": uut_lot_number,
        "uut_identity_source": uut_identity_source,
        "station_definition": station_definition,
        "station_name": station_name,
        "station_location": station_location,
        "station_serial_number": station_serial,
        "station_manufacturer": station_manufacturer,
        "station_model": station_model,
        "station_timezone": station_timezone,
        "operator_id": operator_id,
        "part_definition": part_definition,
        "part_name": part_name,
        "part_revision": part_revision,
        "fixture_definition": fixture_definition,
        "fixture_serial_number": fixture_serial,
        "fixture_manufacturer": fixture_manufacturer,
        "fixture_model": fixture_model,
        "project_name": get_project_name(project_dir),
        "project_dir": project_dir,
        "data_dir": data_dir,
        "test_phase": test_phase,
        "run_rehearsal": run_rehearsal,
        "sequence_id": sequence_id,
        "profile": profile_name,
        "session_inputs": dict(session_inputs or {}),
        "instruments": instrument_records,
        "environment": capture_environment(),
    }
