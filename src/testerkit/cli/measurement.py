"""Find a measurement by name, then summarize it or read its raw readings (the CLI peer of
``testerkit_measurement_find`` / ``_view`` / ``_rows``)."""

from __future__ import annotations

import json
from typing import Any, NoReturn

import click
from pydantic import ValidationError

from testerkit.analysis.measurement_surface import (
    MeasurementRefusal,
    MeasurementRowsRequest,
    MeasurementViewRequest,
    measurement_rows,
    measurement_view,
)
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.cli._common import _get_data_dir
from testerkit.cli.root import main
from testerkit.data.measurement_summary import ROWS_PAGE_SIZE_DEFAULT


def _data_dir_option(func):
    return click.option("--data-dir", default=None, help="Results directory")(func)


def _lookup_options(func):
    for option in reversed(
        (
            click.argument("measurement_name"),
            click.option("--step-path", default=None, help="Step path (exact)"),
            click.option("--characteristic", default=None, help="Characteristic (exact)"),
            click.option("--uut-pin", default=None, help="UUT pin (exact)"),
            click.option("--uut-part-number", default=None, help="Part number"),
            click.option("--station-hostname", default=None, help="Station hostname"),
            click.option("--since", required=True, help="First station day, YYYY-MM-DD"),
            click.option("--until", default=None, help="Last station day, YYYY-MM-DD"),
            click.option(
                "--where",
                "where",
                multiple=True,
                help="Input value, NAME=VALUE (repeat a name for OR), e.g. --where vin=5",
            ),
            _data_dir_option,
        )
    ):
        func = option(func)
    return func


def _where(pairs: tuple[str, ...]) -> dict[str, Any] | None:
    """``--where vin=5 --where vin=12`` as ``{"vin": [5, 12]}`` (a value is JSON when it parses:
    ``5``, ``true``; a string such as ``5 V`` stays text)."""
    chosen: dict[str, list[Any]] = {}
    for pair in pairs:
        name, sep, raw = pair.partition("=")
        if not sep or not name:
            raise click.BadParameter(f"{pair!r} is not NAME=VALUE", param_hint="--where")
        try:
            value = json.loads(raw)
        except ValueError:
            value = raw
        chosen.setdefault(name, []).append(
            value if isinstance(value, bool | int | float | str) else raw
        )
    return {n: v[0] if len(v) == 1 else v for n, v in chosen.items()} or None


def _given(**arguments: Any) -> dict[str, Any]:
    return {name: value for name, value in arguments.items() if value not in (None, ())}


def _refused(refusal: MeasurementRefusal) -> NoReturn:
    click.echo(str(refusal), err=True)
    raise SystemExit(1)


def _invalid(exc: ValidationError) -> NoReturn:
    for error in exc.errors():
        click.echo(f"{'.'.join(map(str, error['loc']))}: {error['msg']}", err=True)
    raise SystemExit(1)


@main.group("measurement")
def measurement_group():
    """Find a measurement by name, summarize it, read its raw readings."""


@measurement_group.command("find")
@click.option("--name-contains", default=None, help="Text in the step path or name (any case)")
@click.option("--measurement-name", default=None, help="Measurement name (exact)")
@click.option("--step-path", default=None, help="Step path (exact)")
@click.option("--uut-part-number", default=None, help="Part number (exact)")
@click.option("--station-hostname", default=None, help="Station hostname (exact)")
@_data_dir_option
@click.option("--json", "as_json", is_flag=True, help="Output as JSON")
def measurement_find(
    name_contains, measurement_name, step_path, uut_part_number, station_hostname, data_dir, as_json
):
    """List the measurements seen on each part and station (filters combine with AND)."""
    with MeasurementsQuery(_data_dir=_get_data_dir(data_dir)) as store:
        rows = store.measurement_identities(
            part=uut_part_number,
            station=station_hostname,
            measurement_name=measurement_name,
            step_path=step_path,
            name_contains=name_contains,
        )
    if as_json:
        click.echo(json.dumps({"data": [r.model_dump(mode="json") for r in rows]}, indent=2))
        return
    if not rows:
        click.echo("No measurements match.")
        return
    for r in rows:
        extra = " ".join(
            f"{label}={value}"
            for label, value in (("characteristic", r.characteristic), ("pin", r.uut_pin))
            if value
        )
        click.echo(
            f"{r.measurement_name}  step={r.step_path}  part={r.uut_part_number}  "
            f"station={r.station_hostname}" + (f"  {extra}" if extra else "")
        )


@measurement_group.command("view")
@_lookup_options
@click.option("--test-phase", "test_phase", multiple=True, help="Test phase (repeatable)")
@click.option("--sequence-id", default=None)
@click.option("--include-retried", is_flag=True)
@click.option("--by", type=click.Choice(["condition", "day"]), default="condition")
@click.option("--offset", default=0, help="Skip this many conditions (or day rows)")
def measurement_view_cmd(**options):
    """Summarize one measurement: totals, then the worst conditions (JSON)."""
    options["where"] = _where(options["where"])
    options["test_phase"] = list(options["test_phase"]) or None
    data_dir = options.pop("data_dir")
    try:
        request = MeasurementViewRequest.model_validate(_given(**options))
    except ValidationError as exc:
        _invalid(exc)
    with MeasurementsQuery(_data_dir=_get_data_dir(data_dir)) as store:
        try:
            result = measurement_view(store, request)
        except MeasurementRefusal as refusal:
            _refused(refusal)
    click.echo(result.model_dump_json(exclude_none=True, indent=2))


@measurement_group.command("rows")
@_lookup_options
@click.option("--day", default=None, help="One station day of the window")
@click.option("--test-phase", "test_phase", multiple=True, help="Test phase (repeatable)")
@click.option("--sequence-id", default=None)
@click.option("--include-retried", is_flag=True)
@click.option("--input-set-code", default=None, help="One input set's code")
@click.option("--outcome", default=None)
@click.option("--offset", default=0, help="Skip this many rows")
@click.option("--limit", default=ROWS_PAGE_SIZE_DEFAULT, help="Rows in the page")
def measurement_rows_cmd(**options):
    """Read the raw readings behind a measurement's input sets, one page (JSON)."""
    options["where"] = _where(options["where"])
    options["test_phase"] = list(options["test_phase"]) or None
    data_dir = options.pop("data_dir")
    try:
        request = MeasurementRowsRequest.model_validate(_given(**options))
    except ValidationError as exc:
        _invalid(exc)
    with MeasurementsQuery(_data_dir=_get_data_dir(data_dir)) as store:
        try:
            result = measurement_rows(store, request)
        except MeasurementRefusal as refusal:
            _refused(refusal)
    click.echo(
        json.dumps(
            result.model_dump(mode="json", exclude={"data": {"__all__": {"file_path"}}}), indent=2
        )
    )
