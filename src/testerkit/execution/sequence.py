"""Resolve a sequence step's effective configuration.

A step's effective config is layered: the test's own code markers, then the
sequence's top-level defaults, then the step (§1.5; later wins). One function
merges the layers following Y79:

* ``limits``, ``params``, ``prompts``, ``auto_answers`` merge by key: a named entry
  replaces the inherited entry whole, a new name adds, ``name: null`` removes.
* ``sweeps``, ``mocks``, ``marks``, ``retry``, ``characteristics``, ``connections``
  and ``roles`` replace whole.

The sequence's own ``sweeps`` are not a default for its steps: they loop the whole
sequence, outermost (:func:`sequence_passes`), one pass per row.

The keyed merge is :func:`testerkit.store.merge_definition` (the rule ``base:`` uses).
Runner-neutral: the pytest plugin reads the code markers off the test and applies the
result as markers.
"""

from __future__ import annotations

import inspect
import itertools
import math
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, NamedTuple, TypeVar

from pydantic import BaseModel, Field, ValidationError

from testerkit.config_errors import ConfigError
from testerkit.data.models import Outcome
from testerkit.execution.sidecar import limit_characteristics
from testerkit.models.capability import (
    describe_values,
    describe_when,
    select_band,
    unsupplied_when_name,
)
from testerkit.models.part import PartDefinition
from testerkit.models.sequence import (
    CLEANUP_REQUIRES_FIX,
    CODE_STEPS,
    ActionStep,
    CallStep,
    CodeStep,
    PromptStep,
    SequenceConfig,
    SequenceLimit,
    Step,
    check_stand_in,
)
from testerkit.models.test_config import (
    GeneratorCall,
    MeasurementLimitConfig,
    ParamRef,
    PromptConfig,
    SequenceSweepEntry,
    SweepEntry,
    TestEntry,
    check_prompt_limits,
    is_param_ref,
    sweep_rows,
)
from testerkit.store import load_sequence, load_strict, merge_definition
from testerkit.utils import pending
from testerkit.utils.generators import generate

__all__ = [
    "CodeLayers",
    "SkipChoice",
    "SkipLayer",
    "called_sequence",
    "cascade",
    "check_auto_answer_names",
    "check_calls",
    "is_output_ref",
    "output_refs",
    "step_requires",
    "EffectiveStep",
    "check_declared_params",
    "check_declared_roles",
    "check_interface_value",
    "check_requires",
    "check_roles",
    "check_sequence",
    "check_when_names",
    "effective_step",
    "fixture_arguments",
    "NameLevel",
    "Names",
    "resolve_names",
    "step_level",
    "swept_names",
    "without_names",
    "plan_prompt_step",
    "plan_step",
    "replaced_values",
    "required_steps",
    "resolve_step_params",
    "skip_text",
    "sequence_loop",
    "sequence_passes",
    "stated_fields",
    "type_word",
    "sweep_definitions",
    "sweep_rows",
    "translate_roles",
    "unmet_requirement",
    "unused_params",
]

_KEYED_MAPS = ("limits", "params", "prompts", "auto_answers")
# Fields of a sequence or step that become TesterKit markers on the step's test item.
_ENTRY_FIELDS = (
    "limits",
    "sweeps",
    "mocks",
    "retry",
    "prompts",
    "characteristics",
    "connections",
)
_LAYER_FIELDS = (*_ENTRY_FIELDS, "params", "auto_answers", "marks", "roles")


def cascade(key: str, step: Any, profile: Any, sequence: Any, default: Any = None) -> Any:
    """The setting *key* (``on_fail``, ``on_error``, ``timeout_seconds``) in force for *step*.

    The one place that says the order: the step's own value (a profile's entry for the step is
    already laid over it), else the profile's top level, else the sequence's own default, else
    *default*. A place that does not write the key falls through to the next; a place that
    writes ``null`` clears what it would inherit, so *default* applies (Y218 (96)).
    """
    for source in (step, profile, sequence):
        if source is not None and key in source.model_fields_set:
            value = getattr(source, key)
            return default if value is None else value
    return default


@dataclass
class CodeLayers:
    """The configuration a step's test carries in code (its markers); the lowest layer.

    ``parametrize`` holds the test's ``@pytest.mark.parametrize`` layers: they apply unless
    the step states the same names under its ``params:`` or ``sweeps:``.
    """

    limits: dict[str, MeasurementLimitConfig] = field(default_factory=dict)
    prompts: dict[str, PromptConfig] = field(default_factory=dict)
    sweeps: list[SweepEntry] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    parametrize: list[SweepEntry] = field(default_factory=list)
    # The code could only be read in part: what depends on the rest is not checked.
    partial: bool = False


class EffectiveStep(BaseModel):
    """One step's merged configuration.

    ``entry`` carries the marker fields and ``marks``. A name the
    code declared but a layer removed with ``null`` is listed in ``removed_limits`` /
    ``removed_prompts`` so the runner can take it off the test's own markers.
    """

    entry: TestEntry
    params: dict[str, Any] = Field(default_factory=dict)
    auto_answers: dict[str, Any] = Field(default_factory=dict)
    roles: dict[str, str] = Field(default_factory=dict)
    # The params whose value took their name out of a weaker sweep.
    replaced: list[str] = Field(default_factory=list)
    # The sweep layers the plan stores: the entry's ``sweeps`` with generators as written.
    sweep_layers: list[dict[str, Any]] = Field(default_factory=list)
    # The same layers exactly as written (``{param:}`` kept), for the vector preview (Y196).
    written_sweep_layers: list[dict[str, Any]] = Field(default_factory=list)
    removed_limits: list[str] = Field(default_factory=list)
    removed_prompts: list[str] = Field(default_factory=list)


def _layer(model: BaseModel) -> dict[str, Any]:
    """The fields a sequence or step states, as the dict :func:`merge_definition` takes.

    A sequence's ``params`` are its interface (names with defaults), not values handed to
    a test, its ``sweeps`` loop the whole sequence and its ``roles`` are the vocabulary a step's
    ``roles:`` names, so only a step's are a layer.
    """
    names = (n for n in model.model_fields_set if n in _LAYER_FIELDS)
    return {
        name: getattr(model, name)
        for name in names
        if not (name in ("params", "sweeps", "roles") and isinstance(model, SequenceConfig))
    }


def stated_fields(sequence: SequenceConfig, step: CodeStep) -> set[str]:
    """The marker fields the sequence's defaults or *step* state.

    Each one replaces the test's own marker for that field.
    """
    return {*_layer(sequence), *_layer(step)} & set(_ENTRY_FIELDS)


def translate_roles(
    own: Mapping[str, str], role_maps: Sequence[Mapping[str, str]]
) -> dict[str, str]:
    """The roles a step's test names, taken through each enclosing call's ``roles:``.

    *own* is the step's ``roles:`` (test role name to a role of its sequence); *role_maps* are
    the ``roles:`` of the calls around it, innermost first, each mapping a callee role name to
    a role of the caller. A role no call mentions keeps its name.
    """
    names = {*own, *(key for role_map in role_maps for key in role_map)}
    translated: dict[str, str] = {}
    for name in names:
        target = own.get(name, name)
        for role_map in role_maps:
            target = role_map.get(target, target)
        if name in own or target != name:
            translated[name] = target
    return translated


def _nulled(sequence: SequenceConfig, step: CodeStep, field_name: str) -> set[str]:
    """Names a layer states as an explicit ``null`` in its *field_name* map."""
    names: set[str] = set()
    for model in (sequence, step):
        layer = _layer(model).get(field_name) or {}
        names.update(name for name, value in layer.items() if value is None)
    return names


# --- a fixed value against a sweep of the same name (Y218 (193)) ---


