"""Fixture commands: ``testerkit fixture list`` and ``fixture show <name>`` (Y136)."""

from __future__ import annotations

import json

import click

from testerkit.api.config_lists import list_fixtures_response
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.store import dump_yaml, get_fixture, scan_fixtures


@main.group()
def fixture():
    """Fixture definition commands."""
    pass


@fixture.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def fixture_list(as_json: bool):
    """List fixture definitions.

    A file that does not load is listed with its problem; the command still exits 0.

    Example:
        testerkit fixture list
    """
    if as_json:
        click.echo(json.dumps(list_fixtures_response().model_dump(mode="json"), indent=2))
        return
    scan = scan_fixtures()
    if not scan.items and not scan.problems:
        click.echo("No fixture definitions found. Add one as fixtures/<name>.yaml.")
        return
    for definition in sorted(scan.items, key=lambda f: f.id):
        click.echo(definition.id)
    for problem in scan.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@fixture.command("show")
@click.argument("name")
def fixture_show(name: str):
    """Show a resolved fixture definition (its `base:` chain applied) as YAML.

    Example:
        testerkit fixture show buck_3v3_bench
    """
    try:
        definition = get_fixture(name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    if definition is None:
        click.echo(f"Fixture not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"fixture: {definition.id}")
    click.echo(dump_yaml(definition.model_dump(mode="json", exclude_none=True)), nl=False)
