"""A command for every read tool, built from the tool's own function (Y261).

Names, options, types, defaults and help come from the functions the MCP server registers
(:mod:`testerkit.mcp.reads`), so the two cannot differ.
"""

from __future__ import annotations

import inspect
import json
import types
from collections.abc import Callable
from typing import Annotated, Any, Literal, Union, get_args, get_origin

import click
from pydantic import TypeAdapter, ValidationError
from pydantic_core import to_jsonable_python

from testerkit.cli._common import Argument, help_of, plain_text
from testerkit.cli._time import (
    format_ts,
    resolve_since_until,
    resolve_until,
    utc_from_variable,
    utc_or_variable,
)
from testerkit.cli.metrics import _renamed
from testerkit.cli.root import main
from testerkit.data._json_numbers import spell_non_finite
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.measurement_text import number_text
from testerkit.data.page_cursor import CursorError
from testerkit.data.run_ids import AmbiguousRunIdError, short_run_id
from testerkit.data.step_names import with_files
from testerkit.mcp.reads import READ_TOOLS
from testerkit.models.config_problem import is_problem

# A required one of these is the command's argument; every other parameter is an option.
_ARGUMENTS = frozenset({"run_id", "channel_id", "type", "id"})

# The options that are instants. The others named ``since``/``until`` are station calendar
# days and pass through as given.
_INSTANTS = {("events", "since"): resolve_since_until, ("events", "until"): resolve_until}

# The reads whose answer has a ``total``, which only ``--json`` prints.
_COUNTED = ("events", "sessions", "files")

_INSTANT_FORMS = (
    "Accepts a relative duration (e.g. '7d', '4h', '30m') or an ISO date/datetime.  Bare values "
    "are local time unless --utc is set."
)
_INSTANT_HELP = {
    "since": f"Only events after this time.  {_INSTANT_FORMS}",
    "until": f"Only events up to this time; a date alone includes that day.  {_INSTANT_FORMS}",
}

# A long list is cut here in the plain output, with a line saying how many are left.
_ROWS = 40

_CELL_COLUMNS = (
    "input_set_code",
    "uut_part_number",
    "station_hostname",
    "test_phase",
    "measurement_outcome",
    "attempt",
    "n",
    "mean",
    "vmin",
    "vmax",
    "limit_low",
    "limit_high",
    "measurement_unit",
)

# Commands whose answer is one list: its key and the columns of the plain table.
_TABLES: dict[str, tuple[str, tuple[str, ...]]] = {
    "events": (
        "events",
        (
            "occurred_at",
            "event_type",
            "session_id",
            "run_id",
            "instrument_role",
            "channel_id",
            "outcome",
        ),
    ),
    "sessions": (
        "sessions",
        ("occurred_at", "session_id", "session_type", "station_definition", "client"),
    ),
    "channels": ("data", ("received_at", "sampled_at", "value", "session_id")),
    "files": ("files", ("created_at", "name", "run_id", "size_bytes", "uri")),
    "steps": (
        "steps",
        ("step_index", "step_name", "outcome", "duration_seconds", "measurement_count", "message"),
    ),
    "input-sets": ("data", ("input_set_code", "input_set")),
    "input-set-cells": ("data", _CELL_COLUMNS),
    "input-set-days": ("data", ("day", *_CELL_COLUMNS)),
    "input-set-values": (
        "data",
        (
            "run_id",
            "run_started_at",
            "uut_serial_number",
            "station_definition",
            "measurement_value",
            "measurement_unit",
            "measurement_outcome",
            "attempt",
            "inputs",
            "outputs",
        ),
    ),
    "measurement-identities": (
        "data",
        (
            "step_path",
            "measurement_name",
            "characteristic",
            "uut_pin",
            "uut_part_number",
            "station_hostname",
        ),
    ),
}


def _with_values(help_text: str, annotation: Any) -> str:
    """*help_text* and the fixed set of values the schema lists, unless it names them all."""
    schema = TypeAdapter(annotation).json_schema()
    for part in schema.get("anyOf", [schema]):
        values = part.get("enum", [])
        # A ``Literal`` becomes a ``click.Choice``, which shows its values itself.
        if values and get_origin(_value_type(annotation)) is not Literal:
            if not all(value in help_text for value in values):
                return f"{help_text.removesuffix('.')}; one of {', '.join(values)}."
    return help_text