LayerT = TypeVar("LayerT", bound=SweepEntry | SequenceSweepEntry)


def swept_names(layers: Sequence[SweepEntry | SequenceSweepEntry]) -> set[str]:
    """Every name any of *layers* sweeps."""
    return {name for layer in layers for name in layer.root}


def without_names(layers: Sequence[LayerT], names: Collection[str]) -> list[LayerT]:
    """*layers* without *names*: the other names of a paired layer keep sweeping together, and
    a layer left with no name is gone."""
    out: list[LayerT] = []
    for layer in layers:
        kept = {name: values for name, values in layer.root.items() if name not in names}
        if kept:
            out.append(layer.model_copy(update={"root": kept}))
    return out


class NameLevel(NamedTuple):
    """One place that can give a name a fixed value or sweep it: the code, the step, or a
    profile's entry for the step. ``sweeps`` is ``None`` where the place states none."""

    values: Mapping[str, Any]
    sweeps: Sequence[SweepEntry | SequenceSweepEntry] | None


class Names(NamedTuple):
    """:func:`resolve_names`'s answer.

    ``lost``: names whose fixed value a sweep takes. ``replaced``: names whose value takes
    them out of a sweep. ``sweeps`` and ``parametrize``: what still sweeps.
    """

    lost: set[str]
    replaced: set[str]
    sweeps: list[Any]
    parametrize: list[SweepEntry]


def resolve_names(levels: Sequence[NameLevel], parametrize: Sequence[SweepEntry] = ()) -> Names:
    """A fixed value against a sweep of the same name (Y218 (193)): the one rule.

    *levels* are weakest first; *parametrize* is the code's ``@pytest.mark.parametrize``. The
    strongest place that states ``sweeps`` replaces the sweeps beneath it whole. A name's
    fixed value is its strongest one (``null`` removes it). The value wins over a sweep from a
    weaker place and takes only that name out of it; otherwise the sweep wins. A stated sweep
    also takes its names out of a ``parametrize``.
    """
    swept_at = max((i for i, lvl in enumerate(levels) if lvl.sweeps is not None), default=0)
    sweeps = list(levels[swept_at].sweeps or []) if levels else []
    values = {name: (i, v) for i, lvl in enumerate(levels) for name, v in lvl.values.items()}
    swept, parametrized = swept_names(sweeps), swept_names(parametrize)
    lost: set[str] = set()
    replaced: set[str] = set()
    for name, (i, value) in values.items():
        if value is None:
            continue
        if (name in swept and swept_at >= i) or (name in parametrized and i == 0):
            lost.add(name)
        elif name in swept | parametrized:
            replaced.add(name)
    return Names(
        lost,
        replaced,
        without_names(sweeps, replaced),
        without_names(parametrize, replaced | swept),
    )


def step_level(step: Any) -> NameLevel:
    """The level a sequence step, or a profile's entry for it, states."""
    stated = step.model_fields_set
    return NameLevel(getattr(step, "params", {}), step.sweeps if "sweeps" in stated else None)


def effective_step(
    sequence: SequenceConfig,
    step: CodeStep,
    code: CodeLayers | None = None,
    values: Mapping[str, Any] | None = None,
    role_maps: Sequence[Mapping[str, str]] = (),
    replaced_by_profile: Collection[str] = (),
) -> EffectiveStep:
    """Merge code, sequence defaults and *step*'s fields into one.

    *values* are this pass's sequence-loop values; they win over the declared defaults
    when a ``{param: name}`` in the step's sweeps or limits resolves. *code* is what the test's
    own markers carry: used for every field the sequence and the step do not state.
    *role_maps* are the ``roles:`` of the calls around a called sequence's step, innermost
    first. *replaced_by_profile* are the names a profile's fixed value took out of the step's
    sweeps (the step here already has the profile's entry laid over it). A merge error names
    the step.
    """
    code = code or CodeLayers()
    code_level = NameLevel(code.params, code.sweeps or None)
    names = resolve_names([code_level, step_level(step)], code.parametrize)
    step_layer = _layer(step)
    if "params" in step_layer:
        step_layer["params"] = {n: v for n, v in step.params.items() if n not in names.lost}
    if "sweeps" in step_layer:
        step_layer["sweeps"] = without_names(step.sweeps, names.replaced)
    code_params = {n: v for n, v in code.params.items() if n not in names.lost}
    code_sweeps = without_names(code.sweeps, names.replaced)
    code_layer: dict[str, Any] = {}
    if code.limits:
        code_layer["limits"] = dict(code.limits)
    if code.prompts:
        code_layer["prompts"] = dict(code.prompts)
    if code_sweeps:
        code_layer["sweeps"] = code_sweeps
    if code_params:
        code_layer["params"] = code_params
    try:
        merged = merge_definition(code_layer, _layer(sequence), _KEYED_MAPS)
        merged = merge_definition(merged, step_layer, _KEYED_MAPS)
    except ConfigError as exc:
        raise ConfigError(
            file=exc.file,
            line=exc.line,
            field=f"{step.where}.{exc.field}" if exc.field else f"{step.where}",
            problem=exc.problem,
            fix=exc.fix,
        ) from exc
    defaults = {**sequence.params, **(values or {})}
    merged["limits"] = _resolve_limits(step, merged.get("limits", {}), defaults)
    _check_auto_answers(step, merged.get("prompts", {}), code.partial)
    try:
        check_prompt_limits(merged.get("prompts", {}), merged.get("limits", {}))
    except ConfigError as exc:
        raise ConfigError(
            field=f"{step.where}.{exc.field}" if exc.field else f"{step.where}",
            problem=exc.problem,
            fix=exc.fix,
        ) from exc
    sweeps = _resolve_sweeps(merged.get("sweeps", []), defaults)
    stated_sweeps = sweep_definitions(merged.get("sweeps", []), defaults)
    # ``@pytest.mark.parametrize`` layers stand beside the step's sweeps.
    kept = names.parametrize
    sweeps = [*kept, *sweeps]
    sweep_layers = [*(dict(layer.root) for layer in kept), *stated_sweeps]
    written_sweep_layers = [
        *(dict(layer.root) for layer in kept),
        *sweep_definitions(merged.get("sweeps", []), None),
    ]
    entry = TestEntry.model_validate(
        {
            **{
                name: merged[name]
                for name in _ENTRY_FIELDS
                if name != "sweeps" and merged.get(name) is not None
            },
            "marks": merged.get("marks") or [],
        }
    )
    entry = entry.model_copy(update={"sweeps": sweeps})
    return EffectiveStep(
        entry=entry,
        params=merged.get("params", {}),
        auto_answers=merged.get("auto_answers", {}),
        roles=translate_roles(merged.get("roles", {}), role_maps),
        replaced=sorted(
            {n for n, v in merged.get("params", {}).items() if v is not None}
            & (names.replaced | set(replaced_by_profile))
        ),
        sweep_layers=sweep_layers,
        written_sweep_layers=written_sweep_layers,
        removed_limits=sorted(
            (set(code.limits) | _nulled(sequence, step, "limits")) - set(entry.limits)
        ),
        removed_prompts=sorted(
            (set(code.prompts) | _nulled(sequence, step, "prompts")) - set(entry.prompts)
        ),
    )


