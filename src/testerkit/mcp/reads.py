"""The read tools' functions: the MCP server registers them and the CLI builds its commands
from them, so names, options, types, defaults and help cannot differ (Y261).

This module stays light: the CLI imports it at startup, so nothing here imports FastMCP, and
the code that reads is imported when a tool is called.
"""

from collections.abc import Callable
from types import ModuleType
from typing import Annotated, Any

from pydantic import Field

from testerkit.api.params import (
    BaseUrl,
    ChannelId,
    ChannelInstrumentChannel,
    ChannelKind,
    ChannelPin,
    ChannelRole,
    ChannelSession,
    ChannelSiteIndex,
    ChannelWriter,
    ComparatorText,
    DaySince,
    DayUntil,
    Definitions,
    EventRole,
    EventsCursor,
    EventSession,
    EventSince,
    EventType,
    EventUntil,
    FileRun,
    FilesCursor,
    FileSession,
    FileUriFilter,
    HistoryMeasurement,
    Hostnames,
    IdentityDefinition,
    IdentityHostname,
    IdentityPart,
    IncludeIncomplete,
    LastN,
    Limit,
    MaxPoints,
    OpenId,
    OpenType,
    OutcomeText,
    PartNumbers,
    ProjectFolder,
    RunId,
    SessionsCursor,
    StepsActionText,
)


def _tools() -> ModuleType:
    """The reading code, imported on first use: it is heavy, and the CLI only needs signatures."""
    from testerkit.mcp import tools

    return tools


def match(
    part_definition: Annotated[
        str | None, Field(description="Part to check: its file name in `parts/` without `.yaml`.")
    ] = None,
    station_definition: Annotated[
        str | None,
        Field(
            description=(
                "Check only this station, in detail: its file name in `stations/` without "
                "`.yaml`. Needs `part_definition`."
            )
        ),
    ] = None,
    fixture_definition: Annotated[
        str | None,
        Field(
            description=(
                "Fixture to find fitting stations for: its file name in `fixtures/` without "
                "`.yaml`."
            )
        ),
    ] = None,
    requirements: Annotated[
        list[dict[str, Any]] | None,
        Field(
            description=(
                "What instruments must be able to do, to get fitting ones from the catalog. "
                "Each entry: function (required), direction (required), low, high, unit "
                "(optional), accuracy (optional: pct_reading, pct_range, absolute), "
                "resolution (optional: digits, bits, value, unit), conditions (optional: each "
                "with low, high, unit)."
            )
        ),
    ] = None,
    project: Annotated[
        str | None,
        Field(
            description=(
                "Folder of the project; required with `fixture_definition` or `requirements`."
            )
        ),
    ] = None,
) -> dict[str, Any]:
    """Check compatibility between parts, stations, and fixtures.

    Usage patterns:
    - match(requirements=[...], project="...") → Recommend catalog instruments
    - match(part_definition="...") → every station, grouped compatible / partial /
      incompatible, each with its missing capabilities, band gaps, unchecked points and
      `notes` (one meter for several readings, a supply's readback) (the `GET /api/match` body)
    - match(part_definition="...", station_definition="...") → that station's row plus
      `compatible` and `matches` (the `GET /api/match` body)
    - match(fixture_definition="...", project="...") → Find stations with required
      instruments

    Requirements format (for catalog recommendations):
    ```python
    testerkit_match(requirements=[
        {"function": "dc_voltage", "direction": "input", "high": 50, "unit": "V"},
        {"function": "dc_voltage", "direction": "output", "high": 12, "unit": "V"},
        {"function": "dc_voltage", "direction": "input", "high": 50, "unit": "V",
         "accuracy": {"pct_reading": 0.01, "pct_range": 0.005}},
        {"function": "ac_voltage", "direction": "input", "high": 10, "unit": "V",
         "conditions": {"frequency": {"low": 1000, "high": 100000, "unit": "Hz"}}},
        {"function": "dc_voltage", "direction": "input",
         "resolution": {"digits": 6.5}},
    ], project=".")
    ```

    Returns:
        Compatibility results with requirements and matches.
    """
    return _tools().match_tool(
        part_definition, station_definition, fixture_definition, requirements, project
    )


