"""Manufacturing-test analytics (metrics) commands."""

from __future__ import annotations

import json
from typing import Any

import click

from testerkit.analysis.measurement_facets import pareto_buckets
from testerkit.api.params import (
    HostnameFilter,
    LotFilter,
    MetricsPeriod,
    MetricsPhase,
    MinSamples,
    PartFilter,
    ProfileFilter,
    ReadingsOfUnit,
    SequenceFilter,
    StationFilter,
    TopN,
)
from testerkit.cli._common import _get_data_dir, add_renamed, help_of
from testerkit.cli._time import resolve_since_until, resolve_until, utc_or_variable
from testerkit.cli.root import main
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.measurement_text import statistic_text
from testerkit.data.step_names import with_files


def _renamed(old: str, new: str, note: str = ""):
    """A hidden option that fails naming the flag that replaced it."""

    def reject(ctx: click.Context, param: click.Parameter, value: str | None) -> None:
        if value is not None:
            raise click.UsageError(f"{old} is now {new}{note}")

    return click.option(
        old, "_" + old.lstrip("-"), hidden=True, expose_value=False, callback=reject
    )


def _base_filters(func):
    """Shared filter options for yield and gold commands."""
    func = click.option("--data-dir", default=None, help="Results directory")(func)
    func = click.option("--test-phase", "phase", default=None, help=help_of(MetricsPhase))(func)
    column = " (the run column name)"
    func = _renamed("--phase", "--test-phase", column)(func)
    func = _renamed("--part", "--uut-part-number", column)(func)
    func = _renamed("--station", "--station-hostname", column)(func)
    func = _renamed("--lot", "--uut-lot-number", column)(func)
    func = click.option(
        "--since",
        default=None,
        help=(
            "Include runs started at or after this time.  "
            "Accepts a relative duration (e.g. '7d', '4h', '30m') or an ISO "
            "date/datetime (e.g. '2024-01-01', '2024-01-01T08:00:00').  "
            "Bare values are interpreted as local time unless --utc is set."
        ),
    )(func)
    func = click.option(
        "--until",
        "until_date",
        default=None,
        help=(
            "Include runs started at or before this time; a date alone includes that day.  "
            "Same format as --since."
        ),
    )(func)
    func = click.option("--uut-part-number", "part", default=None, help=help_of(PartFilter))(func)
    func = click.option(
        "--station-hostname", "station", default=None, help=help_of(HostnameFilter)
    )(func)
    func = click.option(
        "--station-definition", "definition", default=None, help=help_of(StationFilter)
    )(func)
    func = click.option("--uut-lot-number", "lot", default=None, help=help_of(LotFilter))(func)
    func = click.option("--profile-id", "profile", default=None, help=help_of(ProfileFilter))(func)
    func = click.option("--sequence-id", "sequence", default=None, help=help_of(SequenceFilter))(
        func
    )
    func = click.option(
        "--utc",
        "utc_mode",
        is_flag=True,
        callback=utc_or_variable,
        help=(
            "Interpret bare --since/--until values as UTC.  "
            "Also enabled by setting TESTERKIT_UTC=1 in the environment."
        ),
    )(func)
    func = click.option("--json", "as_json", is_flag=True, help="Output as JSON")(func)
    return func


def _resolve_time_filters(
    since: str | None,
    until_date: str | None,
    utc_mode: bool,
) -> tuple[str | None, str | None]:
    """Convert ``--since`` / ``--until`` values for the query layer.

    UTC ISO times, as ``testerkit runs`` passes.

    Raises :class:`click.BadParameter` on parse failure.
    """
    try:
        since_utc = resolve_since_until(since, utc=utc_mode) if since else None
        until_utc = resolve_until(until_date, utc=utc_mode) if until_date else None
    except ValueError as exc:
        raise click.BadParameter(str(exc)) from None
    return since_utc, until_utc


def _measurements_query(data_dir: str | None):
    """Create a MeasurementsQuery with resolved results directory."""
    from testerkit.analysis.measurements_query import MeasurementsQuery

    return MeasurementsQuery(_data_dir=_get_data_dir(data_dir))


@main.group("metrics")
def metrics_group():
    """Manufacturing-test analytics (yield, pareto, ppk, trend, retest, time-loss)."""
    pass


