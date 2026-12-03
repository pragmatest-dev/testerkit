"""Station management commands."""

from __future__ import annotations

import click

from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.store import get_station, scan_stations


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
    scan = _load_or_exit(scan_stations)
    stations = scan.items
    if not stations and not scan.problems:
        click.echo("No station definitions found. Add one as stations/<name>.yaml.")
        return
    for definition in stations:
        children = sorted(other.id for other in stations if other.base == definition.id)
        suffix = f" (base of {', '.join(children)})" if children else ""
        click.echo(f"{definition.id}{suffix}")
    for problem in scan.problems:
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


def _load_or_exit(load):
    """Run a store read; a broken definition file prints its ``ConfigError`` and exits 1."""
    try:
        return load()
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
