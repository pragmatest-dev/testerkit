"""MCP tool implementations - 5 consolidated tools.

Tools:
- testerkit: Unified CRUD (init, list, get, save, read)
- testerkit_discover: Scan for VISA instruments
- testerkit_match: Check compatibility
- testerkit_run: Start a run (and testerkit_run_status: its progress)
- testerkit_open: Get browser URL
"""

import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from types import UnionType
from typing import (
    TYPE_CHECKING,
    Annotated,
    Any,
    Literal,
    Union,
    cast,
    get_args,
    get_origin,
)
from uuid import UUID

from pydantic import BaseModel, RootModel, TypeAdapter, ValidationError

from testerkit.analysis.measurement_facets import ReadingChoice
from testerkit.api.config_lists import (
    asset_row,
    list_assets_response,
    list_fixtures_response,
    list_instruments_response,
    list_parts_response,
    list_profiles_response,
    list_sequences_response,
    list_stations_response,
    profile_detail,
)
from testerkit.api.models import LaunchRequest, PromptAnswerRequest
from testerkit.api.params import (
    ENTITY_TYPES,
    OPEN_PAGES,
    PROJECT_ACTIONS,
    SAVEABLE_TYPES,
    IsoTime,
    MetricsAction,
    RunsAction,
    StepsAction,
)
from testerkit.api.prompts.service import (
    PromptRefused,
    answer_prompt,
    get_prompt,
    list_prompts,
)
from testerkit.api.responses import (
    FixtureResponse,
    InstrumentResponse,
    PartResponse,
    SequenceResponse,
    StationResponse,
    StepsListResponse,
    StepsTreeResponse,
    definition_response,
    with_id,
)
from testerkit.api.run_status import status_of_run
from testerkit.api.runner import get_runner, served_project_root
from testerkit.cli.docs_cmd import docs_page_text
from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError, ImpossibleValue, did_you_mean
from testerkit.data.channels.models import (
    ChannelDescriptor,
    ChannelKind,
    ChannelQueryResult,
    ChannelRecent,
    ChannelStreamData,
    ChannelTypeError,
    ChannelWithRecent,
    SessionStream,
    StreamKey,
    WiringFilter,
    parse_channel_kind,
)
from testerkit.data.data_dir import channels_folder, files_folder, project_data_dir
from testerkit.data.files import run_file_store
from testerkit.data.index_wait import IndexNotReadyError
from testerkit.data.models import Outcome, ensure_utc
from testerkit.data.page_cursor import decode_cursor, encode_cursor
from testerkit.execution.role_clashes import station_save_warnings
from testerkit.execution.sequence import missing_test_warnings
from testerkit.execution.test_source import source_loader
from testerkit.matching.service import (
    MatchAllResponse,
    find_all_station_matches,
    station_match_report,
)
from testerkit.models.asset import AssetFile, asset_kind
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import (
    DefinitionProblemResponse,
    NotFoundProblem,
    RequestNotValidResponse,
    config_error_from_validation,
    is_problem,
    problem,
)
from testerkit.models.definition_files import SaveResult
from testerkit.models.instrument import SearchProblem
from testerkit.models.names_and_units import (
    find_project_root,
    project_folder,
    project_root_for,
)
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import CLEARABLE_KEYS, Clearable, SequenceConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.renamed import METRICS_ACTIONS
from testerkit.serve_state import running_serve
from testerkit.store import (
    ASSET_MODELS,
    NEW_FILE,
    StaleVersionError,
    UnwritableChangeError,
    check_asset_save,
    check_instrument_types,
    copy_instrument_template,
    definition_file,
    definition_snapshot,
    file_content,
    file_version,
    find_definition_file,
    get_asset,
    get_catalog_entry,
    get_fixture,
    get_part,
    get_sequence,
    get_station,
    id_key_error,
    list_stations,
    load_asset,
    load_catalog_entry,
    load_fixture,
    load_part,
    load_profile,
    load_sequence,
    load_station,
    load_strict,
    merge_definition,
    read_yaml,
    save_asset,
    save_catalog_entry,
    save_fixture,
    save_part,
    save_profile,
    save_sequence,
    save_station,
)
from testerkit.utils.enum_meta import lookup_enum as _lookup_enum_fn
from testerkit.utils.enum_meta import render_enum_reference as _render_enum_reference_fn

if TYPE_CHECKING:
    from testerkit.data.event_store import EventStore

logger = logging.getLogger(__name__)


# =============================================================================
# UTC timestamp normalization
# =============================================================================


def _parse_utc_timestamp(value: str) -> datetime:
    """Parse an ISO/RFC3339 timestamp string and return a UTC-aware datetime.

    MCP is a machine/agent contract — the server is UTC-only and never
    interprets bare inputs as local time.  Rules:

    - A value with an explicit offset (e.g. ``"2024-01-01T12:00:00+05:30"``,
      ``"2024-01-01T12:00:00Z"``) is converted to UTC.
    - A bare/naive value (e.g. ``"2024-01-01T12:00:00"``) is treated as UTC
      and stamped with ``tzinfo=UTC`` without shifting the wall-clock value.

    Args:
        value: ISO 8601 / RFC 3339 timestamp string.

    Returns:
        UTC-aware :class:`datetime`.

    Raises:
        ValueError: If ``value`` cannot be parsed by :func:`datetime.fromisoformat`.
    """
    return ensure_utc(datetime.fromisoformat(value))


# =============================================================================
# Project root management
# =============================================================================


def get_project_root(project: str | None = None) -> Path:
    """Get the project root path.

    Args:
        project: Explicit project path; a folder inside a project names that project.
            If None, the project folder, else cwd.

    Returns:
        Resolved project root path.
    """
    if project:
        given = Path(project).expanduser().resolve()
        # A path that is no folder stays as typed: it is reported, not read as its parent.
        return (find_project_root(given) if given.is_dir() else None) or given
    return project_folder() or Path.cwd()


# =============================================================================
# Tool 1: testerkit (unified CRUD)
# =============================================================================


def _lookup_enum(term: str) -> dict[str, Any]:
    """Look up enum value by abbreviation."""
    if not term:
        return problem(
            400,
            "Provide a term via 'id' parameter, "
            "e.g. testerkit_project(action='lookup_enum', id='FRES')",
        )

    results = _lookup_enum_fn(term)
    if not results:
        return {"term": term, "candidates": [], "message": f"No matches for '{term}'"}

    return {
        "term": term,
        "candidates": [
            {
                "enum_value": r.enum_value,
                "enum_type": r.enum_type,
                "name": r.name,
                "instrument_classes": r.instrument_classes,
                "matched_on": r.matched_on,
            }
            for r in results
        ],
    }


def _enum_reference() -> dict[str, Any]:
    """Return full enum reference as markdown."""
    return {"markdown": _render_enum_reference_fn()}


def testerkit_tool(
    action: str,
    type: str | None = None,
    id: str | None = None,
    path: str | None = None,
    content: dict[str, Any] | None = None,
    create: bool = True,
    scaffold: bool = True,
    project: str | None = None,
    test_phase: str | None = None,
    sequence: str | None = None,
    template: str | None = None,
    include_incomplete: bool = False,
    version: str | None = None,
    preview: bool = False,
) -> dict[str, Any]:
    """Unified CRUD operations dispatcher.

    Args:
        project: Project root path. Required for list/get/save/read/new/validate actions
                 (``read`` of a ``docs:`` page needs none).
                 For init action, use 'path' parameter instead.
        template: With ``new`` of an ``instrument``: the shipped generic definition to copy
                  (``generic_dmm``); ``id`` is the new definition's name.
        test_phase: With ``list`` of ``profile``: only profiles of this phase.
        sequence: With ``list`` of ``profile``: only profiles of this sequence.
        include_incomplete: With ``get`` of ``run``: also the steps that are running or have not
                            started.
        version: With ``save`` over an existing file: the ``version`` that ``get`` returned.
        preview: With ``save``: return the diff and write nothing.
    """
    if action not in PROJECT_ACTIONS:
        return problem(400, f"Unknown action '{action}'. Valid: {list(PROJECT_ACTIONS)}")

    if action == "lookup_enum":
        return _lookup_enum(id or path or "")

    if action == "enum_reference":
        return _enum_reference()

    if action == "init":
        return _init_project(path, create, scaffold)

    if action == "read" and path and path.startswith(DOCS_PREFIX):
        return _read_docs_page(path.removeprefix(DOCS_PREFIX))

    # All other actions require project parameter
    if not project:
        return problem(
            400,
            f"action='{action}' requires 'project' parameter"
            " - use the path from testerkit_project(action='init')",
        )

    if action == "list":
        if not type:
            return problem(400, "action='list' requires 'type' parameter")
        return _list_entities(type, project, test_phase, sequence)
    elif action == "get":
        if not type:
            return problem(400, "action='get' requires 'type' parameter")
        if not id:
            return problem(400, "action='get' requires 'id' parameter")
        return _get_entity(type, id, project, include_incomplete)
    elif action == "save":
        if not type:
            return problem(400, "action='save' requires 'type' parameter")
        if not id:
            return problem(400, "action='save' requires 'id' parameter")
        if not content:
            return problem(400, "action='save' requires 'content' parameter")
        return _save_entity(type, id, content, project, version, preview)
    elif action == "read":
        if not path:
            return problem(400, "action='read' requires 'path' parameter")
        return _read_file(path, project)
    elif action == "new":
        if type != "instrument":
            return problem(400, "action='new' requires type='instrument'")
        if not template:
            return problem(400, "action='new' requires 'template' parameter (e.g. generic_dmm)")
        return _new_instrument(template, id, project)
    elif action == "validate":
        return _validate_path(path, project)

    return problem(501, "Not implemented")


DOCS_PREFIX = "docs:"


def _read_docs_page(page: str) -> dict[str, Any]:
    """A shipped docs page by its path under ``docs/`` (what ``testerkit docs show`` prints)."""
    text = docs_page_text(page)
    if text is None:
        return problem(404, f"No docs page {page!r}")
    return {"type": "docs", "path": f"{DOCS_PREFIX}{page}", "content": text}


def _new_instrument(template: str, name: str | None, project: str) -> dict[str, Any]:
    """Copy a shipped generic definition to ``instruments/<name>.yaml``."""
    try:
        target = copy_instrument_template(template, name, project_root=get_project_root(project))
    except ConfigError as exc:
        return definition_problem(exc)
    root = get_project_root(project)
    return {
        "success": True,
        "id": target.stem,
        "path": target.relative_to(root).as_posix(),
        "template": template,
    }


def _validate_path(path: str | None, project: str) -> dict[str, Any]:
    """What ``testerkit validate --json`` returns for *path*, checked against the project root.

    Leaving *path* out checks the whole project, the same files as ``testerkit validate --json``
    with no paths: the definition folders and ``testerkit.yaml``.
    ``{"files": [{"file", "status", "errors", "warnings", "notes"}], "passed": n, "failed": n}``.
    """
    root = get_project_root(project)
    if path is None or not path.strip():
        report = validate_project(root)
        return report.model_dump(
            mode="json", exclude_none=True, exclude={"files": {"__all__": {"previews"}}}
        )
    target = (root / path).resolve()
    if not target.is_relative_to(root.resolve()):
        return problem(422, "Path must be within project directory")
    if not target.exists():
        return problem(404, f"File not found: {path}")
    report = validate_project(root, [target])
    return report.model_dump(
        mode="json", exclude_none=True, exclude={"files": {"__all__": {"previews"}}}
    )


# =============================================================================
# Init project
# =============================================================================


