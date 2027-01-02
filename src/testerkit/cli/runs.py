"""Run listing, display, export, and SBOM commands."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click
from pydantic import TypeAdapter, ValidationError

from testerkit.api.params import (
    GitRemoteFilter,
    HostnameFilter,
    InstrumentRoleFilter,
    InstrumentSerialFilter,
    Limit,
    LotFilter,
    OutcomeFilter,
    PartFilter,
    PhaseFilter,
    ProfileFilter,
    ProjectNameFilter,
    RunsCursor,
    SequenceFilter,
    SerialFilter,
    StationFilter,
)
from testerkit.cli._common import _get_data_dir, argument, help_of
from testerkit.cli._time import format_ts, resolve_since_until, resolve_until, utc_or_variable
from testerkit.cli.root import main
from testerkit.data.data_dir import display_data_dir
from testerkit.data.measurement_text import (
    conditions_text,
    last_attempts,
    limit_text,
    not_started_vectors,
    number_text,
    observed_lines,
    shown_reason,
    step_status,
    values_text,
)
from testerkit.data.models import Outcome, station_label
from testerkit.data.run_ids import AmbiguousRunIdError, short_run_id
from testerkit.data.step_names import with_files
from testerkit.execution.phase_policy import phase_label, rehearsal_line

if TYPE_CHECKING:
    from testerkit.analysis.runs_query import RunRow, RunsQuery
    from testerkit.data.event_log import EventSubscriber


def _run_named(q: RunsQuery, run_id: str) -> RunRow | None:
    """The run *run_id* names. Several runs that start with it end the command with that message."""
    try:
        return q.get(run_id)
    except AmbiguousRunIdError as exc:
        raise click.ClickException(str(exc)) from None


def _whole_run_id(run_id: str, data_dir: str) -> str:
    """The whole id of the run *run_id* names; *run_id* itself when there is no such run."""
    from testerkit.analysis.runs_query import RunsQuery

    with RunsQuery(_data_dir=data_dir) as q:
        run = _run_named(q, run_id)
    return run.run_id if run is not None and run.run_id else run_id


def _find_run_with_file(run_id: str, data_dir: str) -> RunRow | None:
    """The run that has a measurement parquet file, via the daemon's index.

    Goes through ``RunsQuery`` rather than ``ParquetBackend.find_run_file``
    so step-only runs (no measurement parquet on disk) resolve to
    ``None`` cleanly without a glob walk. Same data path as the UI
    and API — one canonical lookup for "where does this run live."
    """
    from testerkit.analysis.runs_query import RunsQuery

    with RunsQuery(_data_dir=data_dir) as q:
        row = _run_named(q, run_id)
    return row if row is not None and row.file_path else None


# The options of ``testerkit runs`` that filter on a run column.
_RUN_FILTERS = (
    "uut_serial_number",
    "uut_part_number",
    "uut_lot_number",
    "station_definition",
    "station_hostname",
    "test_phase",
    "outcome",
    "profile_id",
    "sequence_id",
    "instrument_role",
    "instrument_serial_number",
    "project_name",
    "git_remote",
)

# ``ctx.meta`` key carrying ``testerkit runs --data-dir X`` to its subcommands.
_GROUP_DATA_DIR = "testerkit.runs.data_dir"


@main.group(invoke_without_command=True)
@click.option("--data-dir", default=None, help="Results directory")
@click.option("--limit", default=20, show_default=True, help=help_of(Limit))
@click.option("--cursor", default=None, help=help_of(RunsCursor))
@click.option(
    "--since",
    default=None,
    help=(
        "Show runs started at or after this time.  "
        "Accepts a relative duration (e.g. '7d', '4h', '30m') or an absolute "
        "ISO date/datetime (e.g. '2024-01-01', '2024-01-01T08:00:00', "
        "'2024-01-01T08:00:00+05:00').  "
        "Bare values are interpreted as local time unless --utc is set."
    ),
)
@click.option(
    "--until",
    default=None,
    help=(
        "Show runs started at or before this time; a date alone includes that day.  "
        "Same format as --since."
    ),
)
@click.option(
    "--utc",
    "utc_mode",
    is_flag=True,
    callback=utc_or_variable,
    help=(
        "Display timestamps in UTC (trailing Z) and interpret bare "
        "--since/--until values as UTC.  "
        "Also enabled by setting TESTERKIT_UTC=1 in the environment."
    ),
)
@click.option("--uut-serial-number", default=None, help=help_of(SerialFilter))
@click.option("--instrument-role", default=None, help=help_of(InstrumentRoleFilter))
@click.option("--instrument-serial-number", default=None, help=help_of(InstrumentSerialFilter))
@click.option("--uut-part-number", default=None, help=help_of(PartFilter))
@click.option("--uut-lot-number", default=None, help=help_of(LotFilter))
@click.option("--station-definition", default=None, help=help_of(StationFilter))
@click.option("--station-hostname", default=None, help=help_of(HostnameFilter))
@click.option("--test-phase", default=None, help=help_of(PhaseFilter))
@click.option(
    "--outcome",
    type=click.Choice([o.value for o in Outcome]),
    default=None,
    help=help_of(OutcomeFilter),
)
@click.option("--profile-id", default=None, help=help_of(ProfileFilter))
@click.option("--sequence-id", default=None, help=help_of(SequenceFilter))
@click.option("--project-name", default=None, help=help_of(ProjectNameFilter))
@click.option("--git-remote", default=None, help=help_of(GitRemoteFilter))
@click.option(
    "--refused",
    is_flag=True,
    help="List the runs the index could not show (older or newer format, damaged, not listed, "
    "not saved) with the reason for each. Cannot be combined with --limit, --cursor, --since, "
    "--until or a filter.",
)
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
@click.pass_context
def runs(
    ctx: click.Context,
    data_dir: str | None,
    limit: int,
    cursor: str | None,
    since: str | None,
    until: str | None,
    utc_mode: bool,
    uut_serial_number: str | None,
    instrument_role: str | None,
    instrument_serial_number: str | None,
    uut_part_number: str | None,
    uut_lot_number: str | None,
    station_definition: str | None,
    station_hostname: str | None,
    test_phase: str | None,
    outcome: str | None,
    profile_id: str | None,
    sequence_id: str | None,
    project_name: str | None,
    git_remote: str | None,
    refused: bool,
    as_json: bool,
):
    """List recent test runs; the recover command tries to read or save refused runs again."""
    if ctx.invoked_subcommand is not None:
        # The group's --data-dir applies to the subcommand too.
        ctx.meta[_GROUP_DATA_DIR] = data_dir
        return
    from testerkit.analysis.runs_query import RunRow, RunsQuery, no_match_hint
    from testerkit.data._flight_errors import FlightPermanentError
    from testerkit.data.page_cursor import CursorError
    from testerkit.data.refused_runs import refused_runs_report
    from testerkit.mcp.tools import runs_query

    data_dir = _get_data_dir(data_dir)
    try:
        TypeAdapter(RunsCursor).validate_python(cursor)
    except ValidationError as exc:
        raise click.BadParameter(exc.errors()[0]["msg"], param_hint="--cursor") from None

    if refused:
        for option in ("limit", "cursor", "since", "until", *_RUN_FILTERS):
            if ctx.get_parameter_source(option) is not click.core.ParameterSource.DEFAULT:
                raise click.UsageError(
                    f"--refused lists every refused run; "
                    f"--{option.replace('_', '-')} does not apply."
                )
        try:
            report = refused_runs_report(data_dir=data_dir)
        except FlightPermanentError as exc:
            raise click.ClickException(str(exc)) from None
        if as_json:
            click.echo(report.model_dump_json(indent=2))
        else:
            _echo_refused_table(report.runs, utc_mode)
        return

    # Convert --since / --until to UTC strings before handing to the query layer.
    try:
        since_utc = resolve_since_until(since, utc=utc_mode) if since else None
        until_utc = resolve_until(until, utc=utc_mode) if until else None
    except ValueError as exc:
        raise click.BadParameter(str(exc)) from None

    try:
        answer = runs_query(
            limit=limit,
            cursor=cursor,
            data_dir=data_dir,
            with_total=as_json,
            asked={"since": since, "until": until},
            since=since_utc,
            until=until_utc,
            uut_serial_number=uut_serial_number,
            instrument_role=instrument_role,
            instrument_serial_number=instrument_serial_number,
            uut_part_number=uut_part_number,
            uut_lot_number=uut_lot_number,
            station_definition=station_definition,
            station_hostname=station_hostname,
            test_phase=test_phase,
            outcome=outcome,
            profile_id=profile_id,
            sequence_id=sequence_id,
            project_name=project_name,
            git_remote=git_remote,
        )
        with RunsQuery(_data_dir=data_dir) as q:
            notice = q.refused_files().notice_lines(display_data_dir(data_dir))
    except FlightPermanentError as exc:
        raise click.ClickException(str(exc)) from None
    except CursorError as exc:
        raise click.BadParameter(str(exc), param_hint="--cursor") from None

    if as_json:
        click.echo(json.dumps(answer, indent=2))
    elif not answer["runs"]:
        given = click.get_current_context().params
        filters = {name: given[name] for name in (*_RUN_FILTERS, "since", "until")}
        hint = None if cursor else no_match_hint(filters)
        click.echo(hint or "No test runs found.")
    else:
        _echo_runs_table([RunRow(**run) for run in answer["runs"]], utc_mode)

    # The notice goes to stderr under --json so stdout stays valid JSON.
    for line in notice:
        click.echo(line, err=as_json)


@runs.command(
    "add-again",
    hidden=True,
    add_help_option=False,
    context_settings={"ignore_unknown_options": True},
)
@click.argument("_args", nargs=-1, type=click.UNPROCESSED)
def add_again_renamed(_args: tuple[str, ...]) -> None:
    """The old name of ``runs recover``."""
    raise click.UsageError("'testerkit runs add-again' is now 'testerkit runs recover'.")


@runs.command("recover")
@click.option("--data-dir", default=None, help="Results directory")
@click.pass_context
def recover(ctx: click.Context, data_dir: str | None) -> None:
    """Try once to read or save each refused run again, then print a line per run. No test is
    repeated."""
    data_dir = _get_data_dir(data_dir or ctx.meta.get(_GROUP_DATA_DIR))
    from testerkit.data.refused_runs import RecoverOutcome, recover_refused_runs

    result = recover_refused_runs(data_dir=data_dir)
    if not result.runs:
        click.echo("No refused runs to recover.")
        return
    for run in result.runs:
        who = f"{short_run_id(run.run_id)} {run.uut_serial_number or ''}".strip() or run.file
        if run.outcome is RecoverOutcome.RECOVERED:
            click.echo(f"{who}: now listed")
        elif run.outcome is RecoverOutcome.NO_LONGER_ON_DISK:
            gone = "file" if run.file else "events"
            click.echo(f"{who}: {gone} no longer on disk, removed from the list")
        elif run.outcome is RecoverOutcome.END_NOT_SAVED:
            click.echo(f"{who}: end not saved: {run.error}")
        else:
            click.echo(f"{who}: still not shown: {run.error or 'no reason recorded'}")
    ends = f"{result.end_not_saved} end not saved, " if result.end_not_saved else ""
    click.echo(
        f"{result.recovered} now listed, {result.still_missing} still not shown, {ends}"
        f"{result.no_longer_on_disk} no longer on disk."
    )


def _echo_refused_table(refused_runs: list[Any], utc_mode: bool) -> None:
    """Print the refused runs, newest first, with the reason and the system's own words."""
    if not refused_runs:
        click.echo("No refused runs.")
        return
    click.echo(
        f"{'Run ID':<14} {'Started':<26} {'UUT Serial':<15} {'Project':<20} "
        f"{'Station':<20} {'Hostname':<16} {'Reason':<13} Detail"
    )
    click.echo("-" * 141)
    for run in refused_runs:
        started = format_ts(run.started_at, utc=utc_mode) if run.started_at else ""
        detail = (run.error or "").splitlines()[0] if run.error else ""
        click.echo(
            f"{short_run_id(run.run_id):<14} {started:<26} {run.uut_serial_number or '':<15} "
            f"{run.project_name or '-':<20} {run.station_label:<20} "
            f"{run.station_hostname or '':<16} {run.reason_label:<13} {detail}"
            + (f"  [{run.file}]" if run.file else "")
        )