add_renamed(metrics_group, "summary", "metrics yield")

_STATION_HEADER = f"{'Hostname':<16} {'Station definition':<18}"


def _station_cells(row: Any) -> str:
    """The hostname and station definition of a row, under ``_STATION_HEADER``."""
    return f"{str(row.station_hostname):<16} {row.station_definition or '—':<18}"


@metrics_group.command("yield")
@_base_filters
@click.option(
    "--period",
    type=click.Choice(["day", "week", "month"]),
    default="day",
    help=help_of(MetricsPeriod),
)
def metrics_yield(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    period,
    as_json,
):
    """Yield: FPY, final yield, total yield, runs per unit, RTY, DPMO, duration stats."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    with _measurements_query(data_dir) as store:
        rows = store.yield_summary(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            test_phase=phase,
            since=since,
            until=until_date,
            period=period,
        )

        if not rows:
            click.echo("[]" if as_json else "No data found.")
            return

        if as_json:
            click.echo(
                json.dumps(spell_non_finite([r.model_dump() for r in rows]), indent=2, default=str)
            )
            return

        click.echo(
            f"{'Period':<12} {'Part number':<16} {_STATION_HEADER} "
            f"{'Phase':<12} {'Sequence':<16} "
            f"{'Runs':>5} {'Pass':>5} {'Fail':>5} {'FPY':>6} {'Final':>6} {'Total':>6} "
            f"{'Runs/unit':>9} {'No attempt':>10} {'RTY':>6} {'DPMO':>8} {'Avg(s)':>7}"
        )
        click.echo("-" * 177)

        def percent(value: float | None) -> str:
            return f"{value * 100:.1f}%" if value is not None else "N/A"

        for r in rows:
            fpy = r.first_pass_passed / r.first_pass_total if r.first_pass_total else None
            final = r.final_passed / r.first_pass_total if r.first_pass_total else None
            per_unit = f"{r.runs_per_unit:.2f}" if r.runs_per_unit is not None else "N/A"
            dpmo = f"{r.dpmo:.0f}" if r.dpmo is not None else "N/A"
            avg_d = r.avg_duration_seconds
            avg = f"{avg_d:.1f}" if avg_d is not None else "N/A"
            click.echo(
                f"{str(r.period):<12} {str(r.uut_part_number):<16} "
                f"{_station_cells(r)} "
                f"{r.test_phase:<12} {r.sequence_id:<16} "
                f"{r.total_runs:>5} "
                f"{r.passed:>5} {r.failed:>5} "
                f"{percent(fpy):>6} {percent(final):>6} {percent(r.total_yield):>6} "
                f"{per_unit:>9} {r.units_without_attempt:>10} "
                f"{percent(r.rty):>6} {dpmo:>8} {avg:>7}"
            )


@metrics_group.command("pareto")
@_base_filters
@_renamed("--top", "--top-n")
@click.option("--top-n", "top_n", default=10, show_default=True, help=help_of(TopN))
@click.option(
    "--group-by",
    type=click.Choice(["part", "step", "measurement"]),
    default="part",
    help=(
        "Lens for the pareto: ``part`` groups runs by ``uut_part_number`` "
        "(most-failing SKUs); ``step`` groups steps by ``step_path`` "
        "(most-failing tests); ``measurement`` groups limit-bearing "
        "measurements by name (the historical default)."
    ),
)
def metrics_pareto(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    top_n,
    group_by,
    as_json,
):
    """Top failures (Pareto). Group by part / step / measurement."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    nothing_to_rank = None  # why, when something failed and no row can name it
    if group_by == "step":
        from testerkit.analysis.steps_query import StepsQuery

        store = StepsQuery(_data_dir=data_dir or None)
        try:
            rows = store.pareto(
                top_n=top_n,
                test_phase=phase,
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
                since=since,
                until=until_date,
            )
            if not rows and store._failures_lack_value(
                test_phase=phase,
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
                since=since,
                until=until_date,
            ):
                nothing_to_rank = (
                    "The failed steps have no step path, so there is no step to rank. "
                    "Use --group-by measurement."
                )
        finally:
            store.close()
        header = "Step (step_path)"
    elif group_by == "part":
        from testerkit.analysis.runs_query import RunsQuery

        store = RunsQuery(_data_dir=data_dir or None)
        try:
            rows = store.pareto(
                group_by="uut_part_number",
                top_n=top_n,
                test_phase=phase,
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
                since=since,
                until=until_date,
            )
            if not rows and store._failures_lack_value(
                "uut_part_number",
                test_phase=phase,
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
                since=since,
                until=until_date,
            ):
                nothing_to_rank = (
                    "The failed runs have no part number, so there is no part to rank. "
                    "Use --group-by step."
                )
        finally:
            store.close()
        header = "Part number"
    else:  # measurement (historical)
        store = _measurements_query(data_dir)
        try:
            raw = store.pareto(
                uut_part_number=part,
                station_hostname=station,
                station_definition=definition,
                uut_lot_number=lot,
                profile_id=profile,
                sequence_id=sequence,
                test_phase=phase,
                since=since,
                until=until_date,
                top_n=top_n,
            )
        finally:
            store.close()
        rows = pareto_buckets(raw)
        header = "Measurement (step: name)"

    if not rows:
        click.echo("[]" if as_json else nothing_to_rank or "No data found.")
        return

    if as_json:
        click.echo(json.dumps(spell_non_finite(rows), indent=2, default=str))
        return

    # A label is never cut: what tells two rows apart is at its end.
    labels = [str(r.get("bucket") or "(none)") for r in rows]
    width = max([40, *map(len, labels)])
    click.echo(f"{'#':<4} {header:<{width}} {'Failed':>7} {'Total':>7} {'Rate':>7}")
    click.echo("-" * (width + 30))
    for i, (r, label) in enumerate(zip(rows, labels, strict=True), 1):
        rate = r.get("fail_rate_pct")
        rate_str = f"{rate:>6.1f}%" if rate is not None else "      —"
        click.echo(
            f"{i:<4} {label:<{width}} {r.get('failed_count', 0):>7} "
            f"{r.get('total', 0):>7} {rate_str}"
        )