def _init_project(
    path: str | None = None,
    create: bool = True,
    scaffold: bool = True,
) -> dict[str, Any]:
    """Initialize or switch to a project directory.

    Uses shared scaffolding from testerkit.init for consistency with CLI.
    """
    from testerkit.init import get_project_contents, init_project

    # If no path, report current status
    if path is None:
        root = Path.cwd()  # what `init` with this path would set up
        contents = []
        if root.exists():
            for item in sorted(root.iterdir()):
                if not item.name.startswith("."):
                    contents.append(
                        {
                            "name": item.name,
                            "type": "dir" if item.is_dir() else "file",
                        }
                    )

        return {
            "project_root": str(root),
            "contents": contents,
            "message": (
                f"Current directory: {root}. Use action='init' with path to initialize a project."
            ),
        }

    project_path = Path(path).expanduser().resolve()

    if create and not project_path.exists():
        project_path.mkdir(parents=True)

    if not project_path.exists():
        return problem(422, f"Path does not exist: {path}")

    if not project_path.is_dir():
        return problem(422, f"Path is not a directory: {path}")

    created_dirs: list[str] = []
    created_files: list[str] = []

    if scaffold:
        # Use shared scaffolding logic
        result = init_project(project_path, git=True)
        created_dirs = result["created_dirs"]
        created_files = result["created_files"]

    # List contents
    contents = get_project_contents(project_path)

    return {
        "success": True,
        "project_root": str(project_path),
        "created_directories": created_dirs,
        "created_files": created_files,
        "contents": contents,
        "message": f"Project initialized at {project_path}",
        "next_steps": [
            "Run 'uv sync' to install dependencies",
            "Use testerkit_project(action='read', path='template:test') to see test pattern",
            "Create a part with testerkit_project(action='save', type='part', ...)",
        ],
    }


# =============================================================================
# List entities
# =============================================================================


def _request_not_valid(exc: ValidationError) -> dict[str, Any]:
    """A request model that did not validate: the HTTP body handler's 422 object (Y144)."""
    return RequestNotValidResponse.from_validation_errors(exc.errors()).model_dump(mode="json")


def definition_problem(exc: ConfigError) -> dict[str, Any]:
    """A definition the tool needs did not load: the HTTP routes' 422 problem object."""
    return DefinitionProblemResponse.from_error(exc).body()


def _list_entities(
    entity_type: str,
    project: str,
    test_phase: str | None = None,
    sequence: str | None = None,
) -> dict[str, Any]:
    """List entities of a given type.

    Config kinds list every definition file found; ``problems`` (always present)
    names each file that did not load. Each returns the HTTP list route's object
    (``{"<kind>": [...], "problems": [...]}``).
    """
    if entity_type not in ENTITY_TYPES:
        return problem(400, f"Unknown type '{entity_type}'. Valid: {ENTITY_TYPES}")

    if entity_type == "run":
        items = _list_runs(project)
        return {"type": entity_type, "count": len(items), "items": items}

    root = get_project_root(project)
    # Kinds with an HTTP list route call the route's own function and return its object (Y144).
    if entity_type == "station":
        return list_stations_response(root).model_dump(mode="json")
    if entity_type == "part":
        return list_parts_response(root).model_dump(mode="json")
    if entity_type == "sequence":
        return list_sequences_response(root).model_dump(mode="json")
    if entity_type == "asset":
        return list_assets_response(root).model_dump(mode="json")
    if entity_type == "fixture":
        return list_fixtures_response(root).model_dump(mode="json")
    if entity_type == "instrument":
        return list_instruments_response(root).model_dump(mode="json")
    return list_profiles_response(root, test_phase, sequence).model_dump(mode="json")


def _list_runs(project: str) -> list[dict[str, Any]]:
    """List recent test runs (typed RunRow rows from RunsQuery)."""
    from testerkit.analysis.runs_query import RunsQuery

    q = RunsQuery(_data_dir=_resolve_data_dir(project))
    try:
        return [
            r.model_dump(exclude={"file_path"})
            for r in q.list_recent(limit=50, include_incomplete=True)
        ]
    finally:
        q.close()


# =============================================================================
# Get entity
# =============================================================================


def _get_entity(
    entity_type: str, id: str, project: str, include_incomplete: bool = False
) -> dict[str, Any]:
    """Get full details of an entity."""
    if entity_type not in ENTITY_TYPES:
        return problem(400, f"Unknown type '{entity_type}'. Valid: {ENTITY_TYPES}")

    handlers = {
        "station": _get_station,
        "part": _get_part,
        "sequence": _get_sequence,
        "fixture": _get_fixture,
        "instrument": _get_catalog_entry,
        "asset": _get_asset,
        "profile": _get_profile,
        "run": partial(_get_run, include_incomplete=include_incomplete),
    }
    try:
        result = handlers[entity_type](id, project)
    except ConfigError as exc:
        return definition_problem(exc)

    # Every kind returns exactly the HTTP get body; errors pass through (Y173, Y144).
    return result


def _get_station(station_id: str, project: str) -> dict[str, Any]:
    """Get station configuration."""
    root = get_project_root(project)
    with definition_snapshot("stations", station_id, project_root=root) as version:
        station = get_station(station_id, project_root=root)
        if station is None:
            return problem(404, f"Station '{station_id}' not found")
        body = definition_response(StationResponse, "station", station, root, version=version)
    return body.model_dump(mode="json")


def _get_part(part_id: str, project: str) -> dict[str, Any]:
    """Get part specification from parts/{part_id}.yaml."""
    root = get_project_root(project)
    with definition_snapshot("parts", part_id, project_root=root) as version:
        part = get_part(part_id, project_root=root)
        if part is None:
            return problem(404, f"Part '{part_id}' not found")
        body = definition_response(PartResponse, "part", part, root, version=version)
    return body.model_dump(mode="json")


def _get_profile(profile_id: str, project: str) -> dict[str, Any]:
    """Get a profile (the model the HTTP route returns)."""
    entry = profile_detail(profile_id, get_project_root(project))
    if entry is None:
        return problem(404, f"Profile '{profile_id}' not found")
    return entry.model_dump(mode="json")


def _get_sequence(sequence_id: str, project: str) -> dict[str, Any]:
    """Get a sequence (the model the HTTP route returns)."""
    root = get_project_root(project)
    with definition_snapshot("sequences", sequence_id, project_root=root) as version:
        sequence = get_sequence(sequence_id, project_root=root)
    if sequence is None:
        return problem(404, f"Sequence '{sequence_id}' not found")
    return with_id(SequenceResponse, sequence, version=version).model_dump(mode="json")


def _get_fixture(fixture_id: str, project: str) -> dict[str, Any]:
    """Get fixture configuration."""
    root = get_project_root(project)
    with definition_snapshot("fixtures", fixture_id, project_root=root) as version:
        fixture = get_fixture(fixture_id, project_root=root)
        if fixture is None:
            return problem(404, f"Fixture '{fixture_id}' not found")
        body = definition_response(FixtureResponse, "fixture", fixture, root, version=version)
    return body.model_dump(mode="json")


def _get_catalog_entry(entry_id: str, project: str) -> dict[str, Any]:
    """Get a catalog entry by type or ID."""
    root = get_project_root(project)
    entry = get_catalog_entry(entry_id, project_root=root)
    if entry is None:
        return problem(404, f"Instrument definition '{entry_id}' not found")
    # *entry_id* may be a type: the version is of the file of the entry found.
    with definition_snapshot("instruments", entry.id, project_root=root) as version:
        entry = get_catalog_entry(entry.id, project_root=root) or entry
        body = definition_response(InstrumentResponse, "instrument", entry, root, version=version)
    return body.model_dump(mode="json")


def _get_asset(asset_id: str, project: str) -> dict[str, Any]:
    """Get an asset by file name, or by serial number when only one asset has it."""
    root = get_project_root(project)
    result = get_asset(asset_id, project_root=root)
    if not result:
        return problem(404, f"Asset '{asset_id}' not found")
    with definition_snapshot("assets", result.id, project_root=root) as version:
        result = get_asset(result.id, project_root=root) or result
    return asset_row(result, version).model_dump(mode="json")


def _get_run(run_id: str, project: str, include_incomplete: bool = False) -> dict[str, Any]:
    """Get test run details — typed run+steps+measurements composition."""
    from testerkit.api.schemas import load_run_view

    data_dir = str(_resolve_data_dir(project))
    view = load_run_view(run_id, include_incomplete=include_incomplete, data_dir=data_dir)
    if view is None:
        return problem(404, f"Run '{run_id}' not found")
    return view.model_dump(mode="json")


# =============================================================================
# Save entity
# =============================================================================


def _validate_against_schema(
    entity_type: str,
    entity_id: str,
    content: dict[str, Any],
) -> list[tuple[tuple[str, ...], str]]:
    """Validate content against the Pydantic model for this entity type.

    The id comes from the save call (the file name), not the content, so it
    is supplied here the same way the save path supplies it. Content with an
    ``id`` key is refused: a definition or asset has none; the file name is the id.
    Returns ``(path, message)`` pairs, the path being the field inside ``content`` as
    segments (empty when the error has no field); the list is empty if valid.
    """
    from testerkit.schema_export import SCHEMA_MAP, FileType

    model = SCHEMA_MAP.get(cast(FileType, entity_type))
    if model is None:
        return []  # No schema for this type (e.g. test)
    if "id" in content:
        return [((), str(id_key_error(entity_id)))]
    if entity_type == "asset":
        try:
            asset_kind(content)
        except ConfigError as exc:
            return [((), str(exc))]

    try:
        # A profile has no ``id`` field: its file name is its name.
        model.model_validate(content if entity_type == "profile" else {"id": entity_id} | content)
        return []
    except ValidationError as e:
        return [(tuple(str(loc) for loc in err["loc"]), err["msg"]) for err in e.errors()]


@dataclass(frozen=True)
class _SaveKind:
    """How one kind of definition file is read and saved."""

    folder: str
    model: Any
    load: Callable[[Path], Any]
    save: Callable[..., SaveResult]
    keyed_maps: tuple[str, ...] = ()


_SAVE_KINDS: dict[str, _SaveKind] = {
    "station": _SaveKind(
        "stations", StationDefinition, load_station, save_station, ("instruments",)
    ),
    "part": _SaveKind(
        "parts",
        PartDefinition,
        load_part,
        save_part,
        ("pins", "signal_groups", "characteristics"),
    ),
    "sequence": _SaveKind("sequences", SequenceConfig, load_sequence, save_sequence),
    "fixture": _SaveKind(
        "fixtures",
        FixtureDefinition,
        load_fixture,
        save_fixture,
        ("connections", "instruments"),
    ),
    "instrument": _SaveKind(
        "instruments",
        InstrumentDefinition,
        load_catalog_entry,
        save_catalog_entry,
        ("channels", "attributes"),
    ),
    "profile": _SaveKind("profiles", ProfileConfig, load_profile, save_profile),
    "asset": _SaveKind("assets", AssetFile, load_asset, save_asset),
}


def _type_options(annotation: Any) -> list[Any]:
    """The types an annotation admits, with ``Annotated``, unions and root models opened."""
    origin = get_origin(annotation)
    if origin is Annotated:
        return _type_options(get_args(annotation)[0])
    if origin in (Union, UnionType):
        return [option for arg in get_args(annotation) for option in _type_options(arg)]
    if isinstance(annotation, type) and issubclass(annotation, RootModel):
        return _type_options(annotation.model_fields["root"].annotation)
    return [annotation]


def _entry_type(annotation: Any, key: str) -> tuple[Any, bool]:
    """The type of *key* in a mapping typed *annotation*, and whether ``null`` is content
    there: an entry of a map whose values may be null, or a key a ``null`` clears an inherited
    setting through."""
    options = _type_options(annotation)
    for option in options:
        if isinstance(option, type) and issubclass(option, BaseModel):
            if key in option.model_fields:
                clears = issubclass(option, Clearable) and key in CLEARABLE_KEYS
                return option.model_fields[key].annotation, clears
    for option in options:
        if get_origin(option) is dict:
            value = get_args(option)[1]
            admits = _type_options(value)
            return value, Any in admits or type(None) in admits
    return Any, Any in options


def _merge_patch(current: Any, patch: Any, annotation: Any) -> Any:
    """*current* changed by *patch*: a key left out stays, mappings merge key by key and
    anything else, a list included, is replaced. ``null`` removes a key (RFC 7386), except
    where *annotation*, the type of the mapping, makes it content: there it is written."""
    if not isinstance(patch, dict):
        return patch
    result = dict(current) if isinstance(current, dict) else {}
    for key, value in patch.items():
        entry, null_is_content = _entry_type(annotation, key)
        if value is not None:
            result[key] = _merge_patch(result.get(key), value, entry)
        elif null_is_content:
            result[key] = None
        else:
            result.pop(key, None)
    return result