def _echo_runs_table(test_runs: list[Any], utc_mode: bool) -> None:
    """Print the runs as a fixed-width table; Station is as wide as its longest value."""
    stations = [
        station_label(
            name=run.station_name,
            definition=run.station_definition,
            serial_number=run.station_serial_number,
        )
        for run in test_runs
    ]
    width = max([20, *map(len, stations)])
    host = max([16, *(len(run.station_hostname or "") for run in test_runs)])

    click.echo(
        f"{'Run ID':<14} {'Started':<26} {'UUT Serial':<15} "
        f"{'Project':<20} {'Station':<{width}} {'Hostname':<{host}} {'Outcome':<10} "
        f"{'Phase':<16}"
    )
    click.echo("-" * (108 + width + host))

    for run, station in zip(test_runs, stations, strict=True):
        run_id = short_run_id(run.run_id)
        started = format_ts(run.started_at, utc=utc_mode)
        uut = run.uut_serial_number or ""
        project = run.project_name or "-"
        outcome = run.outcome or "RUNNING"
        click.echo(
            f"{run_id:<14} {started:<26} {uut:<15} {project:<20} {station:<{width}} "
            f"{run.station_hostname or '':<{host}} {outcome:<10} "
            f"{phase_label(run.test_phase, run.run_rehearsal):<16}"
        )


