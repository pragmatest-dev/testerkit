"""Profile commands: ``testerkit profile list`` and ``profile show <name>``."""

from __future__ import annotations

import json

import click

from testerkit.api.config_lists import list_profiles_response, profile_detail
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError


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
    listing = list_profiles_response()
    profiles = [
        p
        for p in listing.profiles
        if (test_phase is None or p.config.test_phase == test_phase)
        and (sequence_id is None or p.config.sequence == sequence_id)
    ]
    problems = listing.problems if test_phase is None and sequence_id is None else []
    if as_json:
        payload = listing.model_copy(update={"profiles": profiles, "problems": problems})
        click.echo(json.dumps(payload.model_dump(mode="json"), indent=2))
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
@click.argument("name")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def profile_show(name: str, as_json: bool):
    """Show a profile: its settings, then its sequence's steps as the profile leaves them.

    Each limit and setting shows its resolved value and the layer it comes from (profile,
    step, or sequence default).
    A profile without a sequence lists its `steps:` keys, which name tests matched at
    collection.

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
    config = detail.config
    click.echo(f"profile: {detail.id}")
    if config.description:
        click.echo(f"  {config.description}")
    for label, value in (
        ("test_phase", config.test_phase),
        ("sequence", config.sequence),
        ("fixture", config.fixture),
        ("stations", ", ".join(config.stations) if config.stations else None),
        ("mock_instruments", config.mock_instruments),
        ("auto_confirm", config.auto_confirm),
        ("on_fail", config.on_fail),
    ):
        if value is not None:
            click.echo(f"{label}: {value}")
    if config.params:
        click.echo("params:")
        for param, value in config.params.items():
            click.echo(f"  {param}: {value}")
    if detail.steps:
        click.echo("steps:")
        for step in detail.steps:
            flag = "  [skipped]" if step.skipped else ""
            click.echo(f"  {step.path}  ({step.target}){flag}")
            if step.overrides:
                click.echo(f"    profile sets: {', '.join(step.overrides)}")
            for limit in step.limits:
                value = limit.value if limit.value is not None else "removed"
                click.echo(f"    limit {limit.name}: {value}  [{limit.origin}]")
            for setting in step.settings:
                click.echo(f"    {setting.name}: {setting.value}  [{setting.origin}]")
    if detail.keys:
        click.echo("keys:")
        for key in detail.keys:
            if key.matched is None:
                click.echo(f"  {key.key}  (names a test; matched when pytest collects)")
            elif key.matched:
                click.echo(f"  {key.key}  -> {', '.join(key.matched)}")
            else:
                click.echo(f"  {key.key}  -> no step")
