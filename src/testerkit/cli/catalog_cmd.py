"""Instrument definition commands."""

from __future__ import annotations

import json
from pathlib import Path

import click

from testerkit.api.config_lists import list_instruments_response
from testerkit.cli._common import argument, with_base_suffix
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.store import (
    authoring_dump,
    base_chain_comment,
    copy_instrument_template,
    get_catalog_entry,
    scan_catalog_entries,
)


@main.group("instrument")
def instrument_group():
    """Instrument definition commands."""
    pass


@instrument_group.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def instrument_list(as_json: bool):
    """List instrument definitions.

    A definition other instruments build on with ``base:`` is shown as
    ``<id> (base of <a>, <b>)``. A file that does not load is listed with its problem;
    the command still exits 0.

    Example:
        testerkit instrument list
    """
    if as_json:
        click.echo(json.dumps(list_instruments_response().model_dump(mode="json"), indent=2))
        return
    scan = scan_catalog_entries()
    if not scan.items and not scan.problems:
        click.echo(
            "No instrument definitions found. Add one as instruments/<name>.yaml, "
            "or copy a template with `testerkit instrument new --from generic_dmm`."
        )
        return
    for definition in sorted(scan.items, key=lambda d: d.id):
        label = with_base_suffix(definition, scan.items)
        click.echo(f"{label}  {definition.type}  {definition.name}")
    for problem in scan.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@instrument_group.command("show")
@argument(
    "name", help="Name of the file in instruments/ without .yaml, or of a shipped definition."
)
def instrument_show(name: str):
    """Show a resolved instrument definition as YAML.

    It is merged with the definitions it builds on, which a comment line names.

    A band row with rows nested inside it carries a `# minus bands[N]` note.

    Example:
        testerkit instrument show keysight_34461a
    """
    try:
        definition = get_catalog_entry(name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    if definition is None:
        click.echo(f"Instrument definition not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"instrument: {definition.id}")
    comment = base_chain_comment("instrument", definition.id)
    if comment:
        click.echo(comment)
    click.echo(authoring_dump(definition), nl=False)


@instrument_group.command("new")
@argument(
    "name", required=False, help="Name of the new definition; left out, the name of the template."
)
@click.option(
    "--from",
    "template",
    required=True,
    help="Shipped template to copy (e.g. generic_dmm)",
)
def instrument_new(name: str | None, template: str):
    """Copy a shipped generic definition into instruments/ as a starting point.

    Example:
        testerkit instrument new bench_dmm --from generic_dmm
    """
    try:
        target = copy_instrument_template(template, name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    click.echo(f"Created {target}")


@instrument_group.command("datasheet")
@argument(
    "yaml_path",
    type=click.Path(exists=True),
    help="Instrument definition to print as a datasheet, as a path.",
)
@click.option(
    "-f",
    "--format",
    "fmt",
    default="html",
    type=click.Choice(["html", "pdf"]),
    help="Output format (default: html)",
)
@click.option("-o", "--output", "output", default=None, type=click.Path(), help="Output file path")
def catalog_datasheet(yaml_path: str, fmt: str, output: str | None):
    """Generate a formatted datasheet from an instrument definition YAML file.

    Example:

        testerkit instrument datasheet instruments/keysight/keysight_e8257d.yaml -o /tmp/e8257d.html
    """
    from testerkit.reports.datasheet import generate_datasheet

    out = generate_datasheet(Path(yaml_path), Path(output) if output else None, fmt=fmt)
    click.echo(f"Datasheet written to {out}")
