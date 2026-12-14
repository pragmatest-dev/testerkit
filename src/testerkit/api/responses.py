"""Response models for HTTP endpoints in :mod:`testerkit.api.app`.

Wraps the dict-shaped JSON payloads each endpoint returns into typed
Pydantic models so the auto-generated OpenAPI (``/api/openapi.json``)
carries enough type information for consumers to codegen against.

Naming convention: ``XListResponse`` for endpoints that wrap a list
under a single key (e.g. ``{"runs": [...]}``); ``XResponse`` for
endpoints that wrap a single object.

Most wrappers reference existing models elsewhere in the codebase
(:class:`~testerkit.analysis.runs_query.RunRow`,
:class:`~testerkit.analysis.steps_query.StepRow`, etc.). A few endpoints
delegate to query functions that return ad-hoc dicts — those use a
loose ``data: list[dict[str, Any]]`` shape with a note that the
schema crystallises at 1.0.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepNode, StepRow
from testerkit.api.models import ActiveRun
from testerkit.api.schemas import CapabilitySummary, RequirementSummary
from testerkit.data.measurement_lookup import MeasurementIdentitiesPage
from testerkit.data.measurement_summary import MeasurementViewResult
from testerkit.data.read_models import (
    InputSetCell,
    InputSetsCatalogRow,
    InputSetValueRow,
    MeasurementDaySummaryRow,
    StationDayLabel,
)
from testerkit.models.asset import AssetKind, AssetRole, FixtureAssetSite
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.config_problem import ConfigProblem
from testerkit.models.definition_files import DefinitionFiles
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig, ProfileEntry
from testerkit.models.sequence import SequenceConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.prompts.relay import OpenDialog
from testerkit.store import merged_definition_files

# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


class RunsListResponse(BaseModel):
    """``GET /runs`` — list of recent runs (denormalized run-level summaries)."""

    runs: list[RunRow]


class MeasurementsListResponse(BaseModel):
    """``GET /runs/{run_id}/measurements`` — flat measurement rows.

    Each row mirrors the parquet ``record_type='measurement'`` shape
    with all run / step / measurement context denormalized.
    """

    measurements: list[dict[str, Any]]


class StepsListResponse(BaseModel):
    """``GET /runs/{run_id}/steps`` — ordered step rows."""

    steps: list[StepRow]


class StepsTreeResponse(BaseModel):
    """``GET /runs/{run_id}/steps/tree`` — hierarchical step tree."""

    tree: list[StepNode]


class RunLaunchResponse(BaseModel):
    """``POST /runs`` — kick-off acknowledgement."""

    run_id: str
    status: Literal["running"]


# ---------------------------------------------------------------------------
# Active runs
# ---------------------------------------------------------------------------


class ActiveRunsResponse(BaseModel):
    """``GET /active`` — currently-tracked runs."""

    active_runs: list[ActiveRun]
    count: int


# ---------------------------------------------------------------------------
# Dialogs
# ---------------------------------------------------------------------------


class DialogsListResponse(BaseModel):
    """``GET /dialogs`` — the open operator dialogs of the project."""

    dialogs: list[OpenDialog]


class DialogRespondAck(BaseModel):
    """``POST /dialogs/{dialog_id}/respond`` — the answer was offered; the asking run decides."""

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


class PartResponse(PartDefinition):
    """``GET /parts/{id}`` — the part with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles


class SequenceResponse(SequenceConfig):
    """``GET /sequences/{id}`` — the sequence with its id."""

    id: str


