"""Shared private helpers used across the pytest plugin.

Pure utility functions with no fixture or hook semantics. Imported by
:mod:`testerkit.pytest_plugin.hooks` (pytest_* lifecycle),
:mod:`testerkit.pytest_plugin.autouse` (autouse fixtures), and the
session fixtures defined in :mod:`testerkit.pytest_plugin.__init__`.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID

import pytest
from pydantic import BaseModel

from testerkit.config_errors import ConfigError, warn
from testerkit.copies import (
    FixtureCopy,
    StationCopy,
    choose_fixture_copy,
    choose_station,
    no_such_fixture,
    station_on_copy,
)
from testerkit.data._process import site_count as launch_site_count
from testerkit.execution._state import (
    get_active_profile,
    get_active_profile_name,
    get_current_site_index,
)
from testerkit.execution.inline import (
    inline_sequence_path,
)
from testerkit.execution.phase_policy import (
    PhaseRules,
    PolicyInForce,
    policies_for,
    rehearsal_line,
)
from testerkit.execution.profile_steps import check_needs_no_sequence
from testerkit.execution.profiles import (
    execution_mock_instruments,
    load_project_defaults,
    mock_instruments_default,
)
from testerkit.execution.sequence import sequences_run
from testerkit.execution.site_runner import is_worker_mode
from testerkit.execution.value_sources import SourceWord
from testerkit.models.asset import Asset
from testerkit.models.names_and_units import find_project_root, project_folder
from testerkit.models.project import DEVELOPMENT, ProjectConfig
from testerkit.models.station import StationDefinition
from testerkit.models.test_config import FixtureDefinition, PromptConfig
from testerkit.prompts import (
    PromptStoppedError,
    PromptUnavailableError,
    UnansweredInCIError,
    ask,
)
from testerkit.prompts.core import TESTERKIT_USE_AUTO_ANSWERS, answered_by
from testerkit.pytest_plugin.markers import field_markers
from testerkit.pytest_plugin.pytest_internals import testerkit_fixtures
from testerkit.store import (
    check_fixture_fit,
    check_part_listed,
    find_definition_file,
    fixture_parts_to_check,
    fixture_roles,
    kind_yaml_files,
    list_assets,
    load_fixture,
    load_part,
    load_sequence,
    load_station,
    load_strict,
    overlay_fixture_asset,
    part_base_chain,
    select_part_file,
    station_base_chain,
    station_with_fixture,
)

if TYPE_CHECKING:
    from testerkit.execution.session_scope import SessionScope
    from testerkit.instruments.pool import InstrumentPool
    from testerkit.models.instrument import InstrumentRecord

# A sequence step's vector values: the sequence loop's row for this pass, and the step's
# own sweep row. Pytest parametrization stores neither; they live on the item.
STEP_OUTER: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
STEP_VECTOR: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# The values a sequence step's ``params:`` give its test: constants of the step, which a
# limit's ``when:`` bands read like a vector's conditions.
STEP_PARAMS: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# The values that replace a swept name in every vector of a step that walks `vectors`.
STEP_PINNED: pytest.StashKey[dict[str, Any]] = pytest.StashKey()
# The names a sequence step's YAML gives values to: its ``params:`` and ``sweeps:``.
YAML_NAMES: pytest.StashKey[set[str]] = pytest.StashKey()
# The names a profile's ``sweeps:`` give a plain test, by function name, on the node it hangs
# under.
PROFILE_SWEPT: pytest.StashKey[dict[str, set[str]]] = pytest.StashKey()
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


_answers_var: ContextVar[dict[tuple[str, tuple[int, ...]], tuple[Any, str]] | None] = ContextVar(
    "_answers_var", default=None
)


def get_answers() -> dict[tuple[str, tuple[int, ...]], tuple[Any, str]]:
    """The answers prompt steps gave so far in this run."""
    answers = _answers_var.get()
    if answers is None:
        answers = {}
        _answers_var.set(answers)
    return answers


def store_answer(key: str, instance: tuple[int, ...], value: Any) -> None:
    """Keep a prompt step's answer for the steps that take ``{output: <step>}``, with who
    gave it."""
    get_answers()[(key, instance)] = (value, answered_by())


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
            value, _source = answers[(value.key, value.instance)]
        resolved[name] = value
    return resolved


def item_vector_params(item: pytest.Item) -> dict[str, Any]:
    """The vector values of one item: pytest parametrization plus a sequence step's rows."""
    callspec = getattr(item, "callspec", None)
    params: dict[str, Any] = dict(callspec.params) if callspec is not None else {}
    return {**params, **item.stash.get(STEP_OUTER, {}), **item.stash.get(STEP_VECTOR, {})}


def item_conditions(item: pytest.Item) -> dict[str, Any]:
    """The values the item's test gets: the sequence's sweep values, under the step's own
    params, under the step's vector. A param that sets a name the sequence sweeps wins. Without
    a sequence, they are its sweep values and what ``testerkit_params`` gives it."""
    callspec = getattr(item, "callspec", None)
    function = getattr(item, "function", None)
    return {
        **(dict(callspec.params) if callspec is not None else {}),
        **getattr(function, "testerkit_marker_params", {}),
        **item.stash.get(STEP_OUTER, {}),
        **resolve_answers(item.stash.get(STEP_PARAMS, {}), missing_ok=True),
        **item.stash.get(STEP_VECTOR, {}),
    }


def item_value_sources(item: pytest.Item) -> dict[str, str]:
    """By name, who gave each of :func:`item_conditions` that the test's Python did not (Y280):
    ``config`` for a ``params:`` or ``sweeps:`` of a sequence or profile, and for an
    ``{output:}`` whoever answered the prompt."""
    names = yaml_names(item) | item.stash.get(STEP_OUTER, {}).keys()
    conditions = item_conditions(item)
    sources = {name: "config" for name in conditions if name in names}
    answers = get_answers()
    swept = item.stash.get(STEP_VECTOR, {})
    for name, value in item.stash.get(STEP_PARAMS, {}).items():
        if isinstance(value, AnswerRef) and name in conditions and name not in swept:
            sources[name] = answers[(value.key, value.instance)][1]
    return sources