# What get adds to a definition's content.
_GET_ONLY = {
    "station": ("files", "version"),
    "part": ("files", "version"),
    "fixture": ("files", "version"),
    "instrument": ("files", "version"),
    "sequence": ("version",),
    "asset": ("kind", "version"),
    "profile": ("steps", "keys", "version"),
}


def _computed_values(data: Any) -> Iterator[tuple[type[BaseModel], str, Any]]:
    """Every computed field below *data*, a model, with the value get shows for it."""
    if isinstance(data, BaseModel):
        dumped = data.model_dump(mode="json")
        for key in type(data).model_computed_fields:
            yield type(data), key, dumped[key]
        for key in type(data).model_fields:
            yield from _computed_values(getattr(data, key))
    elif isinstance(data, (dict, list, tuple)):
        for item in data.values() if isinstance(data, dict) else data:
            yield from _computed_values(item)


def _without_computed(
    content: Any, annotation: Any, shown: list[tuple[type[BaseModel], str, Any]]
) -> Any:
    """*content*, typed *annotation*, without the computed fields that hold a *shown* value."""
    options = _type_options(annotation)
    if isinstance(content, list):
        item = next((get_args(o)[0] for o in options if get_origin(o) is list), Any)
        return [_without_computed(x, item, shown) for x in content]
    if not isinstance(content, dict):
        return content
    models = [o for o in options if isinstance(o, type) and issubclass(o, BaseModel)]
    return {
        key: _without_computed(value, _entry_type(annotation, key)[0], shown)
        for key, value in content.items()
        if not any((model, key, value) in shown for model in models)
    }


def _without_get_fields(
    entity_type: str, id: str, content: dict[str, Any], project: str
) -> dict[str, Any]:
    """*content* without what get added to it, so what get returned can be sent back.

    An ``id`` equal to the one being saved and a get-only field equal to what get returns
    now are dropped; any other value stays and is refused by the schema.
    """
    result = dict(content)
    if result.get("id") == id:
        del result["id"]
    added = [key for key in _GET_ONLY[entity_type] if key in result]
    if added:
        body = _get_entity(entity_type, id, project)
        if not is_problem(body):
            for key in added:
                if result[key] == body.get(key):
                    del result[key]
            if entity_type == "profile" and set(result) == {"config"}:
                result = result["config"]
    kind = _SAVE_KINDS[entity_type]
    root = get_project_root(project)
    path = definition_file(kind.folder, id, project_root=root)
    if path is not None:
        shown = list(_computed_values(load_strict(kind.load, path)))
        if shown:
            result = _without_computed(result, kind.model, shown)
    return result


def _current_content(
    kind: _SaveKind, path: Path | None, content: dict[str, Any], root: Path
) -> dict[str, Any]:
    """What *content* is applied on top of: the definition as it loads now.

    A ``base:`` the file does not already name brings that definition's values in under
    what the file itself holds, so a new file built on a base inherits them.
    """
    current = {} if path is None else file_content(load_strict(kind.load, path))
    base = content.get("base")
    if not kind.keyed_maps or not base:
        return current
    own = {} if path is None else read_yaml(path)
    if own.get("base") == base:
        return current
    base_file = find_definition_file(root / kind.folder, str(base))
    if base_file is None:
        return current  # the save reports the base that does not exist
    base_data = file_content(load_strict(kind.load, base_file))
    return merge_definition(base_data, own, kind.keyed_maps)


def _impossible_value(
    kind: _SaveKind, entity_type: str, path: Path, id: str, content: dict[str, Any]
) -> ImpossibleValue | None:
    """The value of *content* that can never be right, in the words ``validate`` uses for it
    in the file; ``path`` is the file, or the folder a new one goes to."""
    if entity_type == "profile" or "id" in content:
        return None
    path = path if path.suffix else path / f"{id}.yaml"
    try:
        model = kind.model
        if entity_type == "asset":
            model = ASSET_MODELS[asset_kind(content)]
        with project_root_for(path):
            model.model_validate({"id": id} | content)
    except ValidationError as exc:
        found = config_error_from_validation(exc, path)
        return found if isinstance(found, ImpossibleValue) else None
    except ConfigError:
        return None  # the schema check below says what is wrong
    return None


def _asset_file(content: dict[str, Any], id: str, root: Path) -> Path | None:
    """The file an asset save would write when none is named *id*: the file of the same
    definition and serial number, if *content* states both."""
    if _validate_against_schema("asset", id, content):
        return None
    asset = AssetFile.model_validate({"id": id} | content).root
    result = save_asset(asset, project_root=root, preview=True)
    return result.path if result.version is not None else None


def _save_definition(
    entity_type: str,
    id: str,
    content: dict[str, Any],
    project: str,
    version: str | None,
    preview: bool,
) -> dict[str, Any]:
    """Apply *content* to a definition, profile or asset and save it."""
    kind = _SAVE_KINDS[entity_type]
    root = get_project_root(project)
    path = definition_file(kind.folder, id, project_root=root)
    content = _without_get_fields(entity_type, id, content, project)
    if path is None and entity_type == "asset":
        path = _asset_file(content, id, root)

    if version is not None and (path is None or file_version(path) != version):
        return problem(
            409,
            f"The {entity_type} {id!r} changed or was removed since it was read; nothing was "
            "written. Read the file again (get returns `version`) and repeat the change.",
        )
    if path is not None and version is None and not preview:
        return problem(
            422,
            f"{path} exists; nothing was written. Read it again and send the `version` that "
            "get returns.",
        )

    expected = NEW_FILE if path is None else version
    current = _current_content(kind, path, content, root)
    if entity_type == "sequence":
        content = SequenceConfig.in_word_of(content, current)
    merged = _merge_patch(current, content, kind.model)
    impossible = _impossible_value(kind, entity_type, path or root / kind.folder, id, merged)
    if impossible is not None:
        return definition_problem(impossible)
    schema_errors = _validate_against_schema(entity_type, id, merged)
    if schema_errors:
        return RequestNotValidResponse.from_errors(
            schema_errors,
            pointer_root=("content",),
            detail_prefix=f"Content does not match the {entity_type} schema",
        ).model_dump(mode="json")

    warnings: list[str] = []
    if entity_type == "profile":
        profile = ProfileConfig.model_validate(merged)
        result = save_profile(id, profile, project_root=root, version=expected, preview=preview)
    else:
        # An asset already on disk keeps its file name as its id.
        name = path.stem if path is not None else id
        model = kind.model.model_validate({"id": name} | merged)
        if entity_type == "asset":
            model = model.root
            check_asset_save(model, project_root=root)
        elif entity_type == "station":
            warnings = check_instrument_types(model.instruments)
        result = kind.save(model, project_root=root, version=expected, preview=preview)
        if entity_type == "station" and not preview:
            warnings += station_save_warnings(id, root)
        elif entity_type == "sequence":
            # Read, not imported: the server runs none of the project's code to say this.
            warnings = missing_test_warnings(model, result.path, source_loader(root))

    response: dict[str, Any] = {
        "success": True,
        "id": result.path.stem if entity_type == "asset" else id,
        "path": str(result.path),
        "diff": result.diff,
        "version": result.version,
    }
    if warnings:
        response["warnings"] = warnings
    return response


def _save_entity(
    entity_type: str,
    id: str,
    content: dict[str, Any],
    project: str,
    version: str | None = None,
    preview: bool = False,
) -> dict[str, Any]:
    """Validate and save an entity."""
    if entity_type not in SAVEABLE_TYPES:
        return problem(400, f"Unknown type '{entity_type}'. Saveable: {SAVEABLE_TYPES}")

    if entity_type == "test":
        if version is not None or preview:
            return problem(422, "`version` and `preview` do not apply to a test file")
        return _save_test(id, content, project)

    try:
        return _save_definition(entity_type, id, content, project, version, preview)
    except StaleVersionError as exc:
        return problem(409, str(exc))
    except UnwritableChangeError as exc:
        return problem(422, str(exc))
    except ConfigError as exc:
        return definition_problem(exc)


def _save_test(path: str, content: dict[str, Any], project: str) -> dict[str, Any]:
    """Save a Python test file."""
    if "code" not in content:
        return RequestNotValidResponse.from_errors(
            [(("code",), "is required")],
            pointer_root=("content",),
            detail_prefix="Content does not match the test schema",
        ).model_dump(mode="json")

    # Ensure .py extension for pytest discovery
    if not path.endswith(".py"):
        path = f"{path}.py"

    root = get_project_root(project)

    # Support both absolute-ish paths and relative paths
    if path.startswith("parts/") or path.startswith("tests/"):
        filepath = root / path
    else:
        filepath = root / "tests" / path

    # Guard against path traversal (e.g. ../../etc/passwd.py)
    if not filepath.resolve().is_relative_to(root.resolve()):
        return problem(422, "Path must be within the project directory")

    filepath.parent.mkdir(parents=True, exist_ok=True)

    with open(filepath, "w") as f:
        f.write(content["code"])

    return {"success": True, "path": str(filepath)}


# =============================================================================
# Read file
# =============================================================================

TEST_TEMPLATE = '''
================================================================================
FILE 1: tests/test_{part_id}.py
================================================================================

"""Tests for {part_name}.

Tests are plain pytest functions. Limits, sweeps, and mocks live in
the sequence file ``sequences/{part_id}.yaml``. The
``context`` and ``verify`` fixtures come from the TesterKit pytest plugin.
"""

import pytest


@pytest.mark.parametrize("temperature", [25, 85])
@pytest.mark.parametrize("load", [0.1, 0.5, 3.0])
def test_output_voltage(context, psu, dmm, verify) -> None:
    """Output voltage under various conditions."""
    psu.set_voltage(context.inputs.get("vin", 12.0))
    psu.enable_output()
    verify("output_voltage", float(dmm.measure_dc_voltage()))


def test_quiescent_current(context, psu, verify) -> None:
    """Quiescent current in uA."""
    psu.set_voltage(context.inputs.get("vin", 12.0))
    psu.enable_output()
    current_a = psu.measure_current()  # amps
    verify("quiescent_current", current_a * 1e6)  # uA


@pytest.mark.parametrize("load_current", [0.5, 1.0, 2.0])
def test_load_regulation(context, psu, dmm, eload, verify) -> None:
    """Output voltage under load."""
    psu.set_voltage(context.inputs.get("vin", 12.0))
    psu.enable_output()
    eload.set_current(context.inputs["load_current"])
    eload.enable()
    verify("output_voltage", float(dmm.measure_dc_voltage()))
    eload.disable()


================================================================================
FILE 2: sequences/{part_id}.yaml
================================================================================

# One step per test: limits / sweeps / mocks belong to the step.
steps:
  - name: output_voltage
    test: tests/test_{part_id}.py::test_output_voltage
    limits:
      output_voltage:
        characteristic: output_voltage
        guardband_pct: 10
        comparator: GELE
  - name: quiescent_current
    test: tests/test_{part_id}.py::test_quiescent_current
    limits:
      quiescent_current:
        high: 100
        comparator: LE
        unit: uA
  - name: load_regulation
    test: tests/test_{part_id}.py::test_load_regulation
    limits:
      output_voltage:
        characteristic: output_voltage
        guardband_pct: 10
    mocks:
      - target: dmm.measure_dc_voltage
        return_value: 5.0

================================================================================
NOTES
================================================================================

- Sweeps: use ``@pytest.mark.parametrize`` or a step's ``sweeps:`` (a list).
- Limits: declared per-measurement on the step; use ``characteristic:`` to derive
  from a part characteristic, or inline ``low/high`` for direct
  bounds. Condition-indexed bands (``when:``) also supported.
- Mocks: a step's ``mocks:`` installs per-step. Use
  ``--mock-instruments`` to run without hardware.
- The framework checks limits inside ``verify(name, value)`` and
  records a measurement row per call.
'''

