"""Data services for UI - business logic wrappers over testerkit.store.

NO direct YAML parsing or Path I/O here — all persistence goes through testerkit.store.
"""

import json
import logging
import os
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import yaml
from pydantic import BaseModel, Field

from testerkit.analysis.runs_query import RefusedRun, RefusedRunFiles, RunRow, RunsQuery
from testerkit.analysis.steps_query import StepRow, StepsQuery
from testerkit.api.runner import served_project_root
from testerkit.config_errors import ConfigError
from testerkit.copies import StationChoiceRule, choose_station
from testerkit.data._sql_helpers import sql_escape
from testerkit.data.backends.parquet import ParquetBackend, link_notice
from testerkit.data.channels.client import channel_query_client
from testerkit.data.channels.models import (
    ChannelDescriptor,
    ChannelQueryResult,
    ChannelWithRecent,
    SessionStream,
    WiringFilter,
)
from testerkit.data.data_dir import channels_folder, files_folder, resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.files._backend import files_place
from testerkit.data.files.catalog_manager import list_with_streams
from testerkit.data.files.models import FileStream, ListingQuery
from testerkit.data.measurement_text import last_attempts, step_status
from testerkit.data.models import RunSummary, station_label
from testerkit.data.ref import LinkNotice
from testerkit.data.refused_runs import TryAddingAgainResult, try_adding_refused_runs_again
from testerkit.execution.phase_policy import policy_in_force
from testerkit.execution.profiles import (
    RUN_COLUMN_OPTIONS,
    load_project_defaults,
    mock_instruments_default,
    required_input_key_to_cli_flag,
    required_input_key_to_env_var,
    resolve_default_profile,
    resolve_required_inputs,
)
from testerkit.execution.sites import site_label
from testerkit.execution.test_source import read_source
from testerkit.instruments.loader import resolve_station_instruments
from testerkit.matching import service as matching_service
from testerkit.matching.service import MatchBuckets
from testerkit.models.asset import Asset, InstrumentAsset, asset_definition, kind_of_asset
from testerkit.models.config_problem import ConfigProblem, DefinitionScan
from testerkit.models.part import PartDefinition
from testerkit.models.project import DEVELOPMENT, ProfileEntry, ProjectConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureConnection, FixtureDefinition, PromptConfig
from testerkit.prompts import PromptUnavailableError
from testerkit.store import (
    asset_file_stem,
    check_fixture_fit,
    declared_bases,
    definition_files,
    find_definition_file,
    fixture_fits_station,
    fixture_parts_to_check,
    get_part_paths,
    get_station_paths,
    instrument_definition_chain,
    kind_yaml_files,
    list_catalog_entries,
    list_parts,
    list_sequences,
    load_project_config,
    load_project_file,
    load_station,
    part_base_chain,
    scan_assets,
    scan_catalog_entries,
    scan_fixtures,
    scan_stations,
    station_base_chain,
    station_templates,
)
from testerkit.store import (
    get_asset as store_get_asset,
)
from testerkit.store import (
    get_catalog_entry as store_get_catalog_entry,
)
from testerkit.store import (
    get_fixture as store_get_fixture,
)
from testerkit.store import (
    get_part as store_get_part,
)
from testerkit.store import (
    get_station as store_get_station,
)
from testerkit.store import (
    list_assets as store_list_assets,
)
from testerkit.store import (
    list_fixtures as store_list_fixtures,
)
from testerkit.store import (
    list_stations as store_list_stations,
)
from testerkit.store import (
    resolve_catalog_ref as store_resolve_catalog_ref,
)

logger = logging.getLogger(__name__)

# -----------------------------------------------------------------------------
# Part Services
# -----------------------------------------------------------------------------


def discover_parts(scan: DefinitionScan[PartDefinition] | None = None) -> list[dict]:
    """The parts as display dicts.

    A browsing view passes the page's *scan* of the part files. Without one the parts
    come from the strict list: a part file that fails to load, or one id in two files,
    raises ``ConfigError``.
    """
    parts = scan.items if scan is not None else list_parts()
    return [
        {
            "id": p.id,
            "part_number": p.part_number,
            "name": p.name,
            "description": p.description or "",
            "revision": p.revision or "",
            "pins": [
                {
                    "name": key,
                    "designator": pin.designator,
                    "type": pin.type.value,
                    "net": pin.net or "",
                    "description": pin.description or "",
                }
                for key, pin in p.pins.items()
            ],
            "characteristics": {
                name: char.model_dump(mode="json", exclude={"resolved_pins"})
                for name, char in p.characteristics.items()
            },
        }
        for p in parts
    ]


class PartRow(BaseModel):
    """One row in the merged parts list (YAML-configured + parquet-observed).

    Mirrors :class:`StationRow`'s shape (provenance values + run counts)
    so the entity-observed-view pages stay structurally identical.
    """

    model_config = {"extra": "forbid"}

    id: str
    name: str = ""
    revision: str = ""
    characteristics: int = 0
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None
    provenance: Literal["configured", "observed_only"]


def parts_with_provenance(scan: DefinitionScan[PartDefinition]) -> list[PartRow]:
    """Union of YAML-configured parts and parts observed in runs.

    Observation keys on ``uut_part_number`` — the hardware part number
    every run carries regardless of runner — not the config-slug
    ``part_id``. Configured parts join to observed runs by their declared
    ``part_number``; a ``uut_part_number`` seen in run history that no
    configured part declares becomes an ``observed_only`` row, identified
    by that part number (all the global store knows about it).

    See ``docs/_internal/explorations/best-available-identity.md`` (Phase 0).

    *scan* is the page's ``scan_parts``: a file that did not load is a row of its own.
    """
    configured = discover_parts(scan)
    usage = usage_stats_by("uut_part_number")

    rows: list[PartRow] = []
    claimed: set[str] = set()
    for part in configured:
        part_number = part.get("part_number") or ""
        stats = usage.get(part_number, {}) if part_number else {}
        if part_number:
            claimed.add(part_number)
        rows.append(
            PartRow(
                id=part["id"],
                name=part.get("name", "") or "",
                revision=part.get("revision", "") or "",
                characteristics=len(part.get("characteristics", {}) or {}),
                runs=stats.get("runs", 0),
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="configured",
            )
        )

    for part_number, stats in usage.items():
        if part_number in claimed:
            continue
        rows.append(
            PartRow(
                id=part_number,
                runs=stats.get("runs", 0),
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="observed_only",
            )
        )

    return rows


def load_part_model(part_id: str):
    """Load a Part model by ID."""
    return store_get_part(part_id)


def get_required_capabilities(part) -> list[dict]:
    """Get required instrument capabilities for a part."""
    if not part:
        return []

    capabilities = []
    for char_name, char in part.characteristics.items():
        capabilities.append(
            {
                "characteristic": char_name,
                "direction": char.direction.value,
                "function": char.function.value,
                "signals": ", ".join(char.signals.keys()) if char.signals else "",
            }
        )
    return capabilities


def get_compatible_stations_for_part(
    part_id: str, stations: list[StationDefinition] | None = None
) -> list[dict]:
    """Get stations that have instruments satisfying part requirements.

    A page passes the *stations* that loaded; without them a broken station file raises.
    """
    part = store_get_part(part_id)
    if not part:
        return []

    matches = matching_service.find_compatible_stations(part, stations)
    return [
        {
            "id": m.station_id,
            "name": m.station_name,
            "location": m.station_name,
            "notes": m.match_result.notes,
            "problems": m.match_result.problems,
            "unchecked": m.match_result.unchecked,
        }
        for m in matches
        if m.compatible
    ]


def get_partial_stations_for_part(part_id: str) -> list[dict]:
    """Get stations with partial capability coverage for a part."""
    part = store_get_part(part_id)
    if not part:
        return []

    partial_matches = matching_service.find_partial_stations(part)
    return [
        {
            "id": m.station_id,
            "name": m.station_name,
            "location": m.location,
            "coverage": m.coverage_pct,
            "missing": m.missing,
        }
        for m in partial_matches
    ]


def get_all_station_matches_for_part(part_id: str) -> MatchBuckets:
    """Get all stations categorized by compatibility level."""
    part = store_get_part(part_id)
    if not part:
        return MatchBuckets(compatible=[], partial=[], incompatible=[])

    return matching_service.find_all_station_matches(part)


# -----------------------------------------------------------------------------
# Station Services
# -----------------------------------------------------------------------------


def discover_stations():
    """Discover station configurations from YAML files."""
    return store_list_stations()


def discover_launchable_stations(
    scan: DefinitionScan[StationDefinition],
) -> list[StationDefinition]:
    """The stations a run can name: every station file that loaded, except a template (Y167).

    Other files that do not load are passed over, so a page can open beside them.
    """
    loaded = {station.id for station in scan.items}
    files = [path for kind_dir in get_station_paths() for path in kind_yaml_files(kind_dir)]
    templates = station_templates(
        [f for f in files if f.stem in loaded],
        assets=scan_assets(skip_broken_definitions=True).items,
        also_built_on={base for f in files if f.stem not in loaded for base in declared_bases(f)},
    )
    names = {path.stem for path in templates}
    return [station for station in scan.items if station.id not in names]


