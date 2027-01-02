"""Response models for HTTP endpoints in :mod:`testerkit.api.app`.

Wraps the dict-shaped JSON payloads each endpoint returns into typed
Pydantic models so the auto-generated OpenAPI (``/api/openapi.json``)
carries enough type information for consumers to codegen against.

Naming convention: ``XListResponse`` for endpoints that wrap a list
under a single key (e.g. ``{"runs": [...]}``); ``XResponse`` for
endpoints that wrap a single object.

Most wrappers reference existing models elsewhere in the codebase
(:class:`~testerkit.analysis.runs_query.RunRow`,
:class:`~testerkit.analysis.steps_query.StepRow`, etc.). Where a part of
an answer is free-form (event payloads, sample values, metric rows) it
is typed ``dict[str, Any]`` with a comment or docstring saying why.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar

from pydantic import BaseModel, BeforeValidator, Field
from pydantic.json_schema import SkipJsonSchema

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepRow
from testerkit.api.models import ActiveRun
from testerkit.api.schemas import CapabilitySummary, RequirementSummary
from testerkit.data._json_numbers import SPELLED
from testerkit.data.channels.models import ChannelDescriptor, ChannelStreamData, ChannelWithRecent
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    InputSetValueRow,
    MeasurementCombinationsCatalogRow,
    MeasurementDaySummaryRow,
    StationDayLabel,
)
from testerkit.models.asset import AssetKind, AssetRole, FixtureAssetSite
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import ConfigProblem, FileNote, FileWarning
from testerkit.models.definition_files import DefinitionFiles
from testerkit.models.instrument import SearchProblem
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig, ProfileEntry
from testerkit.models.sequence import CLEARABLE_KEYS, SequenceConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.prompts.relay import OpenPrompt
from testerkit.store import merged_definition_files

# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


class RunResponse(RunRow):
    """One run as the API lists it: ``file_path``, a storage path, is left out."""

    file_path: SkipJsonSchema[str | None] = Field(
        default=None, exclude=True, json_schema_extra={"reference": "hidden"}
    )


class PageResponse(BaseModel):
    """What every list that is answered in pages carries beside its entries (Y218 (182))."""

    total: int = Field(description="How many entries match the filters, over all pages.")
    next_cursor: str | None = Field(
        default=None,
        description="Give it as `cursor` to get the next page; left out on the last page.",
    )


class RunsListResponse(PageResponse):
    """``GET /runs`` — list of recent runs (denormalized run-level summaries)."""

    runs: list[RunResponse]


class StepResponse(StepRow):
    """One step or vector row as the API answers it: ``file_path``, a storage path, is left out."""

    file_path: SkipJsonSchema[str | None] = Field(
        default=None, exclude=True, json_schema_extra={"reference": "hidden"}
    )


class StepNodeResponse(BaseModel):
    """One node of the step tree: the step, its vector rows and its child steps."""

    step: StepResponse
    vectors: list[StepResponse] = Field(default_factory=list)
    children: list[StepNodeResponse] = Field(default_factory=list)


class MeasurementsListResponse(BaseModel):
    """``GET /runs/{run_id}/measurements`` — flat measurement rows.

    Each row mirrors the parquet ``record_type='measurement'`` shape
    with all run / step / measurement context denormalized.
    """

    measurements: Annotated[list[dict[str, Any]], SPELLED]


class StepsListResponse(BaseModel):
    """``GET /runs/{run_id}/steps`` — ordered step rows."""

    steps: list[StepResponse]


class StepsTreeResponse(BaseModel):
    """``GET /runs/{run_id}/steps/tree`` — hierarchical step tree."""

    tree: list[StepNodeResponse]


class RunLaunchResponse(BaseModel):
    """``POST /runs`` — kick-off acknowledgement."""

    run_id: str
    status: Literal["running"]
    #: The run's page, when ``testerkit serve`` is running on this machine.
    live_url: str | None = None
    #: What to check about the launch's settings, such as a phase that
    #: ``testerkit.yaml`` does not list.
    warning: str | None = None


# ---------------------------------------------------------------------------
# Active runs
# ---------------------------------------------------------------------------


class ActiveRunsResponse(BaseModel):
    """``GET /active`` — currently-tracked runs."""

    active_runs: list[ActiveRun]


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------


class PromptsListResponse(BaseModel):
    """``GET /prompts`` — the open operator prompts of the project."""

    prompts: list[OpenPrompt]


class PromptAnswerAck(BaseModel):
    """``POST /prompts/{prompt_id}/answer`` — the answer was offered; the asking run decides."""

    status: Literal["offered"]


# ---------------------------------------------------------------------------
# Parts & Stations
# ---------------------------------------------------------------------------

# A definition's id is its file name, so the models leave it out of what they
# write to a file. These API bodies add it back (Y173).


class StationResponse(StationDefinition):
    """``GET /stations/{id}`` — the station with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles
    version: str | None = None