@main.command()
@argument("run_id", help="The run's id, or a start of it that only one run has.")
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "-f",
    "--format",
    "fmt",
    type=click.Choice(["html", "pdf", "json", "csv"]),
    default=None,
    help="Generate report in format",
)
@click.option("-o", "--output", default=None, help="Output file or directory")
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    help="Print the JSON report to standard output; writes no file. Not with -f or -o.",
)
@click.option("-t", "--template", default="default", help="Report template name")
@click.option("--env", is_flag=True, default=False, help="Show environment snapshot")
@click.option(
    "-v",
    "--verbose",
    is_flag=True,
    default=False,
    help="Show each step's full step_path (and the run's parquet file) as a location locator",
)
@click.option(
    "--utc",
    "utc_mode",
    is_flag=True,
    callback=utc_or_variable,
    help=(
        "Display timestamps in UTC (trailing Z).  "
        "Also enabled by setting TESTERKIT_UTC=1 in the environment."
    ),
)
def show(
    run_id: str,
    data_dir: str | None,
    fmt: str | None,
    output: str | None,
    as_json: bool,
    template: str,
    env: bool,
    verbose: bool,
    utc_mode: bool,
):
    """Show details for a specific test run.

    Without -f, prints a summary to the terminal.
    With -f, generates a report file (html, pdf, json, csv).
    With --json, prints what -f json writes and makes no file.

    Examples:
        testerkit show abc123
        testerkit show abc123 -f html
        testerkit show abc123 -f pdf -o reports/
        testerkit show abc123 -f json -o result.json
        testerkit show abc123 --json
    """
    if as_json and (fmt is not None or output is not None):
        other = "-f" if fmt is not None else "-o"
        raise click.UsageError(f"--json prints the run and writes no file; {other} does not apply.")

    data_dir = _get_data_dir(data_dir)

    from testerkit.data.backends.parquet import ParquetBackend
    from testerkit.reports.core import load_run_data

    run_id = _whole_run_id(run_id, data_dir)

    if fmt or as_json:
        # Report generation mode
        from testerkit.reports.core import generate_report, report_json

        try:
            data = load_run_data(run_id, data_dir)
        except FileNotFoundError as e:
            click.echo(str(e), err=True)
            raise SystemExit(1)

        if fmt is None:  # --json
            click.echo(report_json(data, utc=utc_mode), nl=False)
            return
        out_path = output or "."
        result = generate_report(data, out_path, fmt=fmt, template=template, utc=utc_mode)
        click.echo(f"Report generated: {result}")
        return

    from testerkit.analysis.steps_query import StepsQuery

    # Terminal display mode

    try:
        data = load_run_data(run_id, data_dir)
    except FileNotFoundError:
        click.echo(f"Run {run_id} not found.", err=True)
        raise SystemExit(1)

    # Step results from the daemon's steps view — the same per-step source
    # the UI and API use (StepsQuery). Resolving the run already goes through
    # the daemon (RunsQuery, via load_run_data above), so this adds no new
    # dependency and uses the one blessed per-(step, vector) grouping.
    # include_incomplete=True keeps collected steps that did not start, (ended_at
    # NULL) visible. step_path already carries the function identity, so no
    # separate file/function location suffix is shown.
    with StepsQuery(_data_dir=data_dir) as q:
        steps = q.list_for_run(run_id, include_incomplete=True)
        vectors = q.list_vectors_for_run(run_id, include_incomplete=True)

    click.echo(f"Test Run: {data.run_id}")
    click.echo(f"  UUT Serial: {data.uut_serial_number}")
    click.echo(f"  Station: {data.station}")
    click.echo(f"  Hostname: {data.station_hostname}")
    if data.mock_roles:
        click.echo(f"  Mock instruments: {', '.join(data.mock_roles)}")
    click.echo(f"  Outcome: {data.outcome or 'running'}")
    click.echo(f"  Phase: {data.test_phase or ''}")
    if data.run_rehearsal and data.test_phase:
        click.echo(f"  {rehearsal_line(data.test_phase)}")
    click.echo(f"  Started: {format_ts(data.started_at, utc=utc_mode)}")
    click.echo(f"  Ended:   {format_ts(data.ended_at, utc=utc_mode)}")
    click.echo(f"  Steps: {len(last_attempts(steps))}")
    click.echo(f"  Measurements: {data.total_measurements} ({data.failed_measurements} failed)")
    inputs, outputs = ParquetBackend(data_dir=data_dir).get_run_values(data.run_id)
    for label, values in (("Inputs", inputs), ("Outputs", outputs)):
        if values:
            click.echo(f"  {label}: {values_text(values)}")

    if not env and steps:
        click.echo("\nStep Results:")
        if verbose and steps[0].file_path:
            click.echo(f"  file: {steps[0].file_path}")
        # The section (setup, main, cleanup) is shown only when the run has setup or
        # cleanup steps, as the run page does.
        with_sections = any(s.step_section in ("setup", "cleanup") for s in steps)
        # Default shows the concise step_name; -v shows the full step_path
        # (container/function locator). Either gets its file where two files share it.
        names = with_files(
            [
                (
                    ((s.step_path or s.step_name) if verbose else (s.step_name or s.step_path))
                    or "",
                    s.step_target,
                )
                for s in steps
            ]
        )
        for s, name in zip(steps, names, strict=True):
            section = f" [{s.step_section}]" if with_sections and s.step_section else ""
            meas_info = f" ({s.measurement_count} measurements)" if s.measurement_count else ""
            outcome = step_status(s, run_ended=bool(data.ended_at))
            click.echo(f"  {(s.step_index or 0):>2}. {name}{section}: {outcome}{meas_info}")
            # The stated reason: an error's text, a skip reason, a fail message.
            for text in shown_reason(s.message or "", outcome).splitlines():
                click.echo(f"      {text}")
            for line in observed_lines(s, steps, vectors):
                click.echo(f"      observed {line}")
            for vector in not_started_vectors(s, steps, vectors):
                at = conditions_text(vector.inputs)
                where = f" at {at}" if at else ""
                word = vector.outcome or "not_started"
                click.echo(f"      {word}{where}: {shown_reason(vector.message or '', word)}")

    if data.measurements and not env:
        click.echo("\nMeasurements:")
        for m in data.measurements:
            name = m.get("measurement_name") or ""
            unit = m.get("unit")
            outcome = m.get("outcome") or ""
            unit_str = f" {unit}" if unit else ""
            line = f"  {name}: {number_text(m.get('value'))}{unit_str} [{outcome}]"
            limit = limit_text(
                m.get("limit_low"),
                m.get("limit_high"),
                m.get("limit_nominal"),
                m.get("limit_comparator"),
            )
            if limit:
                # ``measure`` keeps a limit for reference and judges nothing (Y124).
                unjudged = " (not judged)" if outcome == Outcome.DONE else ""
                line += f"  limit {limit}{unjudged}"
            if conditions := conditions_text(m.get("inputs") or {}):
                line += f"  at {conditions}"
            if note := data.mock_note(m):
                line += f"  {note}"
            click.echo(line)

    if data.warnings and not env:
        click.echo("\nWarnings:")
        for warning in data.warnings:
            where = f"{warning.step_path}: " if warning.step_path else ""
            first, *rest = warning.message.splitlines() or [""]
            click.echo(f"  {where}{first}")
            for text in rest:
                click.echo(f"      {text}")

    if env:
        from testerkit.sbom import (
            environment_from_parquet,
            format_environment_table,
            saved_packages,
        )

        found = _find_run_with_file(run_id, data_dir)
        if found and found.file_path:
            snapshot = environment_from_parquet(Path(found.file_path))
            if snapshot:
                packages = saved_packages(data_dir, found)
                click.echo(f"\n{format_environment_table(snapshot, packages)}")
            else:
                click.echo("\nNo environment data captured for this run.")
        else:
            click.echo("\nParquet file not found.")