def asset_definition_problems(assets: Sequence[Asset]) -> dict[str, list[ConfigProblem]]:
    """By kind, the problems of the definitions *assets* name that did not load."""
    named: dict[str, set[str]] = {"station": set(), "fixture": set(), "instrument": set()}
    for asset in assets:
        named[kind_of_asset(asset)].add(asset_definition(asset))
    scans = {
        "station": scan_stations,
        "fixture": scan_fixtures,
        "instrument": scan_catalog_entries,
    }
    return {
        kind: [p for p in scans[kind]().problems if p.id in ids] if ids else []
        for kind, ids in named.items()
    }


def definition_file(folder: str, definition_id: str) -> str | None:
    """The project's ``<folder>/**/<id>.yaml``, relative to the project, for a page to name."""
    root = served_project_root()
    path = find_definition_file(root / folder, definition_id)
    return str(path.relative_to(root)) if path else None


_STATION_CHOICE_WHY: dict[StationChoiceRule, str] = {
    "hostname": "matches this computer",
    "default_station": "default_station",
    "only_station": "only station",
}


def launch_station_choice() -> tuple[str, str] | None:
    """The station a run would choose here and why, as ``(station id, why)`` (Y96).

    ``None`` when the run could not choose one: no station, or several with nothing
    selecting one.
    """
    root = served_project_root()

    def resolve(value: str) -> Path | None:
        for folder in get_station_paths(root):
            hit = find_definition_file(folder, value)
            if hit is not None:
                return hit
        return None

    files = definition_files(root / "stations", project_root=root)
    try:
        choice = choose_station(files, resolve)
        if choice is None:
            return None
        station_id = load_station(choice.path).id
    except (OSError, ValueError, yaml.YAMLError):  # ConfigError is a ValueError
        return None
    why = _STATION_CHOICE_WHY.get(choice.rule)
    return (station_id, why) if why else None


def launch_profile_choice() -> tuple[str, str] | None:
    """The profile a run would use here when the form names none, and why, as ``(name, why)``:
    ``TESTERKIT_TEST_PROFILE`` of the server, else ``default_profile``. ``None`` when none applies.
    """
    project = load_project_defaults()
    variable = os.environ.get("TESTERKIT_TEST_PROFILE")
    name = resolve_default_profile(variable, False, project)
    if not name:
        return None
    return name, "TESTERKIT_TEST_PROFILE" if variable else "default"


def launch_mock_default(test_profile: str | None, *, no_profile: bool = False) -> bool:
    """The mock value a run would use, from Y73's order as the server sees it.

    The ``TESTERKIT_MOCK_INSTRUMENTS`` variable (inherited by the run), then the selected
    profile's ``mock_instruments`` (the project's ``default_profile`` when none is
    selected, unless ``no_profile``), then ``testerkit.yaml``, then off.
    """
    project = load_project_defaults()
    name = resolve_default_profile(test_profile, no_profile, project)
    profile = project.profiles.get(name) if name else None
    return mock_instruments_default(profile, project)


def launch_sites(part_id: str, station_id: str, test_profile: str) -> list[tuple[str, str]]:
    """The sites of the fixture a launch would use, as ``(key, label)``, when it has several.

    The fixture is chosen as a run chooses it (Y96): the profile's, else
    ``default_fixture``, else the only one that fits the part and the station. *key* is
    what the launch takes a serial number by.
    """
    root = served_project_root()
    project = load_project_defaults()
    name = resolve_default_profile(test_profile or None, not test_profile, project)
    profile = project.profiles.get(name) if name else None
    fixtures = scan_fixtures(project_root=root).items
    chosen = (profile.fixture if profile else None) or project.default_fixture
    if chosen:
        fitting = [f for f in fixtures if f.id == chosen]
    else:
        fitting = _fixtures_that_fit(fixtures, part_id, station_id, root)
    if len(fitting) != 1 or len(fitting[0].sites or []) < 2:
        return []
    return [
        (site.name or str(index), site_label(site.name, index))
        for index, site in enumerate(fitting[0].sites or [])
    ]


def _fixtures_that_fit(
    fixtures: list[FixtureDefinition], part_id: str, station_id: str, root: Path
) -> list[FixtureDefinition]:
    """The *fixtures* that fit the part and the station."""

    def path_of(folders: list[Path], value: str) -> Path | None:
        hits = (find_definition_file(folder, value) for folder in folders)
        return next((hit for hit in hits if hit is not None), None)

    try:
        station_path = path_of(get_station_paths(root), station_id) if station_id else None
        part_path = path_of(get_part_paths(root), part_id) if part_id else None
        station = load_station(station_path) if station_path else None
        station_chain = station_base_chain(station_path) if station_path else []
        part = store_get_part(part_id, project_root=root) if part_path else None
        part_chain = part_base_chain(part_path) if part_path else []
    except (OSError, ValueError, yaml.YAMLError):  # the launch reports it
        return []
    fitting: list[FixtureDefinition] = []
    for fixture in fixtures:
        if fixture.stations is not None and not fixture_fits_station(fixture, station_chain):
            continue
        if fixture.parts is not None and not part_chain:
            continue
        try:
            check_fixture_fit(
                fixture,
                fixture_parts_to_check(fixture, part, project_root=root),
                station,
                part_chain=part_chain or None,
                project_root=root,
            )
        except ConfigError:
            continue
        fitting.append(fixture)
    return fitting


class _LaunchFlags:
    """The one flag a launch form's field becomes, as the run reads its options."""

    def __init__(self, key: str, value: str) -> None:
        self.flag = required_input_key_to_cli_flag(RUN_COLUMN_OPTIONS.get(key, key))
        self.value = value

    def getoption(self, name: str, default: object = None) -> object:
        return self.value if name == self.flag and self.value else default


def _nobody_asks(*_args: object, **_kwargs: object) -> None:
    raise PromptUnavailableError("the launch form gives no value")


def launch_input_problem(project: ProjectConfig, key: str, value: str, phase: str) -> str | None:
    """Why a launch giving *value* (``""``: nothing) for the required input *key* is refused in
    *phase*, or ``None``: the check the run itself makes before it opens."""
    try:
        resolve_required_inputs(
            project, _LaunchFlags(key, value), phase=phase, asker=_nobody_asks, keys=[key]
        )
    except ConfigError as exc:
        return exc.problem
    return None


def launch_input_required(project: ProjectConfig, phase: str) -> bool:
    """Whether *phase* requires a value for each required input."""
    return policy_in_force("require_inputs", phase, project) is not None


def launch_field_problem(project: ProjectConfig, key: str, value: str, phase: str) -> str | None:
    """What is shown under the launch field of the required input *key*. An empty field shows
    only the problem of its environment variable: a missing value is marked by the label."""
    if not value and not os.environ.get(required_input_key_to_env_var(key)):
        return None
    return launch_input_problem(project, key, value, phase)


def launch_required_inputs() -> dict[str, PromptConfig]:
    """The project's ``required_inputs:`` a launch can give a value for, each with the prompt
    that would ask it. ``operator_id`` is left out: the launch form's Operator field is it."""
    return {
        key: prompt
        for key, prompt in load_project_defaults().required_inputs.items()
        if key != "operator_id"
    }


class StationRow(BaseModel):
    """One row in the merged stations list (YAML-configured + parquet-observed).

    `provenance` carries the config-vs-data relationship for the row:

    - ``configured`` — YAML exists (with or without recorded runs)
    - ``observed_only`` — appears in run history with no YAML counterpart

    Activity for ``configured`` rows lives in the Runs column, not the
    chip — splitting "in use" into its own chip duplicated the Runs
    column without adding precision.
    """

    model_config = {"extra": "forbid"}

    id: str
    name: str = ""
    location: str = ""
    base: str = ""
    instruments: int = 0
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None
    provenance: Literal["configured", "observed_only"]


def stations_with_provenance(
    scan: DefinitionScan[StationDefinition] | None = None,
) -> list[StationRow]:
    """Union of YAML-configured stations and stations observed in runs.

    Two passes: (1) every YAML station becomes a row tagged ``configured``
    or ``in_use`` depending on whether any runs reference its id;
    (2) any station id present in run history without a matching YAML
    file becomes an ``observed_only`` row. Run stats come from the
    existing ``usage_stats_by`` SQL aggregation — no extra query.

    A browsing view passes the *scan*; files with problems are rows of their own.
    """
    configured = {s.id: s for s in (scan.items if scan is not None else discover_stations())}
    flagged = {p.id for p in scan.problems} if scan is not None else set()
    usage = usage_stats_by("station_definition")

    rows: list[StationRow] = []
    for station_id, station in configured.items():
        stats = usage.get(station_id, {})
        runs = stats.get("runs", 0)
        rows.append(
            StationRow(
                id=station_id,
                name=station.name or "",
                location=station.location or "",
                base=station.base or "",
                instruments=len(station.instruments or {}),
                runs=runs,
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="configured",
            )
        )

    for station_id, stats in usage.items():
        if station_id in configured or station_id in flagged:
            continue
        rows.append(
            StationRow(
                id=station_id,
                runs=stats.get("runs", 0),
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="observed_only",
            )
        )

    return rows


