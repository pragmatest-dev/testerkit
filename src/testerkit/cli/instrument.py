"""Asset commands."""

from __future__ import annotations

import json
from datetime import date

import click

from testerkit.cli.root import main
from testerkit.config_errors import ConfigError
from testerkit.models.asset import InstrumentAsset, asset_definition, kind_of_asset
from testerkit.models.instrument import CalibrationInfo
from testerkit.store import get_asset, list_assets, save_asset


@main.group("asset")
def asset_group():
    """Asset commands (the physical copies of instruments, fixtures and stations)."""
    pass


def _or_exit(load):
    """Run a store read; a ``ConfigError`` prints and exits 1."""
    try:
        return load()
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc


def _asset_json(asset) -> dict:
    return {
        "id": asset.id,
        "kind": kind_of_asset(asset),
        **asset.model_dump(mode="json", exclude_none=True),
    }


@asset_group.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def asset_list(as_json: bool):
    """List all asset files."""
    assets = _or_exit(list_assets)
    if as_json:
        click.echo(json.dumps([_asset_json(a) for a in assets], indent=2, default=str))
        return
    if not assets:
        click.echo("No asset files found. Add one as assets/<name>.yaml.")
        return
    click.echo(f"Found {len(assets)} asset(s):\n")
    click.echo(f"{'ID':<30} {'Kind':<11} {'Definition':<25} {'Serial':<20}")
    click.echo("-" * 88)
    for asset in assets:
        click.echo(
            f"{asset.id:<30} {kind_of_asset(asset):<11} "
            f"{asset_definition(asset):<25} {asset.serial_number:<20}"
        )


@asset_group.command("show")
@click.argument("asset_ref")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def asset_show(asset_ref: str, as_json: bool):
    """Show an asset, by file name or by serial number.

    A serial that more than one asset has is an error listing them.
    """
    asset = _or_exit(lambda: get_asset(asset_ref))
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
    if isinstance(asset, InstrumentAsset):
        cal = CalibrationInfo(
            due_date=asset.cal_due,
            last_cal=asset.cal_last,
            certificate=asset.cal_certificate,
            lab=asset.cal_lab,
        )
        if cal:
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
        return
    hostname = getattr(asset, "hostname", None)
    if hostname:
        click.echo(f"Hostname: {hostname}")
    for role, entry in getattr(asset, "instruments", {}).items():
        click.echo(f"  {role}: resource_name={entry.resource_name or '-'}")


@asset_group.command("cal")
@click.argument("asset_ref")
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
    """Update calibration information for an instrument asset.

    Example:
        testerkit asset cal dmm_1 --due 2025-12-15 --cert CAL-2025-001
    """
    asset = _or_exit(lambda: get_asset(asset_ref))
    if asset is None:
        click.echo(f"Asset not found: {asset_ref}", err=True)
        raise SystemExit(1)
    if not isinstance(asset, InstrumentAsset):
        click.echo(f"{asset.id} is not an instrument asset; only those have calibration", err=True)
        raise SystemExit(1)
    if due_date:
        asset.cal_due = date.fromisoformat(due_date)
    if last_cal:
        asset.cal_last = date.fromisoformat(last_cal)
    if certificate:
        asset.cal_certificate = certificate
    if lab:
        asset.cal_lab = lab
    save_asset(asset)
    click.echo(f"Updated calibration for {asset.id}")