def _read_events_by_id(
    id_prefix: str,
    data_dir: str,
) -> tuple[list[dict], str]:
    """Read events matching an ID prefix from the durable event store.

    Auto-detects whether the prefix matches a run_id or session_id.
    Several runs that match are an error, as for every run lookup.

    Reads through the ``EventStore`` seam (the durable index) rather than the
    rotating Arrow IPC outbox: that outbox is bounded to a crash-loss window
    (event_log.py), so a raw ``events/*.arrow`` scan silently misses events for
    any run/session older than it — an incomplete export.

    Returns:
        (events, matched_column) where matched_column is "run_id" or "session_id".
    """
    from testerkit.data.event_store import EventStore

    if not id_prefix:
        return [], ""
    with EventStore(_data_dir=data_dir) as es:
        # ``events()`` returns the *parsed* event dicts (JSON payload merged with
        # writer_key/event_offset) — already the shape ``replay_to_subscriber``
        # consumes, so no further JSON decoding is needed.
        # Filter by id in SQL (run first, then session): the prefix is the
        # only thing we need, never the whole store.
        rows = es.events(run_id_prefix=id_prefix)
        matched_col = "run_id"
        runs = sorted({str(row["run_id"]) for row in rows})
        if len(runs) > 1:
            raise click.ClickException(str(AmbiguousRunIdError(id_prefix, runs[:2])))
        if not rows:
            rows = es.events(session_id_prefix=id_prefix)
            matched_col = "session_id"

    # ``events()`` orders by ``received_at`` (receipt order), which the
    # do_put/ingest insert race can scramble relative to emit order. Replay
    # reconstructs the run hierarchy (RunStarted → steps → RunEnded) and so
    # needs true emit order — sort by ``(writer_key, event_offset)``, the
    # writer-stamped sequence that survives that race.
    rows.sort(key=lambda r: (r.get("writer_key") or "", r.get("event_offset") or 0))

    return (rows, matched_col) if rows else ([], "")