def load_station_config(station_id: str):
    """Load station configuration by ID."""
    return store_get_station(station_id)


def get_station_capabilities(config):
    """Get capabilities from all instruments in a station."""
    if not config:
        return []
    return matching_service.get_station_capabilities(config)


def station_compatible_with_part(station_config, part) -> bool:
    """Check if a station is compatible with a part."""
    if not station_config or not part:
        return False
    result = matching_service.check_station_compatibility(part.id, station_config.id)
    return result.compatible if result else False


# -----------------------------------------------------------------------------
# Instrument Services
# -----------------------------------------------------------------------------


def discover_instrument_types():
    """Discover available instrument types from catalog entries.

    Returns one InstrumentDefinition per unique type (first seen wins).
    """
    entries = []
    seen_types: set[str] = set()
    for entry in list_catalog_entries():
        if entry.type in seen_types:
            continue
        seen_types.add(entry.type)
        entries.append(entry)
    return entries


def load_catalog_entry_by_type(instrument_type: str):
    """Load a catalog entry by type or ID."""
    return store_get_catalog_entry(instrument_type)


def discover_instrument_assets() -> list[InstrumentAsset]:
    """Discover the instrument asset files (one per physical instrument)."""
    return [a for a in store_list_assets() if isinstance(a, InstrumentAsset)]


class UUTRow(BaseModel):
    """One row in the UUTs list — purely observed from run history.

    UUTs are never declared in YAML by design (they're the unit under
    test, identified at runtime by serial). The UUTs page is the only
    entity list whose rows are all observed-only; no provenance chip
    is rendered.
    """

    model_config = {"extra": "forbid"}

    serial: str
    part_number: str = ""
    lot_number: str = ""
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None


def count_uuts() -> int:
    """Number of distinct non-blank ``uut_serial_number`` values in run history."""

    sql = """
        SELECT COUNT(DISTINCT uut_serial_number) AS n
        FROM runs
        WHERE uut_serial_number IS NOT NULL AND uut_serial_number <> ''
    """
    try:
        with RunsQuery() as q:
            rows = q._query_dicts(sql)  # noqa: SLF001 — direct SQL is the documented escape hatch
    except (ValueError, Exception):  # noqa: BLE001 — query layer can raise broadly
        return 0
    return int(rows[0]["n"]) if rows else 0


# What the UUT list can be sorted by. The page gives a name from here, never SQL.
UUT_SORTS: dict[str, str] = {
    "serial": "lower(serial)",
    "part_number": "lower(NULLIF(part_number, ''))",
    "lot_number": "lower(NULLIF(lot_number, ''))",
    "runs": "runs",
    "last_run": "last_run",
}


def uuts_from_runs(
    limit: int | None = None, offset: int = 0, *, sort: tuple[str, bool] | None = None
) -> list[UUTRow]:
    """Distinct UUTs observed in run history, newest-tested first, with per-UUT run counts.

    ``limit`` / ``offset`` page the list in SQL (``None`` = every UUT). ``sort`` is a
    :data:`UUT_SORTS` name and whether descending.

    Groups by ``uut_serial_number``; the part number and lot number are
    aggregated via ``MAX`` (expected constant per serial — taking ``MAX``
    is just a SQL-idiomatic way to surface one value when the GROUP BY
    key uniquely determines the row).
    """

    order = "last_run DESC NULLS LAST, serial"
    if sort is not None:
        direction = "DESC" if sort[1] else "ASC"
        order = f"{UUT_SORTS[sort[0]]} {direction} NULLS LAST, {order}"
    sql = """
        SELECT
            uut_serial_number AS serial,
            MAX(uut_part_number) AS part_number,
            MAX(uut_lot_number) AS lot_number,
            COUNT(*) AS runs,
            COUNT(*) FILTER (WHERE outcome = 'passed') AS passed,
            COUNT(*) FILTER (WHERE outcome = 'failed') AS failed,
            MAX(started_at) AS last_run
        FROM runs
        WHERE uut_serial_number IS NOT NULL AND uut_serial_number <> ''
        GROUP BY uut_serial_number
    """
    # A sort names the columns above inside a function, which needs them one level down.
    sql = f"SELECT * FROM ({sql}) ORDER BY {order} "
    if limit is not None:
        sql += f"LIMIT {int(limit)} OFFSET {int(offset)}"
    try:
        with RunsQuery() as q:
            rows = q._query_dicts(sql)  # noqa: SLF001 — direct SQL is the documented escape hatch
    except (ValueError, Exception):  # noqa: BLE001 — query layer can raise broadly
        return []

    return [
        UUTRow(
            serial=r["serial"],
            part_number=r.get("part_number") or "",
            lot_number=r.get("lot_number") or "",
            runs=r.get("runs", 0),
            passed=r.get("passed", 0),
            failed=r.get("failed", 0),
            last_run=r.get("last_run"),
        )
        for r in rows
        if r.get("serial")
    ]


def _instrument_usage_stats() -> dict[tuple[str, str], dict[str, Any]]:
    """Run-count stats keyed by (definition, serial number) from the ``instruments`` view.

    One row per (run, instrument). Instruments that reported or were pinned to no serial
    are left out: a physical copy is known by its definition and serial.
    """

    sql = """
        SELECT
            definition,
            serial_number,
            COUNT(DISTINCT run_id) AS runs,
            COUNT(DISTINCT run_id) FILTER (WHERE run_outcome = 'passed') AS pass_count,
            COUNT(DISTINCT run_id) FILTER (WHERE run_outcome = 'failed') AS fail_count,
            MAX(run_started_at) AS last_run
        FROM instruments
        WHERE definition IS NOT NULL AND definition <> ''
          AND serial_number IS NOT NULL AND serial_number <> ''
        GROUP BY definition, serial_number
        ORDER BY runs DESC
    """
    try:
        with RunsQuery() as q:
            rows = q._query_dicts(sql)  # noqa: SLF001 — direct SQL is the documented escape hatch
    except (ValueError, Exception):  # noqa: BLE001 — query layer can raise broadly
        return {}

    return {
        (r["definition"], str(r["serial_number"]).strip()): {
            "runs": r.get("runs", 0),
            "passed": r.get("pass_count", 0),
            "failed": r.get("fail_count", 0),
            "last_run": r.get("last_run"),
            "serial": str(r["serial_number"]),
        }
        for r in rows
    }


class InstrumentAssetRow(BaseModel):
    """One row in the merged instrument-inventory list.

    ``id`` is the asset's file name; an observed-only row has no file, so its id is
    ``<definition>_<serial>``. ``identity`` is the definition's manufacturer + model
    (empty when the definition is not in the project).
    """

    model_config = {"extra": "forbid"}

    id: str
    definition: str = ""
    identity: str = ""
    serial: str = ""
    cal_due: str = ""
    cal_lab: str = ""
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None
    provenance: Literal["configured", "observed_only"]


def _definition_identity(definition_id: str) -> str:
    """Manufacturer + model of an instrument definition; empty when it does not load."""
    try:
        entry = store_resolve_catalog_ref(definition_id)
    except ConfigError:
        return ""
    return f"{entry.manufacturer} {entry.model}".strip() if entry else ""


def _definition_chain(definition_id: str) -> list[str]:
    """The definition and the definitions it builds on; just itself when one does not load."""
    try:
        return instrument_definition_chain(definition_id)
    except ConfigError:
        return [definition_id]


class LinkedStation(BaseModel):
    """A station role that uses an instrument definition."""

    id: str
    name: str
    role: str


def stations_using_definition(
    definition_id: str, stations: Sequence[StationDefinition]
) -> list[LinkedStation]:
    """The *stations* with a role whose definition is *definition_id* or builds on it."""
    linked: list[LinkedStation] = []
    for station in stations:
        for role, config in station.instruments.items():
            if config.definition and definition_id in _definition_chain(config.definition):
                linked.append(
                    LinkedStation(id=station.id, name=station.name or station.id, role=role)
                )
    return linked


def instrument_assets_with_provenance(
    scan: DefinitionScan[Asset] | None = None,
) -> list[InstrumentAssetRow]:
    """Union of instrument asset files and instruments observed in runs.

    The two sides meet on the serial number and the definition: a run that used an
    instrument of a definition built on the asset's definition (``base:``) counts for that
    asset, as the runtime lookup finds it. An instrument that appears in a run with a
    serial but has no asset file is rendered as ``observed_only``.
    """
    items = scan.items if scan is not None else discover_instrument_assets()
    configured = [a for a in items if isinstance(a, InstrumentAsset)]
    usage = _instrument_usage_stats()

    chains = {definition: _definition_chain(definition) for definition, _serial in usage}

    rows: list[InstrumentAssetRow] = []
    claimed: set[tuple[str, str]] = set()
    for asset in configured:
        used = [
            key
            for key in usage
            if key[1] == asset.serial_number.strip() and asset.instrument in chains[key[0]]
        ]
        claimed.update(used)
        matched = [usage[key] for key in used]
        last_runs = [s["last_run"] for s in matched if s.get("last_run") is not None]
        rows.append(
            InstrumentAssetRow(
                id=asset.id,
                definition=asset.instrument,
                identity=_definition_identity(asset.instrument),
                serial=asset.serial_number,
                cal_due=asset.cal_due.isoformat() if asset.cal_due else "",
                cal_lab=asset.cal_lab or "",
                runs=sum(s.get("runs", 0) for s in matched),
                passed=sum(s.get("passed", 0) for s in matched),
                failed=sum(s.get("failed", 0) for s in matched),
                last_run=max(last_runs) if last_runs else None,
                provenance="configured",
            )
        )

    for (definition, serial), stats in usage.items():
        if (definition, serial) in claimed:
            continue
        rows.append(
            InstrumentAssetRow(
                id=asset_file_stem(definition, stats["serial"]),
                definition=definition,
                identity=_definition_identity(definition),
                serial=stats["serial"],
                runs=stats.get("runs", 0),
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="observed_only",
            )
        )

    return rows


