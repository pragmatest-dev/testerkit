"""What ``station setup`` and ``fixture setup`` share: scan, ask, plan the differences."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import click

from testerkit.cli._common import _format_instrument
from testerkit.instruments.discovery import (
    InstrumentDiscovery,
    discover_and_identify,
)
from testerkit.instruments.discovery._base import _Discovery
from testerkit.models.asset import InstrumentAsset
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.instrument import InstrumentInfo
from testerkit.models.station import StationInstrumentConfig
from testerkit.store import (
    asset_file_stem,
    find_by_model,
    find_instrument_asset,
    save_asset,
    save_catalog_entry,
)


@dataclass
class Answer:
    """One scanned instrument and what the operator said about it."""

    role: str
    resource_name: str
    definition: str
    info: InstrumentInfo
    new_definition: InstrumentDefinition | None
    type: str
    cal_due: date | None


@dataclass
class SetupPlan:
    """The differences between the scan and the files, ready to write."""

    lines: list[str] = field(default_factory=list)
    roles: dict[str, StationInstrumentConfig] | None = None  # None: the roles are unchanged
    definitions: list[InstrumentDefinition] = field(default_factory=list)
    assets: list[InstrumentAsset] = field(default_factory=list)

    def write_definitions_and_assets(self) -> None:
        for definition in self.definitions:
            save_catalog_entry(definition)
        for asset in self.assets:
            save_asset(asset)


def scan(
    protocols: tuple[str, ...], kind: type[_Discovery] = InstrumentDiscovery
) -> list[tuple[str, InstrumentInfo]]:
    """Run the discovery plugins of *kind*; the answering resources with their identity."""
    results = discover_and_identify(list(protocols) or None, kind)
    answered: list[tuple[str, InstrumentInfo]] = []
    for items in results.values():
        for resource_name, info in items:
            if info and info.manufacturer and info.model:
                click.echo(f"  {_format_instrument(resource_name, info)}")
                answered.append((resource_name, info))
            else:
                click.echo(f"  {resource_name} (could not identify; left out)")
    return answered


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
    resource_name: str,
    info: InstrumentInfo,
    roles: dict[str, StationInstrumentConfig],
    taken: set[str],
    *,
    ask_belongs: bool,
) -> Answer | None:
    """Ask what a scan cannot know about one instrument; ``None`` when it is left out."""
    assert info.manufacturer and info.model
    label = f"{info.manufacturer} {info.model} ({resource_name})"
    if ask_belongs and not click.confirm(f"  Is {label} built into this fixture?", default=True):
        return None
    found = find_by_model(info.manufacturer, info.model)
    definition_id = found.id if found else _definition_id(info)
    kind = found.type if found else None
    # A role already at this address keeps its name.
    role = next(
        (r for r, c in roles.items() if c.resource_name == resource_name and r not in taken),
        None,
    )
    if role is None:
        role = _ask_role(label, kind or definition_id, taken)
        if role is None:
            return None
    new_definition = None
    if found is None:
        kind = click.prompt(f"  Type of {info.manufacturer} {info.model}", default="other")
        new_definition = InstrumentDefinition(
            id=definition_id, manufacturer=info.manufacturer, model=info.model, type=kind
        )
    cal_due = _ask_cal_due(label) if info.serial else None
    assert kind is not None
    return Answer(role, resource_name, definition_id, info, new_definition, kind, cal_due)


def plan_instrument_setup(
    answered: list[tuple[str, InstrumentInfo]],
    existing: dict[str, StationInstrumentConfig],
    *,
    ask_belongs: bool = False,
) -> SetupPlan:
    """Ask about each answering instrument and list what differs from *existing* roles."""
    answers: list[Answer] = []
    taken: set[str] = set()
    for resource_name, info in answered:
        answer = _answer_for(resource_name, info, existing, taken, ask_belongs=ask_belongs)
        if answer is not None:
            taken.add(answer.role)
            answers.append(answer)

    plan = SetupPlan()
    roles = dict(existing)
    changed = False
    for a in answers:
        current = roles.get(a.role)
        if current is None:
            plan.lines.append(
                f"add role {a.role}: type {a.type}, definition {a.definition}, "
                f"resource_name {a.resource_name}"
            )
            roles[a.role] = StationInstrumentConfig(
                type=a.type, definition=a.definition, resource_name=a.resource_name
            )
            changed = True
            continue
        update: dict[str, str] = {}
        for name, new in (("resource_name", a.resource_name), ("definition", a.definition)):
            old = getattr(current, name)
            if old != new:
                plan.lines.append(f"change role {a.role}: {name} {old} -> {new}")
                update[name] = new
        if update:
            roles[a.role] = current.model_copy(update=update)
            changed = True
    plan.roles = roles if changed else None

    plan.definitions = [a.new_definition for a in answers if a.new_definition is not None]
    plan.lines += [f"write instruments/{d.id}.yaml" for d in plan.definitions]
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
        plan.assets.append(asset)
        plan.lines.append(f"set assets/{asset.id}.yaml cal_due {a.cal_due}")
    return plan


def confirm_plan(plan: SetupPlan, assume_yes: bool) -> bool:
    """Show the differences and ask; ``False`` when nothing is to be written or the answer is no."""
    if not plan.lines:
        click.echo("No changes: the files already match the scan.")
        return False
    click.echo("\nChanges:")
    for line in plan.lines:
        click.echo(f"  {line}")
    if not assume_yes and not click.confirm("Write these changes?", default=False):
        click.echo("Nothing written.")
        return False
    return True