class PartResponse(PartDefinition):
    """``GET /parts/{id}`` — the part with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles
    version: str | None = None


class SequenceResponse(SequenceConfig):
    """``GET /sequences/{id}`` — the sequence with its id."""

    id: str
    version: str | None = None


class FixtureResponse(FixtureDefinition):
    """``GET /fixtures/{id}`` — the fixture with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles
    version: str | None = None


class InstrumentResponse(InstrumentDefinition):
    """``GET /instruments/{id}`` — the instrument definition with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles
    version: str | None = None


_D = TypeVar("_D", bound=BaseModel)


def with_id(response_cls: type[_D], definition: BaseModel, **extra: Any) -> _D:
    """The definition as its response model, which carries the id (and any *extra* fields)."""
    stated = {
        key: value
        for key, value in definition
        if key not in CLEARABLE_KEYS or key in definition.model_fields_set
    }
    if isinstance(definition, SequenceConfig):
        stated = definition.keyed_as_written(stated)
    return response_cls.model_validate({**stated, **extra})


def definition_response(
    response_cls: type[_D],
    kind: Literal["part", "station", "fixture", "instrument"],
    definition: PartDefinition | StationDefinition | FixtureDefinition | InstrumentDefinition,
    project_root: Path | None = None,
    **extra: Any,
) -> _D:
    """A definition as its single-fetch body: merged values, ``id`` and ``files`` (Y218 (68)).

    The one builder behind ``GET /<kind>/{id}``, the list rows, MCP and the CLI.
    """
    files = merged_definition_files(kind, definition.id, project_root=project_root)
    return with_id(response_cls, definition, files=files, **extra)


class PartsListResponse(BaseModel):
    """``GET /parts`` — each part as ``GET /parts/{id}`` returns it (Y218 (68))."""

    parts: list[PartResponse]
    problems: list[ConfigProblem]


class PartRequirementsResponse(BaseModel):
    """``GET /parts/{part_id}/requirements`` — required capabilities."""

    part_definition: str
    requirements: list[RequirementSummary]


class StationsListResponse(BaseModel):
    """``GET /stations`` — each station as ``GET /stations/{id}`` returns it (Y218 (68))."""

    stations: list[StationResponse]
    problems: list[ConfigProblem]


class SequenceSummary(BaseModel):
    """One sequence in ``GET /sequences``: its id and interface, e.g. ``buck(temp=25, vin=5.0)``.

    ``step_count`` is the number of top-level steps in the file, in ``setup:``, the main list and
    ``cleanup:``; a call step counts as one.
    """

    id: str
    interface: str
    description: str | None = None
    step_count: int
    version: str | None = None


class SequencesListResponse(BaseModel):
    """``GET /sequences`` — sequence summaries."""

    sequences: list[SequenceSummary]
    problems: list[ConfigProblem]


class FixturesListResponse(BaseModel):
    """``GET /fixtures`` — each fixture as ``GET /fixtures/{id}`` returns it (Y218 (68))."""

    fixtures: list[FixtureResponse]
    problems: list[ConfigProblem]


class ProfilesListResponse(BaseModel):
    """``GET /profiles`` — every profile (each is its own file)."""

    profiles: list[ProfileEntry]
    problems: list[ConfigProblem]


LimitLayer = Literal["profile", "step", "sequence_default", "removed_by_profile", "removed_by_step"]
SettingLayer = Literal[
    "profile",
    "step",
    "sequence_default",
    "profile_default",
    "removed_by_profile",
    "removed_by_step",
]


class LimitOrigin(BaseModel):
    """One limit of a step and the layer it comes from."""

    name: str
    origin: LimitLayer
    # The limit as the run judges it ("3.2 to 3.4 V"); ``None`` when a layer removed it.
    value: str | None = None


class SettingView(BaseModel):
    """One resolved setting of a step (params, sweeps, retry, marks, the stop and timeout settings)
    and its layer."""

    name: str
    # ``None`` when a layer's ``null`` removed an inherited stop or timeout setting.
    value: str | None = None
    origin: SettingLayer


class ProfileStepView(BaseModel):
    """One step of a profile's sequence as the profile leaves it."""

    path: str
    kind: Literal["test", "action", "sequence", "prompt"]
    target: str
    # The step's applied ``description:``: the profile's override when set, else the file's.
    description: str | None = None
    skipped: bool
    overrides: list[str]
    limits: list[LimitOrigin]
    # The step's marks as the run applies them: each layer replaces the list whole (Y131).
    marks: list[str]
    settings: list[SettingView] = Field(default_factory=list)