def load_asset_by_id(asset_ref: str) -> Asset | None:
    """Load one asset by file name, or by serial number when only one asset has it."""
    return store_get_asset(asset_ref)


def resolve_station_instrument_records(station_id: str) -> dict:
    """Resolve a station's instruments to InstrumentRecord objects."""
    config = store_get_station(station_id)
    if not config:
        return {}

    return resolve_station_instruments(config)


# -----------------------------------------------------------------------------
# Test & Sequence Services
# -----------------------------------------------------------------------------


def discover_tests() -> list[dict]:
    """Discover available test directories.

    Legacy directory-grouped list — kept for callers that just want the
    set of folders (e.g. the Launch Test form's Test Path dropdown).
    Prefer :func:`walk_test_files` for the operator-UI list page which
    needs per-file structure.
    """
    tests = []
    root = served_project_root()
    search_paths = [root / "tests"]

    for tests_dir in search_paths:
        if not tests_dir.exists():
            continue
        for test_file in tests_dir.rglob("test_*.py"):
            test_dir = test_file.parent
            relative = test_dir.relative_to(root) if test_dir.is_relative_to(root) else test_dir
            test_entry = {"path": str(relative), "name": test_dir.name}
            if test_entry not in tests:
                tests.append(test_entry)
    return tests


class TestFunctionRow(BaseModel):
    """One test function found by AST walk."""

    model_config = {"extra": "forbid"}

    name: str  # bare function name (``test_foo``)
    class_name: str | None = None  # parent ``TestX`` class if applicable
    markers: list[str] = Field(default_factory=list)  # decorator names sans ``pytest.mark.``
    parametrize_count: int = 0  # rough vector count from @parametrize / @testerkit_sweeps


class TestModuleRow(BaseModel):
    """One test module — a ``test_*.py`` file with its tests and markers."""

    model_config = {"extra": "forbid"}

    path: str  # relative to cwd
    directory: str  # parent directory relative to cwd
    name: str  # filename
    tests: list[TestFunctionRow] = Field(default_factory=list)
    classes: list[str] = Field(default_factory=list)
    parse_error: str | None = None  # set when AST parse fails


def _decorator_marker_name(node: Any) -> str | None:
    """Extract the marker name from a decorator node.

    Returns ``testerkit_sweeps`` for ``@pytest.mark.testerkit_sweeps(...)`` /
    ``@testerkit.mark.testerkit_sweeps(...)`` /
    plain ``@testerkit_sweeps``. Returns ``None`` for decorators that
    don't look like marker references.
    """
    import ast

    target = node
    if isinstance(node, ast.Call):
        target = node.func
    if isinstance(target, ast.Attribute):
        return target.attr
    if isinstance(target, ast.Name):
        return target.id
    return None


def _estimate_vector_count(node: Any) -> int:
    """Best-effort vector count from a parametrize / testerkit_sweeps decorator.

    ``@pytest.mark.parametrize("x", [1, 2, 3])`` → 3.
    ``@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0]}])`` →
    sums the inner-list lengths for a rough cross-part upper bound.

    Returns ``0`` when the decorator shape isn't recognised — the
    overview is a sanity gauge, not a contract.
    """
    import ast

    if not isinstance(node, ast.Call) or not node.args:
        return 0
    name = _decorator_marker_name(node) or ""
    if name == "parametrize":
        # second arg is the values list
        if len(node.args) >= 2 and isinstance(node.args[1], (ast.List, ast.Tuple)):
            return len(node.args[1].elts)
        return 0
    if name in ("testerkit_sweeps", "testerkit_mocks", "testerkit_characteristics"):
        # list-of-dicts form: each dict's values are lists; part across keys
        first = node.args[0]
        if isinstance(first, (ast.List, ast.Tuple)):
            count = 0
            for elt in first.elts:
                if isinstance(elt, ast.Dict):
                    part = 1
                    for v in elt.values:
                        if isinstance(v, (ast.List, ast.Tuple)):
                            part *= max(len(v.elts), 1)
                    count += part
            return count
    return 0


def _function_to_row(node: Any, class_name: str | None) -> TestFunctionRow:
    import ast

    markers: list[str] = []
    vector_count = 0
    for d in node.decorator_list:  # type: ignore[attr-defined]
        marker_name = _decorator_marker_name(d)
        if marker_name and not isinstance(d, ast.Name):
            markers.append(marker_name)
        elif marker_name:
            markers.append(marker_name)
        if isinstance(d, ast.Call):
            vector_count += _estimate_vector_count(d)
    return TestFunctionRow(
        name=node.name,
        class_name=class_name,
        markers=sorted(set(markers)),
        parametrize_count=vector_count,
    )


def walk_test_module(py_path: Path) -> TestModuleRow:
    """Read one test module, without running it, into a :class:`TestModuleRow`.

    Picks up: top-level ``def test_*`` and ``class Test*`` (with their
    ``def test_*`` methods) and the decorators on each. Survives parse
    errors — the row gets a ``parse_error`` and an empty test list.
    """
    root = served_project_root()
    rel = py_path.relative_to(root) if py_path.is_relative_to(root) else py_path
    parent = rel.parent
    row = TestModuleRow(
        path=str(rel),
        directory=str(parent) or ".",
        name=py_path.name,
    )

    try:
        source = read_source(py_path)
    except (OSError, SyntaxError) as exc:
        row.parse_error = str(exc)
        return row

    row.tests = [
        _function_to_row(f.node, f.class_name)
        for f in source.functions
        if not f.conditional
        and f.name.startswith("test_")
        and (f.class_name is None or f.class_name.startswith("Test"))
    ]
    row.classes = [c.name for c in source.classes if c.name.startswith("Test")]
    return row


def walk_test_files(project_root: Path | None = None) -> list[TestModuleRow]:
    """AST-walk every ``test_*.py`` under ``tests/``, sorted by path."""
    root = project_root or served_project_root()
    tests_dir = root / "tests"
    if not tests_dir.exists():
        return []
    return [walk_test_module(p) for p in sorted(tests_dir.rglob("test_*.py"))]


class TestRunStats(BaseModel):
    """Run history of one test: the step records that ran it."""

    model_config = {"extra": "forbid"}

    test: str
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None


def step_path_stats() -> dict[str, TestRunStats]:
    """Counts and recency of the ``steps`` table per test, over all of run history.

    Returns ``{key: TestRunStats}``. The key is ``file.py::Class::function`` of the test a step
    ran, under whatever name a sequence gave the step; a record that names no test (from a
    source other than pytest) is keyed by its step path. Calls and prompts run no test.

    pytest names a file from its root, which can be above the project: a recorded file that
    ends in ``/`` plus one file of the project's ``tests/``, and no other, is that file.
    """

    root = served_project_root()
    paths = [p.relative_to(root).as_posix() for p in root.glob("tests/**/test_*.py")]
    files = " UNION ALL ".join(f"SELECT '{sql_escape(p)}' AS file" for p in paths)
    files = files or "SELECT NULL::VARCHAR AS file WHERE false"

    # The test a step ran, in the form of its node id: a sequence's ``test:`` value may
    # give the module's dotted name. One query groups them, so a run counts once.
    named = r"""
        WITH named AS (
            SELECT *, split_part(step_target, '::', 1) AS module
            FROM steps
            WHERE step_path IS NOT NULL AND step_path <> ''
        ), tested AS (
            SELECT *, CASE
                       WHEN step_type = 'prompt' THEN NULL
                       WHEN step_target LIKE '%::%' THEN
                           CASE WHEN contains(module, '/') OR suffix(module, '.py')
                                THEN regexp_replace(module, '^\./', '')
                                ELSE replace(module, '.', '/') || '.py'
                           END
                           || regexp_replace(substr(step_target, length(module) + 1), '\[.*$', '')
                       WHEN step_type = 'sequence' THEN NULL
                       ELSE step_path
                   END AS test
            FROM named
        )
    """
    # One query maps and groups them, so a run counts once under either name of its file.
    sql = f"""{named}, files AS ({files}), recorded AS (
            SELECT DISTINCT split_part(test, '::', 1) AS module FROM tested
        ), fitted AS (
            SELECT module, MIN(file) AS file
            FROM recorded JOIN files ON suffix(module, '/' || file)
            WHERE module NOT IN (SELECT file FROM files WHERE file IS NOT NULL)
            GROUP BY module
            HAVING COUNT(*) = 1
        ), placed AS (
            SELECT tested.*,
                   COALESCE(fitted.file || substr(test, length(fitted.module) + 1), test) AS key
            FROM tested LEFT JOIN fitted ON fitted.module = split_part(tested.test, '::', 1)
            WHERE test IS NOT NULL
        )
        SELECT key,
               COUNT(DISTINCT run_id) AS runs,
               COUNT(*) FILTER (WHERE outcome = 'passed') AS passed,
               COUNT(*) FILTER (WHERE outcome = 'failed') AS failed,
               MAX(started_at) AS last_run
        FROM placed
        GROUP BY key
    """
    try:
        with StepsQuery() as q:
            rows = q._query_dicts(sql)  # noqa: SLF001 — documented escape hatch
    except (ValueError, Exception):  # noqa: BLE001 — query layer can raise broadly
        return {}

    return {
        r["key"]: TestRunStats(
            test=r["key"],
            runs=r.get("runs", 0),
            passed=r.get("passed", 0),
            failed=r.get("failed", 0),
            last_run=r.get("last_run"),
        )
        for r in rows
    }