def _help_text(description: str) -> str:
    """*description* with its lists and examples kept line for line in ``--help``."""
    blocks = []
    for block in description.split("\n\n"):
        laid_out = any(line.startswith((" ", "-", "`")) for line in block.splitlines())
        blocks.append(f"\b\n{block}" if laid_out else block)
    return "\n\n".join(blocks)


def _value_type(annotation: Any) -> Any:
    """*annotation* without its description, its ``None`` and its validator."""
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if get_origin(annotation) in (Union, types.UnionType):
        kinds = [kind for kind in get_args(annotation) if kind is not type(None)]
        # ``str | list[str]``: the list form takes one value too.
        annotation = next((k for k in kinds if get_origin(k) is list), kinds[0])
        if Literal[""] in kinds:  # a number, or "" to ask for none: read as text
            annotation = str
    if get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    return annotation


def _is_json(kind: Any) -> bool:
    """A structured value that does not fit an option: given as a JSON string."""
    if get_origin(kind) is list:
        return get_origin(get_args(kind)[0]) is dict
    return get_origin(kind) is dict


def _parameter(
    command: str, parameter: inspect.Parameter, help_text: str
) -> tuple[click.Parameter, Callable[[Any], Any]]:
    """The click parameter for one tool parameter, and how its value is read."""
    name, annotation = parameter.name, parameter.annotation
    kind = _value_type(annotation)
    flag = "--" + name.replace("_", "-")
    required = parameter.default is inspect.Parameter.empty
    default = None if required else parameter.default
    adapter: TypeAdapter[Any] = TypeAdapter(annotation)

    def read(value: Any) -> Any:
        if value is None or value == ():
            return default
        try:
            if _is_json(kind):
                value = json.loads(value)
            elif isinstance(value, tuple):
                value = list(value)
            return adapter.validate_python(value)
        except json.JSONDecodeError as exc:
            raise click.BadParameter(f"not JSON: {exc}", param_hint=flag) from None
        except ValidationError as exc:
            raise click.BadParameter(exc.errors()[0]["msg"], param_hint=flag) from None

    if required and name in _ARGUMENTS:
        return Argument([name], help=help_text), read
    options: dict[str, Any] = {"help": help_text, "required": required}
    if kind is bool:
        options.update(is_flag=True, default=default)
    elif _is_json(kind):
        options.update(metavar="JSON")
    elif get_origin(kind) is list:
        options.update(multiple=True, help=f"{help_text}  Repeat for more than one.")
    elif get_origin(kind) is Literal:
        options.update(type=click.Choice(list(get_args(kind))), default=default)
    elif kind in (int, float):
        options.update(type=kind, default=default, show_default=default is not None)
    else:
        options.update(default=default, show_default=default is not None)
    return click.Option([flag, name], **options), read


