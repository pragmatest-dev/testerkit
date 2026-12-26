"""The read tools' functions: the MCP server registers them and the CLI builds its commands
from them, so names, options, types, defaults and help cannot differ (Y261).

This module stays light: the CLI imports it at startup, so nothing here imports FastMCP, and
the code that reads is imported when a tool is called.
"""

from collections.abc import Callable
from types import ModuleType
from typing import Any

from testerkit.api.params import IsoTime, UuidText


def _tools() -> ModuleType:
    """The reading code, imported on first use: it is heavy, and the CLI only needs signatures."""
    from testerkit.mcp import tools

    return tools


def match(
    part_definition: str | None = None,
    station_definition: str | None = None,
    fixture_definition: str | None = None,
    requirements: list[dict[str, Any]] | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """Check compatibility between parts, stations, and fixtures.

    Usage patterns:
    - match(requirements=[...], project="...") → Recommend catalog instruments
    - match(part_definition="...") → every station, grouped compatible / partial /
      incompatible, each with its missing capabilities, band gaps and unchecked points
      (the `GET /api/match` body)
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

    Args:
        part_definition: part id to check compatibility for
        station_definition: Station ID for detailed check (requires part_definition)
        fixture_definition: Fixture ID to find compatible stations
        requirements: Ad-hoc capability requirements for catalog instrument
            recommendations. Each dict: function (required), direction (required),
            low, high, unit (optional), accuracy (optional dict with
            pct_reading/pct_range/absolute), resolution (optional dict with
            digits/bits/value/unit), conditions (optional dict of condition
            dicts with low/high/unit).
        project: Project root path (required for fixture/requirements matching)

    Returns:
        Compatibility results with requirements and matches.
    """
    return _tools().match_tool(
        part_definition, station_definition, fixture_definition, requirements, project
    )


def run_status(run_id: str, project: str | None = None) -> dict[str, Any]:
    """Status of any run in the project, however it was started (this server, `testerkit
    serve`, a terminal, CI), read from the event log: `status` (pending, running or ended,
    derived from the rest), `outcome` (passed, failed, skipped, errored, terminated,
    aborted or done; empty while the run is going), `message` (why a run that could not
    finish ended), `started_at`, `ended_at`, `progress_pct`, `current_step`,
    `sequence_id` (the sequence the run follows, also when a profile or the project's
    `default_sequence` chose it; empty for a plain run). A run whose
    unit failed is ended with outcome `failed`; a run that could not finish is ended
    with outcome `errored`; a run whose process died is ended with outcome `aborted`.

    Args:
        run_id: The run's id (`testerkit_run` returns one for the runs it starts)
        project: Project root path (default: the working directory's project)
    """
    return _tools().run_status_tool(run_id, project)


def open_url(type: str, id: str, base_url: str = "http://localhost:8000") -> dict[str, Any]:
    """Get URL to view an entity in the browser UI.

    Use this when detailed viewing or visual editing is needed.

    Args:
        type: Entity type (part, station, run, fixture)
        id: Entity ID
        base_url: UI server URL (default: http://localhost:8000)

    Returns:
        URL to open in browser.
    """
    return _tools().open_tool(type, id, base_url)


def events(
    session_id: UuidText | None = None,
    event_type: str | None = None,
    role: str | None = None,
    since: IsoTime | None = None,
    limit: int = 100,
    project: str | None = None,
) -> dict[str, Any]:
    """Query events from the event store.

    Args:
        session_id: Filter by session UUID.
        event_type: Filter by event type (e.g. "channel.started", "session.started").
        role: Filter by instrument role.
        since: ISO timestamp (UTC). Bare values without a timezone offset are
            treated as UTC. Values with an explicit offset are converted to UTC.
            Only events after this time are returned.
        limit: Max events to return (default 100).
        project: Project root path.
    """
    return _tools().events_tool(session_id, event_type, role, since, limit, project)


def sessions(project: str | None = None) -> dict[str, Any]:
    """List known sessions with metadata.

    Returns SessionStarted events for the 100 most recent sessions.

    Args:
        project: Project root path.
    """
    return _tools().sessions_tool(project)


def channels(
    channel_id: str,
    session_id: str | None = None,
    last_n: int | None = None,
    max_points: int | None = None,
    project: str | None = None,
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site: str | None = None,
    kind: str | None = None,
) -> dict[str, Any]:
    """Query channel data from the streaming channel store.

    Args:
        channel_id: Channel to query (e.g. "scope.ch1_waveform").
        session_id: Filter to a specific session.
        last_n: Return only the last N rows.
        max_points: Downsample to at most this many rows (M4).
        project: Project root path.
        instrument_role: Only the stream read by this instrument role.
        instrument_channel: Only the stream read on this instrument channel.
        uut_pin: Only the stream wired to this UUT pin; "" for streams with no pin.
        site: Only the stream written by this site of a multi-site launch; "" for
            streams outside one.
        kind: Only the samples of one kind: "number", "bool", "text", "array" or
            "record".
    """
    return _tools().channels_tool(
        channel_id,
        session_id,
        last_n,
        max_points,
        project,
        instrument_role,
        instrument_channel,
        uut_pin,
        site,
        kind,
    )


def files(
    uri: str | None = None,
    session_id: str | None = None,
    run_id: str | None = None,
    limit: int = 50,
    project: str | None = None,
) -> dict[str, Any]:
    """List FileStore artifacts (blobs, waveforms, streaming captures).

    Returns catalog rows newest-first — each carrying its ``file://``
    URI, name, format, session_id, run_id, and created_at. Fetch an
    artifact's bytes separately via its URI (HTTP ``GET /files?uri=``).

    Args:
        uri: Return the single artifact with this ``file://`` URI.
        session_id: Filter to artifacts written by this session.
        run_id: Filter to artifacts produced by this run.
        limit: Maximum rows to return (newest first).
        project: Project root path.
    """
    return _tools().files_tool(uri, session_id, run_id, limit, project)


def input_set_cells(
    step_path: str,
    measurement_name: str,
    since: str,
    until: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    input_set_codes: list[str] | None = None,
    include_retried: bool = False,
    project: str | None = None,
) -> dict[str, Any]:
    """Cells of one measurement over a window of station days (each station's local
    calendar date; ``since`` and ``until`` are those dates, passed through unconverted).

    A cell is the measurements sharing one input set, scope (part, station, phase,
    sequence), outcome, attempt and limit set; it carries its ``input_set_code`` and
    statistics (n, mean, m2, min, max). No default phase filter. ``characteristic`` and
    ``uut_pin`` match exactly: leave them out to match measurements that have none.

    Args:
        step_path: Step path of the measurement.
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        until: Last station day of the window (default: no upper bound).
        characteristic: Characteristic of the measurement.
        uut_pin: UUT pin of the measurement.
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one station hostname.
        test_phase: Narrow to these test phases, a list (an empty list or none means
            every phase).
        sequence_id: Narrow to one sequence.
        input_set_codes: Keep only these input sets (their ``input_set_code``, from
            ``testerkit_input_sets``).
        include_retried: Also return retried (superseded) attempts.
        project: Project root path.
    """
    return _tools().input_set_cells_tool(
        step_path=step_path,
        measurement_name=measurement_name,
        since=since,
        until=until,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        test_phase=test_phase,
        sequence_id=sequence_id,
        input_set_codes=input_set_codes,
        include_retried=include_retried,
        project=project,
    )


def input_set_days(
    step_path: str,
    measurement_name: str,
    since: str,
    until: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    input_set_codes: list[str] | None = None,
    include_retried: bool = False,
    project: str | None = None,
) -> dict[str, Any]:
    """The cells of ``testerkit_input_set_cells`` one station day at a time, oldest first.

    The same arguments and filters (no default phase filter); a cell's trend is its rows
    across the days. ``input_set_codes`` is required: name one to ten input sets (the
    trend limit). A window with more day rows than the cell limit is refused.
    ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
    measurements that have none.

    Args:
        step_path: Step path of the measurement.
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        until: Last station day of the window (default: no upper bound).
        characteristic: Characteristic of the measurement.
        uut_pin: UUT pin of the measurement.
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one station hostname.
        test_phase: Narrow to these test phases, a list (an empty list or none means
            every phase).
        sequence_id: Narrow to one sequence.
        input_set_codes: Keep only these input sets (their ``input_set_code``, from
            ``testerkit_input_sets``).
        include_retried: Also return retried (superseded) attempts.
        project: Project root path.
    """
    return _tools().input_set_days_tool(
        step_path=step_path,
        measurement_name=measurement_name,
        since=since,
        until=until,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        test_phase=test_phase,
        sequence_id=sequence_id,
        input_set_codes=input_set_codes,
        include_retried=include_retried,
        project=project,
    )


def input_sets(
    step_path: str,
    measurement_name: str,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """The input sets seen on one measurement.

    Each row is an ``input_set_code`` (as a cell of ``testerkit_input_set_cells``
    carries it) and its full canonical set, a JSON list of input entries (name, pin,
    typed value, unit). ``characteristic`` and ``uut_pin`` match exactly: leave them
    out to match measurements that have none.

    Args:
        step_path: Step path of the measurement.
        measurement_name: Measurement name.
        characteristic: Characteristic of the measurement.
        uut_pin: UUT pin of the measurement.
        project: Project root path.
    """
    return _tools().input_sets_tool(
        step_path=step_path,
        measurement_name=measurement_name,
        characteristic=characteristic,
        uut_pin=uut_pin,
        project=project,
    )


def measurement_identities(
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """The measurement identities (step, name, characteristic ID, pin) seen on each part
    and station, narrowed to ``uut_part_number`` and ``station_hostname`` when given.

    Args:
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one station hostname.
        project: Project root path.
    """
    return _tools().measurement_identities_tool(
        uut_part_number=uut_part_number, station_hostname=station_hostname, project=project
    )


def station_day_label(
    uut_part_number: str | list[str] | None = None,
    station_hostname: str | list[str] | None = None,
    since: IsoTime | None = None,
    until: IsoTime | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """The label for the station days of the runs of ``uut_part_number`` and
    ``station_hostname``.

    Summary days are each station's local calendar date. The label names the zone of the
    stations in view: ``Day (station time, America/Los_Angeles)`` for one zone name,
    ``Day (station time, UTC−07:00)`` for one offset and no name, ``Day (station time)``
    for offsets that differ across a DST change, ``Day (each station's local time)`` for
    several zones, and ``UTC day`` when none of the runs recorded an offset. When only some
    runs recorded one, ``; older runs in UTC`` ends the parenthesis. Only runs whose
    station day is in ``since`` .. ``until`` count. A malformed ``since`` or ``until``
    returns a 422 problem object.

    Args:
        uut_part_number: Narrow to one part number or a list of them (an empty list or
            none means every part).
        station_hostname: Narrow to one station hostname or a list of them (an empty list or
            none means every station).
        since: First station day, ``YYYY-MM-DD`` (inclusive).
        until: Last station day, ``YYYY-MM-DD`` (inclusive).
        project: Project root path.
    """
    return _tools().station_day_label_tool(
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        since=since,
        until=until,
        project=project,
    )


def input_set_values(
    step_path: str,
    measurement_name: str,
    since: str,
    input_set_code: str,
    until: str | None = None,
    day: str | None = None,
    characteristic: str | None = None,
    uut_pin: str | None = None,
    uut_part_number: str | None = None,
    station_hostname: str | None = None,
    test_phase: list[str] | None = None,
    sequence_id: str | None = None,
    include_retried: bool = False,
    include: list[dict[str, str]] | None = None,
    outcome: str | None = None,
    limit_low: float | None = None,
    limit_high: float | None = None,
    limit_comparator: str | None = None,
    cell: dict[str, Any] | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    """Raw measurement rows of one cell, from a ``testerkit_input_set_cells`` row.

    Pass the whole cell row as ``cell`` to get exactly that cell's rows (part, station,
    phase, outcome, attempt and limit set all matched exactly, null included). Or, for a
    hand-written query, pass the separate filters (``outcome``, the limit set, ...); each
    row says whether it is the ``final`` or a ``retried`` attempt. No default phase
    filter. ``characteristic`` and ``uut_pin`` match exactly: leave them out to match
    measurements that have none.

    Args:
        step_path: Step path of the measurement.
        measurement_name: Measurement name.
        since: First station day of the window (``YYYY-MM-DD``).
        input_set_code: The input set's code, from ``testerkit_input_set_cells``.
        until: Last station day of the window (default: no upper bound).
        day: Narrow to one station day of the window (``YYYY-MM-DD``).
        characteristic: Characteristic of the measurement.
        uut_pin: UUT pin of the measurement.
        uut_part_number: Narrow to one part number.
        station_hostname: Narrow to one station hostname.
        test_phase: Narrow to these test phases, a list (an empty list or none means
            every phase).
        sequence_id: Narrow to one sequence.
        include_retried: Also return retried (superseded) attempts.
        include: Input / output fields to read back per row, as ``{"role": "output" |
            "input", "name": ...}`` objects; values land in each row's ``outputs`` /
            ``inputs``.
        outcome: Narrow to this measurement outcome (the cell's).
        limit_low: The cell's lower limit. Give the cell's non-null limit values (any of
            ``limit_low`` / ``limit_high`` / ``limit_comparator``) to match its limit set
            exactly; one left out matches null.
        limit_high: The cell's upper limit (see ``limit_low``).
        limit_comparator: The cell's limit comparator (see ``limit_low``).
        cell: One row of ``testerkit_input_set_cells`` exactly as returned. Replaces
            ``uut_part_number``, ``station_hostname``, ``test_phase``,
            ``sequence_id``, ``include_retried``, ``outcome`` and the limit fields, which must
            then be left out; its identity fields must equal this call's ``step_path``,
            ``measurement_name``, ``characteristic``, ``uut_pin`` and
            ``input_set_code``.
        project: Project root path.
    """
    return _tools().input_set_values_tool(
        step_path=step_path,
        measurement_name=measurement_name,
        since=since,
        input_set_code=input_set_code,
        until=until,
        day=day,
        characteristic=characteristic,
        uut_pin=uut_pin,
        uut_part_number=uut_part_number,
        station_hostname=station_hostname,
        test_phase=test_phase,
        sequence_id=sequence_id,
        include_retried=include_retried,
        include=include,
        outcome=outcome,
        limit_low=limit_low,
        limit_high=limit_high,
        limit_comparator=limit_comparator,
        cell=cell,
        project=project,
    )


def steps(
    run_id: str,
    action: str = "list",
    project: str | None = None,
    include_incomplete: bool = False,
) -> dict[str, Any]:
    """Query the steps table for one run.

    Args:
        run_id: The run's id, or a start of it that only one run has.
        action: ``list`` for flat ordered rows; ``tree`` for the
            ``step_path``-derived hierarchy.
        project: Project root path.
        include_incomplete: Also return the steps that are running, waiting or never ran.
            One with no ``started_at`` and no outcome is waiting, or never ran once the
            run has ended. One that has started and not ended is running, until the run
            has ended.
    """
    return _tools().steps_tool(run_id, action, project, include_incomplete)  # type: ignore[arg-type]


def history(
    run_id: str,
    measurement_name: str | None = None,
    project: str | None = None,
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

    Args:
        run_id: The run's id, or a start of it that only one run has.
        measurement_name: Look at this measurement at every condition, passed or failed.
            Left out, every failed reading of the run.
        project: Project root path.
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