def module_test_key(module: TestModuleRow, test: TestFunctionRow) -> str:
    """The key of one test of a file in :func:`step_path_stats`."""
    name = f"{test.class_name}::{test.name}" if test.class_name else test.name
    return f"{Path(module.path).as_posix()}::{name}"


def _expected_test_keys(modules: list[TestModuleRow]) -> set[str]:
    """The keys of history that the source accounts for: each test, and each class, which has a
    step of its own."""
    expected: set[str] = set()
    for m in modules:
        for t in m.tests:
            expected.add(module_test_key(m, t))
            if t.class_name:
                expected.add(f"{Path(m.path).as_posix()}::{t.class_name}")
    return expected


def observed_only_step_paths(modules: list[TestModuleRow]) -> list[TestRunStats]:
    """Tests in history with no matching test function in current source.

    Surfaces tests that have been renamed, deleted, or run from a branch
    whose code isn't currently checked out. Sorted by last_run desc so
    the most-recently-orphaned paths come first.
    """
    all_stats = step_path_stats()
    expected = _expected_test_keys(modules)
    orphans = [stats for key, stats in all_stats.items() if key not in expected]
    orphans.sort(key=lambda s: s.last_run or datetime.min.replace(tzinfo=UTC), reverse=True)
    return orphans


# -----------------------------------------------------------------------------
# Fixture Services
# -----------------------------------------------------------------------------


def discover_fixtures():
    """Discover fixture configurations from YAML files."""
    return store_list_fixtures()


class ProfileRow(BaseModel):
    """One row in the profiles list.

    Profiles are config-only today — the runs parquet doesn't carry the
    profile that was active for a given run, so the merged-with-badge
    pattern doesn't apply. Every row is configured-only by definition.
    """

    model_config = {"extra": "forbid"}

    name: str
    stations: str = ""
    fixture: str = ""
    test_phase: str = ""
    sequence: str = ""
    steps_count: int = 0


def discover_sequences() -> list[str]:
    """The ids of the project's sequence files, for the launch form's picker."""
    return sorted(sequence.id for sequence in list_sequences())


def discover_profiles(scan: DefinitionScan[ProfileEntry] | None = None) -> list[ProfileRow]:
    """List configured profiles from the project's ``profiles/`` folder. Per-profile
    fields are extracted into a typed display row. A browsing view passes the *scan*
    of the profile files.
    """
    if scan is not None:
        profiles = {entry.id: entry.config for entry in scan.items}
    else:
        profiles = load_project_config().profiles or {}
    rows: list[ProfileRow] = []
    for name, profile in profiles.items():
        rows.append(
            ProfileRow(
                name=name,
                stations=", ".join(profile.stations or []),
                fixture=profile.fixture or "",
                test_phase=profile.test_phase or "",
                sequence=profile.sequence or "",
                steps_count=len(profile.steps),
            )
        )
    return rows


class FixtureRow(BaseModel):
    """One row in the merged fixtures list (YAML-configured + parquet-observed).

    Mirrors :class:`StationRow` / :class:`PartRow`. The optional
    ``part`` label is the display name of the fixture's part
    family (resolved via ``discover_parts``); observed-only rows
    leave it empty.
    """

    model_config = {"extra": "forbid"}

    id: str
    name: str = ""
    part: str = ""
    revision: str = ""
    connections: int = 0
    runs: int = 0
    passed: int = 0
    failed: int = 0
    last_run: datetime | None = None
    provenance: Literal["configured", "observed_only"]


def fixtures_with_provenance(
    scan: DefinitionScan[FixtureDefinition] | None = None,
    parts_scan: DefinitionScan[PartDefinition] | None = None,
) -> list[FixtureRow]:
    """Union of YAML-configured fixtures and fixtures observed in runs.

    Two passes mirroring :func:`stations_with_provenance`. The display
    ``part`` label is resolved against the parts (the page's *parts_scan*) so the
    operator sees the part name, not just the id.
    """
    configured = {f.id: f for f in (scan.items if scan is not None else discover_fixtures())}
    flagged = {p.id for p in scan.problems} if scan is not None else set()
    parts = {p["id"]: p for p in discover_parts(parts_scan)}
    usage = usage_stats_by("fixture_definition")

    rows: list[FixtureRow] = []
    for fixture_id, fixture in configured.items():
        stats = usage.get(fixture_id, {})
        runs = stats.get("runs", 0)
        part_label = ", ".join(
            (parts.get(part_id) or {}).get("name") or part_id for part_id in fixture.parts or []
        )
        rows.append(
            FixtureRow(
                id=fixture_id,
                name=fixture.name or "",
                part=part_label,
                revision=fixture.revision or "",
                connections=len(fixture_connections(fixture)),
                runs=runs,
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="configured",
            )
        )

    for fixture_id, stats in usage.items():
        if fixture_id in configured or fixture_id in flagged:
            continue
        rows.append(
            FixtureRow(
                id=fixture_id,
                runs=stats.get("runs", 0),
                passed=stats.get("passed", 0),
                failed=stats.get("failed", 0),
                last_run=stats.get("last_run"),
                provenance="observed_only",
            )
        )

    return rows


def load_fixture_config(fixture_id: str):
    """Load fixture configuration by ID."""
    return store_get_fixture(fixture_id)


def get_fixtures_for_part(part_id: str):
    """Get all fixtures that list *part_id* in ``parts:``."""
    all_fixtures = discover_fixtures()
    return [f for f in all_fixtures if part_id in (f.parts or [])]


def fixture_connections(fixture: FixtureDefinition) -> dict[str, FixtureConnection]:
    """Every connection of the fixture; with several sites, as ``<site>/<connection>``."""
    if not fixture.sites:
        return dict(fixture.connections)
    return {
        f"{site.name or index}/{name}": connection
        for index, site in enumerate(fixture.sites)
        for name, connection in fixture.site_connections(index).items()
    }


def get_compatible_stations_for_fixture(fixture_id: str, stations: list[StationDefinition]):
    """The *stations* that have all instruments referenced by a fixture."""
    fixture = load_fixture_config(fixture_id)
    if not fixture:
        return []

    required_instruments = {
        c.instrument_role for c in fixture_connections(fixture).values() if c.instrument_role
    }

    compatible = []
    for station in stations:
        if not station.instruments:
            continue
        station_instruments = set(station.instruments.keys())
        if required_instruments <= station_instruments:
            compatible.append(station)

    return compatible


# -----------------------------------------------------------------------------
# Test Run Services
# -----------------------------------------------------------------------------


def _results_backend() -> ParquetBackend:
    """Build a ParquetBackend using the configured project data_dir."""
    return ParquetBackend(data_dir=resolve_data_dir())


def get_recent_runs(
    limit: int = 10,
    *,
    offset: int = 0,
    include_incomplete: bool = False,
    phase: str | list[str] | None = None,
    part: str | list[str] | None = None,
    station: str | list[str] | None = None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    outcome: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    sort: tuple[str, bool] | None = None,
    serial: str | list[str] | None = None,
    instrument_role: str | list[str] | None = None,
    instrument_serial_number: str | list[str] | None = None,
    project_name: str | list[str] | None = None,
) -> list[RunSummary]:
    """Return one page of recent runs as RunSummary rows.

    Same RunsQuery → RunSummary adapter as :func:`list_all_runs`.
    ``offset`` paginates per the Quasar server-side contract:
    ``offset = (page - 1) * rows_per_page``. Filter args narrow
    by phase / part / station / lot / outcome / since / until.

    ``include_incomplete=True`` surfaces in-flight runs (no
    ``ended_at``) — UI list pages opt in so operators see what's
    running. Default ``False`` keeps the legacy "completed only"
    behavior for callers that expect aggregates.
    """
    return list_all_runs(
        limit=limit,
        offset=offset,
        include_incomplete=include_incomplete,
        phase=phase,
        part=part,
        station=station,
        lot=lot,
        profile=profile,
        outcome=outcome,
        since=since,
        until=until,
        sort=sort,
        serial=serial,
        instrument_role=instrument_role,
        instrument_serial_number=instrument_serial_number,
        project_name=project_name,
    )


