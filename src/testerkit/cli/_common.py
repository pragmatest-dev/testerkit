"""Shared cross-module CLI helpers."""

from __future__ import annotations

import configparser
import re
import shlex
import sys
import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any, Protocol, TypeVar, get_args, get_origin

import click
from pydantic.fields import FieldInfo

from testerkit.config_errors import ConfigError
from testerkit.models.instrument import SearchProblem
from testerkit.models.names_and_units import find_project_root, project_folder
from testerkit.store import definition_snapshot
from testerkit.utils.paths import make_importable

_T = TypeVar("_T")
_Command = TypeVar("_Command", bound=Callable[..., Any] | click.Command)


class Argument(click.Argument):
    """A positional argument with a help text; click has this itself from 8.5 on."""

    def __init__(self, param_decls: Sequence[str], help: str | None = None, **attrs: Any) -> None:
        super().__init__(param_decls, **attrs)
        self.help = help

    def get_help_record(self, ctx: click.Context) -> tuple[str, str]:
        return self.make_metavar(ctx), self.help or ""


def plain_text(text: str) -> str:
    """*text* without its Markdown marks, which a terminal shows as they are."""
    return re.sub(r"^ *```.*\n", "", text, flags=re.MULTILINE).replace("``", "").replace("`", "")


def help_of(annotation: Any) -> str:
    """The description of a parameter, from its annotation (:mod:`testerkit.api.params`)."""
    for extra in get_args(annotation)[1:] if get_origin(annotation) is Annotated else ():
        if isinstance(extra, FieldInfo) and extra.description:
            return plain_text(extra.description)
    return ""


def argument(name: str, **attrs: Any) -> Callable[[_Command], _Command]:
    """``click.argument`` that also takes ``help=``."""
    return click.argument(name, cls=Argument, **attrs)


def add_renamed(
    group: click.Group, old: str, new: str, words: Mapping[str, str] | None = None
) -> None:
    """Keep the command *old* of *group*, hidden, only to say that it is now ``testerkit <new>``.

    Whatever was typed after it is repeated after the new command; a first word that is in
    *words* is given as its new one.
    """

    @group.command(
        old,
        hidden=True,
        add_help_option=False,
        context_settings={"ignore_unknown_options": True},
    )
    @click.argument("args", nargs=-1, type=click.UNPROCESSED)
    @click.pass_context
    def moved(ctx: click.Context, args: tuple[str, ...]) -> None:
        if args and words:
            args = (words.get(args[0], args[0]), *args[1:])
        raise click.UsageError(
            f"{ctx.command_path} is now: {shlex.join(['testerkit', *new.split(), *args])}"
        )


class _Based(Protocol):
    id: str
    base: str | None


def with_base_suffix(definition: _Based, definitions: Iterable[_Based]) -> str:
    """The definition's id, followed by ``(base of <a>, <b>)`` when others build on it (Y56)."""
    children = sorted(other.id for other in definitions if other.base == definition.id)
    return f"{definition.id} (base of {', '.join(children)})" if children else definition.id


def load_or_exit(load: Callable[[], _T]) -> _T:
    """Run a store read; a broken definition file prints its ``ConfigError`` and exits 1."""
    try:
        return load()
    except ConfigError as exc:
        click.echo(str(exc), err=True)
        raise SystemExit(1) from exc


def stop_if_changed(folder: str, entity_id: str, version: str | None, command: str) -> None:
    """Exit, writing nothing, when the file is no longer the one that was loaded."""
    with definition_snapshot(folder, entity_id) as now:
        pass
    if now != version:
        click.echo(
            f"{folder}/{entity_id}.yaml changed while this ran; nothing was written. "
            f"Run '{command}' again.",
            err=True,
        )
        raise SystemExit(1)


def _format_instrument(resource: str, info: object | None) -> str:
    """Format a discovered instrument for display.

    Returns a one-line string like 'Keysight 34465A (TCPIP::...)' or
    'TCPIP::... (could not identify)'.
    """
    if info and getattr(info, "manufacturer", None) and getattr(info, "model", None):
        mfr = info.manufacturer  # type: ignore[union-attr]
        model = info.model  # type: ignore[union-attr]
        serial = getattr(info, "serial_number", None) or ""
        serial_str = f" (SN: {serial})" if serial else ""
        return f"{mfr} {model}{serial_str} ({resource})"
    return f"{resource} (could not identify)"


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