class ProfileKeyMatch(BaseModel):
    """One ``steps:`` key of a profile and what it names."""

    key: str
    # Step paths the key names in the profile's sequence; for a profile without a sequence,
    # the node ids of the project's test files it names (read without importing them).
    # Empty = names nothing.
    matched: list[str]


class ProfileDetail(BaseModel):
    """``GET /profiles/{id}``: a profile plus, when it names a sequence, its steps resolved."""

    id: str
    config: ProfileConfig
    steps: list[ProfileStepView]
    keys: list[ProfileKeyMatch]
    version: str | None = None


class StationCapabilitiesResponse(BaseModel):
    """``GET /stations/{station_id}/capabilities`` — what the station provides."""

    station_definition: str
    capabilities: list[CapabilitySummary]


# ---------------------------------------------------------------------------
# Instruments & Catalog
# ---------------------------------------------------------------------------


class InstrumentTypesResponse(BaseModel):
    """``GET /instruments/types`` — distinct catalog instrument types."""

    instrument_types: list[str]
    problems: list[ConfigProblem]


class InstrumentsListResponse(BaseModel):
    """``GET /instruments`` — each as ``GET /instruments/{id}`` returns it (Y218 (68))."""

    instruments: list[InstrumentResponse]
    problems: list[ConfigProblem]


class AssetRow(BaseModel):
    """One asset record: a physical copy of an instrument, a fixture or a station.

    ``id`` is the file name and ``kind`` says which of ``instrument`` / ``fixture`` /
    ``station`` it is a copy of; the definition id is under that key. The other fields
    are the per-kind facts and are absent where the kind has none.
    """

    id: str
    kind: AssetKind
    serial_number: str
    location: str | None = None
    instrument: str | None = None
    fixture: str | None = None
    station: str | None = None
    hostname: str | None = None
    uut_resource_name: str | None = None
    resource_name: str | None = None
    sites: dict[str, FixtureAssetSite] | None = None
    instruments: dict[str, AssetRole] | None = None
    cal_due: date | None = None
    cal_last: date | None = None
    cal_certificate: str | None = None
    cal_lab: str | None = None
    version: str | None = None


class AssetsResponse(BaseModel):
    """``GET /assets`` — asset records: one per physical copy of an instrument, fixture or
    station."""

    assets: list[AssetRow]
    problems: list[ConfigProblem]


# ---------------------------------------------------------------------------
# Manufacturing-test analytics
# ---------------------------------------------------------------------------


