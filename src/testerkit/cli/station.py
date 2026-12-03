"""Station management commands."""

from __future__ import annotations

import click

from testerkit.cli._check import check_roles, select_station
from testerkit.cli._setup import confirm_plan, plan_instrument_setup, scan
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.models.station import StationDefinition
from testerkit.store import get_station, list_stations, save_station, scan_stations


@main.group()
def station():
    """Station management commands."""
    pass


@station.command("list")
def station_list():
    """List station definitions.

    A definition other stations build on with ``base:`` is shown as
    ``<id> (base of <a>, <b>)``. A file that does not load is listed with its problem;
    the command still exits 0.

    Example:
        testerkit station list
    """
    scanned = _load_or_exit(scan_stations)
    stations = scanned.items
    if not stations and not scanned.problems:
        click.echo("No station definitions found. Add one as stations/<name>.yaml.")
        return
    for definition in stations:
        children = sorted(other.id for other in stations if other.base == definition.id)
        suffix = f" (base of {', '.join(children)})" if children else ""
        click.echo(f"{definition.id}{suffix}")
    for problem in scanned.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@station.command("show")
@click.argument("name")
def station_show(name: str):
    """Show a resolved station definition: its roles with type, definition and resource name.

    Example:
        testerkit station show bench_01
    """
    definition = _load_or_exit(lambda: get_station(name))
    if definition is None:
        click.echo(f"Station not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"station: {definition.id}")
    click.echo(f"name: {definition.name}")
    if definition.base:
        click.echo(f"base: {definition.base}")
    click.echo("roles:")
    for role, config in definition.instruments.items():
        click.echo(
            f"  {role}: type={config.type}, definition={config.definition or '-'}, "
            f"resource_name={config.resource_name or '-'}"
        )


@station.command("setup")
@click.option(
    "--protocol",
    "protocols",
    multiple=True,
    help="Scan only this discovery plugin (repeatable). Default: every instrument plugin.",
)
@click.option("--yes", "assume_yes", is_flag=True, help="Write the changes without asking.")
def station_setup(protocols: tuple[str, ...], assume_yes: bool):
    """Scan for instruments and write the station, definitions and asset files.

    Asks only what a scan cannot know: which station, a role name per instrument, the
    type of a model with no definition, and each calibration due date (blank skips).
    Run again later: it shows what differs and writes only that, after you confirm.

    Example:
        testerkit station setup
    """
    click.echo("Scanning for instruments...")
    answered = scan(protocols)
    if not answered:
        click.echo("No instrument answered the scan. Check the connections, then run it again.")
        return

    known = [definition.id for definition in _load_or_exit(list_stations)]
    default = known[0] if len(known) == 1 else "bench_01"
    listed = f" (existing: {', '.join(known)})" if known else ""
    station_id = click.prompt(f"Station id{listed}", default=default).strip()
    existing = _load_or_exit(lambda: get_station(station_id))

    plan = plan_instrument_setup(answered, dict(existing.instruments) if existing else {})
    if not confirm_plan(plan, assume_yes):
        return
    plan.write_definitions_and_assets()
    if plan.roles is not None:
        save_station(
            (existing or StationDefinition(id=station_id)).model_copy(
                update={"instruments": plan.roles}
            )
        )
    click.echo("Written. Check them with: testerkit validate")


@station.command("check")
@click.argument("name", required=False)
@click.option("--station-serial", default=None, help="Check the station copy with this serial.")
def station_check(name: str | None, station_serial: str | None):
    """Connect every role as a run does, without tests, and report each one.

    Checks that each instrument answers, that what it reports matches the definition and
    the role's serial_number, which asset record it matches, and its calibration date.
    Exits 1 when any role fails. Without NAME the station is chosen as a run chooses it:
    a station copy naming this machine, then default_station, then the only station.

    Example:
        testerkit station check bench_01
    """
    chosen = _load_or_exit(lambda: select_station(name, station_serial))
    click.echo(f"station: {chosen.id}")
    failed = False
    for result in check_roles(chosen):
        click.echo(f"  {result.role}: {result.text}")
        failed = failed or not result.ok
    if not chosen.instruments:
        click.echo("  no roles")
    raise SystemExit(1 if failed else 0)


def _load_or_exit(load):
    """Run a store read; a broken definition file prints its ``ConfigError`` and exits 1."""
    try:
        return load()
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
