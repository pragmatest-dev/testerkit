"""Fixture commands: ``testerkit fixture list`` and ``fixture show <name>`` (Y136)."""

from __future__ import annotations

import json

import click
from pydantic import ValidationError

from testerkit.api.config_lists import list_fixtures_response
from testerkit.cli._check import check_roles, select_fixture, select_station
from testerkit.cli._common import argument, load_or_exit, stop_if_changed, with_base_suffix
from testerkit.cli._setup import confirm_plan, known_protocols, plan_instrument_setup, scan
from testerkit.cli.metrics import _renamed
from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.instruments.discovery import FixtureDiscovery
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition
from testerkit.store import (
    authoring_dump,
    base_chain_comment,
    check_fixture_fit,
    definition_snapshot,
    fixture_parts_to_check,
    fixture_roles,
    get_fixture,
    get_part,
    overlay_fixture_asset,
    save_fixture,
    save_target,
    scan_fixtures,
)


@main.group()
def fixture():
    """Fixture definition commands."""
    pass


@fixture.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def fixture_list(as_json: bool):
    """List fixture definitions.

    A definition other fixtures build on with ``base:`` is shown as
    ``<id> (base of <a>, <b>)``. A file that does not load is listed with its problem;
    the command still exits 0.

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
        click.echo(with_base_suffix(definition, scan.items))
    for problem in scan.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@fixture.command("show")
@argument("name", help="Name of the file in fixtures/ without .yaml.")
def fixture_show(name: str):
    """Show a resolved fixture definition as YAML.

    It is merged with the definitions it builds on, which a comment line names.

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
    comment = base_chain_comment("fixture", definition.id)
    if comment:
        click.echo(comment)
    click.echo(authoring_dump(definition), nl=False)


@fixture.command("setup")
@argument("name", help="Name of the file in fixtures/ without .yaml.")
@click.option(
    "--protocol",
    "protocols",
    multiple=True,
    callback=known_protocols,
    help="Scan only this instrument discovery plugin (repeatable). Default: every one.",
)
@click.option("--yes", "assume_yes", is_flag=True, help="Write the changes without asking.")
def fixture_setup(name: str, protocols: tuple[str, ...], assume_yes: bool):
    """Scan for a fixture's own controller and built-in instruments and write the fixture file.

    Runs the fixture discovery plugins first (a controller, an ID chip or reader that
    identifies the fixture), then the instrument plugins; you say which answering
    instruments are built into this fixture. Shows what differs and writes only that.
    A fixture with no controller and no instruments is passive: nothing to discover.

    Example:
        testerkit fixture setup buck_3v3_bench
    """
    with definition_snapshot("fixtures", name) as version:
        definition = load_or_exit(lambda: get_fixture(name))
    if definition is None:
        click.echo(f"Fixture not found: {name}", err=True)
        raise SystemExit(1)
    if definition.base:
        click.echo(
            f"Fixture {name!r} builds on {definition.base!r}: edit its file by hand; "
            "setup writes whole fixtures only.",
            err=True,
        )
        raise SystemExit(1)

    click.echo("Scanning for fixture controllers...")
    controllers = scan((), FixtureDiscovery, numbered=True)
    update: dict[str, str] = {}
    lines: list[str] = []
    if controllers:
        picked = click.prompt(
            "Which one is this fixture's own controller? (number, blank for none)",
            default="",
            show_default=False,
        ).strip()
        if picked.isdigit() and 1 <= int(picked) <= len(controllers):
            resource_name, info = controllers[int(picked) - 1]
            # A controller needs its driver: a resource name alone is no active fixture.
            driver = click.prompt("Driver class (module.Class)").strip()
            update = {"resource_name": resource_name, "driver": driver}
            if info.manufacturer and not definition.manufacturer:
                update["manufacturer"] = info.manufacturer
            if info.model and not definition.model:
                update["model"] = info.model
            lines += [
                f"set {key} {value}"
                for key, value in update.items()
                if getattr(definition, key) != value
            ]

    click.echo("Scanning for instruments...")
    answered = scan(protocols)
    plan = plan_instrument_setup(answered, dict(definition.instruments), ask_belongs=True)
    plan.lines = lines + plan.lines
    if not confirm_plan(plan, assume_yes):
        return
    stop_if_changed("fixtures", name, version, f"testerkit fixture setup {name}")
    changes: dict = dict(update)
    if plan.roles is not None:
        changes["instruments"] = plan.roles
    last = None
    if changes:
        try:
            # Validated, so a fixture with `sites:` cannot be written with roles (Y70).
            updated = FixtureDefinition.model_validate(
                {"id": definition.id} | definition.model_dump(exclude_none=True) | changes
            )
        except ValidationError as exc:
            click.echo(f"Not written: the changes make fixture {name!r} invalid: {exc}", err=True)
            raise SystemExit(1) from exc
        target = load_or_exit(lambda: save_target("fixtures", name))
        last = (target, lambda: save_fixture(updated, version=version))
    plan.write_files(f"testerkit fixture setup {name}", last)
    click.echo("Written. Check them with: testerkit validate")


@fixture.command("check")
@argument("name", help="Name of the file in fixtures/ without .yaml.")
@click.option(
    "--station-definition", "station_id", default=None, help="Station whose roles to check against."
)
@_renamed("--station", "--station-definition")
@click.option(
    "--part-definition", "part_id", default=None, help="Part whose pins to check against."
)
@_renamed("--part", "--part-definition")
@click.option(
    "--fixture-serial-number", default=None, help="Check the fixture copy with this serial."
)
@_renamed("--fixture-serial", "--fixture-serial-number")
def fixture_check(
    name: str, station_id: str | None, part_id: str | None, fixture_serial_number: str | None
):
    """Check a fixture: its wiring fits the part and station, and its hardware is as filed.

    The wiring check reads the files only: every connection's pin must be on the part and
    every instrument role on the station or the fixture. An active fixture (one with a
    driver or instruments) is also connected as a run connects it, and each role is
    reported like `station check`. Exits 1 on any problem.

    Example:
        testerkit fixture check buck_3v3_bench \
            --station-definition bench_01 --part-definition buck_3v3
    """
    failed = False
    try:
        definition, copy = select_fixture(name, fixture_serial_number)
        if copy.asset is not None:
            definition = overlay_fixture_asset(definition, copy.asset)
        selected = get_part(part_id) if part_id else None
        if part_id and selected is None:
            raise ConfigError(
                field="--part-definition",
                problem=f"no part definition {part_id!r}",
                fix="check `part list`",
            )
        try:
            station = select_station(station_id, None)[0]
        except ConfigError:
            if station_id:
                raise
            station = None
        check_fixture_fit(definition, fixture_parts_to_check(definition, selected), station)
        click.echo(f"fixture: {definition.id}")
        click.echo("  wiring: fits" + (f" station {station.id}" if station else ""))
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc

    if not definition.is_active:
        click.echo("  passive fixture: no hardware to check")
        return
    own = StationDefinition(
        id=definition.id, instruments=fixture_roles(definition, serial=copy.serial_number)
    )
    for result in load_or_exit(
        lambda: check_roles(own, declared_models={definition.id: definition.model})
    ):
        click.echo(f"  {result.role}: {result.text}")
        failed = failed or not result.ok
    raise SystemExit(1 if failed else 0)