def _discover_instruments(interactive: bool = True) -> dict[str, dict[str, dict[str, str]]] | None:
    """Discover instruments and build station data.

    Args:
        interactive: If True, prompt user for role names.
            If False, auto-name from catalog type.

    Returns:
        Station dict with ``instruments`` mapping, or None if nothing found.
    """
    from testerkit.instruments.discovery import discover_and_identify

    click.echo("\nSearching for instruments over VISA...")
    problems: dict[str, SearchProblem] = {}
    results = discover_and_identify(["visa"], problems=problems)

    from testerkit.instruments.discovery import InstrumentInfo

    # Flatten all discovered instruments
    all_instruments: list[tuple[str, InstrumentInfo | None]] = []
    for _proto, items in results.items():
        all_instruments.extend(items)

    if not all_instruments:
        _echo_nothing_found("visa", problems.get("visa"))
        return None
    click.echo(f"VISA: Found {len(all_instruments)} instrument(s)")
    _echo_problem("visa", problems.get("visa"))

    # First pass: determine default role for each instrument
    pending: list[tuple[str, InstrumentInfo | None, str]] = []
    for resource, info in all_instruments:
        click.echo(f"  {_format_instrument(resource, info)}")

        # Determine default role from catalog type
        role = None
        if info and info.manufacturer and info.model:
            try:
                from testerkit.store import find_by_model

                entry = find_by_model(info.manufacturer, info.model)
                if entry and entry.type:
                    role = entry.type
            except (ImportError, OSError, ValueError):
                pass

        if not role and info and info.model:
            role = info.model.lower().replace("-", "_").replace(" ", "_")

        if not role:
            role = "instrument"

        pending.append((resource, info, role))

    # Second pass: prompt for roles (interactive) or auto-assign
    assigned: list[tuple[str, str, InstrumentInfo | None]] = []
    for resource, info, default_role in pending:
        if interactive:
            label = info.model if info and info.model else resource
            role = click.prompt(f"    {label} role", default=default_role)
            if role.lower() == "skip":
                continue
        else:
            role = default_role
        assigned.append((role, resource, info))

    if not assigned:
        return None

    # Deduplicate roles: if multiple instruments share a role, number them
    role_counts: dict[str, int] = {}
    for role, _r, _i in assigned:
        role_counts[role] = role_counts.get(role, 0) + 1

    role_index: dict[str, int] = {}
    station_instruments: dict[str, dict] = {}
    for role, resource, info in assigned:
        if role_counts[role] > 1:
            idx = role_index.get(role, 0) + 1
            role_index[role] = idx
            final_role = f"{role}{idx}"
        else:
            final_role = role

        station_instruments[final_role] = {"resource_name": resource}

    return {"instruments": station_instruments}


def _get_data_dir(data_dir):
    """Resolve results directory from option or project config."""
    from testerkit.data.data_dir import resolve_data_dir

    return str(resolve_data_dir(data_dir))


def add_import_folders(start: Path | None = None) -> None:
    """Import what a test run imports: pytest's ``pythonpath`` setting, and behind everything
    else the project folder.

    A project's drivers and helper modules are then importable by every command, not only
    in a test run.
    """
    _add_pytest_pythonpath(start)
    if folder := find_project_root(start) if start else project_folder():
        make_importable(folder)


def _add_pytest_pythonpath(start: Path | None) -> None:
    """Add pytest's ``pythonpath`` setting to ``sys.path``. The configuration file is found
    as pytest finds it, from the current folder upwards."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        options = _pytest_options(folder)
        if options is None:
            continue
        entries = options.get("pythonpath", [])
        if isinstance(entries, str):
            entries = entries.split()
        for entry in reversed(entries):
            path = str((folder / entry).resolve())
            if path not in sys.path:
                sys.path.insert(0, path)
        return


def _pytest_options(folder: Path) -> Mapping[str, Any] | None:
    """The pytest settings a configuration file in *folder* holds, else ``None``."""
    for name, section in (
        ("pytest.ini", "pytest"),
        (".pytest.ini", "pytest"),
        ("pyproject.toml", ""),
        ("tox.ini", "pytest"),
        ("setup.cfg", "tool:pytest"),
    ):
        path = folder / name
        if not path.is_file():
            continue
        try:
            if name == "pyproject.toml":
                pytest_table = tomllib.loads(path.read_text()).get("tool", {}).get("pytest")
                if pytest_table is not None:
                    return pytest_table.get("ini_options", pytest_table)
                continue
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(path)
        except (OSError, ValueError, configparser.Error):
            continue  # pytest reports a broken configuration file itself
        if parser.has_section(section):
            return parser[section]
    return None