def yaml_names(item: pytest.Item) -> set[str]:
    """The names a YAML file gives values to for this test: a sequence step's ``params:`` and
    ``sweeps:``, or the ``sweeps:`` of a profile for a plain test."""
    own = item.stash.get(YAML_NAMES, None)
    if own is not None:
        return own
    parent = item.parent
    swept = parent.stash.get(PROFILE_SWEPT, {}) if parent is not None else {}
    return swept.get(getattr(item, "originalname", item.name), set())


def config_search_roots(config) -> list[Path]:
    """Where the run finds definitions and assets: its project folder. Without a
    ``testerkit.yaml``, pytest's root folder and the folder it was started in."""
    folder = project_folder()
    if folder is not None:
        return [folder]
    roots = (config.rootpath, Path(config.invocation_params.dir))
    return list(dict.fromkeys(root.resolve() for root in roots))


def run_folder(config) -> Path:
    """What the run's project-relative names start from: its project folder, else pytest's
    root folder."""
    return project_folder() or config.rootpath


def _run_assets(config) -> list[Asset]:
    roots = config_search_roots(config)
    return [asset for root in roots for asset in list_assets(project_root=root)]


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

    Used by the unified ``--station-definition`` / ``--fixture-definition``
    flags to dispatch between "look up ``<subdir>/<id>.yaml``" and "use
    this string as a path verbatim." A real ID never contains ``/`` or
    a ``.yaml`` / ``.yml`` extension, so the heuristic is safe.
    """
    return "/" in value or value.endswith((".yaml", ".yml"))


def _refuse_other_project(flag: str, path: Path) -> None:
    """A file of a project that is not the run's is refused, as typed or as the link leads:
    the run would lay other assets over it, and the addresses could be another bench's."""
    folder = project_folder()
    for file in (path, path.resolve()):
        other = find_project_root(file.parent)
        if other is None or (folder is not None and other == folder.resolve()):
            continue
        mine = "this run has no project" if folder is None else f"this run's project is {folder}"
        raise ConfigError(
            field=flag,
            problem=f"{path} belongs to the project {other}, and {mine}",
            fix=f"start pytest in {other}",
        )


def resolve_id_or_path(config, value: str, subdir: str) -> Path | None:
    """Dispatch a CLI value to either a path or an ID lookup.

    Path-shaped values (containing ``/`` or ending in ``.yaml`` /
    ``.yml``) are returned as-is. ID-shaped values are looked up under
    ``<root>/<subdir>/**/<value>.yaml``. Returns ``None`` when an ID lookup
    finds nothing.
    """
    if is_yaml_path(value):
        _refuse_other_project(f"--{subdir.removesuffix('s')}-definition", Path(value))
        return Path(value)
    return find_yaml_in_subdir(config, subdir, f"{value}.yaml")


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


_STATION_COPY_KEY: pytest.StashKey[StationCopy] = pytest.StashKey()


def select_station(config) -> tuple[Path, str] | None:
    """The station definition file and why it was chosen, or ``None`` when there is no station.

    The choice is made on the first call and kept on ``config.stash``, so every hook,
    fixture and the session header read the same answer.

    The rules are :func:`testerkit.copies.choose_station`, shared with ``station check``
    (first match wins), Y64, Y96:

    1. ``--station-serial-number <serial>`` — the station asset with that serial and its definition.
    2. ``--station-definition <id-or-path>`` — an id looks up ``stations/<id>.yaml``; a path
       (containing ``/`` or ending in ``.yaml``/``.yml``) is used as-is. A station asset
       naming this machine and that station still lays its facts over it.
    3. A station asset naming this machine's hostname, then a station file's ``hostname:``.
    4. ``ProjectConfig.default_station``.
    5. The only station definition in the project.
    6. Several station definitions and nothing selects: :class:`ConfigError`.
    7. No station files: ``None`` (the bringup case).

    A name, serial or ``default_station`` matching nothing, and any ambiguity, is a
    :class:`ConfigError` (an explicit choice never falls back, a clash never picks one).

    The second item is the reason: ``--station-definition``, ``--station-serial-number``,
    ``hostname <host>[, asset <id>]``, ``default_station`` or ``the only station definition``.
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
    asset = select_station_copy(config).asset
    if asset is None:
        return load_station(path)
    # By the whole asset, not its id: another folder may hold a different asset of that name.
    root = next(r for r in config_search_roots(config) if asset in list_assets(project_root=r))
    return station_on_copy(path, asset, project_root=root)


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
    choice = choose_station(
        _station_files(config),
        lambda value: resolve_id_or_path(config, value, "stations"),
        name=config.getoption("--station-definition"),
        serial=config.getoption("--station-serial-number"),
        assets=_run_assets(config),
    )
    if choice is None:
        return None, StationCopy()
    return (choice.path, choice.reason), choice.copy


_PART_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()
_PHASE_RULES_KEY: pytest.StashKey[PhaseRules] = pytest.StashKey()
# How the multi-site orchestrator hands its launch's decision to the sites.
PHASE_RULES_ENV = "_TESTERKIT_PHASE_RULES"
# Set once this session has a run (or has launched its sites).
RAN_KEY: pytest.StashKey[bool] = pytest.StashKey()

# The unit's connected driver (made at session start, yielded by the ``uut`` fixture and
# disconnected at session end) and how the unit's identity was obtained.
UNIT_DRIVER_KEY: pytest.StashKey[Any] = pytest.StashKey()

# An active fixture's connected driver, made at session start for the same reason. The
# instrument pool takes it over (removing it from the stash) when the run connects its
# instruments; the session disconnects whatever is still here at the end.
FIXTURE_DRIVER_KEY: pytest.StashKey[Any] = pytest.StashKey()

# The producer session opened at sessionstart: its scope and id (read by the run fixture, the
# pre-run instrument step and sessionfinish).
SESSION_SCOPE_KEY: pytest.StashKey[SessionScope] = pytest.StashKey()
SESSION_ID_KEY: pytest.StashKey[UUID] = pytest.StashKey()

# The run's instruments (``run_instruments``): the pool that holds them, the records the
# station resolves to, and the session the pool's connects can stop.
RUN_POOL_KEY: pytest.StashKey[InstrumentPool] = pytest.StashKey()
RUN_RECORDS_KEY: pytest.StashKey[dict[str, InstrumentRecord]] = pytest.StashKey()
RUN_SESSION_KEY: pytest.StashKey[pytest.Session] = pytest.StashKey()

# A sequence step's ``roles:`` (test role name -> station role) and the station roles it
# hands to the test as arguments (set on each item at collection).
STEP_ROLES_KEY: pytest.StashKey[dict[str, str]] = pytest.StashKey()
STEP_ROLE_ARGS_KEY: pytest.StashKey[list[str]] = pytest.StashKey()

# The project (``testerkit.yaml``) and its file as loaded at configure; phase requirements
# read these, never the working directory the run happens to be in.
PROJECT_KEY: pytest.StashKey[ProjectConfig] = pytest.StashKey()
PROJECT_FILE_KEY: pytest.StashKey[Path | None] = pytest.StashKey()


class UnitIdentity(BaseModel):
    """Where this run's unit identity came from: ``reported`` by the unit's driver, or
    ``serial_source``, who or what gave a serial it did not report (Y280)."""

    reported: bool = False
    serial_source: SourceWord | None = None


UNIT_IDENTITY_KEY: pytest.StashKey[UnitIdentity] = pytest.StashKey()

# Who gave the values that reached this process as flags, when a launch or a parent run said.
VALUE_SOURCES_KEY: pytest.StashKey[dict[str, SourceWord]] = pytest.StashKey()


def select_part(config) -> tuple[Path, str] | None:
    """The part definition file and why it was chosen, or ``None`` when there is no part.

    The choice is made once per session and kept on ``config.stash``, so the session header,
    the ``part`` fixture and the run metadata read the same answer.

    Order (first match wins), Y96:

    1. ``--uut-part-number <number>`` (with ``--uut-revision <rev>``) — the part file
       that claims that part number. A number no file claims is a :class:`ConfigError`.
    2. The only part definition in the project.
    3. Several part definitions (or several revisions of the part number) and nothing
       given: :class:`ConfigError` listing the part numbers, unless the operator can be
       asked. Then ``None`` is returned and nothing is kept: the question is asked at
       session start, after the operator and before the revision, lot and serial, by
       :func:`resolve_part_choice`.
    4. No part files: ``None`` (the bringup case).

    The second item is the reason: ``--uut-part-number`` or ``the only part definition``.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _PART_CHOICE_KEY in stash:
        return stash[_PART_CHOICE_KEY]
    choice = _choose_part(config, ask=False)
    if choice is _ASK_LATER:
        return None
    if stash is not None:
        stash[_PART_CHOICE_KEY] = choice
    return choice