def _resolve_limits(
    step: CodeStep, limits: Mapping[str, Any], defaults: Mapping[str, Any]
) -> dict[str, MeasurementLimitConfig]:
    """Each limit with its ``{param: name}`` bounds and characteristic read from *defaults*.

    The result is plain limit entries, checked as such: a param that is not a number where
    a bound is, or a bound shape the entry does not allow, is an error naming the step.
    """
    resolved: dict[str, MeasurementLimitConfig] = {}
    for name, limit in limits.items():
        if not isinstance(limit, SequenceLimit):
            resolved[name] = limit
            continue
        try:
            data = _substitute(limit.model_dump(exclude_unset=True), defaults)
            resolved[name] = MeasurementLimitConfig.model_validate(data)
        except ValidationError as exc:
            raise ConfigError(
                field=f"{step.where}.limits.{name}",
                problem=f"limit {name!r} of step {step.name!r} is not valid once its params are "
                f"read: {exc.errors()[0]['msg']}",
                fix="give the param a value the limit can use (a number for a bound)",
            ) from exc
    return resolved


def _substitute(value: Any, defaults: Mapping[str, Any]) -> Any:
    """*value* with every ``{param: name}`` replaced by the param's value."""
    if is_param_ref(value):
        return defaults[value["param"]]
    if isinstance(value, dict):
        return {key: _substitute(item, defaults) for key, item in value.items()}
    if isinstance(value, list):
        return [_substitute(item, defaults) for item in value]
    return value


def _check_auto_answers(step: CodeStep, prompts: Mapping[str, PromptConfig], partial: bool) -> None:
    """Each stand-in the step states names a prompt the step has, and a choice among its choices."""
    for key, answer in step.auto_answers.items():
        prompt = prompts.get(key)
        if prompt is None and partial:
            continue
        if prompt is None:
            raise ConfigError(
                field=f"{step.where}.auto_answers.{key}",
                problem=(
                    f"step {step.name!r}: `auto_answers` names `{key}`, which is no prompt of it"
                ),
                fix=f"name one of the step's prompts: {', '.join(sorted(prompts)) or 'none'}",
            )
        check_stand_in(step.name, prompt, answer)


# --- params: the sequence's interface, `{param: name}` references, delivery to a test ---


def _walk_refs(value: Any) -> Iterator[str]:
    """Every param name referenced anywhere inside *value* (``{param: name}`` or ``ParamRef``)."""
    if isinstance(value, ParamRef):
        yield value.param
    elif isinstance(value, GeneratorCall):
        yield from _walk_refs(value.args)
    elif isinstance(value, (SweepEntry, SequenceSweepEntry)):
        yield from _walk_refs(value.root)
    elif is_param_ref(value):
        yield value["param"]
    elif isinstance(value, SequenceLimit):
        yield from _walk_refs(value.model_dump(exclude_unset=True))
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_refs(item)


def _step_refs(step: Step) -> Iterator[str]:
    yield from _walk_refs(step.params)
    yield from _walk_refs(step.sweeps)
    if not isinstance(step, (CallStep, PromptStep)):
        yield from _walk_refs(step.limits)


def _stand_in_refs(step: Step) -> Iterator[str]:
    """The names a step's stand-in answers (``auto_answer`` / ``auto_answers``) take as params."""
    if isinstance(step, PromptStep):
        yield from _walk_refs(step.auto_answer)
    elif isinstance(step, CODE_STEPS):
        yield from _walk_refs(step.auto_answers)


def _sequence_refs(sequence: SequenceConfig) -> dict[str, Iterator[str]]:
    """The refs in each of the sequence's own fields that accept ``{param: name}``, by field."""
    return {
        "sweeps": _walk_refs(sequence.sweeps),
        "limits": _walk_refs(sequence.limits),
        "auto_answers": _walk_refs(sequence.auto_answers),
    }


def check_declared_params(sequence: SequenceConfig, file: Path) -> None:
    """A sequence's own sweeps and its steps may reference only names it declares.

    A prompt step's stand-in answers may also take the step's own params and sweep keys; a test
    step's take only those.
    """
    declared = sorted(sequence.params)
    layers: list[tuple[str, Iterator[str], set[str]]] = [
        (field, refs, set()) for field, refs in _sequence_refs(sequence).items()
    ]
    for step in sequence.all_steps:
        layers.append((f"{step.where}", _step_refs(step), set()))
        own = {*step.params, *(key for layer in step.sweeps for key in layer.root)}
        if isinstance(step, PromptStep):
            layers.append((f"{step.where}.auto_answer", _stand_in_refs(step), own))
            continue
        # A test step's stand-in reads only the step's own params and sweep keys.
        for name in _stand_in_refs(step):
            if name not in own:
                listed = ", ".join(sorted(own)) if own else "none"
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.auto_answers",
                    problem=f"`{{param: {name}}}` is not a param of step {step.name!r}",
                    fix=(
                        f"a test step's stand-in reads the step's own `params:` and sweeps "
                        f"({listed}); pass it on with `params: {{{name}: {{param: {name}}}}}`"
                    ),
                )
    for where, refs, own in layers:
        for name in refs:
            if name not in sequence.params and name not in own:
                listed = ", ".join(declared) if declared else "none declared"
                raise ConfigError(
                    file=file,
                    field=where,
                    problem=f"`{{param: {name}}}` is not a declared param of this sequence",
                    fix=f"declare `{name}` under the sequence's `params:`; declared: {listed}",
                )


def check_auto_answer_names(
    sequence: SequenceConfig, file: Path, prompt_names: Collection[str]
) -> None:
    """Each sequence-level ``auto_answers:`` key names a prompt step or one of *prompt_names*."""
    known = {step.name for step in sequence.all_steps if isinstance(step, PromptStep)}
    known.update(prompt_names)
    for key in sequence.auto_answers:
        if key not in known:
            raise ConfigError(
                file=file,
                field=f"auto_answers.{key}",
                problem=f"`auto_answers` names `{key}`, which is no prompt in this sequence",
                fix=f"name one of: {', '.join(sorted(known)) or 'none'}",
            )


def unused_params(sequence: SequenceConfig) -> list[str]:
    """Declared sequence params that no step or field of the sequence itself references."""
    used = {name for refs in _sequence_refs(sequence).values() for name in refs}
    for step in sequence.all_steps:
        used.update(_step_refs(step))
        used.update(_stand_in_refs(step))
    return sorted(set(sequence.params) - used)


# --- sweeps: rows, the sequence loop, the vector preview ---


def _with_file(error: ConfigError, file: Path) -> ConfigError:
    """*error* carrying *file*, when it does not name one."""
    if error.file is not None:
        return error
    return ConfigError(
        file=file, line=error.line, field=error.field, problem=error.problem, fix=error.fix
    )


def sequence_loop(sequence: SequenceConfig, file: Path) -> list[SweepEntry]:
    """The sequence's own sweeps, resolved; every key must be a declared param."""
    try:
        entries = _resolve_sweeps(sequence.sweeps, sequence.params)
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    for entry in entries:
        for name in entry.root:
            if name not in sequence.params:
                declared = ", ".join(sorted(sequence.params)) or "none declared"
                raise ConfigError(
                    file=file,
                    field=f"sweeps.{name}",
                    problem=f"`{name}` is looped by the sequence but is not a declared param",
                    fix=f"declare `{name}` under the sequence's `params:`; declared: {declared}",
                )
    return entries


def sequence_passes(sequence: SequenceConfig, file: Path) -> list[dict[str, Any]]:
    """One row per pass of the sequence: its own ``sweeps`` (one empty row when it has none)."""
    return sweep_rows(sequence_loop(sequence, file))