def _command(tool: str, function: Callable[..., Any]) -> click.Command:
    name = tool.removeprefix("testerkit_").replace("_", "-")
    description = plain_text(inspect.getdoc(function) or "").partition("\nReturns:\n")[0].strip()
    signature = inspect.signature(function, eval_str=True)
    # ``match`` and ``open`` take a project root, where its definitions are; the other tools take
    # a project only to find its data folder, which the command line names with ``--data-dir``.
    reads_data = "project" in signature.parameters and name not in ("match", "open")

    params: list[click.Parameter] = []
    readers: dict[str, Callable[[Any], Any]] = {}
    for parameter in signature.parameters.values():
        if parameter.name == "project" and reads_data:
            params.append(click.Option(["--data-dir", "data_dir"], help="Results directory"))
            continue
        help_text = _with_values(help_of(parameter.annotation), parameter.annotation)
        instant = (name, parameter.name) in _INSTANTS
        param, readers[parameter.name] = _parameter(
            name, parameter, _INSTANT_HELP[parameter.name] if instant else help_text
        )
        params.append(param)
    if any(command == name for command, _ in _INSTANTS):
        params.append(
            click.Option(
                ["--utc", "utc_mode"],
                is_flag=True,
                callback=utc_or_variable,
                help="Display timestamps in UTC and read bare --since and --until values as UTC.",
            )
        )
    params.append(click.Option(["--json", "as_json"], is_flag=True, help="Output as JSON"))

    def run(**given: Any) -> None:
        as_json = given.pop("as_json")
        utc = given.pop("utc_mode", None)
        if utc is None:  # a command without --utc
            utc = utc_from_variable()
        asked: dict[str, str | None] = {}
        for (command, parameter_name), resolve in _INSTANTS.items():
            if command == name:
                asked[parameter_name] = given[parameter_name]
            if command == name and given[parameter_name]:
                try:
                    given[parameter_name] = resolve(given[parameter_name], utc=utc)
                except ValueError as exc:
                    raise click.BadParameter(str(exc)) from None
        data_dir = given.pop("data_dir", None)
        arguments = {key: readers[key](value) for key, value in given.items()}
        extra: dict[str, Any] = {"asked": asked} if asked else {}
        if name in _COUNTED:
            extra["with_total"] = as_json
        try:
            result = _read(name, function, arguments, reads_data, data_dir, extra)
        except CursorError as exc:
            raise click.BadParameter(str(exc), param_hint="--cursor") from None
        except AmbiguousRunIdError as exc:
            raise click.ClickException(str(exc)) from None
        _answer(name, result, as_json=as_json, utc=utc)

    command = click.Command(name, params=params, callback=run, help=_help_text(description))
    if name == "input-set-values":
        command = _renamed("--outcome", "--measurement-outcome")(command)
    if name == "events":
        command = _renamed("--role", "--instrument-role")(command)
    if "site_index" in signature.parameters:
        note = ", the number of the site (the first is 0)"
        command = _renamed("--site", "--site-index", note)(command)
    return command


def _read(
    name: str,
    function: Callable[..., Any],
    arguments: dict[str, Any],
    reads_data: bool,
    data_dir: str | None,
    extra: dict[str, Any],
) -> dict[str, Any]:
    """What the MCP tool returns: its own function, or for a data folder the same ``*_tool``."""
    from testerkit.data._flight_errors import FlightPermanentError

    try:
        if not reads_data:
            return function(**arguments)
        from testerkit.mcp import tools

        folder = resolve_data_dir(data_dir)
        read = getattr(tools, f"{function.__name__}_tool")
        return read(**arguments, **extra, data_dir=folder)
    except FlightPermanentError as exc:
        raise click.ClickException(str(exc)) from None


def _answer(name: str, result: dict[str, Any], *, as_json: bool, utc: bool) -> None:
    """Print the answer; a problem object goes to stderr and exits 1."""
    if is_problem(result):
        click.echo(result["detail"], err=True)
        for error in result.get("errors") or []:
            where = error.get("parameter") or error.get("pointer")
            click.echo(f"  {where}: {error['detail']}", err=True)
        raise SystemExit(1)
    value = to_jsonable_python(spell_non_finite(result), fallback=str)
    if as_json:
        click.echo(json.dumps(value, indent=2))
    elif name == "history":
        _echo_history(value)
    elif name == "open":
        click.echo(value["url"])
    else:
        _echo(name, value, utc=utc)


def _cell(value: Any, key: str, *, utc: bool) -> str:
    if value is None:
        return ""
    if key.endswith("_at"):
        return format_ts(value, utc=utc)
    if key == "run_id":
        return short_run_id(value)
    if key == "input_set":
        # Imported here: the analysis modules are heavy.
        from testerkit.analysis.history import input_set_conditions

        return input_set_conditions(value)
    if isinstance(value, float):
        return number_text(value)
    text = value if isinstance(value, str) else json.dumps(value)
    return text.replace("\n", " ")


def _left_over(count: int, what: str) -> None:
    if count > 0:
        click.echo(f"... {count} more {what} (--json has all of them)")


def _echo_table(rows: list[dict[str, Any]], columns: tuple[str, ...], *, utc: bool) -> None:
    """*rows* as a fixed-width table of those of *columns* that any row has a value in."""
    shown = rows[:_ROWS]
    held = [c for c in columns if any(row.get(c) not in (None, "", {}, []) for row in shown)]
    cells = [[_cell(row.get(c), c, utc=utc) for c in held] for row in shown]
    widths = [max(len(c), *(len(line[i]) for line in cells)) for i, c in enumerate(held)]
    for line in [held, ["-" * w for w in widths], *cells]:
        click.echo("  ".join(text.ljust(w) for text, w in zip(line, widths)).rstrip())
    _left_over(len(rows) - len(shown), "rows")