def run_status(
    run_id: RunId,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """Status of any run in the project, however it was started (this server, `testerkit
    serve`, a terminal, CI), read from the event log: `status` (pending, running or ended,
    derived from the rest), `outcome` (passed, failed, skipped, errored, terminated,
    aborted or done; empty while the run is going), `message` (why a run that could not
    finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`,
    `sequence_id` (the sequence the run follows, also when a profile or the project's
    `default_sequence` chose it; empty for a plain run). A run whose
    unit failed is ended with outcome `failed`; a run that could not finish is ended
    with outcome `errored`; a run whose process died is ended with outcome `aborted`.
    """
    return _tools().run_status_tool(run_id, project)


def open_url(
    type: OpenType,
    id: OpenId,
    base_url: BaseUrl = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """Get URL to view an entity in the browser UI.

    Use this when detailed viewing or visual editing is needed.

    Returns:
        URL to open in browser; "not found" for an entity the project does not have.
    """
    return _tools().open_tool(type, id, base_url, project)


def events(
    session_id: EventSession = None,
    event_type: EventType = None,
    instrument_role: EventRole = None,
    since: EventSince = None,
    limit: Limit = 100,
    project: ProjectFolder = None,
    cursor: EventsCursor = None,
    until: EventUntil = None,
) -> dict[str, Any]:
    """Query events from the event store."""
    return _tools().events_tool(
        session_id, event_type, instrument_role, since, limit, project, cursor, until
    )


def sessions(
    project: ProjectFolder = None,
    limit: Limit = 100,
    cursor: SessionsCursor = None,
) -> dict[str, Any]:
    """List known sessions with metadata.

    Returns the SessionStarted event of each listed session.
    """
    return _tools().sessions_tool(project, limit, cursor)


def channels(
    channel_id: ChannelId,
    session_id: ChannelSession = None,
    last_n: LastN = None,
    max_points: MaxPoints = None,
    project: ProjectFolder = None,
    instrument_role: ChannelRole = None,
    instrument_channel: ChannelInstrumentChannel = None,
    uut_pin: ChannelPin = None,
    site_index: ChannelSiteIndex = None,
    kind: ChannelKind = None,
    writer_key: ChannelWriter = None,
) -> dict[str, Any]:
    """Query channel data from the streaming channel store."""
    return _tools().channels_tool(
        channel_id,
        session_id,
        last_n,
        max_points,
        project,
        instrument_role,
        instrument_channel,
        uut_pin,
        site_index,
        kind,
        writer_key,
    )


def files(
    uri: FileUriFilter = None,
    session_id: FileSession = None,
    run_id: FileRun = None,
    limit: Limit = 50,
    project: ProjectFolder = None,
    cursor: FilesCursor = None,
) -> dict[str, Any]:
    """List FileStore artifacts (blobs, waveforms, streaming captures).

    Returns catalog rows newest-first — each carrying its ``file://``
    URI, name, format, session_id, run_id, and created_at. Fetch an
    artifact's bytes separately via its URI (HTTP ``GET /files/content?uri=``).
    """
    return _tools().files_tool(uri, session_id, run_id, limit, project, cursor)


def input_set_cells(
    step_path: Annotated[
        str, Field(description="Path of the step that has the measurement, such as `rail/check`.")
    ],
    measurement_name: Annotated[str, Field(description="Name of the measurement.")],
    since: Annotated[
        str, Field(description="First station day, `YYYY-MM-DD`: the calendar date at the station.")
    ],
    until: Annotated[
        str | None,
        Field(
            description=(
                "Last station day, `YYYY-MM-DD`, itself included; left out, there is no end."
            )
        ),
    ] = None,
    characteristic: Annotated[
        str | None,
        Field(
            description=(
                "Characteristic of the measurement; left out, only measurements without one."
            )
        ),
    ] = None,
    uut_pin: Annotated[
        str | None,
        Field(description="Pin of the measurement; left out, only measurements without one."),
    ] = None,
    uut_part_number: Annotated[str | None, Field(description="Only this part number.")] = None,
    station_hostname: Annotated[
        str | None, Field(description="Only the computer with this name.")
    ] = None,
    station_definition: Annotated[
        str | None,
        Field(description="Only this station definition, by its file name without `.yaml`."),
    ] = None,
    test_phase: Annotated[
        list[str] | None,
        Field(description="Only these phases; left out or empty, every phase."),
    ] = None,
    sequence_id: Annotated[str | None, Field(description="Only this sequence.")] = None,
    input_set_codes: Annotated[
        list[str] | None,
        Field(
            description=(
                "Only these input sets, by their `input_set_code` from `testerkit_input_sets`."
            )
        ),
    ] = None,
    include_retried: Annotated[
        bool, Field(description="Also gives the attempts that a retry replaced.")
    ] = False,
    step_target: Annotated[
        str | None,
        Field(
            description=(
                "Only the test of this file and function, as a row's `step_target` names it; "
                "left out, every test of the step."
            )
        ),
    ] = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """Cells of one measurement over a window of station days (each station's local
    calendar date; ``since`` and ``until`` are those dates, passed through unconverted).

    A cell is the measurements sharing one input set, scope (part, hostname,
    station definition, phase, sequence), outcome, attempt and limit set; it carries its
    ``input_set_code`` and
    statistics (n, mean, m2, min, max). No default phase filter. ``characteristic`` and
    ``uut_pin`` match exactly: leave them out to match measurements that have none.
    """
    return _tools().input_set_cells_tool(
        step_path=step_path,
        step_target=step_target,
        measurement_name=measurement_name,
        since=since,
        until=until,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase=test_phase,
        sequence_id=sequence_id,
        input_set_codes=input_set_codes,
        include_retried=include_retried,
        project=project,
    )


def input_set_days(
    step_path: Annotated[
        str, Field(description="Path of the step that has the measurement, such as `rail/check`.")
    ],
    measurement_name: Annotated[str, Field(description="Name of the measurement.")],
    since: Annotated[
        str, Field(description="First station day, `YYYY-MM-DD`: the calendar date at the station.")
    ],
    until: Annotated[
        str | None,
        Field(
            description=(
                "Last station day, `YYYY-MM-DD`, itself included; left out, there is no end."
            )
        ),
    ] = None,
    characteristic: Annotated[
        str | None,
        Field(
            description=(
                "Characteristic of the measurement; left out, only measurements without one."
            )
        ),
    ] = None,
    uut_pin: Annotated[
        str | None,
        Field(description="Pin of the measurement; left out, only measurements without one."),
    ] = None,
    uut_part_number: Annotated[str | None, Field(description="Only this part number.")] = None,
    station_hostname: Annotated[
        str | None, Field(description="Only the computer with this name.")
    ] = None,
    station_definition: Annotated[
        str | None,
        Field(description="Only this station definition, by its file name without `.yaml`."),
    ] = None,
    test_phase: Annotated[
        list[str] | None,
        Field(description="Only these phases; left out or empty, every phase."),
    ] = None,
    sequence_id: Annotated[str | None, Field(description="Only this sequence.")] = None,
    input_set_codes: Annotated[
        list[str] | None,
        Field(
            description=(
                "Input sets to follow over the days, one to ten, by their `input_set_code` "
                "from `testerkit_input_sets`."
            )
        ),
    ] = None,
    include_retried: Annotated[
        bool, Field(description="Also gives the attempts that a retry replaced.")
    ] = False,
    step_target: Annotated[
        str | None,
        Field(
            description=(
                "Only the test of this file and function, as a row's `step_target` names it; "
                "left out, every test of the step."
            )
        ),
    ] = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """The cells of ``testerkit_input_set_cells`` one station day at a time, oldest first.

    The same arguments and filters (no default phase filter); a cell's trend is its rows
    across the days. ``input_set_codes`` is required: name one to ten input sets (the
    trend limit). A window with more day rows than the cell limit is refused.
    ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
    measurements that have none.
    """
    return _tools().input_set_days_tool(
        step_path=step_path,
        step_target=step_target,
        measurement_name=measurement_name,
        since=since,
        until=until,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase=test_phase,
        sequence_id=sequence_id,
        input_set_codes=input_set_codes,
        include_retried=include_retried,
        project=project,
    )


def input_sets(
    step_path: Annotated[
        str, Field(description="Path of the step that has the measurement, such as `rail/check`.")
    ],
    measurement_name: Annotated[str, Field(description="Name of the measurement.")],
    characteristic: Annotated[
        str | None,
        Field(
            description=(
                "Characteristic of the measurement; left out, only measurements without one."
            )
        ),
    ] = None,
    uut_pin: Annotated[
        str | None,
        Field(description="Pin of the measurement; left out, only measurements without one."),
    ] = None,
    step_target: Annotated[
        str | None,
        Field(
            description=(
                "Only the test of this file and function, as a row's `step_target` names it; "
                "left out, every test of the step."
            )
        ),
    ] = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """The input sets seen on one measurement.

    Each row is an ``input_set_code`` (as a cell of ``testerkit_input_set_cells``
    carries it) and its full canonical set, a JSON list of input entries (name, pin,
    typed value, unit). ``characteristic`` and ``uut_pin`` match exactly: leave them
    out to match measurements that have none.
    """
    return _tools().input_sets_tool(
        step_path=step_path,
        step_target=step_target,
        measurement_name=measurement_name,
        characteristic=characteristic,
        uut_pin=uut_pin,
        project=project,
    )


def measurement_identities(
    uut_part_number: IdentityPart = None,
    station_hostname: IdentityHostname = None,
    station_definition: IdentityDefinition = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """The measurement identities (step, name, characteristic ID, pin) seen on each part,
    hostname and station definition, narrowed to ``uut_part_number``, ``station_hostname`` and
    ``station_definition`` when given.
    """
    return _tools().measurement_identities_tool(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        project=project,
    )


def station_day_label(
    uut_part_number: PartNumbers = None,
    station_hostname: Hostnames = None,
    station_definition: Definitions = None,
    since: DaySince = None,
    until: DayUntil = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """The label for the station days of the runs of ``uut_part_number``,
    ``station_hostname`` and ``station_definition``.

    Summary days are each station's local calendar date. The label names the zone of the
    stations in view: ``Day (station time, America/Los_Angeles)`` for one zone name,
    ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)``
    for offsets that differ across a DST change, ``Day (each station's local time)`` for
    several zones, and ``UTC day`` when none of the runs recorded an offset. When only some
    runs recorded one, ``; older runs in UTC`` ends the parenthesis. Only runs whose
    station day is in ``since`` .. ``until`` count. A malformed ``since`` or ``until``
    returns a 422 problem object.
    """
    return _tools().station_day_label_tool(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        since=since,
        until=until,
        project=project,
    )


def input_set_values(
    step_path: Annotated[
        str, Field(description="Path of the step that has the measurement, such as `rail/check`.")
    ],
    measurement_name: Annotated[str, Field(description="Name of the measurement.")],
    since: Annotated[
        str, Field(description="First station day, `YYYY-MM-DD`: the calendar date at the station.")
    ],
    input_set_code: Annotated[
        str,
        Field(
            description=(
                "Input set whose readings are wanted, by its `input_set_code` from "
                "`testerkit_input_set_cells`."
            )
        ),
    ],
    until: Annotated[
        str | None,
        Field(
            description=(
                "Last station day, `YYYY-MM-DD`, itself included; left out, there is no end."
            )
        ),
    ] = None,
    day: Annotated[str | None, Field(description="Only this station day, `YYYY-MM-DD`.")] = None,
    characteristic: Annotated[
        str | None,
        Field(
            description=(
                "Characteristic of the measurement; left out, only measurements without one."
            )
        ),
    ] = None,
    uut_pin: Annotated[
        str | None,
        Field(description="Pin of the measurement; left out, only measurements without one."),
    ] = None,
    uut_part_number: Annotated[str | None, Field(description="Only this part number.")] = None,
    station_hostname: Annotated[
        str | None, Field(description="Only the computer with this name.")
    ] = None,
    station_definition: Annotated[
        str | None,
        Field(description="Only this station definition, by its file name without `.yaml`."),
    ] = None,
    test_phase: Annotated[
        list[str] | None,
        Field(description="Only these phases; left out or empty, every phase."),
    ] = None,
    sequence_id: Annotated[str | None, Field(description="Only this sequence.")] = None,
    include_retried: Annotated[
        bool, Field(description="Also gives the attempts that a retry replaced.")
    ] = False,
    include: Annotated[
        list[dict[str, str]] | None,
        Field(
            description=(
                'Inputs and outputs to add to each reading, as `{"role": "input" | "output", '
                '"name": ...}` objects.'
            )
        ),
    ] = None,
    measurement_outcome: Annotated[
        OutcomeText | None, Field(description="Only readings with this result.")
    ] = None,
    limit_low: Annotated[
        float | None,
        Field(
            description=(
                "Only readings that were judged with this lower limit. When any of the three "
                "limit parameters is given, one that is left out must be empty in the "
                "reading."
            )
        ),
    ] = None,
    limit_high: Annotated[
        float | None, Field(description="Only readings that were judged with this upper limit.")
    ] = None,
    limit_comparator: Annotated[
        ComparatorText | None,
        Field(description="Only readings that were judged with this comparator."),
    ] = None,
    cell: Annotated[
        dict[str, Any] | None,
        Field(
            description=(
                "One row of `testerkit_input_set_cells` exactly as returned, in place of the "
                "separate filters. `uut_part_number`, `station_hostname`, `station_definition`, "
                "`test_phase`, "
                "`sequence_id`, `include_retried`, `measurement_outcome` and the limit "
                "parameters must "
                "then be left out; its identity fields must equal this call's `step_path`, "
                "`measurement_name`, `characteristic`, `uut_pin` and `input_set_code`."
            )
        ),
    ] = None,
    step_target: Annotated[
        str | None,
        Field(
            description=(
                "Only the test of this file and function, as a row's `step_target` names it; "
                "left out, every test of the step."
            )
        ),
    ] = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """Raw measurement rows of one cell, from a ``testerkit_input_set_cells`` row.

    Pass the whole cell row as ``cell`` to get exactly that cell's rows (part, hostname,
    station definition, phase, outcome, attempt and limit set all matched exactly, null
    included). Or, for a hand-written query, pass the separate filters
    (``measurement_outcome``, the limit set,
    ...); each row says whether it is the ``final`` or a ``retried`` attempt. No default
    phase filter. ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
    measurements that have none.
    """
    return _tools().input_set_values_tool(
        step_path=step_path,
        step_target=step_target,
        measurement_name=measurement_name,
        since=since,
        input_set_code=input_set_code,
        until=until,
        day=day,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        station_definition=station_definition,
        test_phase=test_phase,
        sequence_id=sequence_id,
        include_retried=include_retried,
        include=include,
        measurement_outcome=measurement_outcome,
        limit_low=limit_low,
        limit_high=limit_high,
        limit_comparator=limit_comparator,
        cell=cell,
        project=project,
    )


def steps(
    run_id: RunId,
    action: Annotated[
        StepsActionText,
        Field(
            description=(
                "`list` for the steps in order, `tree` for the steps below the ones they belong to."
            )
        ),
    ] = "list",
    project: ProjectFolder = None,
    include_incomplete: IncludeIncomplete = False,
) -> dict[str, Any]:
    """Query the steps table for one run."""
    return _tools().steps_tool(run_id, action, project, include_incomplete)  # type: ignore[arg-type]


def history(
    run_id: RunId,
    measurement_name: HistoryMeasurement = None,
    project: ProjectFolder = None,
) -> dict[str, Any]:
    """The evidence for why a reading failed. Start here for a limit failure. It names no
    cause: look for the variable that goes with the bad readings yourself.

    ``table`` is CSV, one line per reading of this measurement at these conditions, with
    every recorded variable that changed. Read it for drift, one bad unit, combinations and
    faults that come and go, which ``patterns`` (one variable at a time, with how often
    chance looks as strong) does not find. ``overview`` is every check of every run side by
    side, to see whether the unit is odd in one check or many, so you need no query of your
    own. ``always_together`` lists variables the data
    cannot tell apart; ``never_recorded`` what to ask the user, along with repairs,
    reseating and room temperature. Say "suspected" until a test confirms it. Offer the one
    test that would, and run it only with the user's approval.
    """
    return _tools().history_tool(run_id, measurement_name, project)


READ_TOOLS: dict[str, Callable[..., dict[str, Any]]] = {
    "testerkit_match": match,
    "testerkit_run_status": run_status,
    "testerkit_open": open_url,
    "testerkit_events": events,
    "testerkit_sessions": sessions,
    "testerkit_channels": channels,
    "testerkit_files": files,
    "testerkit_input_set_cells": input_set_cells,
    "testerkit_input_set_days": input_set_days,
    "testerkit_input_sets": input_sets,
    "testerkit_measurement_identities": measurement_identities,
    "testerkit_station_day_label": station_day_label,
    "testerkit_input_set_values": input_set_values,
    "testerkit_steps": steps,
    "testerkit_history": history,
}