class MetricsResponse(BaseModel):
    """Shared shape for ``GET /metrics/*`` endpoints.

    Each metric (``yield``, ``pareto``, ``ppk``, ``trend``,
    ``retest``, ``time-loss``) wraps its DuckDB-aggregated rows under
    ``data``. The row shape is metric-specific; this stays loosely
    typed until 1.0 when the analytics surface freezes.
    """

    data: Annotated[list[dict[str, Any]], SPELLED] = Field(default_factory=list)


class InputSetCellsResponse(BaseModel):
    """``POST /metrics/input-set-cells`` — one cell per input set, scope, outcome, attempt
    and limit set over the requested window."""

    data: list[InputSetCell]


class InputSetCellsBatchResponse(BaseModel):
    """``POST /metrics/input-set-cells/batch`` — one single-route response per request, in the
    order of the requests."""

    data: list[InputSetCellsResponse]


class InputSetDaysResponse(BaseModel):
    """``POST /metrics/input-set-days`` — the day rows behind the cells of the requested
    window, oldest day first."""

    data: list[MeasurementDaySummaryRow]


class InputSetsResponse(BaseModel):
    """``POST /metrics/input-sets`` — the input sets of one measurement identity: short code
    and full canonical set."""

    data: list[InputSetsCatalogRow]


class MeasurementIdentitiesResponse(BaseModel):
    """``GET /metrics/measurement-identities`` — the measurement identities seen on each part
    and station."""

    data: list[MeasurementCombinationsCatalogRow]


class StationDayLabelResponse(BaseModel):
    """``GET /metrics/station-day-label`` — the label for the station days of the runs in view."""

    data: StationDayLabel


class InputSetValuesResponse(BaseModel):
    """``POST /metrics/input-set-values`` — the raw measurement rows of one input set, with the
    requested ``include`` fields in each row's ``inputs`` / ``outputs`` (``file_path`` omitted)."""

    data: list[InputSetValueRow]


# ---------------------------------------------------------------------------
# Files, events and sessions
# ---------------------------------------------------------------------------


class FileCatalogRow(BaseModel):
    """One artifact of the file catalog. ``uri`` is the address of its bytes."""

    uri: str
    session_id: str | None
    run_id: str | None
    name: str | None
    path: str | None
    mime: str | None
    extension: str | None
    size_bytes: int | None
    instrument_role: str | None
    instrument_resource_name: str | None
    created_at: datetime | None
    #: The writer's own metadata, as JSON text.
    attributes: str | None


class FilesCatalogResponse(PageResponse):
    """``GET /files`` — catalog rows, newest first."""

    files: list[FileCatalogRow]


class EventsResponse(PageResponse):
    """``GET /events`` — the newest matching events, oldest first."""

    # Free-form: each event type has its own payload fields.
    events: Annotated[list[dict[str, Any]], SPELLED]


class SessionsResponse(PageResponse):
    """``GET /sessions`` — the ``session.started`` event of each listed session."""

    # Free-form: an event, payload fields and all.
    sessions: Annotated[list[dict[str, Any]], SPELLED]


class SessionDetailResponse(BaseModel):
    """``GET /sessions/{session_id}`` — every event of one session."""

    session_id: str
    # Free-form: each event type has its own payload fields.
    events: Annotated[list[dict[str, Any]], SPELLED]


# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------


class ChannelsListResponse(BaseModel):
    """``GET /channels`` — one descriptor per stream and kind."""

    channels: list[ChannelDescriptor]


class ChannelsRecentResponse(BaseModel):
    """``GET /channels/_recent`` — each stream and kind's descriptor with its recent samples."""

    channels: list[ChannelWithRecent]


class ChannelDataResponse(BaseModel):
    """``GET /channels/{channel_id}`` when one stream (or none) matches."""

    channel_id: str
    # Free-form: a sample's value has the type of its channel.
    data: Annotated[list[dict[str, Any]], SPELLED]


class ChannelStreamsResponse(BaseModel):
    """``GET /channels/{channel_id}`` when the name matches several streams.

    ``site`` is present only on a stream of a multi-site launch.
    """

    channel_id: str
    streams: list[ChannelStreamData]