def resolve_part_choice(config) -> tuple[Path, str] | None:
    """:func:`select_part`, asking the operator for the part number and then the revision
    when they are still open and a prompt is allowed (session start, after the session has
    opened so the questions are recorded as prompts)."""
    stash = getattr(config, "stash", None)
    if stash is not None and _PART_CHOICE_KEY in stash:
        return stash[_PART_CHOICE_KEY]
    choice = _choose_part(config, ask=True)
    if stash is not None:
        stash[_PART_CHOICE_KEY] = choice
    return choice  # type: ignore[return-value]  # ask=True never defers


def part_question_pending(config) -> bool:
    """Whether the part under test still waits for an answer: the operator will be asked for
    it, or it is a ``required_inputs`` value not yet given."""
    project = config.stash[PROJECT_KEY]
    for key in ("uut_part_number", "uut_revision"):
        if key in project.required_inputs and not (
            config.getoption(f"--{key.replace('_', '-')}", None)
            or os.environ.get(f"TESTERKIT_{key.upper()}")
        ):
            return True
    stash = getattr(config, "stash", None)
    if stash is not None and _PART_CHOICE_KEY in stash:
        return False
    return _choose_part(config, ask=False) is _ASK_LATER


def _part_files(config) -> list[Path]:
    """Every part definition file under the project's search roots, each file once."""
    return _kind_files(config, "parts")


_ASK_LATER: Any = object()  # "the operator is asked at session start": nothing chosen yet


def _choose_part(config, *, ask: bool) -> tuple[Path, str] | None:
    files = _part_files(config)
    if not files:
        return None
    parts = [(path, load_strict(load_part, path)) for path in files]
    numbers = ", ".join(sorted(definition.part_number or "" for _, definition in parts))
    part_number = config.getoption("--uut-part-number") or os.environ.get(
        "TESTERKIT_UUT_PART_NUMBER"
    )
    revision = config.getoption("--uut-revision") or os.environ.get("TESTERKIT_UUT_REVISION")
    if not part_number and len(files) > 1 and identity_prompts_allowed(config):
        if not ask:
            return _ASK_LATER
        part_number = ask_identity(
            config,
            "Part number of the unit under test",
            given_by="--uut-part-number <number> or set TESTERKIT_UUT_PART_NUMBER",
            choices=sorted({d.part_number for _, d in parts if d.part_number}),
            field="part_number",
        )
        if part_number:
            _record_answer_source(config, "uut_part_number")
    if part_number and not revision and identity_prompts_allowed(config):
        revisions = sorted(
            {
                d.revision
                for _, d in parts
                if d.revision and (d.part_number or "").casefold() == part_number.casefold()
            }
        )
        if len(revisions) > 1:
            if not ask:
                return _ASK_LATER
            revision = ask_identity(
                config,
                f"Revision of part {part_number}",
                given_by="--uut-revision <rev> or set TESTERKIT_UUT_REVISION",
                choices=revisions,
                field="revision",
            )
    # What was found in the environment or asked for is what a flag would have said.
    if part_number and part_number != config.getoption("--uut-part-number"):
        config.option.uut_part_number = part_number
    if revision and revision != config.getoption("--uut-revision"):
        config.option.uut_revision = revision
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