def check_when_names(
    step: str,
    limits: Mapping[str, MeasurementLimitConfig | None],
    vectors: Sequence[Mapping[str, Any]],
    file: Path,
    params: Mapping[str, Any] | None = None,
    *,
    where: str,
    parts: Sequence[PartDefinition] = (),
    own: Collection[str] = (),
    maybe: Collection[str] = (),
) -> list[str]:
    """Every ``when:`` name of a limit's bands has a value source; no planned vector is in a gap.

    The planned *vectors* (the sequence loop's keys and the step's sweeps) and the step's
    *params* supply the names (Y22). A planned vector that no band holds, with no fallback
    on the limit, is a load error (Y23).

    The names of a part characteristic's bands are checked the same way for each limit in
    *own* (the entries of this step, not the sequence's defaults, which also reach steps that
    never measure them) that reads one. *parts* are the parts the run can be of: an error when
    none of those that have the characteristic fits, else a returned note. *maybe* are names
    only the run can tell are supplied (the test's fixtures).
    """
    params = params or {}
    supplied = set(params)
    supplied |= {key for row in vectors for key in row}
    notes: list[str] = []
    no_source = (
        f"has no value source: no param or sweep of step `{step}` and no loop of the "
        "sequence supplies it"
    )
    for limit_name, cfg in limits.items():
        if cfg is None:
            continue
        for char_id in sorted(limit_characteristics(limit_name, cfg)) if limit_name in own else ():
            declaring = [part for part in parts if char_id in part.characteristics]
            missing = [
                (part.id, key)
                for part in declaring
                if (
                    key := unsupplied_when_name(
                        part.characteristics[char_id].bands, supplied | set(maybe)
                    )
                )
                is not None
            ]
            if not missing:
                continue
            part_id, key = missing[0]
            problem = f"`when:` name `{key}` of characteristic `{char_id}` in part `{part_id}`"
            if len(missing) < len(declaring):
                notes.append(
                    f"not judged: step {step}: {problem} has no value source here; another "
                    "part's bands fit, so it is checked when a run of that part measures"
                )
                continue
            raise ConfigError(
                file=file,
                field=f"{where}.limits.{limit_name}",
                problem=f"{problem} {no_source}",
                fix=f"give `{key}` as a param or sweep of the step, or fix the part's name",
            )
        if not cfg.bands:
            continue
        field = f"{where}.limits.{limit_name}.bands"
        key = unsupplied_when_name(cfg.bands, supplied)
        if key is not None:
            raise ConfigError(
                file=file,
                field=field,
                problem=f"`when:` name `{key}` {no_source}",
                fix=(
                    f"give `{key}` as a param or sweep of the step, loop it in the "
                    "sequence, or remove it from `when:`"
                ),
            )
        if cfg.has_direct_policy():
            continue
        for row in vectors:
            if select_band(cfg.bands, {**params, **row}) is None:
                applies = ", ".join(describe_when(band.when) for band in cfg.bands)
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"no band of limit `{limit_name}` holds the planned vector "
                        f"{describe_values({**params, **row})}; the bands apply when: {applies}"
                    ),
                    fix="add a band whose `when:` covers it, or give the limit its own low/high",
                )
    return notes


def plan_step(
    sequence: SequenceConfig,
    step: CodeStep,
    code: CodeLayers,
    values: Mapping[str, Any],
    file: Path,
    role_maps: Sequence[Mapping[str, str]] = (),
    replaced_by_profile: Collection[str] = (),
    parts: Sequence[PartDefinition] = (),
    maybe: Collection[str] = (),
) -> tuple[EffectiveStep, list[dict[str, Any]], list[str]]:
    """One step in one pass: its effective configuration, the rows of its own sweeps, and
    the notes of the limit check.

    *values* is the pass's row of the sequence's loop. The planned vectors (that row plus
    each sweep row) are checked against the step's limit bands. *role_maps* are the
    ``roles:`` of the calls around the step, innermost first.
    """
    try:
        effective = effective_step(sequence, step, code, values, role_maps, replaced_by_profile)
        rows = sweep_rows(effective.entry.sweeps)
        params = _resolved_params(effective.params, sequence, values)
        notes = (
            []  # a name may come from code that was not read
            if code.partial
            else check_when_names(
                step.name,
                effective.entry.limits,
                [{**values, **row} for row in rows],
                file,
                params,
                parts=parts,
                own=_own_limits(sequence, step, code),
                maybe=maybe,
                where=step.where,
            )
        )
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    return effective, rows, notes


def _own_limits(sequence: SequenceConfig, step: CodeStep, code: CodeLayers) -> set[str]:
    """The limit names that are this step's own: its entries, and its test's markers where the
    sequence's defaults do not replace them."""
    return set(step.limits) | (set(code.limits) - set(sequence.limits))


def plan_prompt_step(
    sequence: SequenceConfig,
    step: PromptStep,
    values: Mapping[str, Any],
    file: Path,
    parts: Sequence[PartDefinition] = (),
    maybe: Collection[str] = (),
) -> tuple[dict[str, Any], list[SweepEntry]]:
    """One prompt step in one pass: its resolved params and its own sweep layers.

    The prompt's ``limit:`` is checked against the planned vectors (the rows of the
    layers) like a ``limits:`` entry.
    """
    try:
        layers = _resolve_sweeps(step.sweeps, {**sequence.params, **values})
        rows = sweep_rows(layers)
        params = _resolved_params(step.params, sequence, values)
        if step.prompt.limit is not None:
            check_when_names(
                step.name,
                {step.name: step.prompt.limit},
                [{**values, **row} for row in rows],
                file,
                params,
                parts=parts,
                own={step.name},
                maybe=maybe,
                where=step.where,
            )
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    return params, layers


def replaced_values(
    effective: EffectiveStep, sequence: SequenceConfig, values: Mapping[str, Any]
) -> dict[str, Any]:
    """The values that took a name out of a sweep, for the vectors of a test that walks them
    (an ``{output:}`` stays one until the run gets there)."""
    raw = {name: effective.params[name] for name in effective.replaced}
    return _resolved_params(raw, sequence, values)


def _resolved_params(
    params: Mapping[str, Any], sequence: SequenceConfig, values: Mapping[str, Any]
) -> dict[str, Any]:
    """A step's params with every ``{param: name}`` replaced by its value."""
    defaults = {**sequence.params, **values}
    return {name: _resolve(raw, defaults) for name, raw in params.items()}


def _code_key(step: CodeStep) -> str:
    """The key that names what a code step runs: ``test`` or ``action``."""
    return "action" if isinstance(step, ActionStep) else "test"


def fixture_arguments(func: Callable[..., Any]) -> set[str]:
    """The arguments of a step's function with no default: fixtures, which may be parametrized
    where the file cannot show it."""
    try:
        parameters = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return set()
    return {name for name, p in parameters.items() if p.default is inspect.Parameter.empty}


def takes_verify(func: Callable[..., Any]) -> bool:
    """Whether a step's function asks for the ``verify`` fixture."""
    try:
        return "verify" in inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False


def action_judges_text(name: str, *, takes_verify: bool) -> str:
    """The warning for an ``action:`` step whose code judges: its verdict counts."""
    what = "takes `verify`, so it judges" if takes_verify else "judged (an `assert` or a `verify`)"
    return (
        f"action {name!r} {what}; the verdict counts. "
        "Use `test:` for a step that judges, or remove the judging from the code"
    )


