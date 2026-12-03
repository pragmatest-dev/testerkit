"""Shared private helpers used across the pytest plugin.

Pure utility functions with no fixture or hook semantics. Imported by
:mod:`testerkit.pytest_plugin.hooks` (pytest_* lifecycle),
:mod:`testerkit.pytest_plugin.autouse` (autouse fixtures), and the
session fixtures defined in :mod:`testerkit.pytest_plugin.__init__`.
"""

from __future__ import annotations

import os
import socket
import sys
import warnings
from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution._state import get_active_profile
from testerkit.execution.profiles import load_project_defaults, resolve_test_phase
from testerkit.execution.site_runner import is_worker_mode
from testerkit.models.asset import FixtureAsset, StationAsset
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition, PromptConfig
from testerkit.prompts import PromptUnavailableError, ask, auto_confirm_active
from testerkit.store import (
    check_fixture_fit,
    find_definition_file,
    fixture_base_chain,
    fixture_parts_to_check,
    kind_yaml_files,
    list_assets,
    load_fixture,
    load_part,
    load_station,
    load_strict,
    overlay_fixture_asset,
    overlay_station_asset,
    part_base_chain,
    select_part_file,
    station_base_chain,
    station_templates,
    station_with_fixture,
)

# A sequence step's vector values: the sequence loop's row for this pass, and the step's
# own sweep row. Pytest parametrization stores neither; they live on the item.
STEP_OUTER: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
STEP_VECTOR: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# The values a sequence step's ``params:`` give its test: constants of the step, which a
# limit's ``when:`` bands read like a vector's conditions.
STEP_PARAMS: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# The markers a sequence step's test inherits from its module and class (outermost first).
# They sit after the function's own on the item.
STEP_INHERITED_MARKS: pytest.StashKey[list[pytest.Mark]] = pytest.StashKey()


def markers_by_precedence(node: pytest.Item, name: str) -> list[pytest.Mark]:
    """The *name* markers of *node* in the order a later-wins reader wants.

    Farthest first, closest last: the module's and class's, then the function's, then what a
    sequence step's config attached.
    """
    inherited = node.stash.get(STEP_INHERITED_MARKS, [])
    chain = [m for n in node.listchain() for m in n.own_markers if m.name == name]
    far = [m for m in chain if any(m is i for i in inherited)]
    near = [m for m in chain if not any(m is i for i in inherited)]
    return [*sorted(far, key=lambda m: inherited.index(m)), *near]


@dataclass(frozen=True)
class AnswerRef:
    """An ``{output: name}`` param: the answer of an earlier prompt step, known at run time."""

    key: str
    instance: tuple[int, ...]


_answers_var: ContextVar[dict[tuple[str, tuple[int, ...]], Any] | None] = ContextVar(
    "_answers_var", default=None
)


def get_answers() -> dict[tuple[str, tuple[int, ...]], Any]:
    """The answers prompt steps gave so far in this run."""
    answers = _answers_var.get()
    if answers is None:
        answers = {}
        _answers_var.set(answers)
    return answers


def store_answer(key: str, instance: tuple[int, ...], value: Any) -> None:
    """Keep a prompt step's answer for the steps that take ``{output: <step>}``."""
    get_answers()[(key, instance)] = value


def clear_answers() -> None:
    _answers_var.set({})


def resolve_answers(params: Mapping[str, Any], *, missing_ok: bool = False) -> dict[str, Any]:
    """*params* with every :class:`AnswerRef` replaced by the answer it names.

    A prompt that gave no answer is an error, unless *missing_ok*: the caller only records
    the step's inputs (the step is skipped, so its test never receives them) and the
    unanswered names are left out.
    """
    resolved: dict[str, Any] = {}
    answers = get_answers()
    for name, value in params.items():
        if isinstance(value, AnswerRef):
            if (value.key, value.instance) not in answers:
                if missing_ok:
                    continue
                raise RuntimeError(f"no answer from prompt step {value.key!r} to hand on")
            value = answers[(value.key, value.instance)]
        resolved[name] = value
    return resolved


def item_vector_params(item: pytest.Item) -> dict[str, Any]:
    """The vector values of one item: pytest parametrization plus a sequence step's rows."""
    callspec = getattr(item, "callspec", None)
    params: dict[str, Any] = dict(callspec.params) if callspec is not None else {}
    return {**params, **item.stash.get(STEP_OUTER, {}), **item.stash.get(STEP_VECTOR, {})}


def config_search_roots(config) -> list[Path]:
    """Project search roots derived from the active pytest config."""
    return [config.rootpath, Path(config.invocation_params.dir)]