# ---------------------------------------------------------------------------
# Discovery, project files and reference (MCP parity)
# ---------------------------------------------------------------------------


def _as_text(value: Any) -> Any:
    return value if value is None or isinstance(value, str) else str(value)


# A discovery plugin that reports a serial as a number must not lose the whole scan.
_PluginText = Annotated[str, BeforeValidator(_as_text)]


class DiscoveredResource(BaseModel):
    """One instrument a scan found; identity fields are null when it reported none."""

    resource_name: _PluginText
    protocol: str
    manufacturer: _PluginText | None
    model: _PluginText | None
    serial_number: _PluginText | None
    type: str | None
    definition: str | None


class DiscoverResponse(BaseModel):
    """``POST /discover`` — the instruments found."""

    success: bool
    count: int
    protocols_scanned: list[str]
    available_protocols: list[str]
    resources: list[DiscoveredResource]
    problems: dict[str, SearchProblem] = Field(
        default_factory=dict,
        description="Each protocol that could not search, or not search everything, and why.",
    )


class OpenEntityResponse(BaseModel):
    """``GET /open`` — the UI address of an entity."""

    success: bool
    url: str
    message: str


class YamlSchemaResponse(BaseModel):
    """``GET /schema/{yaml_type}`` — the JSON Schema of one YAML file type."""

    success: bool
    type: str
    # Free-form: a JSON Schema document. Aliased: ``schema`` is a BaseModel attribute.
    schema_: dict[str, Any] = Field(alias="schema")


class SaveResponse(BaseModel):
    """``POST /save/{entity_type}/{entity_id}`` — what was written, or would be.

    ``diff`` is the change as a unified diff (empty when nothing changes) and ``version`` the
    file's version afterwards; with ``preview`` nothing is written and ``version`` is the
    current one, ``null`` for a new file. A test file has no ``id``, ``diff`` or ``version``;
    ``warnings`` is present only when a station or sequence save has some; a sequence's name
    each step whose test does not exist.
    """

    success: bool
    id: str | None = None
    path: str
    diff: str | None = None
    version: str | None = None
    warnings: list[str] | None = None


class NewEntityResponse(BaseModel):
    """``POST /new/{entity_type}`` — the definition copied from a template."""

    success: bool
    id: str
    path: str
    template: str


class ReadTemplateResponse(BaseModel):
    """``GET /read`` of a ``template:`` path."""

    type: Literal["template", "reference"]
    name: str
    content: str
    notes: list[str] | None = None


class DirectoryEntry(BaseModel):
    """One entry of a directory."""

    name: str
    type: Literal["dir", "file"]


class ReadDirectoryResponse(BaseModel):
    """``GET /read`` of a directory."""

    type: Literal["directory"]
    path: str
    contents: list[DirectoryEntry]


class ReadFileResponse(BaseModel):
    """``GET /read`` of a project file or a ``docs:`` page."""

    type: Literal["file", "docs"]
    path: str
    content: str


class ValidatedFile(BaseModel):
    """One validated file."""

    file: str
    status: Literal["passed", "failed"]
    errors: list[str]
    warnings: list[FileWarning]
    notes: list[FileNote]


class ValidateResponse(BaseModel):
    """``GET /validate`` — one result per file; ``not_checked`` says why the rest was skipped."""

    files: list[ValidatedFile]
    passed: int
    failed: int
    not_checked: str | None = None


class EnumCandidate(BaseModel):
    """One enum value an abbreviation can mean."""

    enum_value: str
    enum_type: str
    name: str
    instrument_classes: list[str]
    matched_on: str


class EnumLookupResponse(BaseModel):
    """``GET /enum/{abbrev}`` — candidates; ``message`` is present when there is none."""

    term: str
    candidates: list[EnumCandidate]
    message: str | None = None


class EnumReferenceResponse(BaseModel):
    """``GET /enum-reference`` — the reference table as markdown."""

    markdown: str