@metrics_group.command("ppk")
@_base_filters
@click.option("--min-samples", default=10, show_default=True, help=help_of(MinSamples))
@click.option(
    "--readings",
    type=click.Choice(["first", "last", "all"]),
    default="first",
    show_default=True,
    help=help_of(ReadingsOfUnit),
)
def metrics_ppk(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    min_samples,
    readings,
    as_json,
):
    """Process performance (Ppk/Pp) per measurement."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    with _measurements_query(data_dir) as store:
        rows = store.ppk(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            test_phase=phase,
            since=since,
            until=until_date,
            min_samples=min_samples,
            readings=readings,
        )

        if not rows:
            click.echo("[]" if as_json else "No measurements with enough samples.")
            return

        if as_json:
            click.echo(
                json.dumps(spell_non_finite([r.model_dump() for r in rows]), indent=2, default=str)
            )
            return

        click.echo(
            f"{'Measurement':<24} {'Characteristic':<16} {'Pin':<10} {'Unit':<6} "
            f"{'N':>5} {'Left out':>8} {'Mean':>10} {'Sigma':>10} {'Ppk':>7} {'Pp':>7} "
            f"{_STATION_HEADER}  Step, conditions"
        )
        click.echo("-" * 165)
        steps = with_files([(r.step_path or "-", r.step_target) for r in rows])
        for r, step in zip(rows, steps, strict=True):
            name = str(r.measurement_name)
            if len(name) > 22:
                name = name[:19] + "..."
            char = str(r.characteristic or "-")
            if len(char) > 14:
                char = char[:11] + "..."
            pin = str(r.uut_pin or "-")
            if len(pin) > 8:
                pin = pin[:5] + "..."
            ppk_val = f"{r.ppk:.3f}" if r.ppk is not None else "N/A"
            pp_val = f"{r.pp:.3f}" if r.pp is not None else "N/A"
            unit = r.measurement_unit or "-"
            click.echo(
                f"{name:<24} {char:<16} {pin:<10} {unit:<6} {r.n or 0:>5} "
                f"{r.readings_left_out:>8} {statistic_text(r.mean, 4):>10} "
                f"{statistic_text(r.sigma, 4):>10} {ppk_val:>7} {pp_val:>7} "
                f"{_station_cells(r)}  {step}, {r.conditions}"
            )
        click.echo(f"Readings of each unit: {readings}.")


@metrics_group.command("trend")
@_base_filters
@click.option(
    "--period",
    type=click.Choice(["day", "week", "month"]),
    default="day",
    help=help_of(MetricsPeriod),
)
def metrics_trend(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    period,
    as_json,
):
    """Yield trend over time."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    with _measurements_query(data_dir) as store:
        rows = store.trend(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            test_phase=phase,
            since=since,
            until=until_date,
            period=period,
        )

        if not rows:
            click.echo("[]" if as_json else "No data found.")
            return

        if as_json:
            click.echo(
                json.dumps(spell_non_finite([r.model_dump() for r in rows]), indent=2, default=str)
            )
            return

        click.echo(
            f"{'Period':<14} {_STATION_HEADER} {'Sequence':<16} "
            f"{'Total':>6} {'Passed':>7} {'Yield':>7}"
        )
        click.echo("-" * 91)
        for r in rows:
            click.echo(
                f"{str(r.period):<14} {_station_cells(r)} {r.sequence_id:<16} "
                f"{r.total:>6} {r.passed:>7} "
                f"{r.yield_pct or 0:>6.1f}%"
            )