@main.command()
@argument("id", help="Id of a run or session, or the start of one.")
@click.option(
    "-f",
    "--format",
    "fmt",
    required=True,
    help="Target format (csv, json, stdf, hdf5, tdms, mdf4)",
)
@click.option("-o", "--output-dir", default=None, help="Output directory")
@click.option("--data-dir", default=None, help="Data directory")
def export(
    id: str,
    fmt: str,
    output_dir: str | None,
    data_dir: str | None,
):
    """Export a test run or session to a different format via event replay.

    Runs are looked up before sessions. A start that several runs have is an error.
    A session gives one file for each of its runs.

    Examples:

        testerkit export abc123 -f csv

        testerkit export abc123 -f stdf -o exports/stdf/
    """
    from testerkit.data.subscribers import get_subscriber_class

    if data_dir is None:
        data_dir = _get_data_dir(None)

    # Look up subscriber class for the format
    cls = get_subscriber_class(fmt)
    if cls is None:
        click.echo(
            f"No subscriber registered for format '{fmt}'. "
            f"Available: {', '.join(_list_export_formats())}",
            err=True,
        )
        raise SystemExit(1)

    if output_dir is None:
        output_dir = f"exports/{fmt}"

    # Find events by run_id or session_id
    events, matched_col = _read_events_by_id(_whole_run_id(id, data_dir), data_dir)
    if not events:
        click.echo(f"No events found for '{id}'.", err=True)
        raise SystemExit(1)

    kind = "session" if matched_col == "session_id" else "run"
    click.echo(f"Matched {kind} {id} ({len(events)} events)")

    # A session is exported run by run (Y334): each file is the one that the export of
    # its run alone writes. The IDs are in the order the runs started.
    starts = [e for e in events if e.get("event_type") == "run.started"]
    run_ids = [str(e["run_id"]) for e in sorted(starts, key=lambda e: e["occurred_at"])]
    if kind == "run" or not run_ids:
        _export_events(cls, fmt, Path(output_dir), events, f"the {kind}")
        return

    failed = False
    for run_id in run_ids:
        short = run_id[:8]  # as in the file name
        run_events = _read_events_by_id(run_id, data_dir)[0]
        try:
            _export_events(cls, fmt, Path(output_dir), run_events, f"run {short}")
        except click.ClickException as e:
            click.echo(f"Error: run {short}: {e.message}", err=True)
            failed = True
    if failed:
        raise SystemExit(1)