def count_recent_runs(
    *,
    include_incomplete: bool = False,
    phase: str | list[str] | None = None,
    part: str | list[str] | None = None,
    station: str | list[str] | None = None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    outcome: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    serial: str | list[str] | None = None,
    instrument_role: str | list[str] | None = None,
    instrument_serial_number: str | list[str] | None = None,
    project_name: str | list[str] | None = None,
) -> int:
    """Total run count under the same filters as ``get_recent_runs``.

    Used by ``/results/list`` to render the absolute "of N" in the
    Quasar pagination footer and the Total Runs stats card. Filter
    args mirror ``get_recent_runs`` so the count stays consistent
    with the paginated rows.
    """

    with RunsQuery() as q:
        return q.count(
            include_incomplete=include_incomplete,
            test_phase=phase,
            uut_part_number=part,
            station_hostname=station,
            uut_lot_number=lot,
            profile_id=profile,
            outcome=outcome,
            uut_serial_number=serial,
            instrument_role=instrument_role,
            instrument_serial_number=instrument_serial_number,
            project_name=project_name,
            since=since,
            until=until,
        )


def get_refused_run_files() -> RefusedRunFiles:
    """Run files the index refused, by reason (for the /results old-data notice)."""

    with RunsQuery() as q:
        return q.refused_files()


def get_refused_runs() -> list[RefusedRun]:
    """The refused runs, newest first (for the /results "Show runs" table)."""

    with RunsQuery() as q:
        return q.refused_runs()


def try_refused_runs_again() -> TryAddingAgainResult:
    """Re-read every refused run file once (the /results "Try again" button).

    The same service the HTTP route and the MCP action call.
    """

    return try_adding_refused_runs_again()


def phase_options(
    found: Iterable[str], asked: Iterable[str] = (), project: ProjectConfig | None = None
) -> list[str]:
    """The phases a page offers: ``development``, the project's ``phases:``, then ``found``
    (the phases in the saved results) and ``asked`` (what the address or file already names),
    each once.

    Raises:
        ConfigError: ``testerkit.yaml`` does not load (only without ``project``).
    """
    if project is None:
        project = load_project_file(served_project_root())
    names = (DEVELOPMENT, *project.phases, *found, *asked)
    return list(dict.fromkeys(name for name in names if name))


def get_runs_filter_options() -> dict[str, list[str]]:
    """Return distinct filter values for the /results filter strip.

    Keys: ``test_phase``, ``uut_part_number``, ``station_hostname``,
    ``uut_lot_number``, ``instrument_role``, ``project_name``. Each maps to its distinct values
    present in the runs table — so the dropdowns only show options
    that have at least one matching run.

    Per-column failure isolation lives in
    :meth:`RunsQuery.distinct_filter_values` (a missing column
    yields ``[]`` for that one filter without affecting the
    others). Wholesale daemon failure (transient connection
    error after retries) raises here; the page handler catches
    and renders a blank-options state.
    """

    with RunsQuery() as q:
        return q.distinct_filter_values()


def _run_row_to_summary(row: Any) -> RunSummary:
    """Adapt a daemon ``RunRow`` to the legacy ``RunSummary`` UI shape.

    Centralizes the field-by-field copy so every callsite that swaps
    ``backend.get_run`` for ``RunsQuery.get`` doesn't reinvent it. The
    UI consumes ``RunSummary``; the daemon emits ``RunRow``; this is
    the only place that names every field.
    """
    return RunSummary(
        run_id=row.run_id or "",
        session_id=row.session_id,
        site_index=row.site_index,
        site_name=row.site_name,
        started_at=row.started_at,
        ended_at=row.ended_at,
        uut_serial_number=row.uut_serial_number,
        uut_part_number=row.uut_part_number,
        part_definition=row.part_definition,
        station_definition=row.station_definition,
        station_name=row.station_name,
        station_serial_number=row.station_serial_number,
        station_hostname=row.station_hostname,
        fixture_definition=row.fixture_definition,
        test_phase=row.test_phase,
        run_rehearsal=row.run_rehearsal,
        project_name=row.project_name,
        operator_id=row.operator_id,
        outcome=row.outcome,
        total_measurements=row.num_measurements or 0,
        total_steps=row.num_steps or 0,
        file_path=row.file_path,
    )


def get_run_detail(run_id: str):
    """Return ``(run, steps, measurements, is_multi_site)`` for a run.

    Resolves the run through the daemon's typed ``RunsQuery`` rather
    than the parquet backend. The backend's ``get_run`` walks the
    parquet glob directly, which can silently miss runs whose unified
    parquet only has step-summary rows (no measurement rows). The
    daemon's index aggregates the unified parquet by ``run_id``, so
    any run reachable from ``/results`` resolves here.

    ``run`` is adapted to ``RunSummary`` (the legacy UI shape the
    detail page expects). ``steps`` is the typed ``list[StepRow]``
    from the daemon's ``steps`` table. ``measurements`` is the flat
    measurement rows when the run recorded any, or ``[]`` for runs
    that produced only step-summary rows. ``is_multi_site`` is
    session→runs fan-out (``len(siblings) > 1``) — the parallel-gantt
    gate. ``site_index`` is always present now (0-based, default 0),
    so it can no longer signal "this run has sibling sites" the way a
    null check once did; a single-UUT run is indistinguishable from a
    multi-site run by ``site_index`` alone.
    """

    backend = _results_backend()
    with RunsQuery(_data_dir=backend.data_dir) as rq:
        run_row = rq.get(run_id)
        if run_row is None:
            return None, [], [], False

        run = _run_row_to_summary(run_row)
        run_id = run_row.run_id or run_id

        is_multi_site = False
        if run.session_id:
            siblings = rq.list_for_session(str(run.session_id), include_incomplete=True)
            is_multi_site = len(siblings) > 1

    measurements: list[dict] = backend.get_measurements(run_id)

    with StepsQuery(_data_dir=backend.data_dir) as q:
        steps = q.list_for_run(run_id, include_incomplete=True)

    return run, steps, measurements, is_multi_site


def get_run_vectors(run_id: str) -> list[StepRow]:
    """The run's vector rows, each with the inputs and outputs of its own vector; a
    step's row holds only the last vector's."""
    with StepsQuery(_data_dir=resolve_data_dir()) as q:
        return q.list_vectors_for_run(run_id, include_incomplete=True)


def input_key(row: Mapping[str, Any], name: str) -> tuple:
    """The vector an input was recorded on, and its name; the same for a reading's row."""
    vector = row.get("vector_index")
    return (
        row.get("step_path") or "",
        row.get("step_target"),
        row.get("step_retry") or 0,
        row.get("vector_outer_index"),
        vector,
        None if vector is None else row.get("vector_retry") or 0,
        name,
    )


def get_run_input_units(run_id: str) -> dict[tuple, str]:
    """The unit of each input that has one, by :func:`input_key`."""
    sql = (
        "SELECT step_path, step_target, step_retry, vector_outer_index, vector_index, "
        "vector_retry, name, unit FROM inputs "
        f"WHERE run_id = '{sql_escape(run_id)}' AND unit IS NOT NULL"
    )
    with StepsQuery(_data_dir=resolve_data_dir()) as q:
        rows = q._query_dicts(sql)  # noqa: SLF001 — documented escape hatch
    return {input_key(r, r["name"]): r["unit"] for r in rows}


def get_run_instruments(run_id: str) -> list[dict[str, Any]]:
    """The instruments the run recorded, also while it is still going."""
    with RunsQuery(_data_dir=resolve_data_dir()) as rq:
        return [view.model_dump() for view in rq.instruments(run_id)]


def get_launch_runs(run: RunSummary) -> list[RunSummary]:
    """The runs of the launch *run* belongs to (its session), in site order; *run* alone when
    it was launched alone."""
    if not run.session_id:
        return [run]
    with RunsQuery(_data_dir=resolve_data_dir()) as rq:
        rows = rq.list_for_session(str(run.session_id), include_incomplete=True)
    runs = [_run_row_to_summary(row) for row in rows]
    return sorted(runs, key=lambda r: (r.site_index or 0, str(r.started_at))) or [run]


def get_run_channels(runs: list[RunSummary], *, multi_site: bool) -> list[ChannelWithRecent]:
    """The channels the session of *runs* wrote, with recent samples. Sites of one launch share
    a session, so in a multi-site launch only the channels of these runs' sites are listed."""
    streams = list_channels_recent(session_id=str(runs[0].session_id))
    if not multi_site:
        return streams
    own = {"", *(r.site_name for r in runs), *(str(r.site_index) for r in runs)}
    return [s for s in streams if s.stream_key.site_label in own]


def get_run_events(run_ids: list[str], session_id: str, limit: int) -> list[dict[str, Any]]:
    """The runs' events, oldest first, with the events of their session that belong to no single
    run (the session's start, its instruments and channels); of the newest ``limit``."""
    store = EventStore.get_shared(resolve_data_dir())
    events = store.events(session_id=UUID(session_id), limit=limit)
    return [e for e in events if e.get("run_id") in (None, "", *run_ids)]