def find_yaml_in_subdir(config, subdir: str, filename: str) -> Path | None:
    """Return ``<root>/<subdir>/**/<filename>`` for the first root that has it, or ``None``.

    Subfolders are searched like the store's getters do; the same id in two
    files raises :class:`ConfigError`.
    """
    entity_id = Path(filename).stem
    for root in config_search_roots(config):
        target = find_definition_file(root / subdir, entity_id)
        if target is not None:
            return target
    return None


def is_yaml_path(value: str) -> bool:
    """Return True if ``value`` looks like a path to a YAML file.

    Used by the unified ``--station`` / ``--fixture``
    flags to dispatch between "look up ``<subdir>/<id>.yaml``" and "use
    this string as a path verbatim." A real ID never contains ``/`` or
    a ``.yaml`` / ``.yml`` extension, so the heuristic is safe.
    """
    return "/" in value or value.endswith((".yaml", ".yml"))


def resolve_id_or_path(config, value: str, subdir: str) -> Path | None:
    """Dispatch a CLI value to either a path or an ID lookup.

    Path-shaped values (containing ``/`` or ending in ``.yaml`` /
    ``.yml``) are returned as-is. ID-shaped values are looked up under
    ``<root>/<subdir>/**/<value>.yaml``. Returns ``None`` when an ID lookup
    finds nothing.
    """
    if is_yaml_path(value):
        return Path(value)
    return find_yaml_in_subdir(config, subdir, f"{value}.yaml")


def _hostname_match_station(config) -> Path | None:
    """Find a station definition whose ``hostname:`` matches this machine.

    Loads every station under the project's search roots, so a ``hostname:``
    inherited through ``base:`` counts. A definition that another match builds on
    is passed over: a ``hostname:`` on a base selects the one child that inherits it.
    A single remaining match wins. Several → warn listing the candidates and return
    None (operator must pass ``--station``). None → None (caller falls through to
    ``ProjectConfig.default_station``).
    """
    host = socket.gethostname()
    matches: dict[str, tuple[Path, list[str]]] = {}
    for yaml_path in _station_files(config):
        station = load_station(yaml_path)
        if station.hostname == host:
            matches[station.id] = (yaml_path, station_base_chain(yaml_path))
    built_on = {name for _, chain in matches.values() for name in chain[1:]}
    candidates = {name: path for name, (path, _) in matches.items() if name not in built_on}
    if len(candidates) == 1:
        return next(iter(candidates.values()))
    if len(candidates) > 1:
        listed = ", ".join(sorted(candidates))
        warnings.warn(
            f"Multiple stations match hostname {host!r}: {listed}. "
            "Pass --station=<id> to disambiguate.",
            stacklevel=2,
        )
    return None


def _kind_files(config, folder: str) -> list[Path]:
    """Every definition file under the project's search roots' *folder*, each file once."""
    files: list[Path] = []
    seen: set[Path] = set()
    for root in config_search_roots(config):
        for yaml_path in kind_yaml_files(root / folder):
            resolved = yaml_path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(yaml_path)
    return files


def _station_files(config) -> list[Path]:
    """Every station definition file under the project's search roots, each file once."""
    return _kind_files(config, "stations")


_STATION_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()


@dataclass(frozen=True)
class StationCopy:
    """The physical station copy a run uses: its asset record, or just a serial given for a
    copy with no record yet. Both ``None`` when the run names no copy."""

    asset: StationAsset | None = None
    serial_number: str | None = None


_STATION_COPY_KEY: pytest.StashKey[StationCopy] = pytest.StashKey()


def _station_assets() -> list[StationAsset]:
    return [asset for asset in list_assets() if isinstance(asset, StationAsset)]


def _station_file_for(config, definition: str, asset: StationAsset) -> Path:
    path = find_yaml_in_subdir(config, "stations", f"{definition}.yaml")
    if path is None:
        raise ConfigError(
            field="station",
            problem=f"station asset {asset.id!r} is for station {definition!r}, "
            "which has no definition file",
            fix=f"add stations/{definition}.yaml or correct the asset's `station:`",
        )
    return path


