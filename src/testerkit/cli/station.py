"""Station management commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

import click

from testerkit.cli._common import _format_instrument
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.instruments.discovery import discover_and_identify
from testerkit.models.asset import InstrumentAsset
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.instrument import InstrumentInfo
from testerkit.models.station import StationDefinition, StationInstrumentConfig
from testerkit.store import (
    asset_file_stem,
    find_by_model,
    find_instrument_asset,
    get_station,
    list_stations,
    save_asset,
    save_catalog_entry,
    save_station,
    scan_stations,
)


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


@dataclass
class _Answer:
    """One scanned instrument and what the operator said about it."""

    role: str
    resource_name: str
    definition: str
    info: InstrumentInfo
    new_definition: InstrumentDefinition | None
    type: str
    cal_due: date | None


def _definition_id(info: InstrumentInfo) -> str:
    return re.sub(r"[^a-z0-9]+", "_", f"{info.manufacturer}_{info.model}".lower()).strip("_")


def _ask_cal_due(label: str) -> date | None:
    while True:
        text = click.prompt(
            f"  {label}: calibration due (YYYY-MM-DD, blank to skip)",
            default="",
            show_default=False,
        ).strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text)
        except ValueError:
            click.echo("  Use the form 2027-01-31.")


def _ask_role(label: str, default: str, taken: set[str]) -> str | None:
    while True:
        role = click.prompt(f"  {label}: role name (skip to leave it out)", default=default)
        role = role.strip()
        if role.lower() == "skip":
            return None
        if role in taken:
            click.echo(f"  The role {role!r} is already used in this run.")
            continue
        return role


def _answer_for(
    resource_name: str, info: InstrumentInfo, existing: StationDefinition | None, taken: set[str]
) -> _Answer | None:
    """Ask what a scan cannot know about one instrument; ``None`` when it is skipped."""
    assert info.manufacturer and info.model
    label = f"{info.manufacturer} {info.model} ({resource_name})"
    found = find_by_model(info.manufacturer, info.model)
    definition_id = found.id if found else _definition_id(info)
    new_definition = None
    kind = found.type if found else None
    # A role already at this address keeps its name.
    role = next(
        (
            r
            for r, c in (existing.instruments if existing else {}).items()
            if c.resource_name == resource_name and r not in taken
        ),
        None,
    )
    if role is None:
        role = _ask_role(label, kind or definition_id, taken)
        if role is None:
            return None
    if found is None:
        kind = click.prompt(f"  Type of {info.manufacturer} {info.model}", default="other")
        new_definition = InstrumentDefinition(
            id=definition_id, manufacturer=info.manufacturer, model=info.model, type=kind
        )
    cal_due = _ask_cal_due(label) if info.serial else None
    assert kind is not None
    return _Answer(role, resource_name, definition_id, info, new_definition, kind, cal_due)


def _plan(
    existing: StationDefinition | None, answers: list[_Answer]
) -> tuple[list[str], dict[str, StationInstrumentConfig] | None]:
    """The change lines, and the station's new roles (``None`` when the station is unchanged)."""
    lines: list[str] = []
    roles = dict(existing.instruments) if existing else {}
    station_changed = False
    for a in answers:
        current = roles.get(a.role)
        if current is None:
            lines.append(
                f"add role {a.role}: type {a.type}, definition {a.definition}, "
                f"resource_name {a.resource_name}"
            )
            roles[a.role] = StationInstrumentConfig(
                type=a.type, definition=a.definition, resource_name=a.resource_name
            )
            station_changed = True
            continue
        update: dict[str, str] = {}
        for field, new in (("resource_name", a.resource_name), ("definition", a.definition)):
            old = getattr(current, field)
            if old != new:
                lines.append(f"change role {a.role}: {field} {old} -> {new}")
                update[field] = new
        if update:
            roles[a.role] = current.model_copy(update=update)
            station_changed = True
    return lines, roles if station_changed else None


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
    results = discover_and_identify(list(protocols) or None)
    answered: list[tuple[str, InstrumentInfo]] = []
    for items in results.values():
        for resource_name, info in items:
            if info and info.manufacturer and info.model:
                click.echo(f"  {_format_instrument(resource_name, info)}")
                answered.append((resource_name, info))
            else:
                click.echo(f"  {resource_name} (could not identify; left out)")
    if not answered:
        click.echo("No instrument answered the scan. Check the connections, then run it again.")
        return

    known = [definition.id for definition in _load_or_exit(list_stations)]
    default = known[0] if len(known) == 1 else "bench_01"
    listed = f" (existing: {', '.join(known)})" if known else ""
    station_id = click.prompt(f"Station id{listed}", default=default).strip()
    existing = _load_or_exit(lambda: get_station(station_id))

    answers: list[_Answer] = []
    taken: set[str] = set()
    for resource_name, info in answered:
        answer = _answer_for(resource_name, info, existing, taken)
        if answer is not None:
            taken.add(answer.role)
            answers.append(answer)

    lines, roles = _plan(existing, answers)
    new_definitions = [a.new_definition for a in answers if a.new_definition is not None]
    lines += [f"write instruments/{d.id}.yaml" for d in new_definitions]
    assets: list[InstrumentAsset] = []
    for a in answers:
        if a.cal_due is None or not a.info.serial:
            continue
        found = find_instrument_asset(a.definition, a.info.serial)
        if found is not None and found.cal_due == a.cal_due:
            continue
        asset = (
            found.model_copy(update={"cal_due": a.cal_due})
            if found is not None
            else InstrumentAsset(
                id=asset_file_stem(a.definition, a.info.serial),
                instrument=a.definition,
                serial_number=a.info.serial,
                cal_due=a.cal_due,
            )
        )
        assets.append(asset)
        lines.append(f"set assets/{asset.id}.yaml cal_due {a.cal_due}")
    if not lines:
        click.echo("No changes: the files already match the scan.")
        return

    click.echo("\nChanges:")
    for line in lines:
        click.echo(f"  {line}")
    if not assume_yes and not click.confirm("Write these changes?", default=False):
        click.echo("Nothing written.")
        return

    for definition in new_definitions:
        save_catalog_entry(definition)
    if roles is not None:
        save_station(
            (existing or StationDefinition(id=station_id)).model_copy(update={"instruments": roles})
        )
    for asset in assets:
        save_asset(asset)
    click.echo("Written. Check them with: testerkit validate")


def _load_or_exit(load):
    """Run a store read; a broken definition file prints its ``ConfigError`` and exits 1."""
    try:
        return load()
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc
