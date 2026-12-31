"""Instrument discovery command."""

from __future__ import annotations

import json

import click

from testerkit.cli._common import _format_instrument
from testerkit.cli._setup import known_protocols
from testerkit.cli.root import main
from testerkit.models.instrument import SearchProblem


def _echo_problem(proto: str, problem: SearchProblem | None) -> None:
    if problem:
        click.echo(f"{proto.upper()}: {problem.message}")


def _echo_nothing_found(proto: str, problem: SearchProblem | None) -> None:
    """The lines of a source that lists nothing: "No instruments found" only after a search."""
    if problem and not problem.searched:
        click.echo(f"\n{proto.upper()}: {problem.message}")
        return
    click.echo(f"\n{proto.upper()}: No instruments found")
    _echo_problem(proto, problem)


@main.command()
@click.option("--visa", "visa_only", is_flag=True, help="VISA instruments only")
@click.option("--ni", "ni_only", is_flag=True, help="NI devices only")
@click.option("--serial", "serial_only", is_flag=True, help="Serial ports only")
@click.option("--lxi", "lxi_only", is_flag=True, help="LXI network instruments only")
@click.option(
    "--protocol",
    "protocols",
    multiple=True,
    callback=known_protocols,
    help="Scan this protocol, by name, also a registered one of your own.  Repeat for more.",
)
@click.option("--identify/--no-identify", default=True, help="Query *IDN? for each instrument")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def discover(
    visa_only: bool,
    ni_only: bool,
    serial_only: bool,
    lxi_only: bool,
    protocols: tuple[str, ...],
    identify: bool,
    as_json: bool,
):
    """Scan for available instruments.

    This is a SLOW operation that scans all configured backends.
    Use at setup time, not during test execution.

    Examples:
        testerkit discover              # Scan all protocols
        testerkit discover --visa       # VISA only
        testerkit discover --no-identify  # Skip *IDN? queries (faster)
    """
    from testerkit.instruments.discovery import discover as do_discover
    from testerkit.instruments.discovery import discover_and_identify

    # Determine which protocols to scan
    chosen = list(protocols) or None
    if visa_only:
        chosen = ["visa"]
    elif ni_only:
        chosen = ["ni"]
    elif serial_only:
        chosen = ["serial"]
    elif lxi_only:
        chosen = ["lxi"]

    if not as_json:
        click.echo("Scanning for instruments...")

    problems: dict[str, SearchProblem] = {}
    if identify:
        results = discover_and_identify(chosen, problems=problems)
    else:
        results = do_discover(chosen, problems=problems)
    # stdout holds the protocols' results alone.
    if as_json:
        for proto, problem in problems.items():
            click.echo(f"{proto.upper()}: {problem.message}", err=True)

    if identify:
        if as_json:
            data = {
                proto: [{"resource_name": resource, "identity": info} for resource, info in items]
                for proto, items in results.items()
            }
            click.echo(json.dumps(data, indent=2, default=str))
            return

        for proto, items in results.items():
            if not items:
                _echo_nothing_found(proto, problems.get(proto))
                continue

            click.echo(f"\n{proto.upper()}: Found {len(items)} instrument(s)")
            click.echo("-" * 60)

            for resource, info in items:
                click.echo(f"  {_format_instrument(resource, info)}")
            _echo_problem(proto, problems.get(proto))
    else:
        if as_json:
            click.echo(json.dumps(results, indent=2, default=str))
            return

        for proto, resources in results.items():
            if not resources:
                _echo_nothing_found(proto, problems.get(proto))
                continue

            click.echo(f"\n{proto.upper()}: Found {len(resources)} instrument(s)")
            click.echo("-" * 60)

            for resource in resources:
                click.echo(f"  {resource}")
            _echo_problem(proto, problems.get(proto))

    click.echo("\nNext: testerkit station setup")
