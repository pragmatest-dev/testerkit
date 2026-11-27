"""Part commands: ``testerkit part list`` and ``part show <name>`` (Y136)."""

from __future__ import annotations

import json

import click

from testerkit.api.config_lists import list_parts_response
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.store import dump_yaml, get_part, scan_parts


@main.group()
def part():
    """Part definition commands."""
    pass


@part.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def part_list(as_json: bool):
    """List part definitions.

    A file that does not load is listed with its problem; the command still exits 0.

    Example:
        testerkit part list
    """
    if as_json:
        click.echo(json.dumps(list_parts_response().model_dump(mode="json"), indent=2))
        return
    scan = scan_parts()
    if not scan.items and not scan.problems:
        click.echo("No part definitions found. Add one as parts/<name>.yaml.")
        return
    for definition in sorted(scan.items, key=lambda p: p.id):
        click.echo(definition.id)
    for problem in scan.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@part.command("show")
@click.argument("name")
def part_show(name: str):
    """Show a resolved part definition (its `base:` chain applied) as YAML.

    Example:
        testerkit part show buck_3v3
    """
    try:
        definition = get_part(name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    if definition is None:
        click.echo(f"Part not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"part: {definition.id}")
    click.echo(dump_yaml(definition.model_dump(mode="json", exclude_none=True)), nl=False)
