"""What ``station setup`` and ``fixture setup`` share: scan, ask, plan the differences."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import click
from pyvisa import rname

from testerkit.cli._common import _echo_problem, _format_instrument, load_or_exit
from testerkit.config_errors import ConfigError
from testerkit.instruments.discovery import (
    FixtureDiscovery,
    InstrumentDiscovery,
    discover_and_identify,
    get_protocol,
    list_protocols,
)
from testerkit.models.asset import Asset, AssetRole, InstrumentAsset, StationAsset
from testerkit.models.catalog import InstrumentDefinition
from testerkit.models.definition_files import SaveResult
from testerkit.models.instrument import InstrumentInfo, SearchProblem
from testerkit.models.station import StationInstrumentConfig
from testerkit.store import (
    NEW_FILE,
    asset_file_stem,
    check_writable,
    definition_snapshot,
    find_by_model,
    find_instrument_asset,
    get_asset,
    resolve_catalog_ref,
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
    # A further station copy's own facts (Y62, Y68): its hostname and its roles' addresses.
    station_asset: StationAsset | None = None
    # The first bench keeps its hostname in the station file (ruling 3, decisions 19a/19b).
    hostname: str | None = None
    # By asset id, the version of each record that was loaded; a new one has none.
    versions: dict[str, str | None] = field(default_factory=dict)

    def _planned_assets(self) -> list[InstrumentAsset | StationAsset]:
        station = [] if self.station_asset is None else [self.station_asset]
        return [*self.assets, *station]

    def write_files(self, command: str, last: tuple[Path, Callable[[], SaveResult]] | None) -> None:
        """Write the planned definitions and assets, then *last*, the station or fixture file
        and its save.

        Every id, version and permission is checked before the first write. If a later
        write still fails, the message names the files already written.
        """
        saves: list[Callable[[], SaveResult]] = []
        for definition in self.definitions:
            preview = load_or_exit(lambda d=definition: save_catalog_entry(d, preview=True))
            _check_target(preview, None, command)
            saves.append(lambda d=definition: save_catalog_entry(d, version=NEW_FILE))
        for asset in self._planned_assets():
            preview = load_or_exit(lambda a=asset: save_asset(a, preview=True))
            version = self.versions.get(asset.id)
            _check_target(preview, version, command)
            saves.append(lambda a=asset, v=version or NEW_FILE: save_asset(a, version=v))
        if last is not None:
            path, save = last
            load_or_exit(lambda: check_writable(path))
            saves.append(save)
        written: list[Path] = []
        for save in saves:
            try:
                written.append(save().path)
            except (ConfigError, OSError) as exc:
                message = str(exc)
                if written:
                    names = ", ".join(f"{path.parent.name}/{path.name}" for path in written)
                    message = message.replace("; nothing was written", "")
                    message += f"\nAlready written: {names}. Run '{command}' again."
                click.echo(message, err=True)
                raise SystemExit(1) from exc


def _check_target(preview: SaveResult, version: str | None, command: str) -> None:
    """Exit unless the file a save would change is still at *version* (``None``: not there)
    and can be written."""
    if preview.version != version:
        click.echo(
            f"{preview.path.parent.name}/{preview.path.name} changed while this ran; nothing "
            f"was written. Run '{command}' again.",
            err=True,
        )
        raise SystemExit(1)
    load_or_exit(lambda: check_writable(preview.path))


def load_asset_for_setup(asset_id: str) -> tuple[Asset | None, str | None]:
    """An asset record and the version a save over it needs, from one read."""
    with definition_snapshot("assets", asset_id) as version:
        return load_or_exit(lambda: get_asset(asset_id)), version


def known_protocols(
    ctx: click.Context, param: click.Parameter, value: tuple[str, ...]
) -> tuple[str, ...]:
    """The ``--protocol`` callback: refuse a name no instrument discovery plugin has."""
    known = [n for n in list_protocols() if isinstance(get_protocol(n), InstrumentDiscovery)]
    for name in value:
        if name not in known:
            raise click.BadParameter(
                f"unknown protocol {name!r}. Known protocols: {', '.join(known)}", ctx, param
            )
    return value


def scan(
    protocols: tuple[str, ...],
    plugin_class: type[InstrumentDiscovery] | type[FixtureDiscovery] = InstrumentDiscovery,
    *,
    numbered: bool = False,
) -> list[tuple[str, InstrumentInfo]]:
    """Run the discovery plugins of *plugin_class*; the answering resources with their
    identity. *numbered* lists them 1, 2, ... so the operator can pick one."""
    problems: dict[str, SearchProblem] = {}
    results = discover_and_identify(list(protocols) or None, plugin_class, problems=problems)
    for protocol, problem in problems.items():
        _echo_problem(protocol, problem)
    # One entry per VISA address, however two plugins spell it; one that knows the identity
    # wins. Any other name means something only to its own plugin.
    found: dict[tuple[str, str], tuple[str, InstrumentInfo | None]] = {}
    for protocol, items in results.items():
        for resource_name, info in items:
            address = _visa_address(resource_name)
            key = ("visa", address) if address else (protocol, resource_name)
            if key not in found or (_identified(info) and not _identified(found[key][1])):
                found[key] = (resource_name, info)
    answered: list[tuple[str, InstrumentInfo]] = []
    for resource_name, info in found.values():
        if info is not None and _identified(info):
            prefix = f"{len(answered) + 1}. " if numbered else ""
            click.echo(f"  {prefix}{_format_instrument(resource_name, info)}")
            answered.append((resource_name, info))
        else:
            click.echo(f"  {resource_name} (could not identify; left out)")
    return answered


def _identified(info: InstrumentInfo | None) -> bool:
    return bool(info and info.manufacturer and info.model)


def _visa_address(resource_name: str) -> str | None:
    """PyVISA's canonical form of a VISA address; ``None`` for any other name."""
    try:
        return rname.to_canonical_name(resource_name)
    except rname.InvalidResourceName:
        return None