INSTRUMENT_TEMPLATE = '''"""{instrument_name} driver.

Name it in the station file, `driver: drivers.{class_name}`. TesterKit passes the role's
`resource_name` as `resource`. A mocked role needs nothing here.
"""

import pyvisa


class {class_name}:
    """{instrument_name} driver."""

    def __init__(self, resource: str) -> None:
        self.resource = resource

    def connect(self) -> None:
        self._visa = pyvisa.ResourceManager().open_resource(
            self.resource, read_termination="\\n", write_termination="\\n", timeout=5000
        )
        self.query("*IDN?")  # raises an error here if the instrument doesn't answer

    def disconnect(self) -> None:
        self._visa.close()

    def query(self, command: str) -> str:
        return self._visa.query(command)

    # Add the methods your tests call, with the commands of your instrument's manual:
    # def measure_voltage(self) -> float:
    #     return float(self.query("MEAS:VOLT:DC?"))
'''

INSTRUMENT_YAML_TEMPLATE = """instrument:
  type: {instrument_type}
  name: {instrument_name}
  description: {description}
  channels:
    "1":
      terminals: [hi, lo]
      connector: binding_post

capabilities:
  - function: dc_voltage
    direction: input
    parameters:
      voltage:
        range: {{low: 0, high: 1000, unit: V}}

scpi_commands:
  identify: "*IDN?"
  reset: "*RST"
"""

CAPABILITY_INTERFACES = """
Available capability interfaces:

MEASUREMENT (direction: input):
  dc_voltage   - Signal DC voltage
  ac_voltage   - Signal AC voltage
  dc_current   - Signal DC current
  ac_current   - Signal AC current
  resistance   - 2-wire resistance
  resistance_4w - 4-wire resistance
  frequency    - Signal frequency
  waveform     - Capture waveform (oscilloscope)
  temperature  - Signal temperature (RTD/thermocouple)

STIMULUS (direction: output):
  dc_voltage   - Source DC voltage (PSU, SMU)
  dc_current   - Source DC current (current source, SMU)

ELECTRONIC LOAD (direction: input):
  dc_current   - Sink current (constant current mode)
  dc_power     - Sink power (constant power mode)
  resistance   - Constant resistance mode

READBACK (readback: true):
  dc_voltage/input with readback: true  - Built-in voltage readback (PSU, eload)
  dc_current/input with readback: true  - Built-in current readback (PSU, eload)
  Matching uses a readback only when no other instrument can measure, and says so.

TERMINAL TOPOLOGY:
  terminals: [hi, lo]                 - Standard 2-wire (binding posts)
  terminals: [hi, lo, sense_hi, sense_lo] - 4-wire Kelvin (PSU remote sense)
  terminals: [signal]                 - Single-ended (BNC, probe)
  terminals: [hi, lo, guard]          - Guarded (triax, SMU)
  ground: floating | shared | earth   - Channel ground topology
  connector: binding_post | bnc | banana | triax | terminal_block | probe
"""


def read_template(path: str) -> dict[str, Any] | None:
    """The shipped template *path* names (``template:test``), or ``None``."""
    if path == "template:test":
        return {
            "type": "template",
            "name": "test",
            "content": TEST_TEMPLATE.format(part_name="PartName", part_id="part_id"),
            "notes": [
                "Tests are plain pytest functions; use context/verify fixtures",
                "Limits, sweeps, and mocks live in the step of sequences/<id>.yaml",
            ],
        }

    if path == "template:instrument":
        return {
            "type": "template",
            "name": "instrument_driver",
            "content": INSTRUMENT_TEMPLATE,
        }

    if path == "template:instrument_yaml":
        return {
            "type": "template",
            "name": "instrument_definition",
            "content": INSTRUMENT_YAML_TEMPLATE,
        }

    if path == "template:capabilities":
        return {
            "type": "reference",
            "name": "capability_interfaces",
            "content": CAPABILITY_INTERFACES,
        }

    return None


def _read_file(path: str, project: str) -> dict[str, Any]:
    """Read a file from the project directory."""
    template = read_template(path)
    if template is not None:
        return template

    # Security: only allow reading from project directory
    root = get_project_root(project)
    filepath = root / path

    try:
        filepath = filepath.resolve()
        if not filepath.is_relative_to(root.resolve()):
            return problem(422, "Path must be within project directory")
    except (OSError, ValueError):
        return problem(422, f"Invalid path: {path}")

    if not filepath.exists():
        parent = filepath.parent
        close = (
            did_you_mean(filepath.name, [f.name for f in parent.glob("*") if f.is_file()])
            if parent.exists()
            else None
        )
        if close:
            suggestion = (parent / close).relative_to(root.resolve()).as_posix()
            return NotFoundProblem(
                detail=f"File not found: {path}. Did you mean: {suggestion}?",
                suggestions=[suggestion],
            ).body()
        return problem(404, f"File not found: {path}")

    if filepath.is_dir():
        contents = []
        for f in sorted(filepath.iterdir()):
            contents.append(
                {
                    "name": f.name,
                    "type": "dir" if f.is_dir() else "file",
                }
            )
        return {
            "type": "directory",
            "path": path,
            "contents": contents,
        }

    try:
        content = filepath.read_text()
        return {
            "type": "file",
            "path": path,
            "content": content,
        }
    except (OSError, UnicodeDecodeError) as e:
        return problem(500, f"Failed to read file: {e}")


# =============================================================================
# Tool 2: discover
# =============================================================================


def discover_tool(protocols: list[str] | None = None) -> dict[str, Any]:
    """Scan for connected instruments using the pluggable discovery system.

    Args:
        protocols: Protocol names to scan (e.g. ["visa", "ni", "serial"]).
            None scans all registered protocols.

    Returns:
        Discovered instruments with identity info, and under ``problems`` each protocol
        that could not search.
    """
    try:
        from testerkit.instruments.discovery import discover_and_identify, list_protocols

        problems: dict[str, SearchProblem] = {}
        results = discover_and_identify(protocols, problems=problems)

        from testerkit.store import list_catalog_entries

        # Load catalog once for type lookups
        catalog = {entry.id: entry for entry in list_catalog_entries()}

        discovered = []
        for proto, items in results.items():
            for resource_name, info in items:
                entry: dict[str, Any] = {
                    "resource_name": resource_name,
                    "protocol": proto,
                    "manufacturer": None,
                    "model": None,
                    "serial_number": None,
                    "type": None,
                    "definition": None,
                }
                if info:
                    entry["manufacturer"] = info.manufacturer
                    entry["model"] = info.model
                    entry["serial_number"] = info.serial_number
                    # Look up type from catalog by model match
                    for cat_id, cat_entry in catalog.items():
                        if (
                            info.model
                            and cat_entry.model
                            and info.model.lower() == cat_entry.model.lower()
                        ):
                            entry["type"] = cat_entry.type
                            entry["definition"] = cat_id
                            break
                discovered.append(entry)

        return {
            "success": True,
            "count": len(discovered),
            "protocols_scanned": list(results.keys()),
            "available_protocols": list_protocols(),
            "resources": discovered,
            "problems": {name: problem.model_dump() for name, problem in problems.items()},
        }

    except ConfigError as exc:
        return definition_problem(exc)
    except (ImportError, OSError, RuntimeError) as e:
        return problem(500, f"Discovery failed: {e}")


# =============================================================================
# Tool 3: match
# =============================================================================