def get_run_warnings(run_ids: list[str]) -> list[dict[str, Any]]:
    """The ``warning.raised`` events of the runs, oldest first of each."""
    try:
        store = EventStore.get_shared(resolve_data_dir())
        return [
            event
            for run_id in run_ids
            for event in store.events(run_id=UUID(run_id), event_type="warning.raised")
        ]
    except Exception:  # noqa: BLE001 — the page is shown without them
        logger.warning("The warnings of runs %s could not be read", run_ids, exc_info=True)
        return []


def warnings_text(count: int) -> str:
    """How many warnings, as the run's page says it."""
    return f"{count} warning{'' if count == 1 else 's'}"


def load_artifact_ref(run_id: str, uri: str):
    """Resolve a measurement-output ref URI to its in-memory payload.

    UI-side counterpart of ``GET /api/runs/{run_id}/ref``: avoids an
    extra HTTP round-trip when the page is rendered in the same
    Python process as the API. Works while the run is still going: only a
    file kept beside an old run (``_ref/``) needs the run's own file.
    """
    from pathlib import Path

    from testerkit.data.backends.parquet import REF_PATH_PREFIX, load_ref

    backend = _results_backend()
    if uri.startswith("channel://"):
        # Resolve channel refs through the daemon's warm index, not an
        # ephemeral globbing store (req 2). ChannelClient.query matches
        # the channel_store.query() shape load_ref calls.
        with channel_query_client(channels_folder(backend.data_dir)) as client:
            return load_ref(uri, channel_store=client)
    if not uri.removeprefix("file://").startswith(REF_PATH_PREFIX):
        return load_ref(uri)
    run = backend.get_run(run_id)
    if run is None or not run.file_path:
        raise FileNotFoundError(f"Run {run_id!r} has no parquet file")
    return load_ref(uri, parquet_path=Path(run.file_path))


def resolve_link_notice(uri: str) -> LinkNotice | None:
    """The notice a ``channel://`` link resolves to (it names several streams), or ``None``:
    from the stream list alone, without loading the channel's samples."""
    backend = _results_backend()
    with channel_query_client(channels_folder(backend.data_dir)) as client:
        return link_notice(uri, client)


class LaunchSite(BaseModel):
    """One site of a launch, as the run's page shows it."""

    run_id: str
    site: str
    uut_serial: str = ""
    station: str = ""
    started_at: datetime | None = None
    ended_at: datetime | None = None
    outcome: str | None = None
    current_step: str = ""
    running_step: str = ""  # the step in flight, "" between steps
    steps_done: int = 0
    steps_total: int = 0


def get_launch_sites(launch_id: str) -> list[LaunchSite]:
    """The runs of one launch, one per site, in site order.

    A launch is its session: every site's run carries the launch id as its session id. The
    current step is the one in flight, else the last one that ended; progress counts the
    logical steps (a retry is the same step) that are done, skipped ones included, against
    those the run planned.
    """
    with RunsQuery() as rq:
        runs = rq.list_for_session(launch_id, include_incomplete=True)
    if not runs:
        return []
    with StepsQuery() as sq:
        steps = sq.list_for_session(launch_id, include_incomplete=True)
    return _launch_sites(runs, steps)


def get_runs_of_launches(launch_ids: list[str]) -> list[RunRow]:
    """Every run of these launches, running ones included; one read for all."""
    if not launch_ids:
        return []
    ids = ", ".join(f"'{sql_escape(i)}'" for i in launch_ids)
    with RunsQuery() as rq:
        found = rq._query_dicts(f"SELECT * FROM runs WHERE session_id IN ({ids})")  # noqa: SLF001
    return [RunRow(**r) for r in found]


def get_running_sites(run_ids: list[str]) -> list[LaunchSite]:
    """Where each of these runs is, as :func:`get_launch_sites` says it; one read for all."""
    if not run_ids:
        return []
    ids = ", ".join(f"'{sql_escape(r)}'" for r in run_ids)
    with RunsQuery() as rq:
        found = rq._query_dicts(f"SELECT * FROM runs WHERE run_id IN ({ids})")  # noqa: SLF001
    with StepsQuery() as sq:
        steps = sq._query_dicts(  # noqa: SLF001 — documented escape hatch
            "SELECT run_id, step_name, step_path, step_target, step_type, step_index, step_retry, "
            f"vector_index, started_at, ended_at, outcome FROM steps WHERE run_id IN ({ids}) "
            "ORDER BY step_index, step_retry"
        )
    return _launch_sites(
        [RunRow(**r) for r in found], [StepRow.model_construct(**s) for s in steps]
    )


def _launch_sites(runs: list[RunRow], steps: list[StepRow]) -> list[LaunchSite]:
    sites: list[LaunchSite] = []
    for run in sorted(runs, key=lambda r: r.site_index or 0):
        own = [
            s
            for s in steps
            if s.run_id == run.run_id and s.vector_index is None and s.step_type != "sequence"
        ]
        # One row per logical step: its latest attempt (a retry is the same step).
        latest: dict[tuple[str, str | None], Any] = {}
        for s in sorted(own, key=lambda row: row.step_retry or 0):
            latest[s.step_path or s.step_name or "", s.step_target] = s
        logical = list(latest.values())
        running = next((s for s in logical if s.started_at and not s.ended_at), None)
        ended = [s for s in own if s.ended_at]
        # A step skipped before it ran has an outcome but no end time; it is still done.
        done = [s for s in logical if s.ended_at or s.outcome is not None]
        current = running or (ended[-1] if ended else None)
        sites.append(
            LaunchSite(
                run_id=run.run_id or "",
                site=site_label(run.site_name, run.site_index),
                uut_serial=run.uut_serial_number or "",
                station=station_label(
                    name=run.station_name,
                    definition=run.station_definition,
                    serial_number=run.station_serial_number,
                ),
                started_at=run.started_at,
                ended_at=run.ended_at,
                outcome=run.outcome,
                current_step=(current.step_name or "") if current else "",
                running_step=(running.step_name or "") if running else "",
                steps_done=len(done),
                steps_total=len(logical),
            )
        )
    return sites


def get_running_runs() -> list[tuple[str, str]]:
    """Every run of the project's store that has not ended, wherever it was started, the
    earliest first, as ``(run id, session id)``."""
    sql = "SELECT run_id, session_id FROM runs WHERE ended_at IS NULL ORDER BY started_at"
    with RunsQuery() as q:
        rows = q._query_dicts(sql)  # noqa: SLF001 — documented escape hatch
    return [(str(r["run_id"]), str(r["session_id"] or "")) for r in rows]


def step_counts(run_ids: list[str]) -> dict[str, int]:
    """The number of steps of each run, a retried step once, as the run's page counts them.
    ``num_steps`` of a run counts every attempt."""
    if not run_ids:
        return {}
    ids = ", ".join(f"'{sql_escape(r)}'" for r in run_ids)
    sql = f"""
        SELECT run_id, COUNT(DISTINCT (step_path, step_target, vector_outer_index)) AS steps
        FROM steps WHERE run_id IN ({ids}) GROUP BY run_id
    """
    with StepsQuery() as q:
        rows = q._query_dicts(sql)  # noqa: SLF001 — documented escape hatch
    return {str(r["run_id"]): r["steps"] for r in rows}


def get_session_steps(session_id: str):
    """Return every step row across the session's sibling runs (typed)."""

    with StepsQuery() as q:
        return q.list_for_session(session_id)


def list_all_runs(
    limit: int = 100,
    *,
    offset: int = 0,
    include_incomplete: bool = False,
    phase: str | list[str] | None = None,
    part: str | list[str] | None = None,
    station: str | list[str] | None = None,
    lot: str | list[str] | None = None,
    profile: str | list[str] | None = None,
    outcome: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    serial: str | list[str] | None = None,
    without_part: bool = False,
    sort: tuple[str, bool] | None = None,
    instrument_role: str | list[str] | None = None,
    instrument_serial_number: str | list[str] | None = None,
    project_name: str | list[str] | None = None,
) -> list[RunSummary]:
    """List a page of runs for cross-run views (UUT history etc.).

    Sources from ``RunsQuery`` (typed) and adapts each ``RunRow``
    to the legacy ``RunSummary`` shape the UI's run-list page
    consumes. Same data, no parquet read.

    ``offset`` skips that many rows before returning ``limit``;
    used by Quasar's server-side pagination. Filter args
    (``phase`` / ``part`` / ``station`` / ``lot`` / ``outcome`` /
    ``since`` / ``until`` / ``serial``) pass through to :meth:`RunsQuery.list_recent`.
    """

    with RunsQuery() as q:
        rows = q.list_recent(
            limit=limit,
            offset=offset,
            include_incomplete=include_incomplete,
            test_phase=phase,
            uut_part_number=part,
            station_hostname=station,
            uut_lot_number=lot,
            profile_id=profile,
            outcome=outcome,
            since=since,
            until=until,
            uut_serial_number=serial,
            instrument_role=instrument_role,
            instrument_serial_number=instrument_serial_number,
            project_name=project_name,
            without_part=without_part,
            _sort=sort,
        )
    return [_run_row_to_summary(r) for r in rows]