def _choose_by_serial(config, serial: str, station_value: str | None):
    """``--station-serial``: the copy with that serial, and the definition it belongs to."""
    same = [
        a
        for a in _station_assets()
        if a.serial_number.strip().casefold() == serial.strip().casefold()
    ]
    if station_value:
        path = resolve_id_or_path(config, station_value, "stations")
        if path is None:
            raise _no_such_station("--station", station_value, config)
        chain = station_base_chain(path)
        for definition in chain:
            for asset in same:
                if asset.station == definition:
                    return path, "--station", StationCopy(asset, asset.serial_number)
        if same:
            elsewhere = ", ".join(f"{a.id} (station {a.station})" for a in same)
            raise ConfigError(
                field="--station-serial",
                problem=f"serial {serial!r} belongs to {elsewhere}, not to station {path.stem!r}",
                fix="name the station the copy belongs to, or give a serial of a new copy",
            )
        return path, "--station", StationCopy(None, serial.strip())
    if len(same) > 1:
        raise ConfigError(
            field="--station-serial",
            problem=f"serial {serial!r} is on more than one station asset: "
            + ", ".join(f"{a.id} (station {a.station})" for a in same),
            fix="also pass --station <id>",
        )
    if not same:
        raise ConfigError(
            field="--station-serial",
            problem=f"no station asset has serial {serial!r}",
            fix="add assets/<name>.yaml with `station:` and that `serial_number:`, "
            "or also pass --station <id> to run a new copy",
        )
    asset = same[0]
    return (
        _station_file_for(config, asset.station, asset),
        "--station-serial",
        StationCopy(asset, asset.serial_number),
    )


def _choose_by_hostname_asset(config):
    """The station asset naming this machine's hostname, or ``None`` (two is a load error)."""
    host = socket.gethostname()
    named = [a for a in _station_assets() if a.hostname and a.hostname == host]
    if not named:
        return None
    asset = named[0]
    return (
        _station_file_for(config, asset.station, asset),
        f"hostname {host}, asset {asset.id}",
        StationCopy(asset, asset.serial_number),
    )


def select_station(config) -> tuple[Path, str] | None:
    """The station definition file and why it was chosen, or ``None`` when there is no station.

    The choice is made on the first call and kept on ``config.stash``, so every hook,
    fixture and the session header read the same answer.

    Order (first match wins), Y96:

    1. ``--station <id-or-path>`` — an id looks up ``stations/<id>.yaml``; a path
       (containing ``/`` or ending in ``.yaml``/``.yml``) is used as-is.
    2. Hostname auto-match — ``socket.gethostname()`` against every station's
       ``hostname:`` field.
    3. ``ProjectConfig.default_station``.
    4. The only station definition in the project.
    5. Several station definitions and nothing selects: :class:`ConfigError`.
    6. No station files: ``None`` (the bringup case).

    ``--station`` or ``default_station`` naming no file is a :class:`ConfigError`
    (an explicit choice that matches nothing never falls back).

    The second item is the reason: ``--station``, ``hostname <host>``,
    ``default_station`` or ``the only station definition``.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _STATION_CHOICE_KEY in stash:
        return stash[_STATION_CHOICE_KEY]
    choice, copy = _choose_station(config)
    if stash is not None:
        stash[_STATION_CHOICE_KEY] = choice
        stash[_STATION_COPY_KEY] = copy
    return choice


def select_station_copy(config) -> StationCopy:
    """The station copy the run uses (see :func:`select_station`, which makes the choice)."""
    select_station(config)
    stash = getattr(config, "stash", None)
    return stash.get(_STATION_COPY_KEY, StationCopy()) if stash is not None else StationCopy()


def load_chosen_station(config) -> StationDefinition | None:
    """The chosen station definition with the copy's asset facts laid over it, or ``None``."""
    path = find_station_file(config)
    if path is None:
        return None
    station = load_station(path)
    asset = select_station_copy(config).asset
    return overlay_station_asset(station, asset) if asset is not None else station


def load_run_station(config) -> StationDefinition | None:
    """The station the run connects: the chosen station (with its copy's asset facts) plus the
    roles of the chosen fixture, if that fixture is active. ``None`` without a station."""
    station = load_chosen_station(config)
    if station is None:
        return None
    fixture = load_chosen_fixture(config)
    if fixture is None:
        return station
    return station_with_fixture(station, fixture, serial=select_fixture_copy(config).serial_number)