def _record_answer_source(config: pytest.Config, name: str) -> None:
    """Keep who answered the prompt for *name*: the answer goes on as an option, to this run and
    to its sites."""
    sources: dict[str, SourceWord] = dict(config.stash.get(VALUE_SOURCES_KEY, {}))
    sources[name] = cast(SourceWord, answered_by())
    config.stash[VALUE_SOURCES_KEY] = sources


_SEQUENCE_CHOICE_KEY: pytest.StashKey[tuple[Path, str] | None] = pytest.StashKey()


def _sequence_files(config) -> list[Path]:
    """Every sequence file under the project's search roots, each file once."""
    return _kind_files(config, "sequences")


def sequence_ids(config) -> list[str]:
    """The ids (file names) of the project's sequence files."""
    return [path.stem for path in _sequence_files(config)]


def command_line_test_paths(config) -> list[str]:
    """The test paths given on the command line; empty when none were given."""
    # Python 3.11 leaves the option out altogether under ``--help``.
    return list(config.getoption("file_or_dir", None) or [])


def step_ids_given(config) -> list[tuple[str, Path, str]]:
    """The step ids on the command line (``sequences/buck.yaml::rail[vin=3.3]``, as pytest
    prints them): each argument, its sequence file and the step it names (Y220). A sequence
    file alone names the whole sequence: its step is empty."""
    known = {path.resolve(): path for path in _sequence_files(config)}
    found: list[tuple[str, Path, str]] = []
    for arg in command_line_test_paths(config):
        file_part, _, step = arg.partition("::")
        file = known.get((Path(config.invocation_params.dir) / file_part).resolve())
        if file is not None:
            found.append((arg, file, step))
    return found


def _names_step(step_id: tuple[str, Path, str]) -> str:
    """What a step id names, for an error: a step of its sequence, or the whole of it."""
    arg, file, step = step_id
    return f"{arg}, {'a step' if step else 'the file'} of sequence {file.stem!r}"


def select_sequence(config) -> tuple[Path, str] | None:
    """The sequence file and why it was chosen, or ``None`` when the run has no sequence.

    The choice is made on the first call and kept on ``config.stash``, so the header,
    the collection and the run metadata read the same answer.

    Order (first match wins), Y96 / Y119:

    1. ``--sequence <id>`` — an id names ``sequences/<id>.yaml``.
    2. The active profile's ``sequence:`` (``--sequence`` for another sequence, or
       ``--no-sequence``, conflicts with it).
    3. The sequence a step id or sequence file on the command line names
       (``sequences/buck.yaml::rail``, ``sequences/buck.yaml``, Y220); with another
       ``--sequence``, another profile ``sequence:`` or ``--no-sequence`` it is an error.
    4. ``ProjectConfig.default_sequence`` when ``--no-sequence`` is not given; test paths
       narrow it (Y219). It gives way to a plain run when the profile has ``steps:`` but no
       ``sequence:``; ``--sequence`` or a step id with such a profile is an error.
    5. No sequence. One sequence file alone is never picked.

    An unknown id is a :class:`ConfigError` listing the available ids. The second
    item is the reason, as the session header shows it (``--sequence``, ``default_sequence``).
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _SEQUENCE_CHOICE_KEY in stash:
        return stash[_SEQUENCE_CHOICE_KEY]
    choice = _choose_sequence(config)
    profile = get_active_profile()
    if choice is None and profile is not None:
        check_needs_no_sequence(get_active_profile_name() or "", profile)
    if stash is not None:
        stash[_SEQUENCE_CHOICE_KEY] = choice
    return choice


def _choose_sequence(config) -> tuple[Path, str] | None:
    inline = inline_sequence_path()
    if inline is not None:
        return _choose_inline_sequence(config, inline)
    sequence_id = config.getoption("--sequence")
    if sequence_id and config.getoption("--no-sequence"):
        raise ConfigError(
            field="--no-sequence",
            problem="--sequence and --no-sequence cannot be used together",
            fix="give one of them",
        )
    profile = get_active_profile()
    bound = profile.sequence if profile is not None else None
    profile_name = get_active_profile_name()
    if bound and sequence_id and sequence_id != bound:
        raise ConfigError(
            field="--sequence",
            problem=(
                f"--sequence {sequence_id!r} conflicts with profile {profile_name!r}, "
                f"which runs sequence {bound!r}"
            ),
            fix=f"drop --sequence, or pick a profile for {sequence_id!r} (--test-profile)",
        )
    if bound and config.getoption("--no-sequence"):
        raise ConfigError(
            field="--no-sequence",
            problem=f"--no-sequence conflicts with profile {profile_name!r}, which runs "
            f"sequence {bound!r}",
            fix="drop --no-sequence, or use --no-test-profile",
        )
    # A profile with `steps:` and no `sequence:` sets steps for the plain pytest run (Y201).
    plain_steps = profile is not None and not bound and bool(profile.steps)
    if sequence_id and plain_steps:
        raise ConfigError(
            field="--sequence",
            problem=(
                f"profile `{profile_name}` sets steps for the plain pytest run; "
                f"sequence `{sequence_id}` was selected with `--sequence`. Drop one."
            ),
            fix="drop --sequence, or drop the profile's `steps:` (or give it a `sequence:`)",
        )
    step_ids = step_ids_given(config)
    if step_ids:
        _check_step_ids(
            step_ids,
            flag=sequence_id,
            no_sequence=config.getoption("--no-sequence"),
            profile_name=profile_name,
            bound=bound,
            plain_steps=plain_steps,
        )
    if sequence_id:
        return _sequence_file(config, "--sequence", sequence_id), "--sequence"
    if bound:
        selector = f"profile {profile_name!r} `sequence:`"
        return _sequence_file(config, selector, bound), f"from profile {profile_name}"
    if config.getoption("--no-sequence"):
        return None
    if step_ids:
        whole = any(not step for _, _, step in step_ids)
        return step_ids[0][1], "named by its file" if whole else "named by its step"
    default = load_project_defaults().default_sequence
    if default and not plain_steps:
        return _sequence_file(config, "default_sequence", default), "default_sequence"
    return None


def _check_step_ids(
    step_ids: list[tuple[str, Path, str]],
    *,
    flag: str | None,
    no_sequence: bool,
    profile_name: str | None,
    bound: str | None,
    plain_steps: bool,
) -> None:
    """Refuse step ids of two sequences, or of another sequence than the run's (Y220)."""
    arg, file, _ = step_ids[0]
    names = _names_step(step_ids[0])
    named = sorted({path.stem for _, path, _ in step_ids})
    if len(named) > 1:
        raise ConfigError(
            field="test path",
            problem=f"the test paths name {len(named)} sequences ({', '.join(named)}), "
            "and a run follows one sequence",
            fix="run each sequence in a run of its own",
        )
    if no_sequence:
        raise ConfigError(
            field="--no-sequence",
            problem=f"--no-sequence conflicts with {names}",
            fix="drop --no-sequence, or name the test (tests/<file>.py::<test>)",
        )
    if flag and flag != file.stem:
        raise ConfigError(
            field="--sequence",
            problem=f"--sequence {flag!r} conflicts with {names}",
            fix=f"drop --sequence, or drop {arg}",
        )
    if bound and bound != file.stem:
        raise ConfigError(
            field="test path",
            problem=(
                f"{names}, conflicts with profile {profile_name!r}, which runs sequence {bound!r}"
            ),
            fix=f"name a step of {bound!r}, or pick a profile for {file.stem!r} (--test-profile)",
        )
    if plain_steps:
        raise ConfigError(
            field="test path",
            problem=(
                f"{names}, conflicts with profile {profile_name!r}, which sets steps for the "
                "plain pytest run"
            ),
            fix="name the test (tests/<file>.py::<test>), or use --no-test-profile",
        )


