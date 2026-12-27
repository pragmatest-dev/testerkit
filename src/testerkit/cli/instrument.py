"""Asset commands."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import click

from testerkit.api.config_lists import asset_row, list_assets_response
from testerkit.cli._common import argument, load_or_exit
from testerkit.cli.root import main
from testerkit.execution._git import is_git_tracked
from testerkit.models.asset import FixtureAsset, InstrumentAsset, asset_definition, kind_of_asset
from testerkit.models.instrument import CalibrationInfo
from testerkit.store import get_asset, save_asset, scan_assets


@main.group("asset")
def asset_group():
    """Asset commands (the physical copies of instruments, fixtures and stations)."""
    pass


def _asset_json(asset) -> dict:
    return asset_row(asset).model_dump(mode="json", exclude_none=True)


@asset_group.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def asset_list(as_json: bool):
    """List all asset files.

    A file that does not load is listed with its problem; the command still exits 0.
    """
    scanned = load_or_exit(scan_assets)
    assets = scanned.items
    if as_json:
        click.echo(json.dumps(list_assets_response().model_dump(mode="json"), indent=2))
        return
    if not assets and not scanned.problems:
        click.echo("No asset files found. Add one as assets/<name>.yaml.")
        return
    if assets:
        click.echo(f"Found {len(assets)} asset(s):\n")
        click.echo(f"{'ID':<30} {'Kind':<11} {'Definition':<25} {'Serial':<20}")
        click.echo("-" * 88)
    for asset in assets:
        click.echo(
            f"{asset.id:<30} {kind_of_asset(asset):<11} "
            f"{asset_definition(asset):<25} {asset.serial_number:<20}"
        )
    for problem in scanned.problems:
        where = f"{problem.file}: {problem.field}" if problem.field else problem.file
        click.echo(f"{problem.id}  (problem: {where}: {problem.problem})")


def _echo_calibration(asset: InstrumentAsset | FixtureAsset) -> None:
    cal = CalibrationInfo(
        due_date=asset.cal_due,
        last_cal=asset.cal_last,
        certificate=asset.cal_certificate,
        lab=asset.cal_lab,
    )
    if not cal:
        return
    click.echo("\nCalibration:")
    if cal.due_date:
        days = cal.days_until_due()
        status = ""
        if days is not None:
            if days < 0:
                status = click.style(f" (EXPIRED, {-days} days overdue)", fg="red")
            elif days < 30:
                status = click.style(f" (due soon, {days} days)", fg="yellow")
            else:
                status = f" ({days} days remaining)"
        click.echo(f"  Due date: {cal.due_date}{status}")
    if cal.last_cal:
        click.echo(f"  Last cal: {cal.last_cal}")
    if cal.certificate:
        click.echo(f"  Certificate: {cal.certificate}")
    if cal.lab:
        click.echo(f"  Lab: {cal.lab}")


@asset_group.command("show")
@argument("asset_ref", help="File name of the asset without .yaml, or its serial number.")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def asset_show(asset_ref: str, as_json: bool):
    """Show an asset, by file name or by serial number.

    A serial that more than one asset has is an error listing them.
    """
    asset = load_or_exit(lambda: get_asset(asset_ref))
    if asset is None:
        click.echo(f"Asset not found: {asset_ref}", err=True)
        raise SystemExit(1)
    if as_json:
        click.echo(json.dumps(_asset_json(asset), indent=2, default=str))
        return
    click.echo(f"Asset: {asset.id}")
    click.echo("-" * 40)
    click.echo(f"{kind_of_asset(asset).capitalize()}: {asset_definition(asset)}")
    click.echo(f"Serial: {asset.serial_number}")
    if asset.location:
        click.echo(f"Location: {asset.location}")
    hostname = getattr(asset, "hostname", None)
    if hostname:
        click.echo(f"Hostname: {hostname}")
    for key in ("uut_resource_name", "resource_name"):
        value = getattr(asset, key, None)
        if value:
            click.echo(f"{key}: {value}")
    for site, facts in getattr(asset, "sites", {}).items():
        click.echo(f"  site {site}: uut_resource_name={facts.uut_resource_name or '-'}")
    for role, entry in getattr(asset, "instruments", {}).items():
        click.echo(
            f"  {role}: resource_name={entry.resource_name or '-'}, "
            f"serial_number={entry.serial_number or '-'}"
        )
    if isinstance(asset, InstrumentAsset | FixtureAsset):
        _echo_calibration(asset)


@asset_group.command("cal")
@argument("asset_ref", help="File name of the asset without .yaml, or its serial number.")
@click.option("--due", "due_date", help="Calibration due date (YYYY-MM-DD)")
@click.option("--last", "last_cal", help="Last calibration date (YYYY-MM-DD)")
@click.option("--cert", "certificate", help="Certificate number")
@click.option("--lab", help="Calibration lab name")
def asset_cal(
    asset_ref: str,
    due_date: str | None,
    last_cal: str | None,
    certificate: str | None,
    lab: str | None,
):
    """Update calibration information for an instrument or fixture asset.

    Example:
        testerkit asset cal dmm_1 --due 2025-12-15 --cert CAL-2025-001
    """
    asset = load_or_exit(lambda: get_asset(asset_ref))
    if asset is None:
        click.echo(f"Asset not found: {asset_ref}", err=True)
        raise SystemExit(1)
    if not isinstance(asset, InstrumentAsset | FixtureAsset):
        click.echo(
            f"{asset.id} is a station asset; only instrument and fixture assets have calibration",
            err=True,
        )
        raise SystemExit(1)
    if due_date:
        asset.cal_due = date.fromisoformat(due_date)
    if last_cal:
        asset.cal_last = date.fromisoformat(last_cal)
    if certificate:
        asset.cal_certificate = certificate
    if lab:
        asset.cal_lab = lab
    saved = save_asset(asset).path
    click.echo(f"Updated calibration for {asset.id}")
    if is_git_tracked(saved):
        here = Path.cwd().resolve()
        file = saved.resolve()
        named = file.relative_to(here).as_posix() if file.is_relative_to(here) else str(file)
        click.echo(
            f"Changed {named}. Commit it: a phase that asks for committed files refuses a run "
            "until you do."
        )