def _address_key(resource_name: str) -> str:
    return _visa_address(resource_name) or resource_name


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


def _ask_role(
    label: str, default: str, taken: set[str], allowed: set[str] | None = None
) -> str | None:
    """A role name for one instrument; *allowed* limits it to the station's existing roles
    (a further copy cannot add one)."""
    while True:
        role = click.prompt(f"  {label}: role name (skip to leave it out)", default=default)
        role = role.strip()
        if role.lower() == "skip":
            return None
        if role in taken:
            click.echo(f"  The role {role!r} is already used in this run.")
            continue
        if allowed is not None and role not in allowed:
            click.echo(
                f"  The station has no role {role!r}; a further copy cannot add one "
                f"(roles: {', '.join(sorted(allowed))}). Add it to the station definition."
            )
            continue
        return role


def _answer_for(
    resource_name: str,
    info: InstrumentInfo,
    roles: dict[str, StationInstrumentConfig],
    taken: set[str],
    new_definitions: dict[str, InstrumentDefinition],
    *,
    ask_belongs: bool,
    copy: bool,
) -> Answer | None:
    """Ask what a scan cannot know about one instrument; ``None`` when it is left out.

    *copy*: the roles are a further station copy's, which can only be matched, not added.
    """
    assert info.manufacturer and info.model
    label = f"{info.manufacturer} {info.model} ({resource_name})"
    if ask_belongs and not click.confirm(f"  Is {label} built into this fixture?", default=True):
        return None
    found = find_by_model(info.manufacturer, info.model)
    if found is None:
        # A file already named for this model (another spelling of the manufacturer) is
        # used, never overwritten.
        found = resolve_catalog_ref(_definition_id(info))
    definition_id = found.id if found else _definition_id(info)
    kind = found.type if found else None
    # A role already at this address keeps its name, and the address as it is written.
    address = _address_key(resource_name)
    role = next(
        (
            r
            for r, c in roles.items()
            if c.resource_name and _address_key(c.resource_name) == address and r not in taken
        ),
        None,
    )
    if role is not None:
        resource_name = roles[role].resource_name or resource_name
    if role is None and copy:
        # The same model at another address: the one free role of that definition.
        same_model = [
            r for r, c in roles.items() if c.definition == definition_id and r not in taken
        ]
        role = same_model[0] if len(same_model) == 1 else None
    if role is None:
        free = {r for r in roles if r not in taken}
        role = _ask_role(
            label,
            "skip" if copy else (kind or definition_id),
            taken,
            free if copy else None,
        )
        if role is None:
            return None
    new_definition = None
    if found is None:
        new_definition = new_definitions.get(definition_id)
        if new_definition is None:
            kind = click.prompt(f"  Type of {info.manufacturer} {info.model}", default="other")
            new_definition = InstrumentDefinition(
                id=definition_id, manufacturer=info.manufacturer, model=info.model, type=kind
            )
            new_definitions[definition_id] = new_definition
        else:
            kind = new_definition.type
            new_definition = None  # already planned for an earlier instrument of this model
    cal_due = _ask_cal_due(label) if info.serial_number else None
    assert kind is not None
    return Answer(role, resource_name, definition_id, info, new_definition, kind, cal_due)