def _choose_station(config) -> tuple[tuple[Path, str] | None, StationCopy]:
    no_copy = StationCopy()
    station_value = config.getoption("--station")
    serial = config.getoption("--station-serial")
    if serial:
        path, reason, copy = _choose_by_serial(config, serial, station_value)
        return (path, reason), copy
    if station_value:
        path = resolve_id_or_path(config, station_value, "stations")
        if path is None:
            raise _no_such_station("--station", station_value, config)
        files = _station_files(config)
        if path.resolve() in {t.resolve() for t in station_templates(files)}:
            raise ConfigError(
                field="--station",
                problem=(
                    f"--station {station_value!r} is a station template: it has no hostname or "
                    "resources of its own, other stations build on it"
                ),
                fix=f"name a station built on it (a file with `base: {path.stem}`)",
            )
        return (path, "--station"), no_copy
    asset_hit = _choose_by_hostname_asset(config)
    if asset_hit is not None:
        path, reason, copy = asset_hit
        return (path, reason), copy
    hostname_hit = _hostname_match_station(config)
    if hostname_hit is not None:
        return (hostname_hit, f"hostname {socket.gethostname()}"), no_copy
    project = load_project_defaults()
    if project.default_station:
        path = find_yaml_in_subdir(config, "stations", f"{project.default_station}.yaml")
        if path is None:
            raise _no_such_station("default_station", project.default_station, config)
        return (path, "default_station"), no_copy
    all_files = _station_files(config)
    templates = station_templates(all_files)
    files = [path for path in all_files if path not in templates]
    if len(files) == 1:
        return (files[0], "the only station definition"), no_copy
    if files:
        listed = ", ".join(path.stem for path in files)
        profile = get_active_profile()
        listing = (
            f"; the profile's `stations:` lists {profile.stations}"
            if profile is not None and profile.stations is not None
            else ""
        )
        raise ConfigError(
            field="station",
            problem=(
                f"{len(files)} station definitions found ({listed}) and nothing selects one"
                f"{listing}"
            ),
            fix="pass --station <id>, or set default_station in testerkit.yaml",
        )
    return None, no_copy


def _no_such_station(selector: str, value: str, config) -> ConfigError:
    found = ", ".join(path.stem for path in _station_files(config))
    return ConfigError(
        field=selector,
        problem=(
            f"{selector} {value!r} matches no station definition "
            f"({'found: ' + found if found else 'no station files found'})"
        ),
        fix=f"name an existing station definition, or add stations/{value}.yaml",
    )


_PART_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()


def select_part(config) -> tuple[Path, str] | None:
    """The part definition file and why it was chosen, or ``None`` when there is no part.

    The choice is made on the first call and kept on ``config.stash``, once per session,
    so the session header, the ``part`` fixture and the run metadata read the same answer.

    Order (first match wins), Y96:

    1. ``--uut-part-number <number>`` (with ``--uut-revision <rev>``) — the part file
       that claims that part number. A number no file claims is a :class:`ConfigError`.
    2. The only part definition in the project.
    3. Several part definitions and nothing given: :class:`ConfigError` listing the
       part numbers.
    4. No part files: ``None`` (the bringup case).

    The second item is the reason: ``--uut-part-number`` or ``the only part definition``.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _PART_CHOICE_KEY in stash:
        return stash[_PART_CHOICE_KEY]
    choice = _choose_part(config)
    if stash is not None:
        stash[_PART_CHOICE_KEY] = choice
    return choice


def _part_files(config) -> list[Path]:
    """Every part definition file under the project's search roots, each file once."""
    return _kind_files(config, "parts")


def _choose_part(config) -> tuple[Path, str] | None:
    files = _part_files(config)
    if not files:
        return None
    parts = [(path, load_strict(load_part, path)) for path in files]
    numbers = ", ".join(sorted(definition.part_number or "" for _, definition in parts))
    part_number = config.getoption("--uut-part-number")
    revision = config.getoption("--uut-revision")
    if part_number:
        path = select_part_file(parts, part_number, revision)
        if path is not None:
            return path, "--uut-part-number"
        raise ConfigError(
            field="--uut-part-number",
            problem=f"no part definition has part number {part_number!r} (found: {numbers})",
            fix="name a part number one of the parts/ files carries",
        )
    if len(files) == 1:
        only, definition = parts[0]
        if revision and definition.revision not in (None, revision):
            raise ConfigError(
                file=only,
                field="--uut-revision",
                problem=(
                    f"the only part definition has revision {definition.revision!r}, "
                    f"not {revision!r}"
                ),
                fix=f"pass --uut-revision {definition.revision}, or add a part file "
                f"with `revision: {revision}`",
            )
        return only, "the only part definition"
    raise ConfigError(
        field="part",
        problem=f"{len(files)} part definitions found ({numbers}) and nothing selects one",
        fix="pass --uut-part-number <number> (and --uut-revision <rev>)",
    )


_SEQUENCE_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()


def _sequence_files(config) -> list[Path]:
    """Every sequence file under the project's search roots, each file once."""
    return _kind_files(config, "sequences")


def sequence_ids(config) -> list[str]:
    """The ids (file names) of the project's sequence files."""
    return [path.stem for path in _sequence_files(config)]