def _echo_fields(value: Any, indent: str = "") -> None:
    """An answer that is not one table, a line per field."""
    items = value.items() if isinstance(value, dict) else enumerate(value, 1)
    for key, item in list(items)[:_ROWS]:
        if isinstance(item, (dict, list)) and item:
            click.echo(f"{indent}{key}:")
            _echo_fields(item, indent + "  ")
        else:
            click.echo(f"{indent}{key}: {'' if item is None else item}")
    _left_over(len(value) - _ROWS, "entries")


def _flat_tree(nodes: list[dict[str, Any]], depth: int = 0) -> list[dict[str, Any]]:
    rows = []
    for node in nodes:
        step = node["step"]
        rows.append({**step, "step_name": "  " * depth + str(step.get("step_name") or "")})
        rows.extend(_flat_tree(node.get("children") or [], depth + 1))
    return rows


def _echo(name: str, value: dict[str, Any], *, utc: bool) -> None:
    if "streams" in value:  # one channel name read through several wirings
        for stream in value["streams"]:
            wiring = ", ".join(f"{k}={v}" for k, v in stream.items() if k != "data" and v)
            click.echo(f"\n{wiring}")
            _echo_table(stream["data"], _TABLES[name][1], utc=utc)
        return
    if name not in _TABLES:
        _echo_fields(value)
        return
    key, columns = _TABLES[name]
    rows = _flat_tree(value["tree"]) if "tree" in value else value[key]
    if not rows:
        click.echo(f"No {name.replace('-', ' ')} found.")
        return
    _echo_table(_with_files(rows, columns), columns, utc=utc)


def _with_files(rows: list[dict[str, Any]], columns: tuple[str, ...]) -> list[dict[str, Any]]:
    """The table's rows with the file added to a step's name where two files share it."""
    column = next((c for c in ("step_name", "step_path") if c in columns), None)
    if column is None:
        return rows
    names = with_files([(str(row.get(column) or ""), row.get("step_target")) for row in rows])
    return [{**row, column: name} for row, name in zip(rows, names, strict=True)]


def _echo_csv(text: str, what: str) -> None:
    """The header and the newest rows: the failure asked about is one of the last."""
    header, *rows = text.strip().splitlines() or [""]
    click.echo(f"  {header}")
    if len(rows) > _ROWS:
        click.echo(f"  ... {len(rows) - _ROWS} earlier {what} (--json has all of them)")
    for line in rows[-_ROWS:]:
        click.echo(f"  {line}")


def _echo_history(value: dict[str, Any]) -> None:
    """Each reading's table and patterns, then every check of every run."""
    click.echo(f"Run {short_run_id(value['run_id'])}  UUT {value.get('uut_serial_number') or ''}")
    if value.get("message"):
        click.echo(value["message"])
    steps = with_files(
        [(r.get("step_path") or "", r.get("step_target")) for r in value["readings"]]
    )
    for reading, step in zip(value["readings"], steps, strict=True):
        unit = reading.get("measurement_unit") or ""
        click.echo(
            f"\n{step} {reading['measurement_name']} "
            f"at {reading['conditions'] or 'no conditions'}: "
            f"{number_text(reading.get('measurement_value'))} {unit} "
            f"[{reading.get('measurement_outcome') or ''}]"
        )
        click.echo(reading["summary"])
        _echo_csv(reading["table"], "readings")
        if reading["patterns"]:
            click.echo("Patterns (chance near 0 is unlikely to be chance):")
            for pattern in reading["patterns"][:10]:
                click.echo(
                    f"  {pattern['variable']} (chance {pattern['chance']}): {pattern['averages']}"
                )
            _left_over(len(reading["patterns"]) - 10, "patterns")
    if value.get("overview"):
        click.echo("\nEvery check of every run:")
        _echo_csv(value["overview"], "runs")


for _tool, _function in READ_TOOLS.items():
    main.add_command(_command(_tool, _function))