def _choose_inline_sequence(config, inline: Path) -> tuple[Path, str]:
    """The sequence the launch carried inline (E1); it excludes every named source."""
    profile = get_active_profile()
    if config.getoption("--sequence") or config.getoption("--no-sequence"):
        raise ConfigError(
            field="--sequence",
            problem="an inline sequence cannot be combined with --sequence or --no-sequence",
            fix="give one of them",
        )
    if step_ids := step_ids_given(config):
        raise ConfigError(
            field="test path",
            problem=f"an inline sequence cannot be combined with {_names_step(step_ids[0])}",
            fix="name the tests to run by path, or run the sequence without the inline one",
        )
    if profile is not None and profile.sequence:
        raise ConfigError(
            field="sequence",
            problem=(
                f"profile {get_active_profile_name()!r} runs sequence {profile.sequence!r}; "
                "an inline sequence cannot be combined with it"
            ),
            fix="drop the profile's `sequence:`, or run the sequence without the inline one",
        )
    return inline, "inline"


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


def check_sequence_parts(config) -> None:
    """Hold the run's part to the ``parts:`` of its sequence and of every sequence that one
    calls (Y332), and warn where the run has no part to hold to them.

    Raises:
        ConfigError: the part is not in one of the lists.
    """
    choice = select_sequence(config)
    if choice is None:
        return
    try:
        sequence = load_strict(load_sequence, choice[0])
    except ValueError:
        return  # collecting the sequence says why it does not load
    part = select_part(config)
    chain = part_base_chain(part[0]) if part else None
    for one in sequences_run(sequence, choice[0]):
        if one.parts is None:
            continue
        if chain:
            check_part_listed(one.parts, chain, kind="sequence", id=one.id)
        elif not config.getoption("--collect-only", default=False):
            warn(
                f"sequence {one.id!r} lists `parts:` {one.parts} and this run has no part, "
                "so which unit it runs on is not checked"
            )


def resolve_sequence_id(config) -> str | None:
    """The id of the chosen sequence (the file name), or ``None`` on a bare run."""
    choice = select_sequence(config)
    return choice[0].stem if choice is not None else None


def sequence_narrowing(config) -> str | None:
    """What narrows the chosen sequence (test paths, ``-k``, ``-m``); ``None`` if nothing does."""
    parts: list[str] = []
    paths = command_line_test_paths(config)
    # A sequence file given alone names all of its sequence: the paths narrow nothing.
    if paths and all(step for _, _, step in step_ids_given(config)):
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
    """The fixture named by ``--fixture-definition``, the profile or ``default_fixture`` (Y96).

    1. ``--fixture-definition <id-or-path>`` — an id looks up ``fixtures/<id>.yaml``; a path
       (containing ``/`` or ending in ``.yaml``/``.yml``) is used as-is.
    2. The active profile's ``fixture:``.
    3. ``ProjectConfig.default_fixture``.

    A name that matches no file is a :class:`ConfigError`: an explicit choice that
    matches nothing never falls back. ``None`` when none of the three is set.

    When ``--fixture-definition <X>`` is passed and the active profile declares ``fixture: <Y>``
    with ``Y != X``, the CLI wins with a warning.
    """
    cli_fixture = config.getoption("--fixture-definition")
    profile = get_active_profile()
    profile_fixture = profile.fixture if profile is not None else None

    if cli_fixture and profile_fixture and cli_fixture != profile_fixture:
        warn(
            f"--fixture-definition={cli_fixture!r} overrides active profile's "
            f"fixture={profile_fixture!r}. CLI wins (explicit beats "
            "declarative).",
            stacklevel=2,
        )

    if cli_fixture:
        match = resolve_id_or_path(config, cli_fixture, "fixtures")
        if match is None:
            raise no_such_fixture(
                "--fixture-definition", cli_fixture, _kind_files(config, "fixtures")
            )
        return match, "--fixture-definition"

    if profile_fixture:
        match = find_yaml_in_subdir(config, "fixtures", f"{profile_fixture}.yaml")
        if match is None:
            raise no_such_fixture(
                "profile fixture", profile_fixture, _kind_files(config, "fixtures")
            )
        return match, "profile"

    project = load_project_defaults()
    if project.default_fixture:
        match = find_yaml_in_subdir(config, "fixtures", f"{project.default_fixture}.yaml")
        if match is None:
            raise no_such_fixture(
                "default_fixture", project.default_fixture, _kind_files(config, "fixtures")
            )
        return match, "default_fixture"
    return None