def usage_stats_by(field: str) -> dict[str, dict[str, Any]]:
    """Aggregate run stats grouped by a ``RunRow`` field.

    Used by the configuration list pages (Stations, Parts,
    Fixtures, Instruments, Tests) to show "how busy is this entity"
    columns next to each row. Returns
    ``{value: {runs, passed, failed, last_run}}`` keyed by the
    grouped field's value (e.g. ``station_definition``).

    Skips runs where the grouped field is null. Aggregation is pushed
    into SQL so the daemon returns one row per distinct value — safe
    regardless of total run count.

    ``field`` must be a valid ``usage_stats`` group-by column; an invalid
    name raises ``ValueError`` — a programming error, surfaced rather than
    silently masked as "no data" (the failure mode that hid the parts bug).
    """

    with RunsQuery() as q:
        rows = q.usage_stats(field)

    return {
        r["value"]: {
            "runs": r.get("runs", 0),
            "passed": r.get("pass_count", 0),
            "failed": r.get("fail_count", 0),
            "errored": r.get("errored_count", 0),
            "last_run": r.get("last_run"),
        }
        for r in rows
        if r.get("value")
    }


def aggregate_run_stats(
    steps: list, measurements: list[dict], ended_runs: Collection[str] = ()
) -> dict[str, Any]:
    """Compute run-level stats from typed steps + flat measurement rows.

    ``steps`` is the typed ``list[StepRow]`` from the daemon's
    ``steps`` table — the step counts come straight
    from there so measurement-less runs render correct counts.
    Measurement counts come from the flat measurement parquet rows.
    ``ended_runs`` are the ids of the runs that are over: no step of theirs is running.

    Returned keys: total_measurements, passed_measurements,
    failed_measurements, total_steps, steps_by_outcome
    (``running`` and ``not_started`` beside the outcomes).
    """
    # Measurement rows key their outcome as ``measurement_outcome`` (the
    # ``measurements`` view column) — the same key the flat Measurements tab reads.
    # ``outcome`` is not a column on a measurement row, so it always missed → 0/0.
    total_measurements = len(measurements)
    failed_measurements = sum(1 for m in measurements if m.get("measurement_outcome") == "failed")
    passed_measurements = sum(1 for m in measurements if m.get("measurement_outcome") == "passed")

    last = last_attempts(steps)
    steps_by_outcome = Counter(step_status(s, run_ended=str(s.run_id) in ended_runs) for s in last)

    return {
        "total_measurements": total_measurements,
        "passed_measurements": passed_measurements,
        "failed_measurements": failed_measurements,
        "total_steps": len(last),
        "steps_by_outcome": steps_by_outcome,
    }


# -----------------------------------------------------------------------------
# Event / Channel Store Services
# -----------------------------------------------------------------------------
#
# Thin in-process adapters over the shared query implementations in
# ``testerkit.mcp.tools``. The HTTP API uses the same functions, so the
# operator UI and external clients see the same shapes.


def query_events(
    *,
    session_id: str | None = None,
    event_type: str | None = None,
    role: str | None = None,
    since: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:
    """Browse the event log with optional filters.

    Returns ``{"events": [...]}``, with ``next_cursor`` when there are older ones. See
    :func:`testerkit.mcp.tools.events_query` for filter semantics.
    """
    from testerkit.mcp.tools import events_query

    return events_query(
        session_id,
        event_type,
        role,
        since,
        limit,
        with_total=False,
        data_dir=resolve_data_dir(),
    )


def get_session(session_id: str) -> dict[str, Any] | None:
    """The ``SessionStarted`` event of one session, however old; ``None`` when there is none."""
    try:
        wanted = UUID(session_id)
    except ValueError:
        return None
    found = EventStore.get_shared(resolve_data_dir()).sessions(session_id=wanted)
    return found[0] if found else None


def query_sessions() -> dict[str, Any]:
    """List known sessions (``session.started`` events).

    Returns ``{"sessions": [...]}``, the newest 100. Each entry is a
    SessionStarted event dict — ``session_id``, ``client``,
    ``occurred_at``, ``station_hostname``, ``operator_name``, etc.
    See :func:`format_session_label` for the operator-readable
    one-liner the filter widgets render.
    """
    from testerkit.mcp.tools import sessions_query

    return sessions_query(with_total=False, data_dir=resolve_data_dir())


def list_channels() -> list[ChannelDescriptor]:
    """The channel registry's streams, one descriptor per stream and kind."""
    from testerkit.mcp.tools import list_channel_streams

    return list_channel_streams(data_dir=resolve_data_dir())


def list_channels_recent(
    *, last_n: int = 50, session_id: str | None = None
) -> list[ChannelWithRecent]:
    """The channel registry's streams plus recent samples, per stream and kind.

    Used by the operator UI to render sparkline cells and a live-
    updating "Latest" column. ``last_n`` caps the per-stream sample
    count returned (default 50 — enough for a sparkline trace). With
    ``session_id``, only what that session wrote.
    """
    from testerkit.mcp.tools import recent_channel_streams

    return recent_channel_streams(last_n=last_n, session_id=session_id, data_dir=resolve_data_dir())


def list_stream_kinds(channel_id: str) -> list[SessionStream]:
    """What each session wrote on each stream of the name."""
    from testerkit.mcp.tools import list_stream_kinds as tool

    return tool(channel_id, data_dir=resolve_data_dir())


def list_stream_writers(
    channel_id: str, session_id: str | None = None
) -> list[tuple[str, str, str]]:
    """Every ``(session_id, wiring tag, writer_key)`` that stored a sample of the name."""
    from testerkit.mcp.tools import list_stream_writers as tool

    return tool(channel_id, session_id, data_dir=resolve_data_dir())


def query_channel(
    channel_id: str,
    *,
    session_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    wiring: WiringFilter | None = None,
    kind: str | None = None,
) -> ChannelQueryResult:
    """Query data for one channel name with optional filters / M4 display reduction.

    Each row is a dict matching the channel's Arrow schema (timestamp + value /
    samples + source_method + session_id + sample_offset). ``wiring`` narrows a
    name read through several wirings; a name that still matches several streams
    comes back as ``streams``, one per wiring (see :class:`ChannelQueryResult`).
    """
    from testerkit.mcp.tools import query_channel_streams

    return query_channel_streams(
        channel_id,
        session_id=session_id,
        since=since,
        until=until,
        last_n=last_n,
        max_points=max_points,
        wiring=wiring,
        kind=kind,
        data_dir=resolve_data_dir(),
    )


# -----------------------------------------------------------------------------
# FileStore Services
# -----------------------------------------------------------------------------


def files_dir_exists() -> bool:
    """Whether the files folder of this data folder is there to be listed.

    Lets the operator UI distinguish "no artifacts written yet"
    (directory exists, empty walk) from "files directory not found"
    (directory missing — possible data wipe, misconfigured data_dir,
    or fresh project that has never written a FileStore artifact).
    The two surfaces want different empty-state copy.

    A configured files backend is not asked: a page must not wait for a share or a
    server. The files service searches it, and answers with what it found.
    """
    files_dir = files_folder(resolve_data_dir())
    return files_place(files_dir) != files_dir.resolve().as_uri() or files_dir.exists()


def list_recent_files(*, limit: int = 200) -> list[dict[str, Any]]:
    """Return artifact descriptors from the files catalog daemon, newest first.

    Each descriptor: ``{"uri", "session_id", "filename", "mime",
    "extension", "size_bytes", "created_at", "attributes"}``, up to
    ``limit`` most-recent artifacts. Reads through the daemon's warm
    catalog (req 2) — never a directory walk — so it works identically
    against a local or remote blob backend. Returns an empty list when
    the files dir doesn't exist yet (nothing has been written).
    """
    return list_files_and_streams(limit=limit)[0]


def list_files_and_streams(
    *, limit: int = 200
) -> tuple[list[dict[str, Any]], list[FileStream] | None]:
    """The :func:`list_recent_files` descriptors and the streams that are open or were not
    closed, read from the files service in one answer. The streams are ``None`` when they
    are not known now."""
    files_dir = files_folder(resolve_data_dir())
    if not files_dir_exists():
        return [], []
    rows, streams = list_with_streams(files_dir, ListingQuery(limit=limit))
    entries = [
        {
            "uri": r["uri"],
            "session_id": r["session_id"],
            "filename": r["name"],
            "mime": r["mime"],
            "extension": r["extension"],
            "size_bytes": r["size_bytes"],
            "created_at": r["created_at"],
            "attributes": json.loads(r["attributes"]) if r["attributes"] else {},
        }
        for r in rows
    ]
    return entries, streams


def list_file_streams(
    *, session_id: str | None = None, run_id: str | None = None
) -> list[FileStream] | None:
    """The files that ``files.stream`` wrote or writes in a session or run; ``None`` when
    they are not known now."""
    files_dir = files_folder(resolve_data_dir())
    if not files_dir_exists():
        return []
    return list_with_streams(files_dir, ListingQuery(session_id=session_id, run_id=run_id))[1]


# -----------------------------------------------------------------------------
# Yield Services
# -----------------------------------------------------------------------------
