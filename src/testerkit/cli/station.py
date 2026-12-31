"""Station management commands."""

from __future__ import annotations

import socket

import click

from testerkit.cli._check import check_roles, select_station
from testerkit.cli._common import argument, load_or_exit, stop_if_changed, with_base_suffix
from testerkit.cli._setup import (
    confirm_plan,
    known_protocols,
    load_asset_for_setup,
    plan_instrument_setup,
    scan,
)
from testerkit.cli.metrics import _renamed
from testerkit.cli.root import main
from testerkit.execution.role_clashes import station_save_warnings
from testerkit.instruments.visa_library import visa_library_problem
from testerkit.models.asset import StationAsset
from testerkit.models.station import StationDefinition
from testerkit.store import (
    NEW_FILE,
    asset_file_stem,
    authoring_dump,
    base_chain_comment,
    definition_file,
    definition_snapshot,
    get_station,
    list_assets,
    list_stations,
    overlay_station_asset,
    same_hostname,
    same_serial,
    save_station,
    save_target,
    scan_stations,
    station_address_error,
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
    scanned = load_or_exit(scan_stations)
    stations = scanned.items
    if not stations and not scanned.problems:
        click.echo("No station definitions found. Add one as stations/<name>.yaml.")
        return
    for definition in stations:
        click.echo(with_base_suffix(definition, stations))
    for problem in scanned.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


@station.command("show")
@argument("name", help="Name of the file in stations/ without .yaml.")
def station_show(name: str):
    """Show a resolved station definition as YAML.

    It is merged with the definitions it builds on, which a comment line names.

    Example:
        testerkit station show bench_01
    """
    definition = load_or_exit(lambda: get_station(name))
    if definition is None:
        click.echo(f"Station not found: {name}", err=True)
        raise SystemExit(1)
    click.echo(f"station: {definition.id}")
    comment = base_chain_comment("station", definition.id)
    if comment:
        click.echo(comment)
    click.echo(authoring_dump(definition), nl=False)


@station.command("setup")
@click.option(
    "--protocol",
    "protocols",
    multiple=True,
    callback=known_protocols,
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
    answered = scan(protocols)
    if not answered:
        no_library = (not protocols or "visa" in protocols) and visa_library_problem()
        hint = "" if no_library else " Check the connections, then run it again."
        click.echo(f"No instrument answered the scan.{hint}")
        return

    known = [definition.id for definition in load_or_exit(list_stations)]
    default = known[0] if len(known) == 1 else "bench_01"
    listed = f" (existing: {', '.join(known)})" if known else ""
    station_id = click.prompt(f"Station id{listed}", default=default).strip()
    load_or_exit(lambda: definition_file("stations", station_id))  # refuses an unusable id
    with definition_snapshot("stations", station_id) as version:
        existing = load_or_exit(lambda: get_station(station_id))
    host = socket.gethostname()

    copies = [
        asset
        for asset in load_or_exit(list_assets)
        if isinstance(asset, StationAsset) and asset.station == station_id
    ]
    mine = next((a for a in copies if a.hostname and same_hostname(a.hostname, host)), None)
    mine_version = None
    if mine is not None:
        loaded, mine_version = load_asset_for_setup(mine.id)
        mine = loaded if isinstance(loaded, StationAsset) else mine
    # A station whose file names another machine, or that already has copy records, is a
    # design this machine is a further copy of: its facts go in an asset record (Y62, Y63).
    further = existing is not None and (
        mine is not None
        or bool(copies)
        or (existing.hostname is not None and not same_hostname(existing.hostname, host))
    )
    if existing is not None and further:
        copy_exists = mine is not None
        if mine is None:
            mine = _new_copy(station_id, host, copies)
        effective = overlay_station_asset(existing, mine)
        plan = plan_instrument_setup(
            answered,
            dict(effective.instruments),
            copy=mine,
            copy_exists=copy_exists,
            own_bench=bool(existing.hostname and same_hostname(existing.hostname, host)),
        )
    else:
        plan = plan_instrument_setup(answered, dict(existing.instruments) if existing else {})
        if existing is None or existing.hostname is None:
            plan.hostname = host
            plan.lines.append(f"set hostname {host}")
    if mine is not None and mine_version is not None:
        plan.versions[mine.id] = mine_version
    if not confirm_plan(plan, assume_yes):
        if not plan.lines and mine is not None:
            _say_missing_addresses(mine)
        return
    stop_if_changed("stations", station_id, version, "testerkit station setup")
    last = None
    if plan.roles is not None or plan.hostname is not None:
        station_definition = existing or StationDefinition(id=station_id)
        update: dict = {
            "instruments": plan.roles if plan.roles is not None else station_definition.instruments
        }
        if plan.hostname is not None:
            update["hostname"] = plan.hostname
        changed = station_definition.model_copy(update=update)
        target = load_or_exit(lambda: save_target("stations", station_id))
        last = (target, lambda: save_station(changed, version=version or NEW_FILE))
    plan.write_files("testerkit station setup", last)
    click.echo("Written. Check them with: testerkit validate")
    for warning in station_save_warnings(station_id):
        click.echo(f"Warning: {warning}", err=True)
    if mine is not None:
        _say_missing_addresses(plan.station_asset or mine)


def _say_missing_addresses(asset: StationAsset) -> None:
    """Warn about the roles the scan did not find: a run stops until they have an address."""
    if error := station_address_error(asset):
        click.echo(f"Warning: {error}", err=True)


def _new_copy(station_id: str, host: str, copies: list[StationAsset]) -> StationAsset:
    """The asset record for this machine as a further copy of *station_id*; asks its serial."""
    serial = click.prompt(
        "Serial number of this station copy (free text: a barcode, an asset tag, the PC name)",
        default=host,
    ).strip()
    if any(same_serial(copy.serial_number, serial) for copy in copies):
        click.echo(
            f"Serial {serial!r} is already a copy of station {station_id!r}; "
            "give this machine its own.",
            err=True,
        )
        raise SystemExit(1)
    return StationAsset(
        id=asset_file_stem(station_id, serial),
        station=station_id,
        serial_number=serial,
        hostname=host,
    )


@station.command("check")
@argument(
    "name",
    required=False,
    help=(
        "Name of the file in stations/ without .yaml; left out, the station that a run would use."
    ),
)
@click.option(
    "--station-definition",
    default=None,
    help="The station to check, as pytest's --station-definition.",
)
@_renamed("--station", "--station-definition")
@click.option(
    "--station-serial-number", default=None, help="Check the station copy with this serial."
)
@_renamed("--station-serial", "--station-serial-number")
def station_check(
    name: str | None, station_definition: str | None, station_serial_number: str | None
):
    """Connect every role as a run does, without tests, and report each one.

    Checks that each instrument answers, that what it reports matches the definition and
    the role's serial_number, and its calibration date (taken from the instrument's asset
    record when one matches). Exits 1 when any role fails. The station is chosen exactly as
    a run chooses it: `--station-serial-number`, then NAME (or
    `--station-definition`), then a station copy naming this machine, a station file's
    `hostname:`, `default_station`, then the only station. The first line says which station
    and why.

    Example:
        testerkit station check bench_01
    """
    if name and station_definition and name != station_definition:
        raise click.UsageError(
            f"two stations named: {name!r} and --station-definition {station_definition!r}"
        )
    chosen, choice = load_or_exit(
        lambda: select_station(name or station_definition, station_serial_number)
    )
    serial = choice.copy.serial_number
    copy = f", copy {serial}" if serial else ""
    click.echo(f"station: {chosen.id}{copy} ({choice.reason})")
    if choice.copy.asset is not None and (
        error := station_address_error(choice.copy.asset, station_file=choice.path)
    ):
        click.echo(str(error), err=True)
        raise SystemExit(1)
    failed = False
    for result in load_or_exit(lambda: check_roles(chosen)):
        click.echo(f"  {result.role}: {result.text}")
        failed = failed or not result.ok
    if not chosen.instruments:
        click.echo("  no roles")
    raise SystemExit(1 if failed else 0)