def check_sequence(
    sequence: SequenceConfig,
    file: Path,
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]] | None = None,
    station_roles: Collection[str] | None = None,
    station: str = "",
    profile_roles: Mapping[str, str] | None = None,
    profile: str = "",
    parts: Sequence[PartDefinition] = (),
) -> list[str]:
    """Resolve and check a sequence; the preview lines of each swept step.

    A step's lines are one per loop level (``vin(3) = [3, 4, 5]``; paired names in
    parentheses), outermost first (the sequence's own loop, then the step's sweeps, code layer
    included), then the total (``6 vectors = vin(3) × load(2)``). Where the passes differ, the
    level has a line per value and the total is a sum (``8 vectors = 3 (top=2) + 5 (top=4)``).
    Every pass is planned as the run plans it.

    *load_test* finds a step's test and the configuration its markers carry (a
    ``LookupError`` means it does not resolve); without it only the file itself is checked.
    *station_roles* are the roles of the station *station*; a step's ``roles:`` and the
    sequence's own ``roles:`` are checked against them, and without them those are not checked.
    *profile_roles* is the profile's ``roles:`` adapter (named *profile*), applied as the run
    applies it. *parts* are the project's parts, for the condition names of their bands.
    """
    check_declared_roles(sequence, station_roles, station, file, profile, profile_roles)
    check_declared_params(sequence, file)
    check_requires(sequence, file)
    check_calls(sequence, file)
    passes = _passes(sequence, file)
    loop_written = sweep_definitions(sequence.sweeps, None)
    previews: list[str] = []
    prompt_names: set[str] = set()
    all_read = True
    for step in sequence.all_steps:
        if isinstance(step, PromptStep):
            vectors: list[_Vectors] = []
            for p in passes:
                _, layers = plan_prompt_step(p.sequence, step, p.row, file, parts)
                vectors.append(_Vectors(p.above, layers))
            previews.extend(
                _preview(step.name, vectors, [*loop_written, *sweep_definitions(step.sweeps, None)])
            )
            continue
        if isinstance(step, CallStep):
            previews.extend(
                _call_previews(step, passes, file, file, load_test, loop_written, step.name, parts)
            )
            continue
        func: Callable[..., Any] | None = None
        code = CodeLayers()
        if load_test is not None:
            try:
                func, code = load_test(step)
            except LookupError as exc:
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.{_code_key(step)}",
                    problem=(
                        f"step {step.name!r} runs {step.test!r}, which does not resolve ({exc})"
                    ),
                    fix="use `path/to/file.py::function` or `package.module::function`",
                ) from exc
        all_read = all_read and not code.partial
        vectors = []
        notes: list[str] = []
        written: list[dict[str, Any]] = []
        for p in passes:
            effective, _, pass_notes = plan_step(
                p.sequence,
                step,
                code,
                p.row,
                file,
                parts=parts,
                maybe=fixture_arguments(func) if func is not None else (),
            )
            if func is not None:
                resolve_step_params(
                    step,
                    p.sequence,
                    func,
                    effective.params,
                    file,
                    p.row,
                    # A param may replace a sweep that was not read.
                    effective.params if code.partial else effective.replaced,
                )
            check_roles(sequence, step, effective.roles, station_roles, file)
            notes.extend(pass_notes)
            prompt_names.update(effective.entry.prompts)
            written = effective.written_sweep_layers
            vectors.append(_Vectors(p.above, effective.entry.sweeps))
        if isinstance(step, ActionStep) and func is not None and takes_verify(func):
            previews.append(f"warning: {action_judges_text(step.name, takes_verify=True)}")
        previews.extend(dict.fromkeys(notes))
        if not code.partial:
            previews.extend(_preview(step.name, vectors, [*loop_written, *written]))
    if all_read:
        check_auto_answer_names(sequence, file, prompt_names)
    return previews


class _Pass(NamedTuple):
    """One pass of a sequence: the sequence as this pass runs it, the pass's row of its own
    loop, and each loop level above its steps with the row it is at."""

    sequence: SequenceConfig
    row: dict[str, Any]
    above: tuple[tuple[SweepEntry, dict[str, Any]], ...]


class _Vectors(NamedTuple):
    """A step's vectors in one pass: the loop levels above it and its own sweep layers."""

    above: tuple[tuple[SweepEntry, dict[str, Any]], ...]
    own: Sequence[SweepEntry]


def _level_rows(
    layers: Sequence[SweepEntry],
) -> Iterator[tuple[tuple[SweepEntry, dict[str, Any]], ...]]:
    """Every row of *layers*, each level kept apart."""
    return itertools.product(*([(layer, row) for row in sweep_rows([layer])] for layer in layers))


def _passes(
    sequence: SequenceConfig,
    file: Path,
    above: tuple[tuple[SweepEntry, dict[str, Any]], ...] = (),
) -> list[_Pass]:
    return [
        _Pass(sequence, {k: v for _, row in levels for k, v in row.items()}, (*above, *levels))
        for levels in _level_rows(sequence_loop(sequence, file))
    ]


def _call_previews(
    call: CallStep,
    passes: Sequence[_Pass],
    caller_file: Path,
    run_file: Path,
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]] | None,
    above_written: Sequence[Mapping[str, Any]],
    path: str,
    parts: Sequence[PartDefinition],
) -> list[str]:
    """The preview lines of a call step and of the called sequence's steps.

    A step's chain is the enclosing sequence's levels, each calling level's, the callee's own
    loop, then the step's own, outermost first. Only steps that loop somewhere get lines.
    *run_file* is the sequence the run is of, which a value error names.
    """
    callee, callee_file = load_called(call, caller_file)
    check_declared_params(callee, callee_file)
    check_requires(callee, callee_file)
    vectors: list[_Vectors] = []
    inner: list[_Pass] = []
    for p in passes:
        effective, _, layers = called_sequence(p.sequence, call, callee, p.row, run_file)
        vectors.append(_Vectors(p.above, layers))
        for levels in _level_rows(layers):
            row = {k: v for _, level in levels for k, v in level.items()}
            row_sequence = effective.model_copy(update={"params": {**effective.params, **row}})
            inner.extend(_passes(row_sequence, callee_file, (*p.above, *levels)))
    written = [*above_written, *sweep_definitions(call.sweeps, None)]
    previews = _preview(path, vectors, written)
    written = [*written, *sweep_definitions(callee.sweeps, None)]
    for step in callee.all_steps:
        name = f"{path}/{step.name}"
        if isinstance(step, CallStep):
            previews.extend(
                _call_previews(step, inner, callee_file, run_file, load_test, written, name, parts)
            )
            continue
        vectors = []
        counted = True
        if isinstance(step, PromptStep):
            own_written = sweep_definitions(step.sweeps, None)
            for p in inner:
                _, layers = plan_prompt_step(p.sequence, step, p.row, run_file, parts)
                vectors.append(_Vectors(p.above, layers))
        else:
            func: Callable[..., Any] | None = None
            code = CodeLayers()
            if load_test is not None:
                try:
                    func, code = load_test(step)
                except LookupError:
                    continue  # the callee's own check reports it
            counted = not code.partial
            if isinstance(step, ActionStep) and func is not None and takes_verify(func):
                previews.append(f"warning: {action_judges_text(name, takes_verify=True)}")
            own_written = []
            for p in inner:
                effective_child, _, _ = plan_step(
                    p.sequence,
                    step,
                    code,
                    p.row,
                    run_file,
                    parts=parts,
                    maybe=fixture_arguments(func) if func is not None else (),
                )
                if func is not None:
                    resolve_step_params(
                        step,
                        p.sequence,
                        func,
                        effective_child.params,
                        run_file,
                        p.row,
                        effective_child.params if code.partial else effective_child.replaced,
                    )
                own_written = effective_child.written_sweep_layers
                vectors.append(_Vectors(p.above, effective_child.entry.sweeps))
        if counted:
            previews.extend(_preview(name, vectors, [*written, *own_written]))
    return previews


def _show(value: Any) -> str:
    """A value as written in YAML flow style; a list past five values keeps its first three
    and last two."""
    if isinstance(value, list):
        shown = [_show(v) for v in value]
        if len(shown) > 5:
            shown = [*shown[:3], "...", *shown[-2:]]
        return f"[{', '.join(shown)}]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_show(v)}" for k, v in value.items()) + "}"
    return repr(value) if isinstance(value, str) else str(value)