def _export_events(
    cls: type[EventSubscriber], fmt: str, output_dir: Path, events: list[dict], subject: str
) -> None:
    """Write one export of *events* and say which file it is, or why there is none."""
    from testerkit.data.subscribers import replay_to_subscriber
    from testerkit.data.subscribers._output_file import OutputFile

    # Subscriber subclasses define their own __init__ signature (typically
    # taking an output directory); the base class has none, so pyright can't
    # verify the call statically.
    written: list[OutputFile] = []
    try:
        sub = cls(output_dir, on_output=written.append)  # type: ignore[call-arg]
        replay_to_subscriber(sub, events)
    except (OSError, ValueError, *cls.write_errors) as e:
        reason = " ".join(str(e).split()) or type(e).__name__
        raise click.ClickException(f"{fmt} export failed: {reason}") from e

    for output in written:
        click.echo(f"Exported: {output.path}")
        for note in output.notes:
            click.echo(note)
    if not written:
        why = ""
        if not any(e.get("event_type") == "measurement.recorded" for e in events):
            why = f": {subject} has no measurements"
        click.echo(f"No file written{why}.", err=True)


def _list_export_formats() -> list[str]:
    """List available export formats (excluding report formats)."""
    from testerkit.data.subscribers import list_subscribers

    return sorted(f for f in list_subscribers() if f not in {"html", "pdf"})