def command_line_test_paths(config) -> list[str]:
    """The test paths given on the command line; empty when none were given."""
    return list(config.getoption("file_or_dir") or [])


def select_sequence(config) -> tuple[Path, str] | None:
    """The sequence file and why it was chosen, or ``None`` when the run has no sequence.

    The choice is made on the first call and kept on ``config.stash``, so the header,
    the collection and the run metadata read the same answer.

    Order (first match wins), Y96 / Y119:

    1. ``--sequence <id>`` — an id names ``sequences/<id>.yaml``.
    2. ``ProjectConfig.default_sequence`` when the command line has no test paths
       and ``--no-sequence`` is not given.
    3. No sequence. One sequence file alone is never picked.

    An unknown id is a :class:`ConfigError` listing the available ids. The second
    item is the reason: ``--sequence`` or ``default_sequence``.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _SEQUENCE_CHOICE_KEY in stash:
        return stash[_SEQUENCE_CHOICE_KEY]
    choice = _choose_sequence(config)
    if stash is not None:
        stash[_SEQUENCE_CHOICE_KEY] = choice
    return choice


def _choose_sequence(config) -> tuple[Path, str] | None:
    sequence_id = config.getoption("--sequence")
    if sequence_id and config.getoption("--no-sequence"):
        raise ConfigError(
            field="--no-sequence",
            problem="--sequence and --no-sequence cannot be used together",
            fix="give one of them",
        )
    if sequence_id:
        return _sequence_file(config, "--sequence", sequence_id), "--sequence"
    if config.getoption("--no-sequence"):
        return None
    default = load_project_defaults().default_sequence
    if default and not command_line_test_paths(config):
        return _sequence_file(config, "default_sequence", default), "default_sequence"
    return None


def _sequence_file(config, selector: str, sequence_id: str) -> Path:
    path = find_yaml_in_subdir(config, "sequences", f"{sequence_id}.yaml")
    if path is not None:
        return path
    found = ", ".join(sequence_ids(config))
    raise ConfigError(
        field=selector,
        problem=(
            f"{selector} {sequence_id!r} matches no sequence "
            f"({'available: ' + found if found else 'no sequence files found'})"
        ),
        fix=f"name an existing sequence, or add sequences/{sequence_id}.yaml",
    )


def resolve_sequence_id(config) -> str | None:
    """The id of the chosen sequence (the file name), or ``None`` on a bare run."""
    choice = select_sequence(config)
    return choice[0].stem if choice is not None else None


def sequence_narrowing(config) -> str | None:
    """What narrows the chosen sequence (test paths, ``-k``, ``-m``); ``None`` if nothing does."""
    parts: list[str] = []
    paths = command_line_test_paths(config)
    if paths:
        parts.append(" ".join(paths))
    keyword = config.getoption("keyword")
    if keyword:
        parts.append(f"-k {keyword}")
    markexpr = config.getoption("markexpr")
    if markexpr:
        parts.append(f"-m {markexpr}")
    return ", ".join(parts) or None


def no_sequence_tip(config) -> str:
    """The one tip line printed when the run has no sequence."""
    ids = sequence_ids(config)
    if not ids:
        return "Running without a sequence."
    return f"Running without a sequence. Available: {', '.join(ids)} — use pytest --sequence <name>"


def find_station_file(config) -> Path | None:
    """Return the station file :func:`select_station` chooses, or ``None``."""
    choice = select_station(config)
    return choice[0] if choice is not None else None


def resolve_station_id(config) -> str | None:
    """Return the id of the station :func:`select_station` chooses (the file name).

    ``None`` when nothing resolves — the bringup tier without any station
    declared. Callers that need a non-null string (e.g., the run-record stamp)
    should provide their own fallback.
    """
    choice = select_station(config)
    return choice[0].stem if choice is not None else None


def _no_such_fixture(selector: str, value: str, config) -> ConfigError:
    found = ", ".join(path.stem for path in _kind_files(config, "fixtures"))
    return ConfigError(
        field=selector,
        problem=(
            f"{selector} {value!r} matches no fixture definition "
            f"({'found: ' + found if found else 'no fixture files found'})"
        ),
        fix=f"name an existing fixture definition, or add fixtures/{value}.yaml",
    )


_FIXTURE_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()
_IMPLICIT_FIXTURE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()


def select_fixture(config) -> tuple[Path, str] | None:
    """The fixture definition file and why it was chosen, or ``None`` when none is wanted.

    The explicit tiers answer from the first call; the implicit tiers (the only definition
    that fits, or one picked from several) are decided once collection has shown which steps
    need a fixture, by :func:`decide_implicit_fixture`, and read back from here.
    """
    stash = getattr(config, "stash", None)
    if stash is None:
        return _explicit_fixture(config)
    if _FIXTURE_CHOICE_KEY not in stash:
        stash[_FIXTURE_CHOICE_KEY] = _explicit_fixture(config)
    return stash[_FIXTURE_CHOICE_KEY] or stash.get(_IMPLICIT_FIXTURE_KEY, None)


def find_fixture_file(config) -> Path | None:
    """The chosen fixture definition's path, or ``None`` (see :func:`select_fixture`)."""
    choice = select_fixture(config)
    return choice[0] if choice else None