def _paired(shown: Sequence[str]) -> str:
    """One shown value, or the paired values of one level in parentheses."""
    return shown[0] if len(shown) == 1 else f"({', '.join(shown)})"


_SHOWN_PASSES = 6


def _level_line(layer: SweepEntry, written: Mapping[str, Any]) -> tuple[str, str]:
    """One loop level's label (``vin(3)``) and its line: the definition as written, then the
    resolved values when they differ from it."""
    names = list(layer.root)
    size = len(sweep_rows([layer]))
    label = f"{names[0]}({size})" if len(names) == 1 else f"({', '.join(names)})({size})"
    as_written = _paired([_show(written[n]) for n in names])
    resolved = _paired([_show(layer.root[n]) for n in names])
    if as_written == resolved:
        return label, f"{label} = {as_written}"
    return label, f"{label} = {as_written} = {resolved}"


def _preview(
    name: str, passes: Sequence[_Vectors], definitions: Sequence[Mapping[str, Any]]
) -> list[str]:
    """The preview of a step from its vectors in each pass (no loop levels: no lines).

    One line per loop level (keys of one layer are paired, shown in parentheses with the
    count), then the total with the levels joined by ``×``. A level whose values differ
    between passes has a line for each, and the total is then a sum, each term naming the
    values of the outer levels that make it differ. *definitions* are the levels exactly as
    written (``{param:}`` kept, generators not expanded), one per level.
    """
    chains = [[*(layer for layer, _ in p.above), *p.own] for p in passes]
    if not chains or not chains[0]:
        return []
    values = [[layer.root for layer in chain] for chain in chains]
    differs = [j for j in range(len(chains[0])) if any(v[j] != values[0][j] for v in values)]

    def tag(at: int, kept: Sequence[int]) -> str:
        above = passes[at].above
        return ", ".join(f"{k}={_show(v)}" for i in kept for k, v in above[i][1].items())

    def determines(kept: Sequence[int]) -> bool:
        seen: dict[str, list[Any]] = {}
        return all(seen.setdefault(tag(at, kept), v) == v for at, v in enumerate(values))

    # The outer levels whose values decide what differs, inner ones dropped first.
    kept = list(range(min(differs[-1], len(passes[0].above)))) if differs else []
    for level in reversed(kept.copy()):
        rest = [i for i in kept if i != level]
        if determines(rest):
            kept = rest

    lines: list[str] = []
    labels: list[str] = []
    for j, written in enumerate(definitions):
        if j not in differs:
            label, line = _level_line(chains[0][j], written)
            labels.append(label)
            lines.append(f"{name}: {line}")
            continue
        shown = list(
            dict.fromkeys(
                f"{_level_line(chain[j], written)[1]} ({tag(at, kept)})"
                for at, chain in enumerate(chains)
            )
        )
        lines.extend(f"{name}: {line}" for line in shown[:_SHOWN_PASSES])
        if len(shown) > _SHOWN_PASSES:
            lines.append(f"{name}: … ({len(shown)} passes)")

    counts: dict[str, int] = {}
    for at, p in enumerate(passes):
        key = tag(at, kept)
        counts[key] = counts.get(key, 0) + len(sweep_rows(p.own))
    if differs:
        total = sum(counts.values())
        terms = [f"{count} ({key})" for key, count in counts.items()]
        if len(terms) > _SHOWN_PASSES:
            terms = [*terms[:_SHOWN_PASSES], f"… ({len(terms)} passes)"]
        how = " + ".join(terms)
    else:
        total = math.prod(len(sweep_rows([layer])) for layer in chains[0])
        how = " × ".join(labels)
    noun = "vector" if total == 1 else "vectors"
    lines.append(f"{name}: {total} {noun} = {how}")
    return lines


def is_output_ref(value: Any) -> bool:
    """``{output: step_name}``: a one-key mapping naming an earlier prompt step."""
    return isinstance(value, dict) and set(value) == {"output"}


def _walk_outputs(value: Any) -> Iterator[str]:
    if is_output_ref(value):
        yield value["output"]
    elif isinstance(value, (SweepEntry, SequenceSweepEntry)):
        yield from _walk_outputs(value.root)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk_outputs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_outputs(item)


def output_refs(step: Step) -> list[str]:
    """The prompt steps a test step's ``params:`` take an answer from (``{output: name}``)."""
    if not isinstance(step, CODE_STEPS):
        return []
    return list(dict.fromkeys(_walk_outputs(step.params)))


def step_requires(step: Step) -> list[str]:
    """What a step requires: its ``requires:`` plus every ``{output:}`` it uses (implied)."""
    return [*step.requires, *(n for n in output_refs(step) if n not in step.requires)]


def _check_output_places(step: Step, file: Path) -> None:
    """``{output: name}`` is a whole value of a test step's ``params:``, and nowhere else."""
    misplaced = [*_walk_outputs(step.sweeps)]
    if isinstance(step, CODE_STEPS):
        for value in step.params.values():
            if not is_output_ref(value):
                misplaced.extend(_walk_outputs(value))
    else:
        misplaced.extend(_walk_outputs(step.params))
    if misplaced:
        raise ConfigError(
            file=file,
            field=f"{step.where}",
            problem=(
                f"step {step.name!r}: `{{output: {misplaced[0]}}}` is a whole value of a test "
                "step's `params:`, not part of a sweep, a nested value, or a prompt or call step"
            ),
            fix="take the answer in a test step: `params: {<arg>: {output: <step>}}`; "
            "to hand it into a called sequence, take it in a test step there",
        )


def _check_outputs(sequence: SequenceConfig, file: Path) -> None:
    """Every ``{output: name}`` names an earlier prompt step that has no sweeps of its own."""
    by_name = {step.name: step for step in sequence.all_steps}
    for step in sequence.all_steps:
        _check_output_places(step, file)
    for step in sequence.all_steps:
        for name in output_refs(step):
            source = by_name.get(name)
            field = f"{step.where}.params"
            if source is None:
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=f"step {step.name!r} takes `{{output: {name}}}`, which is not a step",
                    fix=f"name one of the sequence's prompt steps: "
                    f"{', '.join(n for n, s in by_name.items() if isinstance(s, PromptStep))}",
                )
            if not isinstance(source, PromptStep):
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=f"`{{output: {name}}}` names {name!r}, which is not a prompt step",
                    fix="only a prompt step has an answer to take",
                )
            if source.sweeps:
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"`{{output: {name}}}` names a prompt step that has its own `sweeps:`, "
                        "so it has no single answer"
                    ),
                    fix="ask it once, or put the loop in a called sequence",
                )


SkipLayer = Literal["sequence", "profile"]


class SkipChoice(NamedTuple):
    """What a layer says about one step's ``skip:``: the file that said it and the value.

    A ``True`` or a reason skips the step; ``False`` is a stated un-skip, which also lifts the
    test function's own ``@pytest.mark.skip``.
    """

    layer: SkipLayer
    name: str
    value: bool | str

    @property
    def skips(self) -> bool:
        """Whether this choice skips the step (a stated ``False`` does not)."""
        return bool(self.value)

    @property
    def text(self) -> str:
        """The recorded reason."""
        return skip_text(self.layer, self.name, self.value)


def skip_text(layer: SkipLayer, name: str, value: bool | str) -> str:
    """The recorded reason: ``skipped by <layer> <name>`` plus ``: <reason>`` when given."""
    return f"skipped by {layer} {name}" + (f": {value}" if isinstance(value, str) else "")


