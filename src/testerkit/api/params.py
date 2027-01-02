"""Parameter types the HTTP routes and the MCP tools share, so both refuse the same values.

A value of the wrong form is a 422 that names the parameter (Y213, Y218 (27)). An empty string
passes: it already counted as not given.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal, get_args
from uuid import UUID

from pydantic import AfterValidator, Field
from pydantic_core import PydanticCustomError

from testerkit.analysis.measurement_facets import ReadingChoice
from testerkit.data.channels.models import ChannelKind as SampleKind
from testerkit.data.events import EVENT_TYPE_NAMES
from testerkit.data.models import Outcome
from testerkit.data.page_cursor import NOT_A_CURSOR, read_cursor
from testerkit.models.enums import Comparator, one_of
from testerkit.schema_export import SCHEMA_MAP

# The forms the store can compare: Python also reads 20260131, 2026-W05 and 2026-01-31T14.
_DATE_OR_TIME = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}.*)?")


def _iso_time(value: str) -> str:
    if value:
        try:
            datetime.fromisoformat(value)
            readable = _DATE_OR_TIME.fullmatch(value) is not None
        except ValueError:
            readable = False
        if not readable:
            raise PydanticCustomError(
                "iso_time", "Not a date or time such as 2026-01-31 or 2026-01-31T14:00:00Z"
            )
    return value


def _uuid_text(value: str) -> str:
    if value:
        try:
            UUID(value)
        except ValueError:
            raise PydanticCustomError("uuid_text", "Not a full UUID") from None
    return value


def _file_uri(value: str) -> str:
    if not value.startswith("file://") or "\0" in value:
        raise PydanticCustomError("file_uri", "Not a file:// URI")
    return value


def _cursor_of(kind: str) -> AfterValidator:
    def check(value: str) -> str:
        if value:
            try:
                read_cursor(kind, value)
            except ValueError:
                raise PydanticCustomError("cursor", NOT_A_CURSOR) from None
        return value

    return AfterValidator(check)


IsoTime = Annotated[str, AfterValidator(_iso_time)]
UuidText = Annotated[str, AfterValidator(_uuid_text)]
FileUri = Annotated[str, AfterValidator(_file_uri)]
Period = Literal["day", "week", "month"]

# The fixed value sets. The code that checks a value and the schema that lists the values both
# read them here.
PROJECT_ACTIONS = (
    "init",
    "list",
    "get",
    "save",
    "read",
    "new",
    "validate",
    "lookup_enum",
    "enum_reference",
)
ENTITY_TYPES = [
    "station",
    "part",
    "sequence",
    "fixture",
    "instrument",
    "asset",
    "profile",
    "run",
]
# Everything except "run" (read-only test results) can be saved.
SAVEABLE_TYPES = [
    "station",
    "part",
    "sequence",
    "fixture",
    "instrument",
    "asset",
    "profile",
    "test",
]
MetricsAction = Literal["yield", "pareto", "ppk", "trend", "retest", "time_loss"]
RunsAction = Literal["list", "get", "refused"]
StepsAction = Literal["list", "tree"]
# What ``open`` opens, and the folder of each in the browser address.
OPEN_PAGES = {"part": "parts", "station": "stations", "run": "results", "fixture": "fixtures"}

ProjectActionText = Annotated[str, one_of(PROJECT_ACTIONS)]
EntityTypeText = Annotated[str, one_of(dict.fromkeys([*ENTITY_TYPES, *SAVEABLE_TYPES]))]
SaveableTypeText = Annotated[str, one_of(SAVEABLE_TYPES)]
MetricsActionText = Annotated[str, one_of(get_args(MetricsAction))]
RunsActionText = Annotated[str, one_of(get_args(RunsAction))]
StepsActionText = Annotated[str, one_of(get_args(StepsAction))]
SchemaTypeText = Annotated[str, one_of(SCHEMA_MAP)]
OutcomeText = Annotated[str, one_of(Outcome)]
ComparatorText = Annotated[str, one_of(Comparator)]

# The parameters that more than one route or tool takes. The description is what the API
# description, an agent and the reference pages show, so it is written once.
RunId = Annotated[str, Field(description="The run's id, or a start of it that only one run has.")]
PartFilter = Annotated[str | None, Field(description="Only runs of this part number.")]
LotFilter = Annotated[str | None, Field(description="Only runs of this lot.")]
StationFilter = Annotated[
    str | None,
    Field(description="Only runs on this station definition, by its file name without `.yaml`."),
]
HostnameFilter = Annotated[
    str | None, Field(description="Only runs from the computer with this name.")
]
ProfileFilter = Annotated[str | None, Field(description="Only runs with this test profile.")]
SequenceFilter = Annotated[
    str | None,
    Field(description="Only runs of this sequence. `(no sequence)` selects the runs without one."),
]
PhaseFilter = Annotated[str | None, Field(description="Only runs of this phase.")]
MetricsPhase = Annotated[
    str | None,
    Field(
        description=(
            "Only runs of this phase, or `all` for every phase. Left out, development "
            "runs are hidden when the other filters leave runs of another phase. "
            "Rehearsals are never counted."
        )
    ),
]
MetricsSince = Annotated[
    IsoTime | None,
    Field(
        description=(
            "First day or time of the period, as ISO 8601; a date is the station's day. A date "
            "with a time is compared with when the run started, and is UTC unless it has an "
            "offset."
        )
    ),
]
MetricsUntil = Annotated[
    IsoTime | None,
    Field(
        description=(
            "Last day or time of the period, itself included, as ISO 8601; a date is the "
            "station's day. A date with a time is compared with when the run started, and is "
            "UTC unless it has an offset."
        )
    ),
]
MetricsPeriod = Annotated[
    Period, Field(description="Length of time that one row of the answer covers.")
]
TopN = Annotated[int, Field(description="How many of the most frequent failures are listed.")]
MinSamples = Annotated[
    int, Field(description="How many readings a measurement must have to be listed.")
]
ReadingsOfUnit = Annotated[
    ReadingChoice,
    Field(
        description=(
            "Which readings count when a unit was measured more than once: its `first` ever, its "
            "`last` or `all`."
        )
    ),
]
DaySince = Annotated[
    IsoTime | None,
    Field(description="First station day, `YYYY-MM-DD`: the calendar date at the station."),
]
DayUntil = Annotated[
    IsoTime | None, Field(description="Last station day, `YYYY-MM-DD`, itself included.")
]
PartNumbers = Annotated[
    str | list[str] | None,
    Field(description="Only runs of this part number, or of one in a list; left out, every part."),
]
Hostnames = Annotated[
    str | list[str] | None,
    Field(
        description=(
            "Only runs from the computer with this name, or from one in a list; left out, "
            "every computer."
        )
    ),
]
IdentityPart = Annotated[str | None, Field(description="Only measurements of this part number.")]
IdentityHostname = Annotated[
    str | None, Field(description="Only measurements from the computer with this name.")
]
Definitions = Annotated[
    str | list[str] | None,
    Field(
        description=(
            "Only runs on this station definition, by its file name without `.yaml`, or on "
            "one in a list; left out, every one."
        )
    ),
]
IdentityDefinition = Annotated[
    str | None,
    Field(
        description=(
            "Only measurements on this station definition, by its file name without `.yaml`."
        )
    ),
]
IncludeIncomplete = Annotated[
    bool,
    Field(
        description=(
            "Also gives the steps that are running or have not started. A step "
            "with no `started_at` and no outcome has not started. One that has started "
            "and not ended is running, until the run has ended."
        )
    ),
]
HistoryMeasurement = Annotated[
    str | None,
    Field(
        description=(
            "Look at this measurement at every condition, passed or failed; left out, at "
            "every failed reading of the run."
        )
    ),
]
EventSession = Annotated[
    UuidText | None, Field(description="Only events of this session, by its full id.")
]
EventType = Annotated[
    Annotated[str, one_of(EVENT_TYPE_NAMES)] | None,
    Field(description="Only events of this type, such as `session.started`."),
]
ROLE_IS_INSTRUMENT_ROLE = "`role` is now `instrument_role`"  # of the events (#466)
EventRole = Annotated[
    str | None, Field(description="Only events of the instrument with this role.")
]
EventSince = Annotated[
    IsoTime | None,
    Field(
        description=(
            "Only events after this time, as an ISO 8601 time. A time without an offset is UTC."
        )
    ),
]
EventUntil = Annotated[
    IsoTime | None,
    Field(
        description=(
            "Only events up to this time, itself included, as an ISO 8601 time; a date includes "
            "that day. A time without an offset, and a date, are UTC."
        )
    ),
]
ChannelId = Annotated[str, Field(description="Name of the channel, such as `scope.ch1_waveform`.")]
ChannelSession = Annotated[str | None, Field(description="Only samples of this session.")]
LastN = Annotated[int | None, Field(description="Only the newest samples, at most this many.")]
MaxPoints = Annotated[
    int | None,
    Field(
        description=(
            "Reduce the answer to at most this many samples that keep the shape of the curve."
        )
    ),
]
ChannelRole = Annotated[
    str | None, Field(description="Only samples that the instrument with this role read.")
]
ChannelInstrumentChannel = Annotated[
    str | None, Field(description="Only samples from this channel of the instrument.")
]
ChannelPin = Annotated[
    str | None,
    Field(
        description=(
            "Only samples read at this pin of the unit; an empty text selects samples "
            "without a pin."
        )
    ),
]
SITE_IS_SITE_INDEX = "`site` is now `site_index`, the number of the site (the first is 0)"
ChannelSiteIndex = Annotated[
    int | Literal[""] | None,
    Field(
        description=(
            "Only samples of the site with this number in a run with several sites (the first "
            "is 0); an empty text selects samples from outside one."
        )
    ),
]
ChannelWriter = Annotated[
    str | None,
    Field(
        description=(
            "Only samples of one writer (one producing process): the first 8 characters of the "
            "writer id stored in the file, as in each sample's `writer_key`; an empty text "
            "selects samples TesterKit 0.7 wrote."
        )
    ),
]
ChannelKind = Annotated[
    Annotated[str, one_of(SampleKind)] | None,
    Field(description="Only samples of one kind of value."),
]
FileUriFilter = Annotated[
    str | None, Field(description="Only the file with this `file://` address.")
]
FileSession = Annotated[str | None, Field(description="Only files that this session saved.")]
FileRun = Annotated[str | None, Field(description="Only files of this run.")]
Limit = Annotated[
    int, Field(description="How many entries the answer has at most; the newest ones are given.")
]
_CURSOR = (
    "The `next_cursor` of an earlier answer with the same filters, for the entries that follow "
    "it; left out, the newest."
)
RunsCursor = Annotated[Annotated[str, _cursor_of("runs")] | None, Field(description=_CURSOR)]
EventsCursor = Annotated[Annotated[str, _cursor_of("events")] | None, Field(description=_CURSOR)]
SessionsCursor = Annotated[
    Annotated[str, _cursor_of("sessions")] | None, Field(description=_CURSOR)
]
FilesCursor = Annotated[Annotated[str, _cursor_of("files")] | None, Field(description=_CURSOR)]
_STAR = (
    "The whole value matches, and `*` stands for any characters: `A-1` is only `A-1`, `A-1*` "
    "starts with it, `*17` ends with it. Upper and lower case differ."
)
SerialFilter = Annotated[
    str | None,
    Field(description=f"Only runs of the unit with this serial number. {_STAR}"),
]
ProjectNameFilter = Annotated[
    str | None,
    Field(
        description=(
            "Only runs of the project with this name, without regard to capitals: the `name` "
            "in its `testerkit.yaml`."
        )
    ),
]
GitRemoteFilter = Annotated[
    str | None,
    Field(
        description=(
            "Only runs of the repository at this address; without `project_name`, only those "
            "that saved no project name, so runs of named projects are left out. The SSH and "
            "HTTPS forms of one repository match. With `project_name`, a run that saved no "
            "address counts by its name."
        )
    ),
]
InstrumentRoleFilter = Annotated[
    str | None,
    Field(
        description=(
            "Only runs that recorded an instrument under this role, such as `dmm`. With "
            f"`instrument_serial_number`, both are one instrument. Mocks are left out. {_STAR}"
        )
    ),
]
InstrumentSerialFilter = Annotated[
    str | None,
    Field(
        description=(
            "Only runs that recorded an instrument with this serial number; mocks are left "
            f"out. {_STAR}"
        )
    ),
]
OutcomeFilter = Annotated[
    Outcome | None,
    Field(
        description=(
            "Only runs with this result: `passed`, `failed`, `errored`, `skipped`, `done`, "
            "`terminated` or `aborted`."
        )
    ),
]
PromptId = Annotated[UuidText, Field(description="Id of the prompt.")]
PromptRun = Annotated[
    UuidText | None, Field(description="Only prompts of this run, by its full id.")
]
PromptSession = Annotated[
    UuidText | None, Field(description="Only prompts of this session, by its full id.")
]
OpenType = Annotated[str, one_of(OPEN_PAGES), Field(description="What to open.")]
OpenId = Annotated[
    str, Field(description="Id of the run, or the name of the file without `.yaml`.")
]
BaseUrl = Annotated[
    str | None,
    Field(
        description=(
            "Address of the operator interface; left out, the running `testerkit serve` of this "
            "project, or `http://localhost:8000` when none runs; over HTTP, the address of the "
            "request."
        )
    ),
]
Protocols = Annotated[
    list[str] | None,
    Field(
        description=(
            "Kinds of connection to search, such as `visa`, `ni` or `serial`; left out, "
            "all of them."
        )
    ),
]
ProjectFolder = Annotated[
    str | None,
    Field(description="Folder of the project; left out, the project of the working folder."),
]
ServedProject = Annotated[
    str | None,
    Field(
        description=(
            "Folder of the project; only the one that the server was started in is accepted, so "
            "it can be left out."
        )
    ),
]