def _explicit_fixture(config) -> tuple[Path, str] | None:
    """The fixture named by ``--fixture``, the profile or ``default_fixture`` (Y96).

    1. ``--fixture <id-or-path>`` — an id looks up ``fixtures/<id>.yaml``; a path
       (containing ``/`` or ending in ``.yaml``/``.yml``) is used as-is.
    2. The active profile's ``fixture:``.
    3. ``ProjectConfig.default_fixture``.

    A name that matches no file is a :class:`ConfigError`: an explicit choice that
    matches nothing never falls back. ``None`` when none of the three is set.

    When ``--fixture <X>`` is passed and the active profile declares ``fixture: <Y>``
    with ``Y != X``, the CLI wins with a warning.
    """
    cli_fixture = config.getoption("--fixture")
    profile = get_active_profile()
    profile_fixture = profile.fixture if profile is not None else None

    if cli_fixture and profile_fixture and cli_fixture != profile_fixture:
        warnings.warn(
            f"--fixture={cli_fixture!r} overrides active profile's "
            f"fixture={profile_fixture!r}. CLI wins (explicit beats "
            "declarative).",
            stacklevel=2,
        )

    if cli_fixture:
        match = resolve_id_or_path(config, cli_fixture, "fixtures")
        if match is None:
            raise _no_such_fixture("--fixture", cli_fixture, config)
        return match, "--fixture"

    if profile_fixture:
        match = find_yaml_in_subdir(config, "fixtures", f"{profile_fixture}.yaml")
        if match is None:
            raise _no_such_fixture("profile fixture", profile_fixture, config)
        return match, "profile"

    project = load_project_defaults()
    if project.default_fixture:
        match = find_yaml_in_subdir(config, "fixtures", f"{project.default_fixture}.yaml")
        if match is None:
            raise _no_such_fixture("default_fixture", project.default_fixture, config)
        return match, "default_fixture"
    return None


@dataclass(frozen=True)
class FixtureCopy:
    """The physical fixture copy a run uses: its asset record, or just a serial given for a
    copy with no record yet. Both ``None`` when the run names no copy."""

    asset: FixtureAsset | None = None
    serial_number: str | None = None


def select_fixture_copy(config) -> FixtureCopy:
    """The fixture copy named by ``--fixture-serial`` (or ``TESTERKIT_FIXTURE_SERIAL``).

    The serial must belong to an asset of the chosen fixture definition or of one it builds
    on; an asset of another definition is an error naming both. A serial no asset has is a
    new copy, recorded as given. Nothing is chosen when no fixture is.
    """
    serial = (
        config.getoption("--fixture-serial") or os.environ.get("TESTERKIT_FIXTURE_SERIAL") or ""
    ).strip()
    path = find_fixture_file(config)
    if not serial or path is None:
        return FixtureCopy()
    same = [
        a
        for a in list_assets()
        if isinstance(a, FixtureAsset) and a.serial_number.strip().casefold() == serial.casefold()
    ]
    chain = fixture_base_chain(path)
    for definition in chain:
        for asset in same:
            if asset.fixture == definition:
                return FixtureCopy(asset, asset.serial_number)
    if same:
        elsewhere = ", ".join(f"{a.id} (fixture {a.fixture})" for a in same)
        raise ConfigError(
            field="--fixture-serial",
            problem=f"serial {serial!r} belongs to {elsewhere}, not to fixture {path.stem!r}",
            fix="pass the fixture the copy belongs to, or give a serial of a new copy",
        )
    return FixtureCopy(None, serial)


def load_chosen_fixture(config) -> FixtureDefinition | None:
    """The chosen fixture definition with the copy's asset facts laid over it, or ``None``."""
    path = find_fixture_file(config)
    if path is None:
        return None
    fixture = load_fixture(path)
    asset = select_fixture_copy(config).asset
    return overlay_fixture_asset(fixture, asset) if asset is not None else fixture


