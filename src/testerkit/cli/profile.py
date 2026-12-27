"""Profile commands: ``testerkit profile list`` and ``profile show <name>``."""

from __future__ import annotations

import json

import click

from testerkit.api.config_lists import list_profiles_response, profile_detail
from testerkit.cli._common import argument
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.store import authoring_dump


@main.group()
def profile():
    """Profile commands."""
    pass


@profile.command("list")
@click.option("--test-phase", "test_phase", default=None, help="Only profiles of this phase")
@click.option("--sequence", "sequence_id", default=None, help="Only profiles of this sequence")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def profile_list(test_phase: str | None, sequence_id: str | None, as_json: bool):
    """List profiles with their phase and sequence.

    A file that does not load is listed with its problem; the command still exits 0.

    Example:
        testerkit profile list --test-phase production
    """
    listing = list_profiles_response(test_phase=test_phase, sequence=sequence_id)
    profiles = listing.profiles
    problems = listing.problems
    if as_json:
        click.echo(json.dumps(listing.model_dump(mode="json"), indent=2))
        return
    if not profiles and not problems:
        click.echo("No profiles found. Add one as profiles/<name>.yaml.")
        return
    for entry in profiles:
        config = entry.config
        click.echo(
            f"{entry.id}  phase={config.test_phase or '-'}  sequence={config.sequence or '-'}"
            f"  steps={len(config.steps)}"
        )
    for problem in problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@profile.command("show")
@argument("name", help="Name of the file in profiles/ without .yaml.")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def profile_show(name: str, as_json: bool):
    """Show a profile as written (authoring syntax).

    A profile with no sequence also lists its `steps:` keys with the tests they name.

    Example:
        testerkit profile show production
    """
    try:
        detail = profile_detail(name)
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
    if detail is None:
        click.echo(f"Profile not found: {name}", err=True)
        raise SystemExit(1)
    if as_json:
        click.echo(json.dumps(detail.model_dump(mode="json"), indent=2))
        return
    click.echo(f"profile: {detail.id}")
    click.echo(authoring_dump(detail.config), nl=False)
    if detail.keys and not detail.config.sequence:
        click.echo("keys:")
        for key in detail.keys:
            if key.matched:
                click.echo(f"  {key.key}  -> {', '.join(key.matched)}")
            else:
                click.echo(f"  {key.key}  -> matches nothing")