def check_requires(sequence: SequenceConfig, file: Path) -> None:
    """Every step a ``requires:`` names exists, comes earlier, and forms no cycle.

    Names resolve among the sequence's own steps (the step's own level). A step that takes
    ``{output: name}`` requires ``name`` as well. A required step that is skipped is not an
    error: the steps that require it are skipped at run time.
    """
    names = [step.name for step in sequence.all_steps]
    position = {name: i for i, name in enumerate(names)}
    _check_outputs(sequence, file)
    for step in sequence.cleanup:
        if output_refs(step):
            raise ConfigError(
                file=file,
                field=f"cleanup.{step.name}.params",
                problem=(
                    f"cleanup step {step.name!r} takes `{{output: {output_refs(step)[0]}}}`, "
                    "which makes it wait for that step; every cleanup step runs, whether or "
                    "not another step did"
                ),
                fix=CLEANUP_REQUIRES_FIX,
            )
    for step in sequence.all_steps:
        for required in step_requires(step):
            if required not in position:
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.requires",
                    problem=f"step {step.name!r} requires {required!r}, which is not a step",
                    fix=f"name one of the sequence's steps: {', '.join(names)}",
                )
    graph = {step.name: step_requires(step) for step in sequence.all_steps}
    for name in names:
        cycle = _cycle_through(name, graph)
        if cycle:
            raise ConfigError(
                file=file,
                field=f"{next(s for s in sequence.all_steps if s.name == name).where}.requires",
                problem=f"`requires:` forms a cycle: {' -> '.join(cycle)}",
                fix="remove one of the requirements so the steps can run in order",
            )
    for step in sequence.all_steps:
        for required in step_requires(step):
            if position[required] > position[step.name]:
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.requires",
                    problem=(
                        f"step {step.name!r} requires {required!r}, which comes later in the "
                        "sequence"
                    ),
                    fix=f"move {required!r} above {step.name!r}, or remove the requirement",
                )


# --- calls: a step that runs another sequence ---


def load_called(call: CallStep, file: Path) -> tuple[SequenceConfig, Path]:
    """The sequence a call step runs: ``<id>.yaml`` in the calling sequence's folder."""
    path = file.parent / f"{call.sequence}.yaml"
    if not pending.is_file(path):
        ids = sorted(p.stem for p in pending.glob(file.parent, "*.yaml"))
        raise ConfigError(
            file=file,
            field=f"{call.where}.sequence",
            problem=(
                f"step {call.name!r} calls sequence {call.sequence!r}, which is not a file here"
            ),
            fix=f"name a sequence beside this one: {', '.join(ids)}",
        )
    return load_strict(load_sequence, path), path


def _swept_names(entries: Sequence[SequenceSweepEntry]) -> list[str]:
    return [name for entry in entries for name in entry.root]


def check_calls(sequence: SequenceConfig, file: Path, chain: Sequence[str] = ()) -> None:
    """Every call names a sequence, its params and sweep keys are the callee's declared names,
    and no sequence calls itself, directly or through others.
    """
    chain = (*chain, sequence.id)
    for step in sequence.all_steps:
        if not isinstance(step, CallStep):
            continue
        if step.sequence in chain:
            cycle = " -> ".join([*chain[chain.index(step.sequence) :], step.sequence])
            raise ConfigError(
                file=file,
                field=f"{step.where}.sequence",
                problem=f"sequences call each other in a cycle: {cycle}",
                fix="remove one of the calls",
            )
        callee, path = load_called(step, file)
        declared = ", ".join(sorted(callee.params)) or "none declared"
        for where, names in (("params", list(step.params)), ("sweeps", _swept_names(step.sweeps))):
            for name in names:
                if name not in callee.params:
                    raise ConfigError(
                        file=file,
                        field=f"{step.where}.{where}.{name}",
                        problem=(
                            f"step {step.name!r} passes `{name}`, which `{step.sequence}` "
                            "does not declare"
                        ),
                        fix=f"use one of its params: {declared}",
                    )
        for name, value in step.params.items():
            problem = check_interface_value(name, value, callee.params.get(name))
            if problem is not None:
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.params.{name}",
                    problem=f"step {step.name!r}: {problem}",
                    fix=f"pass `{name}` a {type_word(callee.params[name])}, "
                    f"or change `{name}`'s default in `{step.sequence}`",
                )
        if sequence.roles:
            for name, target in step.roles.items():
                if target not in sequence.roles:
                    raise ConfigError(
                        file=file,
                        field=f"{step.where}.roles.{name}",
                        problem=f"`{target}` is not a role of the sequence",
                        fix=f"use one of the sequence's roles: {', '.join(sorted(sequence.roles))}",
                    )
        if callee.roles:
            for name in step.roles:
                if name not in callee.roles:
                    raise ConfigError(
                        file=file,
                        field=f"{step.where}.roles.{name}",
                        problem=(
                            f"step {step.name!r} maps `{name}`, which `{step.sequence}` "
                            "does not declare as a role"
                        ),
                        fix=f"use one of its roles: {', '.join(sorted(callee.roles))}",
                    )
        check_calls(callee, path, chain)


def called_sequence(
    caller: SequenceConfig,
    call: CallStep,
    callee: SequenceConfig,
    values: Mapping[str, Any],
    file: Path,
) -> tuple[SequenceConfig, dict[str, str], list[SweepEntry]]:
    """The callee as this call runs it, the call's ``roles:``, and its sweeps.

    The callee's params take the call's ``params``; nothing else of the call reaches inside
    it, and the caller's own sequence-level defaults do not flow in. *values* are the
    caller's pass row, which ``{param: name}`` in the call resolves against.
    """
    try:
        defaults = {**caller.params, **values}
        passed = {name: _resolve(raw, defaults) for name, raw in call.params.items()}
        layers = _resolve_sweeps(call.sweeps, defaults)
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    effective = callee.model_copy(update={"params": {**callee.params, **passed}})
    return effective, dict(call.roles), layers


def _cycle_through(start: str, graph: Mapping[str, list[str]]) -> list[str] | None:
    """The first cycle that leads back to *start* by following ``requires:``, or None."""
    trail = [start]

    def walk(name: str) -> bool:
        for required in graph[name]:
            if required == start:
                trail.append(start)
                return True
            if required not in trail:
                trail.append(required)
                if walk(required):
                    return True
                trail.pop()
        return False

    return trail if walk(start) else None


def required_steps(graph: Mapping[str, Sequence[str]], names: Collection[str]) -> set[str]:
    """Every step *names* require, transitively (not *names* themselves unless required).

    *graph* maps a step's name to the names it ``requires:``.
    """
    needed: set[str] = set()
    pending = [required for name in names for required in graph.get(name, [])]
    while pending:
        name = pending.pop()
        if name not in needed:
            needed.add(name)
            pending.extend(graph.get(name, []))
    return needed


def unmet_requirement(
    requires: Sequence[str], outcome_of: Callable[[str], Outcome | None]
) -> str | None:
    """Why a step cannot run: the first requirement that did not pass, or None.

    *outcome_of* gives a step's rolled-up outcome in this run (None = it recorded none). A
    requirement is met when it passed or ran without a verdict (DONE); anything else, a
    skipped requirement included, means the step is skipped.
    """
    for name in requires:
        outcome = outcome_of(name)
        if outcome in (Outcome.PASSED, Outcome.DONE):
            continue
        if outcome is None:
            what = "did not run"
        elif outcome in (Outcome.FAILED, Outcome.ERRORED):
            what = outcome.value
        else:
            what = f"was {outcome.value}"
        return f"requires {name!r}, which {what}"
    return None


