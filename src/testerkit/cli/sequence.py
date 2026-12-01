"""Sequence commands: ``testerkit sequence list`` and ``sequence show <name>`` (Y136)."""

from __future__ import annotations

import json

import click

from testerkit.api.config_lists import list_sequences_response, sequence_interface
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.models.sequence import CallStep, SequenceStep
from testerkit.store import get_sequence


@main.group()
def sequence():
    """Sequence commands."""
    pass


@sequence.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def sequence_list(as_json: bool):
    """List sequences with their interface (params and defaults).

    A file that does not load is listed with its problem; the command still exits 0.

    Example:
        testerkit sequence list
    """
    listing = list_sequences_response()
    if as_json:
        click.echo(json.dumps(listing.model_dump(mode="json"), indent=2))
        return
    if not listing.sequences and not listing.problems:
        click.echo("No sequences found. Add one as sequences/<name>.yaml.")
        return
    for summary in listing.sequences:
        click.echo(summary.interface)
    for problem in listing.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@sequence.command("show")
@click.argument("name")
def sequence_show(name: str):
    """Show a sequence's params and its steps, each with its description.

    Example:
        testerkit sequence show buck
    """
    try:
        found = get_sequence(name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    if found is None:
        click.echo(f"Sequence not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"sequence: {sequence_interface(found)}")
    if found.description:
        click.echo(f"  {found.description}")
    if found.params:
        click.echo("params:")
        for param, value in found.params.items():
            click.echo(f"  {param}: {value}")
    click.echo("steps:")
    for step in found.steps:
        target = (
            step.test
            if isinstance(step, SequenceStep)
            else f"sequence {step.sequence}"
            if isinstance(step, CallStep)
            else "prompt"
        )
        click.echo(f"  {step.name}  ({target})")
        if step.description:
            click.echo(f"    {step.description}")