def given_fixture_serial(config) -> str | None:
    """The serial ``--fixture-serial-number`` or ``TESTERKIT_FIXTURE_SERIAL_NUMBER`` gives,
    stripped; one of only spaces is none, as a UUT serial is."""
    flag = (config.getoption("--fixture-serial-number") or "").strip()
    return flag or os.environ.get("TESTERKIT_FIXTURE_SERIAL_NUMBER", "").strip() or None


def select_fixture_copy(config) -> FixtureCopy:
    """The fixture copy that ``--fixture-serial-number`` (or its environment variable) names.

    The serial must belong to an asset of the chosen fixture definition or of one it builds
    on; an asset of another definition is an error naming both. A serial no asset has is a
    new copy, recorded as given. Nothing is chosen when no fixture is.
    """
    serial = given_fixture_serial(config)
    path = find_fixture_file(config)
    if path is None:
        return FixtureCopy()
    return choose_fixture_copy(path, serial, assets=_run_assets(config) if serial else [])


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

    True when it takes the ``pins``, ``connections`` or ``fixture_manager`` fixture (``connections``
    not beside explicit channels, which need no fixture), or carries
    ``testerkit_connections`` in a form that needs a fixture: a list of connection names,
    or an instrument with ``"all"`` channels. Explicit channels and a limit that names a
    characteristic need none; a part never forces a fixture, so neither does the
    ``testerkit_characteristics`` marker.
    """
    marks = list(field_markers(item, "testerkit_connections"))
    if any(mark.args or "all" in mark.kwargs.values() for mark in marks):
        return True
    wiring = {"pins", "fixture_manager"}
    if not marks:
        wiring.add("connections")
    return bool(testerkit_fixtures(item, wiring))


def decide_implicit_fixture(config, items: list[pytest.Item]) -> tuple[Path, str] | None:
    """Choose the fixture when no flag, profile or ``default_fixture`` names one (Y96, Y139).

    Nothing is chosen when no selected step needs a fixture. Otherwise the only definition
    that fits the part and the station is used. Several fit: the operator is asked, and under
    ``CI`` or with nobody to ask a :class:`ConfigError` names them. None fits: a
    :class:`ConfigError` naming the step that needs one.
    """
    stash = getattr(config, "stash", None)
    if stash is not None and _IMPLICIT_FIXTURE_KEY in stash:
        return stash[_IMPLICIT_FIXTURE_KEY]
    if select_fixture(config) is not None:
        return None
    needing = [item for item in items if item_needs_fixture(item)]
    if not needing:
        return None
    fitting, rejected = _fitting_fixtures(config)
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
                f"{'; '.join(f'{name}: {why}' for name, why in rejected) or 'none'})"
            ),
            fix="pass --fixture-definition <id>, set default_fixture in testerkit.yaml, or add "
            "a fixture that wires this part to this station",
        )
    if stash is not None:
        stash[_IMPLICIT_FIXTURE_KEY] = choice
    return choice


def unique_fixture_files(roots: list[Path]) -> list[Path]:
    """Every fixture file under *roots*; one id in two different files is a :class:`ConfigError`."""
    by_id: dict[str, Path] = {}
    for root in roots:
        for path in kind_yaml_files(root / "fixtures"):
            first = by_id.setdefault(path.stem, path)
            if first.resolve() != path.resolve():
                raise ConfigError(
                    file=first,
                    problem=f"fixture id {path.stem!r} is also defined in {path}",
                    fix="rename one of the files, the file name is the id",
                )
    return list(by_id.values())


def fixture_owned_roles(config) -> dict[str, list[str]]:
    """Every role a fixture definition adds (its built-in instruments and its own driver),
    with the ids of the fixtures that provide it.

    Each is registered as a test argument that resolves the chosen fixture at first use
    (Y96, Y182): asking for a role does not choose the fixture, and a fixture chosen from
    the part and station (after collection) supplies its roles as well.
    """
    providers: dict[str, list[str]] = {}
    for path in _kind_files(config, "fixtures"):
        try:
            roles = fixture_roles(load_strict(load_fixture, path))
        except ConfigError:
            continue  # a broken fixture file is reported where the fixture is used
        for role in roles:
            providers.setdefault(role, []).append(path.stem)
    return providers


def role_not_chosen(role: str, owners: list[str]) -> ConfigError:
    """The error for a test taking *role* of a fixture this run did not choose."""
    return ConfigError(
        field="fixture",
        problem=(
            f"role {role!r} belongs to fixture {', '.join(owners)}, which this run did not choose"
        ),
        fix=f"pass --fixture-definition {owners[0]}, or set default_fixture in testerkit.yaml",
    )


def _fitting_fixtures(config) -> tuple[list[Path], list[tuple[str, str]]]:
    """The fixture files that fit the chosen part and station, and why each other did not."""
    station_choice = select_station(config)
    station = load_chosen_station(config) if station_choice else None
    station_chain = station_base_chain(station_choice[0]) if station_choice else []
    part_choice = select_part(config)
    selected = load_part(part_choice[0]) if part_choice else None
    part_chain = part_base_chain(part_choice[0]) if part_choice else []
    fitting: list[Path] = []
    rejected: list[tuple[str, str]] = []
    for path in unique_fixture_files(config_search_roots(config)):
        fixture = load_strict(load_fixture, path)
        if fixture.stations is not None and not any(n in fixture.stations for n in station_chain):
            rejected.append((path.stem, f"its `stations:` list {fixture.stations} has no match"))
            continue
        if fixture.parts is not None and not part_chain:
            rejected.append((path.stem, "it lists `parts:` and no part is selected"))
            continue
        try:
            check_fixture_fit(
                fixture,
                fixture_parts_to_check(fixture, selected),
                station,
                part_chain=part_chain or None,
            )
        except ConfigError as exc:
            rejected.append((path.stem, exc.problem))
            continue
        fitting.append(path)
    return fitting, rejected


def _pick_among(config, fitting: list[Path]) -> tuple[Path, str] | None:
    """Several fixtures fit: an operator is asked, and a run that nobody can answer stops."""
    names = ", ".join(path.stem for path in fitting)
    error = ConfigError(
        field="fixture",
        problem=f"more than one fixture fits this part and station: {names}",
        fix="pass --fixture-definition <id>, or set default_fixture in testerkit.yaml",
    )
    if config.getoption("--collect-only", default=False):
        return None
    try:
        answer = ask(
            PromptConfig(
                message="Which fixture is on the bench?",
                prompt_type="choice",
                choices=[path.stem for path in fitting],
            )
        )
    except UnansweredInCIError as exc:
        raise UnansweredInCIError(
            field="prompt",
            problem=(
                "'Which fixture is on the bench?' is asked: CI is set, so nothing would answer it"
            ),
            fix=(
                "pass --fixture-definition <id>, or set default_fixture in testerkit.yaml "
                f"({TESTERKIT_USE_AUTO_ANSWERS} never answers this)"
            ),
        ) from exc
    except PromptStoppedError as exc:
        # No run has begun: the launch ends with what stopped it.
        raise pytest.UsageError(str(exc)) from exc
    except (PromptUnavailableError, ConfigError) as exc:
        raise error from exc
    chosen = next((path for path in fitting if path.stem == answer), None)
    if chosen is None:
        raise error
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
        warn(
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


def class_nodes(node: pytest.Item | pytest.Collector) -> list[pytest.Class]:
    """The class nodes a test sits in, outermost first: a class inside a class has both."""
    return [n for n in node.listchain() if isinstance(n, pytest.Class)]


def class_path(classes: Iterable[type]) -> str:
    """The part of a step path that *classes*, outermost first, make: ``TestOuter/TestInner``."""
    return "/".join(cls.__name__ for cls in classes)


def node_cls_func(node: pytest.Item) -> tuple[str | None, str | None]:
    """Extract ``(class_path, original_func_name)`` for a pytest node.

    Strips parametrize ``[...]`` suffixes so that parametrized tests
    map to the same base function name as their non-parametrized
    siblings — needed for profile cascade lookups and for
    stable code-identity stamping.
    """
    home = getattr(node, "home", None)
    if home is not None:
        # A sequence step: the class of its test, whatever class node sits above the item.
        classes = [home.obj] if isinstance(home, pytest.Class) else []
    else:
        classes = [n.obj for n in class_nodes(node)]
    cls_name = class_path(classes) or None
    func_name = getattr(node, "originalname", None) or node.name.split("[")[0]
    return cls_name, func_name


def state_node(node: pytest.Item) -> Any:
    """The node an item's per-function state is kept on: the module or class node of a
    sequence step's test, else the item's parent."""
    return getattr(node, "home", None) or node.parent


def typed_option(config: pytest.Config, flag: str) -> str | None:
    """What this launch's own command line gave for *flag* (``""`` for a switch), else ``None``.

    ``addopts`` and ``PYTEST_ADDOPTS`` are not the launch's command line: they are a file
    and an environment variable.
    """
    args = [str(arg) for arg in config.invocation_params.args]
    for index, arg in reversed(list(enumerate(args))):
        if arg == flag:
            return args[index + 1] if index + 1 < len(args) else ""
        if arg.startswith(f"{flag}="):
            return arg.partition("=")[2]
    return None


def requested_test_phase(config: pytest.Config) -> str | None:
    """The phase the run asks for: the profile's ``test_phase:``, else ``--test-phase`` /
    ``TESTERKIT_TEST_PHASE``, else ``None`` (``development``).

    A profile's phase plus a flag or env value that names a different one is a
    :class:`ConfigError`, except ``--test-phase development`` typed for this launch, which
    runs the profile's settings with ``development``'s rules.
    """
    given = config.getoption("--test-phase") or os.environ.get("TESTERKIT_TEST_PHASE")
    profile = get_active_profile()
    chosen = profile.test_phase if profile is not None else None
    if chosen is None:
        return given
    if typed_option(config, "--test-phase") == DEVELOPMENT:
        return DEVELOPMENT
    if given and given != chosen:
        flag = config.getoption("--test-phase")
        source = "--test-phase" if flag else "TESTERKIT_TEST_PHASE"
        stop = "drop the flag" if flag else "unset TESTERKIT_TEST_PHASE"
        raise ConfigError(
            field="test_phase",
            problem=(
                f"{source} {given!r} conflicts with profile {get_active_profile_name()!r}, "
                f"which sets test_phase {chosen!r}"
            ),
            fix=f"{stop} (the profile picks the phase), give --test-phase development "
            "to run it without the phase's policies, or pick another profile",
        )
    return chosen


def _decide_phase_rules(config: pytest.Config) -> PhaseRules:
    """Decide where the run is saved and whose requirements apply."""
    passed = os.environ.get(PHASE_RULES_ENV)
    if passed and is_worker_mode():
        # A site runs under what its launch decided; it reads no setting again.
        return PhaseRules.model_validate_json(passed)

    requested = requested_test_phase(config)
    phase = requested or DEVELOPMENT
    project = config.stash.get(PROJECT_KEY, None) or load_project_defaults()
    file = config.stash.get(PROJECT_FILE_KEY, None)
    run_rehearsal = bool(config.getoption("--rehearse", default=False))
    if run_rehearsal:
        if typed_option(config, "--rehearse") is None:
            raise ConfigError(
                field="--rehearse",
                problem="--rehearse is for one launch and came from addopts",
                fix="type it on the command line, or set it in the launch request",
            )
        if typed_option(config, "--test-phase") == DEVELOPMENT:
            raise ConfigError(
                field="--rehearse",
                problem="--rehearse enforces a phase's policies and --test-phase development "
                "drops them",
                fix="give one of them",
            )
        if phase == DEVELOPMENT:
            raise ConfigError(
                field="--rehearse",
                problem="there is nothing to rehearse: this run is in development",
                fix="pick a profile or --test-phase for the phase to rehearse, or drop --rehearse",
            )
    return PhaseRules(
        requested=requested,
        phase=phase,
        run_rehearsal=run_rehearsal,
        requirements=policies_for(phase, project, file),
    )


def phase_rules(config: pytest.Config) -> PhaseRules:
    """The launch's phase decision, made once at the first call (session start) and kept on
    ``config.stash``: a later change to a setting or the environment does not move it."""
    stash = getattr(config, "stash", None)
    if stash is not None and _PHASE_RULES_KEY in stash:
        return stash[_PHASE_RULES_KEY]
    rules = _decide_phase_rules(config)
    if stash is not None:
        stash[_PHASE_RULES_KEY] = rules
    return rules


def current_test_phase(config: pytest.Config) -> str:
    """The phase the run is saved in."""
    return phase_rules(config).phase


def phase_line(config: pytest.Config) -> str:
    """One line saying which phase the run is going to."""
    rules = phase_rules(config)
    if rules.run_rehearsal:
        return f"testerkit: {rehearsal_line(rules.phase)}"
    return f"testerkit: phase {rules.phase!r}"


def skipped_finally_warning(version: tuple[object, ...] = sys.version_info) -> str | None:
    """The run header's warning on an interpreter where an interruption can skip a ``finally``
    (CPython issue #130279); ``None`` on any other. The one place that names the versions."""
    if sys.implementation.name != "cpython" or version[:2] != (3, 13):
        return None
    return (
        "testerkit: WARNING: on this Python an interruption (Ctrl-C, a step timeout) can skip a "
        "`finally` / `with` in the same function as a `while` loop; put safe states in fixture "
        "teardown or `cleanup:` steps; Python 3.12 or 3.14 avoid it"
    )


_MOCK_INSTRUMENTS_KEY: pytest.StashKey[bool] = pytest.StashKey()


def mocks_active(config: pytest.Config) -> bool:
    """The run's ``mock_instruments`` value: settled once per run, then only read (Y283).

    A site or an xdist worker takes the value the run that started it passed on. Any other
    process settles it, highest priority first:

    1. CLI flag: ``--mock-instruments`` (True) or ``--no-mock-instruments``
       (False). Either explicit flag wins.
    2. Env var ``TESTERKIT_MOCK_INSTRUMENTS``.
    3. The active profile's ``mock_instruments:``.
    4. ``testerkit.yaml: mock_instruments:`` (project default).
    5. ``False`` if nothing else set.

    Steps 2-5 are :func:`~testerkit.execution.profiles.mock_instruments_default`.

    Raises:
        ConfigError: a site or xdist worker that was passed no value.
    """
    settled = config.stash.get(_MOCK_INSTRUMENTS_KEY, None)
    if settled is None:
        cli = config.getoption("mock_instruments", default=None)
        if is_worker_mode() or hasattr(config, "workerinput"):
            settled = execution_mock_instruments()
            if settled is None:
                raise ConfigError(
                    field="mock_instruments",
                    problem="the run that started this process passed on no value",
                    fix="start the run with `pytest`",
                )
        elif cli is not None:
            settled = bool(cli)
        else:
            settled = mock_instruments_default(get_active_profile(), load_project_defaults())
        config.stash[_MOCK_INSTRUMENTS_KEY] = settled
    return settled


def is_multi_site_worker() -> bool:
    """Return True when this process is one of N>1 workers in a multi-site run."""
    return is_worker_mode() and launch_site_count() > 1


def is_xdist_worker_of_launched_session(config: pytest.Config) -> bool:
    """Return True in an xdist worker of a run that was launched with a session id.

    The launcher (``_TESTERKIT_SESSION_ID``) opened that session in the controller process;
    the workers attach to it, as the sites of a multi-site run attach to the orchestrator's.
    A worker is told by xdist's documented ``config.workerinput``, which belongs to the
    worker's own session (an inner pytester run or a child process started by a test does not
    have it, though it inherits the ``PYTEST_XDIST_WORKER`` variable). Plain ``pytest -n`` has
    no inherited id, and each of its processes keeps its own session.
    """
    return hasattr(config, "workerinput") and bool(os.environ.get("_TESTERKIT_SESSION_ID"))


def stream_site_index(config: pytest.Config | None = None) -> int | None:
    """The number of the site that this process's channel streams carry (Y218 (104), (106)): in
    a multi-site launch's worker and in a single-process run that selects one site
    (``--site=N``, given as *config*); ``None`` in every other process (plain pytest, a single-site
    run, an interactive ``connect()`` session)."""
    selected = config is not None and bool(config.getoption("--site", default=None))
    if not (is_multi_site_worker() or selected):
        return None
    return get_current_site_index()


def identity_prompts_allowed(config: pytest.Config) -> bool:
    """Whether a missing identity value may be asked for: not a collect-only run, and not a
    site worker (its orchestrator already asked). A serial is asked only where a policy
    requires it; a part number or revision whenever there are several to choose from."""
    return not config.getoption("--collect-only", default=False) and not is_worker_mode()


def ask_identity(
    config: pytest.Config,
    message: str,
    *,
    given_by: str,
    requirement: PolicyInForce | None = None,
    choices: list[str] | None = None,
    field: str | None = None,
) -> str | None:
    """Ask the operator for one identity value; ``None`` when nobody can be asked.

    Goes through :func:`testerkit.prompts.ask` (terminal or the operator UI's prompt), with
    pytest's output capture suspended so a terminal prompt is seen. Auto answers never
    supplies an identity value: with no operator to ask, the answer is ``None``. *field*
    names a non-serial input (part number, revision) so its recent answers come first.

    Under ``CI`` nothing can answer: the message says how to give the value up front
    (*given_by*) and which *requirement* asked for it.
    """
    prompt = PromptConfig(
        message=message,
        prompt_type="choice" if choices else "text",
        choices=choices,
    )
    try:
        answer = ask(prompt, field=field)
    except UnansweredInCIError as exc:
        why = f", and {requirement.describe()} asks for it" if requirement else ""
        raise UnansweredInCIError(
            field="prompt",
            problem=f"{message!r} is asked{why}: CI is set, so nothing would answer it",
            fix=f"pass {given_by} ({TESTERKIT_USE_AUTO_ANSWERS} never answers this)",
        ) from exc
    except PromptStoppedError:
        raise
    except (PromptUnavailableError, ConfigError):  # auto answers have none for this
        return None
    return str(answer).strip() if answer is not None else None