def check_roles(
    sequence: SequenceConfig,
    step: CodeStep,
    roles: Mapping[str, str],
    station_roles: Collection[str] | None,
    file: Path,
) -> None:
    """A step's ``roles:`` target is a role of its sequence when the sequence declares roles;
    the *roles* it ends up with (taken through the calls around it) are roles of the station."""
    declared = sequence.roles
    for test_role, target in step.roles.items():
        if declared and target not in declared:
            raise ConfigError(
                file=file,
                field=f"{step.where}.roles.{test_role}",
                problem=f"`{target}` is not a role of the sequence",
                fix=f"use one of the sequence's roles: {', '.join(sorted(declared))}",
            )
    if station_roles is None:
        return
    for test_role, target in roles.items():
        if target not in station_roles:
            raise ConfigError(
                file=file,
                field=f"{step.where}.roles.{test_role}",
                problem=f"`{target}` is not a role of the station",
                fix=f"use one of the station's roles: {', '.join(sorted(station_roles)) or 'none'}",
            )


def check_declared_roles(
    sequence: SequenceConfig,
    station_roles: Collection[str] | None,
    station: str,
    file: Path,
    profile: str = "",
    profile_roles: Mapping[str, str] | None = None,
) -> None:
    """Every role the sequence declares is a role of the station (roles bind by name).

    A profile's ``roles:`` map a declared role to the station role it is bound to (*profile*
    names it); the error then names the profile, whose mapping is what to change.
    """
    if station_roles is None:
        return
    mapping = profile_roles or {}
    for role in (*sequence.roles, *(r for r in sequence.reserve if r not in sequence.roles)):
        target = mapping.get(role, role)
        key = "roles" if role in sequence.roles else "reserve"
        if target in station_roles:
            continue
        has = ", ".join(sorted(station_roles))
        if role in mapping:
            raise ConfigError(
                file=file,
                field=key,
                problem=(
                    f"`{role}` -> `{target}` (profile `{profile}` `roles:`) is not a role of "
                    f"station {station!r}"
                ),
                fix=(
                    f"change `{role}: {target}` under `roles:` in profile `{profile}` to one of "
                    f"the station's roles ({has}), or add `{target}` to the station's instruments"
                ),
            )
        raise ConfigError(
            file=file,
            field=key,
            problem=f"`{role}` is not a role of station {station!r}",
            fix=(
                f"add `{role}` to the station's instruments, or remove it from the "
                f"sequence's `{key}:` (the station has: {has})"
            ),
        )


def _resolve(value: Any, defaults: Mapping[str, Any]) -> Any:
    """Replace ``{param: name}`` references by the param's value, then expand generators."""
    if isinstance(value, ParamRef):
        return defaults[value.param]
    if isinstance(value, GeneratorCall):
        return generate(value.name, _resolve(value.args, defaults))
    if is_param_ref(value):
        return defaults[value["param"]]
    if isinstance(value, dict):
        return {k: _resolve(v, defaults) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, defaults) for v in value]
    return value


def _resolve_sweeps(
    sweeps: Sequence[SweepEntry | SequenceSweepEntry], defaults: Mapping[str, Any]
) -> list[SweepEntry]:
    """Resolve every reference in the sweeps before anything expands."""
    resolved: list[SweepEntry] = []
    for entry in sweeps:
        dims: dict[str, Any] = {}
        for arg, values in entry.root.items():
            try:
                value = _resolve(values, defaults)
            except ConfigError as exc:
                raise ConfigError(field=f"sweeps.{arg}", problem=exc.problem, fix=exc.fix) from exc
            if not isinstance(value, list):
                raise ConfigError(
                    field=f"sweeps.{arg}",
                    problem=f"the values of `{arg}` resolve to {value!r}, not a list",
                    fix="a `{param: name}` that supplies a whole sweep list must hold a list",
                )
            dims[arg] = value
        try:
            resolved.append(SweepEntry.model_validate(dims))
        except ValidationError as exc:
            message = exc.errors()[0]["msg"].removeprefix("Value error, ")
            problem, _, fix = message.rpartition(". ")
            raise ConfigError(field="sweeps", problem=problem, fix=fix) from exc
    return resolved


def sweep_definitions(
    sweeps: Sequence[SweepEntry | SequenceSweepEntry], defaults: Mapping[str, Any] | None
) -> list[dict[str, Any]]:
    """The sweep layers as the plan stores them: ``{param:}`` resolved, generators as written.

    A generator stays its ``{linear: {...}}`` mapping (arguments resolved); it is expanded
    only when a record is built, with the same generators :func:`_resolve` uses. With
    *defaults* ``None`` nothing is resolved: the layers exactly as the file writes them
    (``{param: name}`` kept), which the vector preview shows first (Y196).
    """
    layers: list[dict[str, Any]] = []
    for entry in sweeps:
        layer: dict[str, Any] = {}
        for arg, values in entry.root.items():
            if defaults is None:
                layer[arg] = _as_written(values)
            elif isinstance(values, GeneratorCall):
                layer[arg] = {values.name: _resolve(values.args, defaults)}
            else:
                layer[arg] = _resolve(values, defaults)
        layers.append(layer)
    return layers


def _as_written(value: Any) -> Any:
    """*value* as the file writes it: ``{param: name}`` kept, generators unexpanded."""
    if isinstance(value, ParamRef):
        return {"param": value.param}
    if isinstance(value, GeneratorCall):
        return {value.name: _as_written(value.args)}
    if isinstance(value, dict):
        return {k: _as_written(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_as_written(v) for v in value]
    return value


def type_word(value: Any) -> str:
    """The kind of a value, in the words a config author uses."""
    if isinstance(value, bool):
        return "true/false"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "text"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "mapping"
    return type(value).__name__


def check_interface_value(name: str, value: Any, default: Any) -> str | None:
    """The problem with *value* for the sequence param *name* whose interface default is
    *default* (the type is inferred from the default, Y54), or ``None``.

    A ``{param:}`` / ``{output:}`` reference is read at run time, and a param without a
    default has no type to check.
    """
    if default is None or is_param_ref(value) or is_output_ref(value):
        return None
    if _type_ok(value, default):
        return None
    return (
        f"`{name}` is {value!r} ({type_word(value)}), but the interface default "
        f"{default!r} makes it a {type_word(default)}"
    )


def _type_ok(value: Any, default: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def resolve_step_params(
    step: CodeStep,
    sequence: SequenceConfig,
    func: Callable[..., Any],
    params: Mapping[str, Any],
    file: Path,
    values: Mapping[str, Any] | None = None,
    replaced: Collection[str] = (),
) -> dict[str, Any]:
    """The values a step hands to its test: constants or resolved ``{param: name}``.

    *params* are the step's effective params (:attr:`EffectiveStep.params`: the test's own
    ``testerkit_params`` marker under the step's). *values* are this pass's sequence-loop
    values, which win over the declared defaults. A name the test has no argument for, or a
    value whose type differs from the argument's code default, is a :class:`ConfigError`.
    """
    arguments = inspect.signature(func).parameters
    accepted = ", ".join(arguments) or "none"
    resolved: dict[str, Any] = {}
    for name, raw in params.items():
        field = f"{step.where}.params.{name}"
        if name not in arguments:
            # A value that replaced a sweep reaches a test walking `vectors` in its vectors.
            if name in replaced and "vectors" in arguments:
                continue
            raise ConfigError(
                file=file,
                field=field,
                problem=f"`{step.test}` has no argument `{name}`",
                fix=f"use one of its arguments: {accepted}",
            )
        value = _resolve(raw, {**sequence.params, **(values or {})})
        default = arguments[name].default
        # An ``{output:}`` is an earlier prompt's answer, known only when the run gets there.
        if (
            default is not inspect.Parameter.empty
            and default is not None
            and not is_output_ref(value)
        ):
            if not _type_ok(value, default):
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"{value!r} is a {type(value).__name__}, but the test's default for "
                        f"`{name}` ({default!r}) is a {type(default).__name__}"
                    ),
                    fix=f"give `{name}` a {type(default).__name__}",
                )
        resolved[name] = value
    return resolved