def item_needs_fixture(item: pytest.Item) -> bool:
    """Whether the step's test asks for wiring (Y139).

    True when it takes the ``pins`` or ``fixture_manager`` fixture, or carries
    ``testerkit_connections`` in a form that needs a fixture: a list of connection names,
    or an instrument with ``"all"`` channels. Explicit channels and a limit that names a
    characteristic need none; a part never forces a fixture, so neither does the
    ``testerkit_characteristics`` marker.
    """
    if {"pins", "fixture_manager"} & set(getattr(item, "fixturenames", ())):
        return True
    for mark in item.iter_markers("testerkit_connections"):
        if mark.args or any(value == "all" for value in mark.kwargs.values()):
            return True
    return False


def decide_implicit_fixture(config, items: list[pytest.Item]) -> tuple[Path, str] | None:
    """Choose the fixture when no flag, profile or ``default_fixture`` names one (Y96, Y139).

    Nothing is chosen when no selected step needs a fixture. Otherwise the only definition
    that fits the part and the station is used. Several fit: in ``development`` a
    :class:`ConfigError` lists them; in other phases the operator is asked (headless is the
    same error). None fits: a :class:`ConfigError` naming the step that needs one.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _IMPLICIT_FIXTURE_KEY in stash:
        return stash[_IMPLICIT_FIXTURE_KEY]
    if select_fixture(config) is not None:
        return None
    needing = [item for item in items if item_needs_fixture(item)]
    if not needing:
        return None
    fitting = _fitting_fixtures(config)
    if len(fitting) == 1:
        choice: tuple[Path, str] | None = (fitting[0], "the only fixture that fits")
    elif fitting:
        choice = _pick_among(config, fitting)
    elif config.getoption("--collect-only", default=False):
        choice = None
    else:
        raise ConfigError(
            field="fixture",
            problem=(
                f"step {needing[0].nodeid!r} needs a fixture and none fits the part and "
                f"the station (fixtures found: "
                f"{', '.join(p.stem for p in _kind_files(config, 'fixtures')) or 'none'})"
            ),
            fix="pass --fixture <id>, set default_fixture in testerkit.yaml, or add "
            "a fixture that wires this part to this station",
        )
    if stash is not None:
        stash[_IMPLICIT_FIXTURE_KEY] = choice
    return choice


def _fitting_fixtures(config) -> list[Path]:
    """The fixture files that fit the chosen part and station: lists, pins and roles."""
    station_choice = select_station(config)
    station = load_chosen_station(config) if station_choice else None
    station_chain = station_base_chain(station_choice[0]) if station_choice else []
    part_choice = select_part(config)
    selected = load_part(part_choice[0]) if part_choice else None
    part_chain = part_base_chain(part_choice[0]) if part_choice else []
    fitting: list[Path] = []
    for path in _kind_files(config, "fixtures"):
        fixture = load_strict(load_fixture, path)
        if fixture.stations is not None and not any(n in fixture.stations for n in station_chain):
            continue
        if fixture.parts is not None and not part_chain:
            continue
        try:
            check_fixture_fit(
                fixture,
                fixture_parts_to_check(fixture, selected),
                station,
                part_chain=part_chain or None,
            )
        except ConfigError:
            continue
        fitting.append(path)
    return fitting


def _pick_among(config, fitting: list[Path]) -> tuple[Path, str] | None:
    """Several fixtures fit: ``development`` and headless runs stop; an operator is asked."""
    names = ", ".join(path.stem for path in fitting)
    error = ConfigError(
        field="fixture",
        problem=f"more than one fixture fits this part and station: {names}",
        fix="pass --fixture <id>, or set default_fixture in testerkit.yaml",
    )
    if config.getoption("--collect-only", default=False):
        return None
    phase = resolve_test_phase(
        config.getoption("--test-phase") or os.environ.get("TESTERKIT_TEST_PHASE"),
        mocks_active=mocks_active(config),
        auto_confirm=auto_confirm_active(),
    )
    if phase == "development":
        raise error
    try:
        answer = ask(
            PromptConfig(
                message="Which fixture is on the bench?",
                prompt_type="choice",
                choices=[path.stem for path in fitting],
            )
        )
    except (PromptUnavailableError, ConfigError) as exc:
        raise error from exc
    chosen = next(path for path in fitting if path.stem == answer)
    return chosen, "chosen at the prompt"


def safe_get_session_fixture(request: pytest.FixtureRequest, name: str) -> Any:
    """Safely fetch a session-scoped fixture value, returning ``None`` if unavailable.

    Only attempts to access fixtures that exist at session scope to avoid
    ScopeMismatch errors from test-defined fixtures with the same name.
    Setup failures (e.g. ValidationError on YAML load) are surfaced as a
    warning and resolved to ``None`` — the autouse fixtures that consume
    this helper are best-effort lookups, not gating preconditions.
    """
    try:
        return request.getfixturevalue(name)
    except pytest.FixtureLookupError:
        return None
    except (ValueError, TypeError, OSError) as exc:
        warnings.warn(
            f"Fixture {name!r} setup failed: {exc}",
            RuntimeWarning,
            stacklevel=2,
        )
        return None


def join_marker_names(markers: Any, sort: bool = False) -> str | None:
    """Return a comma-joined marker-name string, or ``None`` when empty.

    Accepts anything iterable that yields objects with a ``.name``
    attribute — ``item.iter_markers()`` or ``item.own_markers``.
    ``sort=True`` produces deterministic output for the collection
    manifest; leaving it unsorted preserves source order for code
    identity (which is what the audit cares about).

    De-duplicates by name (first occurrence wins the position), single-
    sourced here rather than left to every caller/renderer: a marker
    applied at more than one level pytest walks — e.g. once directly on
    the test function and again via a fixture/plugin that re-applies it —
    makes ``item.iter_markers()`` yield the SAME name more than once (it
    walks the marker chain, it doesn't de-dupe). Two marker OBJECTS with
    the same name are one semantic tag, not two, so collapsing them here
    (the single place this string gets built, not the display layer) is
    correct for every consumer — the web run-detail Markers column, CLI
    reports, and any future renderer alike — instead of re-implementing
    the same de-dup ad hoc wherever the string is displayed (docs/36 P4).
    """
    if not markers:
        return None
    names = list(dict.fromkeys(m.name for m in markers))
    if sort:
        names.sort()
    return ",".join(names) or None


def node_cls_func(node: pytest.Item) -> tuple[str | None, str | None]:
    """Extract ``(class_name, original_func_name)`` for a pytest node.

    Strips parametrize ``[...]`` suffixes so that parametrized tests
    map to the same base function name as their non-parametrized
    siblings — needed for profile cascade lookups and for
    stable code-identity stamping.
    """
    cls = getattr(node, "cls", None)
    cls_name = cls.__name__ if cls is not None else None
    func_name = getattr(node, "originalname", None) or node.name.split("[")[0]
    return cls_name, func_name


def mocks_active(config: pytest.Config) -> bool:
    """Return whether mock instruments are requested.

    Single source of truth for every consumer (``pytest_sessionstart``,
    ``_build_run_metadata``, the ``mock_instruments`` session fixture,
    ``site_runner``). Resolution order, highest priority first:

    1. CLI flag — ``--mock-instruments`` (True) or ``--no-mock-instruments``
       (False). Either explicit flag wins.
    2. Env var ``TESTERKIT_MOCK_INSTRUMENTS=1`` — set by the API runner so
       a server-launched subprocess inherits the operator's choice.
    3. ``testerkit.yaml: mock_instruments:`` — project default.
    4. ``False`` if nothing else set.
    """
    cli = config.getoption("mock_instruments", default=None)
    if cli is not None:
        return bool(cli)
    env = os.environ.get("TESTERKIT_MOCK_INSTRUMENTS")
    if env is not None:
        return env == "1"
    return load_project_defaults().mock_instruments


def is_multi_site_worker() -> bool:
    """Return True when this process is one of N>1 workers in a multi-site run."""
    return is_worker_mode() and int(os.environ.get("_TESTERKIT_SITE_COUNT", "1")) > 1


def prompt_for_serial(test_phase: str, site_index: int | None = None) -> str:
    """Prompt for UUT serial or raise if non-interactive.

    Args:
        test_phase: Current test phase (for error message).
        site_index: If provided, prompt for a specific site.

    Returns:
        Non-empty serial string.
    """
    label = f" for site {site_index}" if site_index is not None else ""

    if sys.stdin.isatty():
        serial = input(
            f"[testerkit] test_phase='{test_phase}' requires a UUT serial{label}.\n"
            f"  Enter UUT serial (or Ctrl+C to abort): "
        )
        serial = serial.strip()
        if not serial:
            raise pytest.UsageError(
                f"UUT serial number is required{label} for "
                f"non-development test phases. "
                "Use --uut-serial <serial> or enter a serial when prompted."
            )
        return serial

    raise pytest.UsageError(
        f"UUT serial number is required for test_phase='{test_phase}'{label}. "
        "Use --uut-serial <serial> or --uut-serials <index>=serial."
    )