class FixtureResponse(FixtureDefinition):
    """``GET /fixtures/{id}`` — the fixture with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles


class InstrumentResponse(InstrumentDefinition):
    """``GET /instruments/{id}`` — the instrument definition with its id.

    ``base`` is left out: the values are merged, and ``files`` names the chain (Y218 (48)).
    """

    id: str
    base: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    files: DefinitionFiles


_D = TypeVar("_D", bound=BaseModel)


def with_id(response_cls: type[_D], definition: BaseModel, **extra: Any) -> _D:
    """The definition as its response model, which carries the id (and any *extra* fields)."""
    return response_cls.model_validate({**dict(definition), **extra})


def definition_response(
    response_cls: type[_D],
    kind: Literal["part", "station", "fixture", "instrument"],
    definition: PartDefinition | StationDefinition | FixtureDefinition | InstrumentDefinition,
    project_root: Path | None = None,
) -> _D:
    """A definition as its single-fetch body: merged values, ``id`` and ``files`` (Y218 (68)).

    The one builder behind ``GET /<kind>/{id}``, the list rows, MCP and the CLI.
    """
    return with_id(
        response_cls,
        definition,
        files=merged_definition_files(kind, definition.id, project_root=project_root),
    )


class PartsListResponse(BaseModel):
    """``GET /parts`` — each part as ``GET /parts/{id}`` returns it (Y218 (68))."""

    parts: list[PartResponse]
    problems: list[ConfigProblem]


class PartRequirementsResponse(BaseModel):
    """``GET /parts/{part_id}/requirements`` — required capabilities."""

    part_id: str
    requirements: list[RequirementSummary]


class StationsListResponse(BaseModel):
    """``GET /stations`` — each station as ``GET /stations/{id}`` returns it (Y218 (68))."""

    stations: list[StationResponse]
    problems: list[ConfigProblem]


class SequenceSummary(BaseModel):
    """One sequence in ``GET /sequences``: its id and interface, e.g. ``buck(temp=25, vin=5.0)``.

    ``step_count`` is the number of top-level steps in the file; a call step counts as one.
    """

    id: str
    interface: str
    description: str | None = None
    step_count: int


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


LimitLayer = Literal["profile", "step", "sequence default", "removed by profile", "removed by step"]
SettingLayer = Literal["profile", "step", "sequence default", "profile default"]


class LimitOrigin(BaseModel):
    """One limit of a step and the layer it comes from."""

    name: str
    origin: LimitLayer
    # The limit as the run judges it ("3.2 to 3.4 V"); ``None`` when a layer removed it.
    value: str | None = None


class SettingView(BaseModel):
    """One resolved setting of a step (params, sweeps, retry, marks, on_fail) and its layer."""

    name: str
    value: str
    origin: SettingLayer


class ProfileStepView(BaseModel):
    """One step of a profile's sequence as the profile leaves it."""

    path: str
    kind: Literal["test", "call", "prompt"]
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


class StationCapabilitiesResponse(BaseModel):
    """``GET /stations/{station_id}/capabilities`` — what the station provides."""

    station_id: str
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

    Each metric (``summary``, ``pareto``, ``ppk``, ``trend``,
    ``retest``, ``time-loss``) wraps its DuckDB-aggregated rows under
    ``data``. The row shape is metric-specific; this stays loosely
    typed until 1.0 when the analytics surface freezes.
    """

    data: list[dict[str, Any]] = Field(default_factory=list)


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


class MeasurementIdentitiesResponse(MeasurementIdentitiesPage):
    """``GET /metrics/measurement-identities`` — one bounded page of the measurement identities
    seen on each part and station (``limit`` is the effective page size, at most 100)."""


class MeasurementViewResponse(BaseModel):
    """``POST /metrics/measurement-view`` — the compact summary of one measurement."""

    data: MeasurementViewResult


class StationDayLabelResponse(BaseModel):
    """``GET /metrics/station-day-label`` — the label for the station days of the runs in view."""

    data: StationDayLabel


class InputSetValuesResponse(BaseModel):
    """``POST /metrics/input-set-values`` — the raw measurement rows of one input set, with the
    requested ``include`` fields in each row's ``inputs`` / ``outputs`` (``file_path`` omitted)."""

    data: list[InputSetValueRow]


# ---------------------------------------------------------------------------
# Loose passthrough — events / sessions / channels / MCP parity
# ---------------------------------------------------------------------------
#
# These endpoints delegate to MCP tool functions or DuckDB query
# helpers that return ad-hoc dict payloads. Until the MCP tool surface
# crystallises with typed contracts (post-0.1.0), use a permissive
# ``dict[str, Any]`` shape and document the actual keys in the
# endpoint docstring.


class GenericObjectResponse(BaseModel):
    """Permissive passthrough for endpoints that return ad-hoc objects.

    Used for events/sessions/channels/MCP-parity endpoints whose
    return shape is defined by the underlying tool/query function.
    The wire format is whatever ``model_extra`` allows.
    """

    model_config = {"extra": "allow"}