def _plan_roles(
    plan: SetupPlan, answers: list[Answer], existing: dict[str, StationInstrumentConfig]
) -> None:
    """Roles added or changed in the station or fixture definition itself."""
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


def _plan_copy_facts(
    plan: SetupPlan,
    answers: list[Answer],
    effective: dict[str, StationInstrumentConfig],
    copy: StationAsset,
    copy_exists: bool,
    own_bench: bool,
) -> None:
    """A further copy's roles: each found address goes into its asset record, also one that is
    the same in the station file (Y323), and a serial number that differs. *own_bench*: the
    station file names this very computer, so only an address that differs is written."""
    asset_roles = dict(copy.instruments)
    changed = False
    name = f"assets/{copy.id}.yaml"
    if not copy_exists:
        plan.lines.append(
            f"write {name}: station {copy.station}, serial {copy.serial_number}, "
            f"hostname {copy.hostname}"
        )
    for a in answers:
        current = effective[a.role]
        facts: dict[str, str] = {}
        stated = asset_roles.get(a.role, AssetRole()).resource_name
        if (current.resource_name if own_bench else stated) != a.resource_name:
            facts["resource_name"] = a.resource_name
        if (
            current.serial_number
            and a.info.serial_number
            and current.serial_number != a.info.serial_number
        ):
            facts["serial_number"] = a.info.serial_number
        for key, value in facts.items():
            plan.lines.append(f"set {name} instruments.{a.role}.{key} {value}")
        if facts:
            asset_roles[a.role] = asset_roles.get(a.role, AssetRole()).model_copy(update=facts)
            changed = True
    if changed or not copy_exists:
        plan.station_asset = copy.model_copy(update={"instruments": asset_roles})


def plan_instrument_setup(
    answered: list[tuple[str, InstrumentInfo]],
    existing: dict[str, StationInstrumentConfig],
    *,
    ask_belongs: bool = False,
    copy: StationAsset | None = None,
    copy_exists: bool = True,
    own_bench: bool = False,
) -> SetupPlan:
    """Ask about each answering instrument and list what differs from *existing* roles.

    With *copy* (a further station copy's asset record, per Y62 and Y68) the roles of
    *existing* are the station as this copy runs it; every found address, and a serial
    number that differs, is written into the asset's per-role ``resource_name`` /
    ``serial_number``, never into the shared definition. *copy_exists* is ``False``
    when the asset file is yet to be written; *own_bench* is ``True`` when the station file
    names this very computer.
    """
    answers: list[Answer] = []
    taken: set[str] = set()
    new_definitions: dict[str, InstrumentDefinition] = {}
    for resource_name, info in answered:
        answer = _answer_for(
            resource_name,
            info,
            existing,
            taken,
            new_definitions,
            ask_belongs=ask_belongs,
            copy=copy is not None,
        )
        if answer is not None:
            taken.add(answer.role)
            answers.append(answer)

    plan = SetupPlan()
    if copy is not None:
        _plan_copy_facts(plan, answers, existing, copy, copy_exists, own_bench)
    else:
        _plan_roles(plan, answers, existing)

    plan.definitions = [a.new_definition for a in answers if a.new_definition is not None]
    plan.lines += [f"write instruments/{d.id}.yaml" for d in plan.definitions]
    for a in answers:
        if a.cal_due is None or not a.info.serial_number:
            continue
        found = find_instrument_asset(a.definition, a.info.serial_number)
        if found is not None:
            loaded, version = load_asset_for_setup(found.id)
            found = loaded if isinstance(loaded, InstrumentAsset) else found
            plan.versions[found.id] = version
        if found is not None and found.cal_due == a.cal_due:
            continue
        asset = (
            found.model_copy(update={"cal_due": a.cal_due})
            if found is not None
            else InstrumentAsset(
                id=asset_file_stem(a.definition, a.info.serial_number),
                instrument=a.definition,
                serial_number=a.info.serial_number,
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