def match_tool(
    part_definition: str | None = None,
    station_definition: str | None = None,
    fixture_definition: str | None = None,
    requirements: list[dict[str, Any]] | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """Check compatibility between parts, stations, and fixtures.

    Args:
        part_definition: part id to check compatibility for
        station_definition: Station ID for detailed check
        fixture_definition: Fixture ID to find compatible stations
        requirements: Ad-hoc capability requirements for catalog recommendations
        project: Project root path (required for fixture/requirements matching)
    """
    try:
        return _match(
            part_definition, station_definition, fixture_definition, requirements, project
        )
    except ConfigError as exc:
        return definition_problem(exc)


def match_report(part_id: str, station_id: str | None, project: str | None) -> dict[str, Any]:
    """The ``GET /api/match`` body: one station's row and matches, or every station's row."""
    root = get_project_root(project) if project else None
    part = get_part(part_id, project_root=root)
    if not part:
        return problem(404, f"Part '{part_id}' not found")
    if station_id:
        station = get_station(station_id, project_root=root)
        if not station:
            return problem(404, f"Station '{station_id}' not found")
        return station_match_report(part, station).model_dump(mode="json")
    return MatchAllResponse(
        part_definition=part_id, stations=find_all_station_matches(part, project_root=root)
    ).model_dump(mode="json")


def _match(
    part_id: str | None,
    station_id: str | None,
    fixture_id: str | None,
    requirements: list[dict[str, Any]] | None,
    project: str | None,
) -> dict[str, Any]:
    # Requirements mode: recommend catalog instruments
    if requirements is not None:
        from testerkit.matching.service import recommend_from_catalog

        project_path = get_project_root(project) if project else None
        return recommend_from_catalog(requirements, project_path)

    # Part only: every station's row; part + station: that station's row and matches
    if part_id and (station_id or not fixture_id):
        return match_report(part_id, station_id, project)

    # Fixture: find stations with required instruments
    if fixture_id:
        if not project:
            return problem(400, "fixture_definition matching requires 'project' parameter")

        fixture_result = _get_fixture(fixture_id, project)
        if is_problem(fixture_result):
            return fixture_result

        required_instruments = {
            connection["instrument_role"]
            for connection in fixture_result.get("connections", {}).values()
            if connection.get("instrument_role")
        }

        compatible = []

        for station in list_stations(project_root=get_project_root(project)):
            sid = station.id
            station_config = _get_station(sid, project)

            if not is_problem(station_config):
                station_instruments = set(station_config.get("instruments", {}).keys())
                missing = required_instruments - station_instruments

                compatible.append(
                    {
                        "station_definition": sid,
                        "compatible": len(missing) == 0,
                        "missing_instruments": list(missing) if missing else None,
                    }
                )

        return {
            "fixture_definition": fixture_id,
            "required_instruments": list(required_instruments),
            "stations": compatible,
        }

    return problem(
        400, "Provide part_definition, part_definition+station_definition, or fixture_definition"
    )


# =============================================================================
# Tool 4: run
# =============================================================================


async def run_tool(project: str, fields: dict[str, Any]) -> dict[str, Any]:
    """Start a run on the project's launcher and return ``{run_id, status}`` at once.

    The same launch function ``POST /api/runs`` calls, awaited on the MCP server's own loop.

    Args:
        project: Project root path
        fields: The launch fields (``LaunchRequest``); a field left out is not sent. The launch is
            always declared ``started_by="agent"``
    """
    try:
        request = LaunchRequest(**{**fields, "started_by": "agent"})
    except ValidationError as exc:
        return _request_not_valid(exc)
    try:
        launched = await get_runner().start(request, get_project_root(project))
    except ConfigError as exc:
        return definition_problem(exc)
    except NotADirectoryError as exc:
        return problem(404, str(exc))
    return launched.model_dump(mode="json", exclude_none=True)


def prompt_picture_bytes(uri: str, project: str | None = None) -> bytes | None:
    """The picture at *uri* (an open prompt's ``image``) from the project's files store."""
    return run_file_store(_resolve_data_dir(project)).read(uri)


def prompts_tool(
    action: Literal["list", "get", "answer"],
    prompt_id: str | None = None,
    run_id: str | None = None,
    session_id: str | None = None,
    answer: PromptAnswerRequest | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """The project's open prompts: the objects ``GET /api/prompts``,
    ``GET /api/prompts/{id}`` and ``POST /api/prompts/{id}/answer`` give.

    Args:
        action: ``list`` (open prompts, optionally of one run or session), ``get`` or ``answer``
        prompt_id: the prompt (``get``, ``answer``)
        run_id: only this run's prompts (``list``)
        session_id: only this session's prompts (``list``)
        answer: the answer offered (``answer``)
        project: the project whose prompts to read (default: the working directory's)
    """
    data_dir = _resolve_data_dir(project)
    try:
        if action == "list":
            return list_prompts(run_id, session_id, data_dir=data_dir).model_dump(mode="json")
        if prompt_id is None:
            return problem(400, f"prompts action {action!r} needs prompt_id")
        if action == "get":
            return get_prompt(prompt_id, data_dir=data_dir).model_dump(mode="json")
        if action == "answer":
            if answer is None or answer.answered_by == "operator":
                return problem(
                    400,
                    "an answer needs answered_by: 'agent_relayed' when you pass on an answer "
                    "that the user named or said yes to, 'agent' when you chose it or worked "
                    "it out yourself",
                )
            return answer_prompt(prompt_id, answer, data_dir=data_dir).model_dump(mode="json")
        return problem(400, f"Unknown prompts action {action!r}")
    except PromptRefused as exc:
        return problem(exc.status, exc.detail)


def run_status_tool(
    run_id: str, project: str | None = None, *, data_dir: Path | None = None
) -> dict[str, Any]:
    """Status of any run in the project, however it was started: the object
    ``GET /api/runs/{run_id}/status`` gives."""
    try:
        data_dir = data_dir or _resolve_data_dir(project)
    except ConfigError as exc:
        return definition_problem(exc)
    status = status_of_run(run_id, launched=get_runner().get_status(run_id), data_dir=data_dir)
    if status is None:
        return problem(404, f"Run '{run_id}' not found")
    return status.model_dump(mode="json")


# =============================================================================
# Tool 5: open
# =============================================================================


def open_tool(
    entity_type: str, id: str, base_url: str | None = None, project: str | None = None
) -> dict[str, Any]:
    """Get URL to open entity in browser UI: at *base_url*, else at the running
    ``testerkit serve`` of the entity's project, else at the default address. An entity the
    project does not have is "not found"; a definition with a problem gets its address."""
    routes = {kind: f"/{page}/{id}" for kind, page in OPEN_PAGES.items()}

    if entity_type not in routes:
        return problem(400, f"Unknown type '{entity_type}'. Valid: {list(routes.keys())}")

    root = get_project_root(project) if project else served_project_root().resolve()
    if entity_type == "run":
        from testerkit.analysis.runs_query import RunsQuery

        query = RunsQuery(_data_dir=_resolve_data_dir(project))
        try:
            if query.get(id) is None:
                return problem(404, f"Run '{id}' not found")
        finally:
            query.close()
    else:
        found = _get_entity(entity_type, id, str(root))
        if is_problem(found):
            try:  # a definition with a problem exists: its page shows the problem
                exists = find_definition_file(root / f"{entity_type}s", id) is not None
            except ConfigError:  # the id is in two files
                exists = True
            if not exists:
                return found

    if base_url is None:
        # One state file per machine: use it only for the project it serves.
        serve = running_serve()
        ours = serve is not None and serve.project == str(root)
        base_url = serve.url if serve and ours else "http://localhost:8000"
    url = f"{base_url.rstrip('/')}{routes[entity_type]}"

    return {
        "success": True,
        "url": url,
        "message": f"Open {url} to view {entity_type} '{id}'",
    }


def _resolve_data_dir(project: str | None) -> Path:
    """The data dir of *project*, honoring its ``testerkit.yaml`` ``data_dir``; with no project
    named, the one this server was started in. Every tool reads the same folder; none falls
    back silently to the global one.

    Raises:
        ConfigError: the project's ``testerkit.yaml`` does not load.
    """
    return project_data_dir(get_project_root(project) if project else served_project_root())


def events_query(
    session_id: str | None = None,
    event_type: str | None = None,
    instrument_role: str | None = None,
    since: str | None = None,
    limit: int = 100,
    *,
    cursor: str | None = None,
    until: str | None = None,
    with_total: bool = True,
    asked: dict[str, str | None] | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Query events from the event store.

    Shared implementation for HTTP API and MCP tool.

    Args:
        session_id: Filter by session UUID.
        event_type: Filter by event type (e.g. "channel.started").
        instrument_role: Filter by instrument role.
        since: ISO timestamp (UTC; bare values without an offset are treated as UTC).
            Only events after this time are returned.
        limit: Max events to return (default 100).
        cursor: The ``next_cursor`` of an earlier answer, for the older events that follow it.
        until: ISO timestamp or date, read like ``since``; a date includes that day.
        with_total: ``False`` leaves ``total`` out, for a caller that does not show it.
        asked: ``since`` and ``until`` as the caller wrote them, where they were resolved
            before this call: the cursor is checked against these.
        data_dir: Explicit results directory (takes precedence).
    """
    from testerkit.data.event_store import EventStore

    store = EventStore(_data_dir=data_dir)
    try:
        filters: dict[str, Any] = {
            "session_id": UUID(session_id) if session_id else None,
            "event_type": event_type,
            "instrument_role": instrument_role,
            "since": _parse_utc_timestamp(since) if since else None,
            "until": _events_until(until) if until else None,
        }
        given = {**filters, "since": since, "until": until, **(asked or {})}
        return _events_page(store, "events", "events", limit, cursor, filters, given, with_total)
    finally:
        store.close()


def _events_until(value: str) -> str:
    """The last moment that ``until`` includes, in UTC as events are: a date is its whole day."""
    if len(value) == len("2026-01-31"):
        value = f"{value}T23:59:59.999999"
    return _parse_utc_timestamp(value).isoformat()


def _events_page(
    store: "EventStore",
    kind: str,
    key: str,
    limit: int,
    cursor: str | None,
    filters: dict[str, Any],
    given: dict[str, Any],
    with_total: bool,
) -> dict[str, Any]:
    """One page of the events that match *filters*, under *key*; *given* are the filters as
    the cursor knows them."""
    before = int(decode_cursor(kind, cursor, given)[1]) if cursor else None
    events, older = store._page(limit=limit, before=before, **filters)
    answer: dict[str, Any] = {key: events}
    if with_total:
        answer["total"] = store._count(**filters)
    if older is not None:
        answer["next_cursor"] = encode_cursor(kind, given, None, older)
    return answer


def sessions_query(
    *,
    limit: int = 100,
    cursor: str | None = None,
    with_total: bool = True,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """List the most recent ``limit`` sessions with metadata from SessionStarted events.

    Shared implementation for HTTP API and MCP tool.
    """
    from testerkit.data.event_store import EventStore

    store = EventStore(_data_dir=data_dir)
    try:
        filters = {"event_type": "session.started"}
        return _events_page(store, "sessions", "sessions", limit, cursor, filters, {}, with_total)
    finally:
        store.close()


def session_detail_query(
    session_id: str,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Get events for a specific session.

    Returns ``{"session_id": ..., "events": [...]}`` if the session has
    events, or ``None`` if no events exist for that session id.
    """
    from uuid import UUID

    from testerkit.data.event_store import EventStore

    store = EventStore(_data_dir=data_dir)
    try:
        sid = UUID(session_id)
        events = store.events(session_id=sid)
        if not events:
            return None
        return {"session_id": session_id, "events": events}
    finally:
        store.close()


def query_channel_streams(
    channel_id: str,
    session_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    wiring: WiringFilter | None = None,
    kind: str | None = None,
    writer_key: str | None = None,
    *,
    data_dir: Path | None = None,
) -> ChannelQueryResult:
    """Query channel data as a typed result (see :func:`channels_query`).

    One matching stream gives ``data``; several give ``streams``, one entry per
    wiring. With ``session_id`` the streams counted are the ones that session wrote,
    with ``kind`` the ones holding that kind.

    Raises:
        ValueError: ``kind`` is not one of the five.
    """
    from testerkit.data.channels.client import channel_query_client

    chosen = parse_channel_kind(kind)
    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return ChannelQueryResult(channel_id=channel_id, data=[])

    since_dt = _parse_utc_timestamp(since) if since else None
    until_dt = _parse_utc_timestamp(until) if until else None
    wiring = wiring or WiringFilter()

    with channel_query_client(channels_folder(base)) as client:
        streams = _matching_streams(client, channel_id, session_id, wiring, chosen)
        common: dict[str, Any] = {
            "session_id": session_id,
            "start": since_dt,
            "end": until_dt,
            "last_n": last_n,
            "max_points": max_points,
            "kind": chosen,
            "writer_key": writer_key,
            "keep_wiring": True,
        }
        if len(streams) <= 1:
            table = client.query(channel_id, **common, wiring=wiring)
            return ChannelQueryResult(channel_id=channel_id, data=_sample_rows(table))
        out: list[ChannelStreamData] = []
        for key in streams:
            table = client.query(channel_id, **common, wiring=WiringFilter.from_key(key))
            out.append(
                ChannelStreamData(
                    instrument_role=key.instrument_role,
                    instrument_channel=key.instrument_channel,
                    uut_pin=key.uut_pin,
                    site_index=key.site_index,
                    site=key.site,
                    data=_sample_rows(table),
                )
            )
    return ChannelQueryResult(channel_id=channel_id, streams=out)


def _sample_rows(table: Any) -> list[dict[str, Any]]:
    """The rows of a ``keep_wiring`` query as served: without the stream's ``wiring`` tag,
    and ``writer_key`` as its first 8 characters."""
    rows = table.to_pylist()
    for row in rows:
        row.pop("wiring", None)
        if "writer_key" in row:
            row["writer_key"] = row["writer_key"][:8]
    return rows


def list_stream_keys(
    channel_id: str,
    session_id: str | None = None,
    wiring: WiringFilter | None = None,
    *,
    data_dir: Path | None = None,
) -> list[StreamKey]:
    """The streams a name has (with ``session_id``, the ones that session wrote)."""
    from testerkit.data.channels.client import channel_query_client

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return []
    with channel_query_client(channels_folder(base)) as client:
        return _matching_streams(client, channel_id, session_id, wiring or WiringFilter())


def _matching_streams(
    client: Any,
    channel_id: str,
    session_id: str | None,
    wiring: WiringFilter,
    kind: ChannelKind | None = None,
) -> list[StreamKey]:
    """The streams of a name that pass ``wiring`` (and, with ``session_id`` or ``kind``,
    that the session wrote, holding that kind), sorted — read from the daemon's
    per-session registry."""
    return sorted(
        {
            key
            for session, key, found, _last in client.stream_kinds()
            if key.channel_id == channel_id
            and (not session_id or session[:8] == session_id[:8])
            and (kind is None or found is kind)
            and wiring.matches(key)
        }
    )


def list_stream_writers(
    channel_id: str, session_id: str | None = None, *, data_dir: Path | None = None
) -> list[tuple[str, str, str]]:
    """Every ``(session_id, wiring tag, writer_key)`` that stored a sample of the name."""
    from testerkit.data.channels.client import channel_query_client

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return []
    with channel_query_client(channels_folder(base)) as client:
        return client.stream_writers(channel_id, session_id)


def list_stream_kinds(channel_id: str, *, data_dir: Path | None = None) -> list[SessionStream]:
    """What each session wrote on each stream of the name."""
    from testerkit.data.channels.client import channel_query_client

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return []
    with channel_query_client(channels_folder(base)) as client:
        return [row for row in client.stream_kinds() if row.stream.channel_id == channel_id]


def channels_query(
    channel_id: str,
    session_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
    writer_key: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Query channel data from the channel store.

    Shared implementation for HTTP API and MCP tool. Each row carries its
    ``sample_offset`` — the sample's per-session position. That's part of the
    channel ticket (``channel://…&sample_offset=N``), so it travels with the data.
    Each writer (one producing process) counts its own positions, so a row also carries
    ``writer_key``: the first 8 characters of the writer id stored in the file (``""``
    for data written by TesterKit 0.7), as the ticket's ``writer_key``.

    A name read through several wirings is several streams. When one stream
    matches, the result is ``{"channel_id": name, "data": [...]}``; when more
    than one matches, it is ``{"channel_id": name, "streams": [{"instrument_role",
    "instrument_channel", "uut_pin", "data": [...]}, ...]}``, one entry per wiring (a stream
    of a multi-site launch also carries its ``"site_index"``).

    Args:
        channel_id: Channel to query.
        session_id: Filter to a specific session.
        since: ISO timestamp (UTC; bare values without an offset are treated as UTC).
            Only samples at or after this time are returned.
        until: ISO timestamp (UTC; bare values without an offset are treated as UTC).
            Only samples at or before this time are returned.
        last_n: Return only the last N rows.
        max_points: Downsample to at most this many rows (M4).
        instrument_role: Only the stream read by this instrument role.
        instrument_channel: Only the stream read on this instrument channel.
        uut_pin: Only the stream wired to this UUT pin; ``""`` for streams with no pin.
        site_index: Only the stream written by the site with this number of a multi-site
            launch; ``""`` for streams outside one.
        kind: Only the samples of one kind: ``number``, ``bool``, ``text``, ``list`` or
            ``dict``.
        writer_key: Only the samples of one writer, named as in each row's ``writer_key``;
            ``""`` for the samples TesterKit 0.7 wrote.
        data_dir: Explicit results directory (takes precedence).
    """
    try:
        parse_channel_kind(kind)
    except ValueError as exc:
        return problem(422, str(exc))
    try:
        result = query_channel_streams(
            channel_id,
            session_id,
            since,
            until,
            last_n,
            max_points,
            WiringFilter(
                instrument_role=instrument_role,
                instrument_channel=instrument_channel,
                uut_pin=uut_pin,
                site_index=site_index,
            ),
            kind,
            writer_key,
            data_dir=data_dir,
        )
    except ChannelTypeError as exc:
        return problem(409, str(exc))
    # An empty answer is for a channel that exists: a name nothing was recorded under is not one.
    if not result.data and not result.streams and not _channel_exists(channel_id, data_dir):
        return problem(404, f"Channel '{channel_id}' not found")
    return result.to_json()


def _channel_exists(channel_id: str, data_dir: Path | None) -> bool:
    """Whether the store knows a channel of this name (it had a sample or an open stream)."""
    base = data_dir if data_dir else _resolve_data_dir(None)
    if not channels_folder(base).exists():
        return False
    return any(d.channel_id == channel_id for d in list_channel_streams(data_dir=base)) or bool(
        list_stream_kinds(channel_id, data_dir=base)
    )


def files_query(
    uri: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    limit: int = 50,
    *,
    cursor: str | None = None,
    with_total: bool = True,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """List FileStore artifacts from the file catalog.

    Shared implementation for the HTTP API and MCP tool. Returns catalog
    rows (uri, name, format, session_id, run_id, created_at, ...) newest
    first. ``uri`` returns the single matching artifact; ``session_id``
    / ``run_id`` filter the listing. An artifact's bytes are fetched
    separately by its ``file://`` URI.
    """
    from testerkit.data.files import catalog_manager

    base = data_dir if data_dir else _resolve_data_dir(None)
    given = {"uri": uri, "session_id": session_id, "run_id": run_id}
    files_dir = files_folder(base)  # need not exist: the files can be kept elsewhere
    rows = catalog_manager.list_artifacts(
        files_dir,
        uri=uri,
        session_id=session_id,
        run_id=run_id,
        limit=limit + 1 if limit > 0 else limit,
        after=decode_cursor("files", cursor, given) if cursor else None,
    )
    answer: dict[str, Any] = {"files": rows[: max(limit, 0)]}
    if with_total:
        answer["total"] = catalog_manager.count_artifacts(
            files_dir, uri=uri, session_id=session_id, run_id=run_id
        )
    if limit > 0 and len(rows) > limit:
        last = rows[limit - 1]
        answer["next_cursor"] = encode_cursor("files", given, last["created_at"], last["uri"])
    return answer


def list_channel_streams(*, data_dir: Path | None = None) -> list[ChannelDescriptor]:
    """The known streams' descriptors, served by the daemon — one per stream and kind."""
    from testerkit.data.channels.client import channel_query_client

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return []
    with channel_query_client(channels_folder(base)) as client:
        return client.channels()


def channels_list_query(*, data_dir: Path | None = None) -> dict[str, Any]:
    """List known streams with their descriptors, served by the daemon.

    Shared implementation for HTTP API and MCP tool. Returns
    ``{"channels": [descriptor, ...]}``, one entry per stream (a channel name read
    through one wiring) and kind, each with its ``kind``. Reads the daemon's descriptor map
    (Flight ``list_flights``), never the channel store's files.
    """
    return {
        "channels": [d.model_dump(mode="json") for d in list_channel_streams(data_dir=data_dir)]
    }


def recent_channel_streams(
    *,
    last_n: int = 50,
    session_id: str | None = None,
    data_dir: Path | None = None,
) -> list[ChannelWithRecent]:
    """Every stream's descriptor with its recent samples (see
    :func:`channels_recent_query`); with ``session_id``, only what that session wrote."""
    from testerkit.data.channels.client import channel_query_client

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return []

    out: list[ChannelWithRecent] = []
    with channel_query_client(channels_folder(base)) as client:
        streams = client.channels()
        if session_id:
            wrote = {
                (s.stream, s.kind) for s in client.stream_kinds() if s.session_id == session_id
            }
            streams = [d for d in streams if (d.stream_key, d.kind) in wrote]
        for d in streams:
            try:
                table = client.query(
                    d.channel_id,
                    session_id=session_id,
                    last_n=last_n,
                    wiring=WiringFilter.from_descriptor(d),
                    kind=d.kind,
                )
                rows = table.to_pylist()
            except IndexNotReadyError:
                raise
            except (OSError, ValueError, RuntimeError):
                rows = []

            samples, latest = _build_recent_series(rows)
            last_updated_at = (
                str(rows[-1]["received_at"]) if rows and rows[-1].get("received_at") else None
            )
            out.append(
                ChannelWithRecent(
                    **d.model_dump(),
                    recent=ChannelRecent(
                        latest=latest, samples=samples, last_updated_at=last_updated_at
                    ),
                )
            )
    return out


def channels_recent_query(
    *,
    last_n: int = 50,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Registry + recent samples per stream and kind for live dashboards.

    Returns the same descriptors as :func:`channels_list_query`, plus
    a ``recent`` block per stream: the most recent ``last_n`` samples
    as ``{"latest": float | str | None, "samples": [(iso_ts, value), ...]}``.
    Used by the operator UI to render sparkline cells alongside the
    descriptor row, and to update them live via short-poll.

    Array channels return ``latest`` as a one-line summary string and
    ``samples`` as the per-capture-time scalar series (one point per
    capture; the array contents themselves aren't sparkline-friendly).
    """
    return {
        "channels": [
            c.model_dump(mode="json")
            for c in recent_channel_streams(last_n=last_n, data_dir=data_dir)
        ]
    }


def _derive_liveness(
    session_id: str,
    channel_id: str,
    last_updated_at: datetime | None,
    closed: set[tuple[str, str]],
    ended: set[str],
    now: datetime,
    stale_after: float,
) -> str:
    """Liveness for one registry row: lifecycle (event store) + recency staleness.

    A registry row's existence already implies "started", so only the terminal
    signals are consulted — ``closed`` (ChannelEnded) and ``ended`` (SessionEnded).
    Otherwise the channel is open: ``live`` if a sample landed within
    ``stale_after`` seconds, else ``open_stale`` (open but quiet — e.g. a crashed
    producer whose session hasn't been closed yet).
    """
    if (session_id, channel_id) in closed:
        return "closed"
    if session_id in ended:
        return "dead"
    if last_updated_at is not None and (now - last_updated_at).total_seconds() <= stale_after:
        return "live"
    return "open_stale"


def channels_liveness_query(
    *,
    stale_after: float = 30.0,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Channel registry rows with a derived liveness, for discovery dashboards.

    One row per ``(hostname, channel, session)`` version, each tagged
    ``liveness ∈ {live, open_stale, closed, dead}``. The descriptor and
    ``last_updated_at`` come from the channel store's own registry (the source of
    truth); the terminal lifecycle signals come from the event store (the
    authority on session/channel close) as augmentation. ``stale_after`` is the
    freshness window — there is no universal "live" without a rate expectation,
    so a channel with no sample within it reads ``open_stale``, not ``live``.
    """

    from testerkit.data.channels.client import channel_query_client
    from testerkit.data.event_store import EventStore

    base = data_dir if data_dir else _resolve_data_dir(None)
    if not (channels_folder(base)).exists():
        return {"channels": []}

    with channel_query_client(channels_folder(base)) as client:
        registry = client.channel_registry().to_pylist()

    # Terminal lifecycle signals (augmentation). If the event store is
    # unreachable, fall back to recency alone (closed/ended stay empty).
    closed: set[tuple[str, str]] = set()
    ended: set[str] = set()
    # Only endings since the earliest listed channel first appeared matter.
    firsts = [r["first_seen_at"] for r in registry if r.get("first_seen_at")]
    try:
        if firsts:
            floor = min(firsts)
            with EventStore(_data_dir=base) as es:
                for e in es.events(event_type="channel.ended", since=floor):
                    closed.add(
                        (str(e.get("session_id")), json.loads(e["json"]).get("channel_id", ""))
                    )
                for e in es.events(event_type="session.ended", since=floor):
                    ended.add(str(e.get("session_id")))
    except IndexNotReadyError:
        raise
    except Exception:  # noqa: BLE001
        pass

    now = datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    for r in registry:
        sid, cid = str(r.get("session_id")), r.get("channel_id", "")
        live = _derive_liveness(sid, cid, r.get("last_updated_at"), closed, ended, now, stale_after)
        rows.append(
            {
                **r,
                "first_seen_at": str(r["first_seen_at"]) if r.get("first_seen_at") else None,
                "last_updated_at": str(r["last_updated_at"]) if r.get("last_updated_at") else None,
                "liveness": live,
            }
        )
    return {"channels": rows}


def _build_recent_series(rows: list[dict[str, Any]]) -> tuple[list[Any], Any]:
    """Build the sparkline series + latest value from raw channel rows.

    Two cases:

    * **Array rows** — the most recent row carries a list-typed
      ``value`` (post-C3a-pre rename; pre-rename this was
      ``samples``). The sparkline is that capture's values
      directly (the within-capture trace), and ``latest`` is the
      array's final value. This matches what an operator wants to
      see for scope traces: the actual waveform shape.
    * **Scalar rows** — each row's ``value`` (or ``y`` / ``reading``)
      contributes one point to the sparkline keyed by ``received_at``.
      ``latest`` is the most recent point's value.

    The sparkline output is ``[(ts_str, value), ...]`` for scalars
    and ``[value, ...]`` for arrays (no timestamp per intra-
    capture value). The UI's sparkline renderer accepts either —
    it pulls the second element of tuples and treats bare numbers
    as a value sequence.
    """
    if not rows:
        return [], None

    last_row = rows[-1]
    last_value = last_row.get("value")
    # Distinguish array rows from scalar rows by payload shape: a
    # list-typed ``value`` means "this row holds N inner values"
    # (array channel); anything else is a scalar row.
    if isinstance(last_value, list) and last_value:
        numeric = [v for v in last_value if isinstance(v, (int, float))]
        latest_value = numeric[-1] if numeric else None
        return list(numeric), latest_value

    samples: list[tuple[str, Any]] = []
    latest: Any = None
    for row in rows:
        ts = row.get("received_at")
        value = _channel_row_scalar(row)
        if ts is not None and value is not None:
            samples.append((str(ts), value))
    if samples:
        latest = samples[-1][1]
    return samples, latest


def _channel_row_scalar(row: dict[str, Any]) -> Any:
    """Pull a single scalar from a channel row, or ``None`` if none stamped.

    Post-C3a-pre: a row's ``value`` can be a scalar (scalar channel)
    OR a list (array channel). This helper returns scalars only; for
    array rows the caller handles the list shape separately.
    """
    for key in ("value", "y", "reading"):
        if key in row and row[key] is not None and not isinstance(row[key], list):
            return row[key]
    return None


# Thin wrappers for MCP tools (resolve project → data_dir)


def events_tool(
    session_id: str | None = None,
    event_type: str | None = None,
    instrument_role: str | None = None,
    since: str | None = None,
    limit: int = 100,
    project: str | None = None,
    cursor: str | None = None,
    until: str | None = None,
    *,
    with_total: bool = True,
    asked: dict[str, str | None] | None = None,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Query events from the event store (MCP tool wrapper)."""
    return events_query(
        session_id,
        event_type,
        instrument_role,
        since,
        limit,
        cursor=cursor,
        until=until,
        with_total=with_total,
        asked=asked,
        data_dir=data_dir or _resolve_data_dir(project),
    )


def sessions_tool(
    project: str | None = None,
    limit: int = 100,
    cursor: str | None = None,
    *,
    with_total: bool = True,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """List known sessions (MCP tool wrapper)."""
    return sessions_query(
        limit=limit,
        cursor=cursor,
        with_total=with_total,
        data_dir=data_dir or _resolve_data_dir(project),
    )


def channels_tool(
    channel_id: str,
    session_id: str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    project: str | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: int | Literal[""] | None = None,
    kind: str | None = None,
    writer_key: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Query channel data (MCP tool wrapper)."""
    return channels_query(
        channel_id,
        session_id=session_id,
        last_n=last_n,
        max_points=max_points,
        instrument_role=instrument_role,
        instrument_channel=instrument_channel,
        uut_pin=uut_pin,
        site_index=site_index,
        kind=kind,
        writer_key=writer_key,
        data_dir=data_dir or _resolve_data_dir(project),
    )


def files_tool(
    uri: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    limit: int = 50,
    project: str | None = None,
    cursor: str | None = None,
    *,
    with_total: bool = True,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """List FileStore artifacts (MCP tool wrapper)."""
    return files_query(
        uri=uri,
        session_id=session_id,
        run_id=run_id,
        limit=limit,
        cursor=cursor,
        with_total=with_total,
        data_dir=data_dir or _resolve_data_dir(project),
    )


def steps_tool(
    run_id: str,
    action: StepsAction = "list",
    project: str | None = None,
    include_incomplete: bool = False,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Query the steps table for a run.

    Args:
        run_id: The run's id, or a start of it that only one run has.
        action: ``list`` for flat ordered rows; ``tree`` for the
            ``step_path``-derived hierarchy.
        project: Project root path.
        include_incomplete: Also return the steps that are running or have not started.
    """
    if action not in get_args(StepsAction):
        valid = list(get_args(StepsAction))
        return problem(400, f"Unknown action '{action}'. Valid: {valid}")

    from testerkit.api.schemas import load_run_steps

    rows = load_run_steps(
        run_id,
        tree=action == "tree",
        include_incomplete=include_incomplete,
        data_dir=data_dir or _resolve_data_dir(project),
    )
    if rows is None:
        return problem(404, f"Run '{run_id}' not found")
    # The HTTP routes' models, so both answer the same object.
    dumped = [r.model_dump(mode="json") for r in rows]
    if action == "tree":
        return StepsTreeResponse.model_validate({"tree": dumped}).model_dump(mode="json")
    return StepsListResponse.model_validate({"steps": dumped}).model_dump(mode="json")


def runs_tool(
    action: RunsAction = "list",
    run_id: str | None = None,
    limit: int = 50,
    project: str | None = None,
    *,
    uut_serial_number: str | None = None,
    uut_part_number: str | None = None,
    uut_lot_number: str | None = None,
    station_definition: str | None = None,
    station_hostname: str | None = None,
    test_phase: str | None = None,
    outcome: Outcome | None = None,
    profile_id: str | None = None,
    sequence_id: str | None = None,
    instrument_role: str | None = None,
    instrument_serial_number: str | None = None,
    project_name: str | None = None,
    git_remote: str | None = None,
    since: str | None = None,
    until: str | None = None,
    cursor: str | None = None,
    include_incomplete: bool = False,
) -> dict[str, Any]:
    """Query the runs table.

    Args:
        action: ``list`` returns the most recent runs; ``get`` returns
            one run by ``run_id``, what ``GET /runs/{run_id}`` returns; ``refused``
            returns the runs the index could not show (not saved included), with the
            reason for each (what ``GET /runs/refused`` returns).
        run_id: Required when ``action='get'``: the run's id, or a start of it that only one
            run has.
        limit: Cap on rows returned by ``list`` (default 50).
        project: Project root path.
        uut_part_number, uut_lot_number, station_definition, station_hostname, test_phase,
            outcome, profile_id, sequence_id: Filters of ``list``, each a run column matched
            exactly, as on ``GET /runs``.
        uut_serial_number, instrument_role, instrument_serial_number: Filters of ``list``: the
            whole number or role, ``*`` for any characters (``A-1*``).
        project_name, git_remote: Filters of ``list``: the project, as on
            :meth:`RunsQuery.list_recent`. ``project`` is the project's folder instead.
        since, until: Filters of ``list``: the first and last day or time of the period.
        cursor: The ``next_cursor`` of an earlier ``list``, for the runs that follow it.
        include_incomplete: For ``get``: also the steps that are running or have not started.
    """
    filters: dict[str, Any] = {
        "uut_serial_number": uut_serial_number,
        "uut_part_number": uut_part_number,
        "uut_lot_number": uut_lot_number,
        "station_definition": station_definition,
        "station_hostname": station_hostname,
        "test_phase": test_phase,
        "outcome": outcome,
        "profile_id": profile_id,
        "sequence_id": sequence_id,
        "instrument_role": instrument_role,
        "instrument_serial_number": instrument_serial_number,
        "project_name": project_name,
        "git_remote": git_remote,
        "since": since,
        "until": until,
    }
    if action != "list" and (any(filters.values()) or cursor):
        return problem(422, f"Filters work only with action='list', not '{action}'")

    from testerkit.data.refused_runs import refused_runs_report

    if action == "refused":
        return refused_runs_report(data_dir=_resolve_data_dir(project)).model_dump(mode="json")
    if action == "list":
        return runs_query(
            limit=limit, cursor=cursor, data_dir=_resolve_data_dir(project), **filters
        )

    if not run_id:
        return problem(400, "run_id is required when action='get'")
    # The HTTP route's object: the run with its steps, readings and warnings (Y144, Y173).
    from testerkit.api.schemas import load_run_view

    view = load_run_view(
        run_id, include_incomplete=include_incomplete, data_dir=_resolve_data_dir(project)
    )
    if view is None:
        return problem(404, f"Run '{run_id}' not found")
    return view.model_dump(mode="json")


def runs_query(
    *,
    limit: int = 50,
    cursor: str | None = None,
    data_dir: Path | str | None = None,
    with_total: bool = True,
    asked: dict[str, str | None] | None = None,
    **filters: Any,
) -> dict[str, Any]:
    """One page of runs, newest first: what ``GET /runs``, the MCP tool and ``testerkit runs
    --json`` answer. *filters* are those of :meth:`RunsQuery.list_recent`; *asked* are
    ``since`` and ``until`` as the caller wrote them, which the cursor is checked against."""
    from testerkit.analysis.runs_query import RunsQuery

    given = {**filters, **(asked or {})}
    with RunsQuery(_data_dir=data_dir) as q:
        rows = q.list_recent(
            limit=limit + 1 if limit > 0 else limit,
            _after=decode_cursor("runs", cursor, given) if cursor else None,
            include_incomplete=True,
            **filters,
        )
        total = q.count(include_incomplete=True, **filters) if with_total else None
    page = rows[: max(limit, 0)]
    answer: dict[str, Any] = {
        "runs": [r.model_dump(mode="json", exclude={"file_path"}) for r in page],
    }
    if total is not None:
        answer["total"] = total
    if page and len(rows) > len(page):
        last = page[-1]
        answer["next_cursor"] = encode_cursor("runs", given, last.started_at, str(last.run_id))
    return answer


def history_tool(
    run_id: str,
    measurement_name: str | None = None,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """The evidence for why a run's readings failed: the object
    ``GET /api/runs/{run_id}/history`` gives.

    Args:
        run_id: The run's id, or a start of it that only one run has.
        measurement_name: Look at this measurement at every condition, passed or failed.
            Left out, every failed reading of the run.
        project: Project root path.
    """
    from testerkit.analysis.history import load_history

    history = load_history(
        run_id,
        measurement_name,
        data_dir=data_dir or _resolve_data_dir(project),
    )
    if history is None:
        return problem(404, f"Run '{run_id}' not found")
    return history.model_dump(mode="json")


def schema_tool(yaml_type: str | None = None) -> dict[str, Any]:
    """Get JSON Schema for TesterKit YAML file types.

    Returns the JSON Schema so AI agents can validate generated YAML
    before saving it.

    Args:
        yaml_type: A file type from SCHEMA_MAP (e.g. instrument, part,
            station, fixture, asset, project).
            If None, returns the list of available types.

    Returns:
        The JSON Schema dict, or list of available types.
    """
    from testerkit.schema_export import SCHEMA_MAP

    if yaml_type is None:
        return {
            "success": True,
            "available_types": list(SCHEMA_MAP.keys()),
            "message": "Pass yaml_type to get the schema for a specific type.",
        }

    if yaml_type not in SCHEMA_MAP:
        return problem(400, f"Unknown type '{yaml_type}'. Valid: {list(SCHEMA_MAP.keys())}")

    model = SCHEMA_MAP[yaml_type]
    return {
        "success": True,
        "type": yaml_type,
        "schema": model.model_json_schema(),
    }


# ---------------------------------------------------------------------------
# Tool 10: testerkit_metrics — manufacturing-test analytics
# ---------------------------------------------------------------------------


def metrics_tool(
    action: str,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    station_definition: str | None = None,
    test_phase: str | None = None,
    since: str | None = None,
    until: str | None = None,
    period: str = "day",
    top_n: int = 10,
    min_samples: int = 10,
    project: str | None = None,
    uut_lot_number: str | None = None,
    profile_id: str | None = None,
    sequence_id: str | None = None,
    readings: ReadingChoice = "first",
) -> dict[str, Any]:
    """Query manufacturing-test analytics (DuckDB SQL aggregated from parquet rows).

    Args:
        action: One of: yield, pareto, ppk, trend, retest, time_loss.
            ``yield`` returns yield rows per (part, hostname,
            station definition, phase, sequence, period)
            with FPY, final yield, total yield (passes per run), runs per unit, run
            counts, duration stats, RTY (rolled throughput yield) and DPMO (defects
            per million measurement opportunities).
        uut_part_number: Filter by part number.
        station_hostname: Filter by the computer's name.
        station_definition: Filter by the station file's id.
        uut_lot_number: Filter by lot number.
        profile_id: Filter by the test profile the run used.
        sequence_id: Filter by sequence. "(no sequence)" selects the runs that have none.
        test_phase: Filter by test phase. With none, development is hidden only when the other
            filters leave data from another phase; 'all' = no filter.
        since: Start of the window, inclusive. A date (``"2024-01-01"``) is each station's
            local day. A date with a time is compared with when the run started; it is UTC
            unless it has an offset.
        until: End of the window, inclusive. Read like ``since``.
        period: Time bucket — day, week, or month (default: day).
        top_n: Number of top failures for pareto (default: 10).
        min_samples: Minimum sample count for ppk (default: 10).
        readings: For ppk, which readings count when a unit was measured more than once:
            first (default), last or all.
        project: Project root path.
    """
    if new := METRICS_ACTIONS.get(action):
        return problem(400, f"action '{action}' is now '{new}'")
    if action not in get_args(MetricsAction):
        valid = list(get_args(MetricsAction))
        return problem(400, f"Unknown action '{action}'. Valid: {valid}")

    from testerkit.analysis.measurements_query import MeasurementsQuery

    data_dir = _resolve_data_dir(project)

    kwargs: dict[str, Any] = {
        "uut_part_number": uut_part_number,
        "station_hostname": station_hostname,
        "station_definition": station_definition,
        "test_phase": test_phase,
        "since": since,
        "until": until,
        "uut_lot_number": uut_lot_number,
        "profile_id": profile_id,
        "sequence_id": sequence_id,
    }

    with MeasurementsQuery(_data_dir=data_dir) as store:
        match action:
            case "yield":
                rows = store.yield_summary(**kwargs, period=period)
                return {"data": [r.model_dump() for r in rows]}
            case "pareto":
                rows = store.pareto(**kwargs, top_n=top_n)
                return {"data": [r.model_dump() for r in rows]}
            case "ppk":
                rows = store.ppk(**kwargs, min_samples=min_samples, readings=readings)
                return {"data": [r.model_dump() for r in rows]}
            case "trend":
                rows = store.trend(**kwargs, period=period)
                return {"data": [r.model_dump() for r in rows]}
            case "retest":
                rows = store.retest(**kwargs, period=period)
                return {"data": [r.model_dump() for r in rows]}
            case "time_loss":
                rows = store.time_loss(**kwargs, period=period)
                return {"data": [r.model_dump() for r in rows]}
            case _:
                return problem(400, f"Unknown action '{action}'")


# ---------------------------------------------------------------------------
# Tools: testerkit_input_set_cells / testerkit_input_set_values
# ---------------------------------------------------------------------------


def input_set_cells_tool(
    step_path: str,
    measurement_name: str,
    since: str,
    until: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    step_target: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    station_definition: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    input_set_codes: list[str] | None = None,
    include_retried: bool = False,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Cells of one measurement over a window of station days (each station's local calendar
    date; ``since`` and ``until`` are those dates, passed through unconverted).

    A cell is the measurements sharing one input set, scope (part, hostname,
    station definition, phase, sequence), outcome, attempt and limit set.
    ``characteristic`` and ``uut_pin`` match exactly: leave them out to match measurements that
    have none.

    Args:
        step_path: Step path of the measurement.
        step_target: Only the test of this file and function, as a row's ``step_target``
            names it (default: every test of the step).
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        until: Last station day of the window (default: no upper bound).
        characteristic: Characteristic of the measurement (default: none).
        uut_pin: UUT pin of the measurement (default: none).
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one hostname.
        station_definition: Narrow to one station definition.
        test_phase: Narrow to these test phases, a list (no default phase filter; an empty
            list or none means every phase).
        sequence_id: Narrow to one sequence.
        input_set_codes: Keep only these input sets (their ``input_set_code``; see
            ``testerkit_input_sets``).
        include_retried: Also return retried (superseded) attempts.
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import MeasurementsQuery
    from testerkit.data.read_models import (
        InputSetCellsRequest,
        cells_limit_refusal,
    )

    try:
        request = InputSetCellsRequest.model_validate(
            {
                "step_path": step_path,
                "step_target": step_target,
                "measurement_name": measurement_name,
                "characteristic": characteristic,
                "uut_pin": uut_pin,
                "since": since,
                "until": until,
                "uut_part_number": uut_part_number,
                "station_hostname": station_hostname,
                "station_definition": station_definition,
                "test_phase": test_phase,
                "sequence_id": sequence_id,
                "input_set_codes": input_set_codes,
                "include_retried": include_retried,
            }
        )
    except ValidationError as exc:
        return _request_not_valid(exc)
    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        cells = store.input_set_cells(request)
    return cells_limit_refusal(len(cells)) or {"data": [c.model_dump(mode="json") for c in cells]}


def input_set_days_tool(
    step_path: str,
    measurement_name: str,
    since: str,
    until: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    step_target: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    station_definition: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    input_set_codes: list[str] | None = None,
    include_retried: bool = False,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """The cells of ``testerkit_input_set_cells`` one station day at a time, oldest day first.

    The same arguments and filters; a cell's trend is its rows across the days.
    ``input_set_codes`` is required: name one to ten input sets (the trend limit). A window
    with more day rows than the cell limit is refused, never cut.
    ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
    measurements that have none.

    Args:
        step_path: Step path of the measurement.
        step_target: Only the test of this file and function, as a row's ``step_target``
            names it (default: every test of the step).
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        until: Last station day of the window (default: no upper bound).
        characteristic: Characteristic of the measurement (default: none).
        uut_pin: UUT pin of the measurement (default: none).
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one hostname.
        station_definition: Narrow to one station definition.
        test_phase: Narrow to these test phases, a list (an empty list or none means every
            phase).
        sequence_id: Narrow to one sequence.
        input_set_codes: Keep only these input sets (their ``input_set_code``; see
            ``testerkit_input_sets``).
        include_retried: Also return retried (superseded) attempts.
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import MeasurementsQuery
    from testerkit.data.read_models import (
        InputSetCellsRequest,
        cells_limit_refusal,
        trend_codes_refusal,
    )

    try:
        request = InputSetCellsRequest.model_validate(
            {
                "step_path": step_path,
                "step_target": step_target,
                "measurement_name": measurement_name,
                "characteristic": characteristic,
                "uut_pin": uut_pin,
                "since": since,
                "until": until,
                "uut_part_number": uut_part_number,
                "station_hostname": station_hostname,
                "station_definition": station_definition,
                "test_phase": test_phase,
                "sequence_id": sequence_id,
                "input_set_codes": input_set_codes,
                "include_retried": include_retried,
            }
        )
    except ValidationError as exc:
        return _request_not_valid(exc)
    refusal = trend_codes_refusal(request.input_set_codes)
    if refusal is not None:
        return refusal
    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        days = store.input_set_days(request)
    return cells_limit_refusal(len(days)) or {"data": [d.model_dump(mode="json") for d in days]}


def input_sets_tool(
    step_path: str,
    measurement_name: str,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    step_target: str | None = None,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """The input sets seen on one measurement: each one's ``input_set_code`` (as a cell of
    ``testerkit_input_set_cells`` carries it) and its full canonical set, a JSON list of
    input entries (name, pin, typed value, unit).

    Args:
        step_path: Step path of the measurement.
        step_target: Only the test of this file and function, as a row's ``step_target``
            names it (default: every test of the step).
        measurement_name: Measurement name.
        characteristic: Characteristic of the measurement (default: none).
        uut_pin: UUT pin of the measurement (default: none).
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import MeasurementsQuery
    from testerkit.data.read_models import MeasurementIdentity

    try:
        identity = MeasurementIdentity.model_validate(
            {
                "step_path": step_path,
                "step_target": step_target,
                "measurement_name": measurement_name,
                "characteristic": characteristic,
                "uut_pin": uut_pin,
            }
        )
    except ValidationError as exc:
        return _request_not_valid(exc)
    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        return {"data": [r.model_dump(mode="json") for r in store.input_sets(identity)]}


def measurement_identities_tool(
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    station_definition: str | None = None,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """The measurement identities (step, name, characteristic ID, pin) seen on each part and
    station, narrowed to ``uut_part_number``, ``station_hostname`` and
    ``station_definition`` when given.

    Args:
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one hostname.
        station_definition: Narrow to one station definition.
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import MeasurementsQuery

    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        rows = store.measurement_identities(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
        )
        return {"data": [r.model_dump(mode="json") for r in rows]}


def station_day_label_tool(
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    station_definition: str | list[str] | None = None,
    since: str | None = None,
    until: str | None = None,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """The label for the station days of the runs of ``uut_part_number``,
    ``station_hostname`` and ``station_definition``.

    Summary days are each station's local calendar date. The label names the zone of the
    stations in view: ``Day (station time, America/Los_Angeles)`` for one zone name,
    ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)`` for
    offsets that differ across a DST change, ``Day (each station's local time)`` for several
    zones, and ``UTC day`` when none of the runs recorded an offset. When only some runs
    recorded one, ``; older runs in UTC`` ends the parenthesis. Only runs whose station day
    is in ``since`` .. ``until`` count. A malformed ``since`` or ``until`` returns a 422
    problem object.

    Args:
        uut_part_number: Narrow to one part number or a list of them (an empty list or none
            means every part).
        station_hostname: Narrow to one hostname or a list of them (an empty list or
            none means every station).
        since: First station day, ``YYYY-MM-DD`` (inclusive).
        until: Last station day, ``YYYY-MM-DD`` (inclusive).
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import MeasurementsQuery

    day = TypeAdapter(IsoTime)
    days: dict[str, str | None] = {}
    parameter_errors: list[tuple[str, str]] = []
    for name, value in (("since", since), ("until", until)):
        try:
            days[name] = day.validate_python(value) if value is not None else None
        except ValidationError as exc:
            parameter_errors.append((name, exc.errors()[0]["msg"]))
    if parameter_errors:
        return RequestNotValidResponse.from_errors(
            [], parameter_errors=parameter_errors
        ).model_dump(mode="json")
    first, last = days["since"], days["until"]
    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        label = store.station_day_label(
            uut_part_number=uut_part_number,
            station_hostname=station_hostname,
            station_definition=station_definition,
            since=first,
            until=last,
        )
        return {"data": label.model_dump()}


def input_set_values_tool(
    step_path: str,
    measurement_name: str,
    since: str,
    input_set_code: str,
    until: str | None = None,
    day: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    step_target: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    station_definition: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    include_retried: bool = False,
    include: list[dict[str, str]] | None = None,
    measurement_outcome: str | None = None,
    limit_low: float | None = None,
    limit_high: float | None = None,
    limit_comparator: str | None = None,
    cell: dict[str, Any] | None = None,
    project: str | None = None,
    *,
    data_dir: Path | None = None,
) -> dict[str, Any]:
    """Raw measurement rows of one cell, from a ``testerkit_input_set_cells`` row.

    Pass the whole cell row as ``cell`` to get exactly that cell's rows (part, hostname, station
    definition, phase,
    outcome, attempt and limit set all matched exactly, null included). Or, for a hand-written
    query, pass the separate filters (``measurement_outcome``, the limit set, ...); each row
    says whether it is the ``final`` or a ``retried`` attempt. ``characteristic`` and
    ``uut_pin`` match exactly: leave them out to match measurements that have none.

    Args:
        step_path: Step path of the measurement.
        step_target: Only the test of this file and function, as a row's ``step_target``
            names it (default: every test of the step).
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        input_set_code: The input set's code, from ``testerkit_input_set_cells``.
        until: Last station day of the window (default: no upper bound).
        day: Narrow to one station day of the window (``YYYY-MM-DD``).
        characteristic: Characteristic of the measurement (default: none).
        uut_pin: UUT pin of the measurement (default: none).
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one hostname.
        station_definition: Narrow to one station definition.
        test_phase: Narrow to these test phases, a list (no default phase filter; an empty
            list or none means every phase).
        sequence_id: Narrow to one sequence.
        include_retried: Also return retried (superseded) attempts.
        include: Input / output fields to read back per row, as ``{"role": "output" |
            "input", "name": ...}`` objects; their values come back in each row's
            ``outputs`` / ``inputs``.
        measurement_outcome: Narrow to this measurement outcome (the cell's).
        limit_low: The cell's lower limit. Give the cell's non-null limit values (any of
            ``limit_low`` / ``limit_high`` / ``limit_comparator``) to match its limit set
            exactly; one left out matches null.
        limit_high: The cell's upper limit (see ``limit_low``).
        limit_comparator: The cell's limit comparator (see ``limit_low``).
        cell: One row of ``testerkit_input_set_cells`` exactly as returned. Replaces
            ``uut_part_number``, ``station_hostname``, ``station_definition``,
            ``test_phase``, ``sequence_id``,
            ``include_retried``, ``measurement_outcome`` and the limit fields, which must
            then be left out; its identity fields must equal this call's ``step_path``,
            ``measurement_name``, ``characteristic``, ``uut_pin`` and ``input_set_code``.
        project: Project root path.
    """
    from testerkit.analysis.measurements_query import IncludeFieldTypeError, MeasurementsQuery
    from testerkit.data.read_models import InputSetValuesRequest

    limit_set = {
        "limit_low": limit_low,
        "limit_high": limit_high,
        "limit_comparator": limit_comparator,
    }
    try:
        request = InputSetValuesRequest.model_validate(
            {
                **(limit_set if any(v is not None for v in limit_set.values()) else {}),
                "measurement_outcome": measurement_outcome,
                "step_path": step_path,
                "step_target": step_target,
                "measurement_name": measurement_name,
                "characteristic": characteristic,
                "uut_pin": uut_pin,
                "since": since,
                "until": until,
                "day": day,
                "input_set_code": input_set_code,
                "uut_part_number": uut_part_number,
                "station_hostname": station_hostname,
                "station_definition": station_definition,
                "test_phase": test_phase,
                "sequence_id": sequence_id,
                "include_retried": include_retried,
                "include": include,
                "cell": cell,
            }
        )
    except ValidationError as exc:
        return _request_not_valid(exc)
    with MeasurementsQuery(_data_dir=data_dir or _resolve_data_dir(project)) as store:
        try:
            rows = store.input_set_values(request)
        except IncludeFieldTypeError as exc:
            return RequestNotValidResponse.from_include_error(exc.index, str(exc)).model_dump(
                mode="json"
            )
        return {"data": [r.model_dump(mode="json", exclude={"file_path"}) for r in rows]}