@metrics_group.command("retest")
@_base_filters
@click.option(
    "--period",
    type=click.Choice(["day", "week", "month"]),
    default="day",
    help=help_of(MetricsPeriod),
)
def metrics_retest(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    period,
    as_json,
):
    """Retest rates: units run more than once with the same sequence."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    with _measurements_query(data_dir) as store:
        rows = store.retest(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            test_phase=phase,
            since=since,
            until=until_date,
            period=period,
        )

        if not rows:
            click.echo("[]" if as_json else "No data found.")
            return

        if as_json:
            click.echo(
                json.dumps(spell_non_finite([r.model_dump() for r in rows]), indent=2, default=str)
            )
            return

        click.echo(
            f"{'Period':<14} {_STATION_HEADER} "
            f"{'Units':>8} {'Retested':>9} {'Rate':>7} {'Avg retests':>12}"
        )
        click.echo("-" * 90)
        for r in rows:
            click.echo(
                f"{str(r.period):<14} {_station_cells(r)} {r.total_serials:>8} "
                f"{r.retested_count:>9} {r.retest_rate or 0:>6.1f}% "
                f"{r.avg_retries or 0:>12.1f}"
            )


@metrics_group.command("time-loss")
@_base_filters
@click.option(
    "--period",
    type=click.Choice(["day", "week", "month"]),
    default="day",
    help=help_of(MetricsPeriod),
)
def metrics_time_loss(
    data_dir,
    phase,
    since,
    until_date,
    part,
    station,
    definition,
    lot,
    profile,
    sequence,
    utc_mode,
    period,
    as_json,
):
    """Time lost to failures and errors."""
    since, until_date = _resolve_time_filters(since, until_date, utc_mode)
    with _measurements_query(data_dir) as store:
        rows = store.time_loss(
            uut_part_number=part,
            station_hostname=station,
            station_definition=definition,
            uut_lot_number=lot,
            profile_id=profile,
            sequence_id=sequence,
            test_phase=phase,
            since=since,
            until=until_date,
            period=period,
        )

        if not rows:
            click.echo("[]" if as_json else "No data found.")
            return

        if as_json:
            click.echo(
                json.dumps(spell_non_finite([r.model_dump() for r in rows]), indent=2, default=str)
            )
            return

        click.echo(
            f"{'Period':<14} {_STATION_HEADER} "
            f"{'Total(s)':>10} {'Pass(s)':>10} {'Fail(s)':>10} {'Error(s)':>10}"
        )
        click.echo("-" * 94)
        for r in rows:
            click.echo(
                f"{str(r.period):<14} {_station_cells(r)} "
                f"{r.total_time_seconds or 0:>10.1f} "
                f"{r.pass_time_seconds or 0:>10.1f} "
                f"{r.fail_time_seconds or 0:>10.1f} "
                f"{r.error_time_seconds or 0:>10.1f}"
            )