@main.command()
@argument("run_id", help="The run's id, or a start of it that only one run has.")
@click.option("--data-dir", default=None, help="Results directory")
@click.option("-o", "--output", default=None, help="Output file (default: stdout)")
def sbom(run_id: str, data_dir: str | None, output: str | None):
    """Export CycloneDX SBOM for a test run's software environment.

    Reads the environment and the package list saved with the run and
    converts them to CycloneDX 1.6 JSON format.

    Examples:
        testerkit sbom abc123
        testerkit sbom abc123 -o sbom.json
    """
    from testerkit.sbom import (
        NO_PACKAGE_LIST,
        environment_from_parquet,
        generate_cyclonedx,
        saved_packages,
    )

    data_dir = _get_data_dir(data_dir)

    found = _find_run_with_file(run_id, data_dir)
    if not found or not found.file_path:
        click.echo(f"Run {run_id} not found.", err=True)
        raise SystemExit(1)

    snapshot = environment_from_parquet(Path(found.file_path))
    if not snapshot:
        click.echo("No environment data captured for this run.", err=True)
        raise SystemExit(1)

    packages = saved_packages(data_dir, found)
    if packages is None:
        click.echo(NO_PACKAGE_LIST, err=True)
        raise SystemExit(1)

    try:
        sbom_str = generate_cyclonedx(snapshot, packages)
    except ImportError as e:
        click.echo(str(e), err=True)
        raise SystemExit(1)

    if output:
        Path(output).write_text(sbom_str)
        click.echo(f"SBOM written to {output}")
    else:
        click.echo(sbom_str)
