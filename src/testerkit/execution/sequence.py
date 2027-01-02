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
import os
import re
import unittest
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager, nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, TypeVar
from unittest import mock

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from testerkit.config_errors import (
    ConfigError,
    raise_all,
)
from testerkit.data.models import Outcome
from testerkit.execution.connections import (
    ConnectionResolutionError,
    declared_connections,
    function_misfit,
)
from testerkit.execution.limits import band_gap_error, derive_limit
from testerkit.execution.prompt_images import check_prompt_pictures
from testerkit.execution.sidecar import (
    bare_tolerance,
    bare_tolerance_error,
    callable_read,
    characteristics_read,
    check_characteristic_units,
    limit_characteristics,
    unknown_characteristic_error,
    unknown_characteristics,
)
from testerkit.models.capability import (
    describe_values,
    describe_when,
    select_band,
    unsupplied_when_name,
)
from testerkit.models.config_problem import config_error_from_validation, warning_line
from testerkit.models.names_and_units import get_project_root, near_condition_name
from testerkit.models.part import PartDefinition
from testerkit.models.sequence import (
    CLEANUP_REQUIRES_FIX,
    CODE_STEPS,
    ActionStep,
    CodeStep,
    PromptStep,
    SequenceConfig,
    SequenceLimit,
    SequenceStepConfig,
    Step,
    TestStepConfig,
    check_auto_answer,
)
from testerkit.models.test_config import (
    FixtureConnection,
    FixtureDefinition,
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

if TYPE_CHECKING:
    from testerkit.execution.profile_steps import Layer

__all__ = [
    "CODE_FIELDS",
    "CodeLayers",
    "InCode",
    "UNREAD_MARK",
    "in_force",
    "LevelValues",
    "StepVectors",
    "SweepLevel",
    "VectorTerm",
    "unfilled_arguments",
    "UnsetParam",
    "unset_params",
    "without_unset",
    "without_unset_call",
    "without_unset_loop",
    "unknown_sweep",
    "SkipChoice",
    "SkipLayer",
    "called_sequence",
    "cascade",
    "check_auto_answer_names",
    "check_calls",
    "is_output_ref",
    "output_refs",
    "param_refs",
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
    "step_test_error",
    "kind_phrase",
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
    """The setting *key* (``on_fail``, ``on_error``) in force for *step*, and the order of a
    sequence's ``timeout_seconds``: the value on the call (*step*; ``None`` for the run's own
    sequence), else the profile's (the run's own only), else the one at the top of the sequence.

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

    limits: dict[str, MeasurementLimitConfig | None] = field(default_factory=dict)
    prompts: dict[str, PromptConfig] = field(default_factory=dict)
    sweeps: list[SweepEntry] = field(default_factory=list)
    params: dict[str, Any] = field(default_factory=dict)
    parametrize: list[SweepEntry] = field(default_factory=list)
    characteristics: list[str] = field(default_factory=list)
    # The code could only be read in part: what depends on the rest is not checked.
    partial: bool = False
    # The fixtures the test can ask for, as far as the files show; a run asks pytest.
    fixtures: frozenset[str] = frozenset()
    # What the markers give for the fields a run reads off the test's item: retry, mocks,
    # connections.
    stated: dict[str, Any] = field(default_factory=dict)
    # The fields of CODE_FIELDS that the code may set in a way that cannot be read, each with
    # the ``file:line`` of the marker, empty where that is not known.
    unread: dict[str, str] = field(default_factory=dict)
    # Whether the test carries ``@pytest.mark.skip``.
    skipped: bool = False
    # The limits that only a marker of the module or the class states, so several tests get them.
    shared_limits: frozenset[str] = frozenset()
    # Whether it carries ``skipif``, whose condition only a run decides.
    may_skip: bool = False

    def in_code(self, name: str) -> InCode:
        """What the markers give for one of CODE_FIELDS: known, not set, or not readable."""
        for held in (name, "parametrize") if name == "sweeps" else (name,):
            if held in self.unread:
                return InCode(unread=self.unread[held])
        if name in ("retry", "connections", "mocks"):
            found = self.stated.get(name)
        elif name == "sweeps":
            found = self.sweeps or self.parametrize
        else:
            found = getattr(self, name)
        return InCode(value=found or None)


CODE_FIELDS = (
    "retry",
    "connections",
    "sweeps",
    "parametrize",  # sweeps too, but a step's stated sweeps do not replace them
    "limits",
    "mocks",
    "prompts",
    "params",
)


class InCode(NamedTuple):
    """What a test's markers give for a field. Both ``None``: they give nothing."""

    value: Any = None
    unread: str | None = None  # where the marker that cannot be read is


UNREAD_MARK = "testerkit:unread"
"""Stands for the arguments of a marker that is computed in code."""


# The connections of each site of each of the project's fixtures, one set per site.
ConnectionSets = Sequence[Mapping[str, FixtureConnection]]


class StepWarning(BaseModel):
    """A warning about one step. ``step`` is named as in :class:`StepVectors`; ``argument`` is
    the argument of its test that gets no value, empty for a warning about something else."""

    model_config = ConfigDict(frozen=True)

    step: str
    problem: str
    fix: str
    argument: str = ""
    # The key in the file, when it is not ``steps.<step>``.
    field: str = ""
    # For a warning about what the test's own markers write: the test and the key in them.
    in_test: str = ""
    # A note, which an editor shows as it shows a warning: ``validate`` prints it on its own.
    note: bool = False

    def line(self) -> str:
        """The line ``validate`` prints."""
        return warning_line(self.problem, self.fix, self.in_test)


class LevelValues(BaseModel):
    """One level as one set of outer values gives it: ``text`` is the values as the preview
    writes them, ``outer`` the outer values that give these (none where no pass differs)."""

    count: int
    text: str
    outer: dict[str, Any] = Field(default_factory=dict)


class SweepLevel(BaseModel):
    """One loop level of a step; paired names share it. ``count`` is ``None`` when the passes
    differ, and ``shown`` then has one entry for each set of values."""

    names: list[str]
    count: int | None
    shown: list[LevelValues]


class VectorTerm(BaseModel):
    """The vectors the passes with these outer values make together."""

    count: int
    outer: dict[str, Any]


class StepVectors(BaseModel):
    """How many vectors a step has, and from which levels, outermost first.

    ``step`` is the step's name, after its callers' names inside a call. ``total`` is ``None``
    when the count is not known because the step's code could only be read in part. ``terms``
    has the parts of the total where the passes differ.
    """

    step: str
    total: int | None
    levels: list[SweepLevel] = Field(default_factory=list)
    terms: list[VectorTerm] = Field(default_factory=list)

    def lines(self) -> list[str]:
        """The preview ``validate`` prints; none for a step that loops nowhere."""
        if not self.levels:
            return []
        lines: list[str] = []
        labels: list[str] = []
        for level in self.levels:
            if level.count is not None:
                (values,) = level.shown
                labels.append(_label(level.names, level.count))
                lines.append(f"{self.step}: {labels[-1]} = {values.text}")
                continue
            shown = list(
                dict.fromkeys(
                    f"{_label(level.names, v.count)} = {v.text} ({_tag(v.outer)})"
                    for v in level.shown
                )
            )
            lines.extend(f"{self.step}: {line}" for line in shown[:_SHOWN_PASSES])
            if len(shown) > _SHOWN_PASSES:
                lines.append(f"{self.step}: … ({len(shown)} passes)")
        if any(level.count is None for level in self.levels):
            terms = [f"{term.count} ({_tag(term.outer)})" for term in self.terms]
            if len(terms) > _SHOWN_PASSES:
                terms = [*terms[:_SHOWN_PASSES], f"… ({len(terms)} passes)"]
            how = " + ".join(terms)
        else:
            how = " × ".join(labels)
        noun = "vector" if self.total == 1 else "vectors"
        lines.append(f"{self.step}: {self.total} {noun} = {how}")
        return lines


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
    # The names the sequence, the step or a profile states a limit (or ``null``) for.
    file_limits: list[str] = Field(default_factory=list)
    # The names the step (a profile's entry laid over it included) states a limit for.
    step_limits: list[str] = Field(default_factory=list)
    # For each name in ``file_limits``, what each file layer states, the replaced ones too.
    limit_layers: dict[str, list[MeasurementLimitConfig | None]] = Field(default_factory=dict)
    # The names whose limit is stated only at the top of the step's sequence.
    default_limits: list[str] = Field(default_factory=list)


def _layer_entries(
    step: CodeStep,
    name: str,
    layers: Sequence[Mapping[str, Any]],
    defaults: Mapping[str, Any],
) -> list[MeasurementLimitConfig | None]:
    """The entries that `layers`, the weakest first, state for `name`, params read; ``None``
    for a ``null``. An entry that a stronger one replaced and whose params give no limit keeps
    what it states as written."""
    entries: list[MeasurementLimitConfig | None] = []
    for layer in layers:
        if name not in layer:
            continue
        entry = layer[name]
        if entry is not None:
            try:
                entry = _resolve_limits(step, {name: entry}, defaults)[name]
            except (ConfigError, KeyError):
                pass
        entries.append(entry)
    return entries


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


def step_test_error(step: CodeStep, exc: ConfigError, file: Path) -> ConfigError:
    """*exc*, raised by the markers of the step's test, as an error of the sequence file."""
    return ConfigError(
        file=file,
        field=f"{step.where}.{_code_key(step)}",
        problem=f"{exc.field}: {exc.problem}" if exc.field else exc.problem,
        fix=exc.fix,
    )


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
    merged, names, step_layer = _merged(sequence, step, code)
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
    sweeps = _step_sweeps(step, merged.get("sweeps", []), defaults)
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
    file_limits: list[str] = sorted(
        {*(_layer(sequence).get("limits") or {}), *step_layer.get("limits", {})}
    )
    layers = [
        _layer(sequence).get("limits") or {},
        *step._under_limits,
        step_layer.get("limits", {}),
    ]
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
        file_limits=file_limits,
        limit_layers={name: _layer_entries(step, name, layers, defaults) for name in file_limits},
        step_limits=sorted(n for n, v in step_layer.get("limits", {}).items() if v is not None),
        default_limits=sorted(
            set(_layer(sequence).get("limits") or {}).difference(
                step_layer.get("limits", {}), *step._under_limits
            )
        ),
        removed_limits=sorted(
            (set(code.limits) | _nulled(sequence, step, "limits")) - set(entry.limits)
        ),
        removed_prompts=sorted(
            (set(code.prompts) | _nulled(sequence, step, "prompts")) - set(entry.prompts)
        ),
    )


def _merged(
    sequence: SequenceConfig, step: Step, code: CodeLayers
) -> tuple[dict[str, Any], Names, dict[str, Any]]:
    """The code, the sequence's defaults and the step's fields laid over each other, the
    values not yet read; who won between a fixed value and a sweep; and the step's own layer."""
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
        # A code ``null`` is no entry here; the removed limits carry it.
        code_layer["limits"] = {n: v for n, v in code.limits.items() if v is not None}
    if code.prompts:
        code_layer["prompts"] = dict(code.prompts)
    if code_sweeps:
        code_layer["sweeps"] = code_sweeps
    if code_params:
        code_layer["params"] = code_params
    try:
        merged = merge_definition(code_layer, _layer(sequence), _KEYED_MAPS)
        # A profile's ``null`` over the step's own value has removed it already.
        for field_name, name in step._taken:
            if field_name in step_layer and name not in merged.get(field_name, {}):
                step_layer[field_name] = {
                    n: v for n, v in step_layer[field_name].items() if n != name
                }
        merged = merge_definition(merged, step_layer, _KEYED_MAPS)
    except ConfigError as exc:
        raise ConfigError(
            file=exc.file,
            line=exc.line,
            field=f"{step.where}.{exc.field}" if exc.field else f"{step.where}",
            problem=exc.problem,
            fix=exc.fix,
        ) from exc
    return merged, names, step_layer


def in_force(sequence: SequenceConfig, step: Step, code: CodeLayers) -> dict[str, Any]:
    """What a run of *step* has of each field that a test's markers can give too, by name,
    ``{param:}`` not yet read. Two steps that give the same here run the same.

    *sequence* holds the defaults above the step; *step* has a profile's entry laid over it
    already. A ``null`` limit or prompt stays, as it records without judging.
    """
    merged, names, _ = _merged(sequence, step, code)
    stated = stated_fields(sequence, step) if isinstance(step, CODE_STEPS) else set()
    beneath = {**code.stated, "characteristics": code.characteristics}
    for name, value in beneath.items():
        if name not in stated and value:
            merged[name] = getattr(TestEntry.model_validate({name: value}), name)
    for name, removed in (("limits", code.limits), ("prompts", code.prompts)):
        nulls = {n for n, v in removed.items() if v is None}
        if isinstance(step, CODE_STEPS):
            nulls |= _nulled(sequence, step, name)
        if missing := nulls - set(merged.get(name) or {}):
            merged[name] = {**(merged.get(name) or {}), **dict.fromkeys(missing)}
    params = merged.get("params") or {}
    merged["params"] = {n: v for n, v in params.items() if v is not None and n not in names.lost}
    merged["sweeps"] = [*names.parametrize, *(merged.get("sweeps") or [])]
    if (retry := merged.get("retry")) is not None and not retry.max_retries:
        del merged["retry"]
    return {name: value for name, value in merged.items() if value not in (None, [], {})}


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
            error = config_error_from_validation(exc, None)
            if error.field:  # the same message as for a value written as is
                raise ConfigError(
                    field=f"{step.where}.limits.{name}.{error.field}",
                    problem=error.problem,
                    fix=error.fix,
                ) from exc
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
    """Each auto answer of the step names a prompt it has, and a choice among its choices."""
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
        check_auto_answer(step.name, prompt, answer)


# --- params: the sequence's interface, `{param: name}` references, delivery to a test ---


def param_refs(value: Any) -> Iterator[str]:
    """Every param name referenced anywhere inside *value* (``{param: name}`` or ``ParamRef``)."""
    if isinstance(value, ParamRef):
        yield value.param
    elif isinstance(value, GeneratorCall):
        yield from param_refs(value.args)
    elif isinstance(value, (SweepEntry, SequenceSweepEntry)):
        yield from param_refs(value.root)
    elif is_param_ref(value):
        yield value["param"]
    elif isinstance(value, SequenceLimit):
        yield from param_refs(value.model_dump(exclude_unset=True))
    elif isinstance(value, dict):
        for item in value.values():
            yield from param_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from param_refs(item)


def _step_refs(step: Step) -> Iterator[str]:
    yield from param_refs(step.params)
    yield from param_refs(step.sweeps)
    if not isinstance(step, (SequenceStepConfig, PromptStep)):
        yield from param_refs(step.limits)


def _auto_answer_refs(step: Step) -> Iterator[str]:
    """The names a step's auto answers (``auto_answer`` / ``auto_answers``) take as params."""
    if isinstance(step, PromptStep):
        yield from param_refs(step.auto_answer)
    elif isinstance(step, CODE_STEPS):
        yield from param_refs(step.auto_answers)


def _sequence_refs(sequence: SequenceConfig) -> dict[str, Iterator[str]]:
    """The refs in each of the sequence's own fields that accept ``{param: name}``, by field."""
    return {
        "sweeps": param_refs(sequence.sweeps),
        "limits": param_refs(sequence.limits),
        "auto_answers": param_refs(sequence.auto_answers),
    }


def check_declared_params(sequence: SequenceConfig, file: Path) -> None:
    """A sequence's own sweeps and its steps may reference only names it declares.

    A prompt step's auto answers may also take the step's own params and sweep keys; a test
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
            layers.append((f"{step.where}.auto_answer", _auto_answer_refs(step), own))
            continue
        # A test step's auto answer reads only the step's own params and sweep keys.
        for name in _auto_answer_refs(step):
            if name not in own:
                listed = ", ".join(sorted(own)) if own else "none"
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.auto_answers",
                    problem=f"`{{param: {name}}}` is not a param of step {step.name!r}",
                    fix=(
                        f"a test step's auto answer reads the step's own `params:` and sweeps "
                        f"({listed}); pass it on with `params: {{{name}: {{param: {name}}}}}`"
                    ),
                )
    for where, refs, own in layers:
        for name in refs:
            if name not in sequence.params and name not in own:
                listed = ", ".join(declared) if declared else "none declared"
                error = ConfigError(
                    file=file,
                    field=where,
                    problem=f"`{{param: {name}}}` is not a declared param of this sequence",
                    fix=f"declare `{name}` under the sequence's `params:`; declared: {listed}",
                )
                error.param_ref = name
                raise error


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


def unused_param_text(name: str) -> str:
    """The warning for a declared param that nothing references, as a run and the check say it."""
    return f"param `{name}` is declared but no step uses it"


def unused_params(sequence: SequenceConfig) -> list[str]:
    """Declared sequence params that no step or field of the sequence itself references."""
    used = {name for refs in _sequence_refs(sequence).values() for name in refs}
    for step in sequence.all_steps:
        used.update(_step_refs(step))
        used.update(_auto_answer_refs(step))
    return sorted(set(sequence.params) - used)


# --- a param that no value reaches ---


class UnsetParam(NamedTuple):
    """A param that no value reaches. *file* and *field* are where it is missing, and *called*
    is the sequence that declares it when a call is what leaves it out. *limit* names the
    limits at the top of the sequence that refer to it, when only they bring it to a step:
    whether the step's test uses such a limit is not known before it runs."""

    name: str
    file: Path
    field: str
    called: str = ""
    limit: str = ""

    @property
    def said(self) -> str:
        of = f" of `{self.called}`" if self.called else ""
        return f"`{self.name}`{of} has no value"

    @property
    def fix(self) -> str:
        if self.called:
            return f"pass it under this step's `params:`, or give it a value in `{self.called}`"
        return "give it a value here, or pass it from the sequence that calls this one"

    def _by_limit(self, applies_to: str) -> str:
        noun, verb, it = (
            ("limits", "use", "apply") if "," in self.limit else ("limit", "uses", "applies")
        )
        return (
            f"{self.said}; the {noun} {_quoted(self.limit.split(', '))} at the top of the "
            f"sequence {verb} it and {it} to {applies_to}"
        )

    def error(self, steps: Sequence[str]) -> ConfigError:
        """What stops a run in which *steps* would run."""
        noun, verb = ("step", "needs") if len(steps) == 1 else ("steps", "need")
        named = f"{noun} {_quoted(steps)}"
        return ConfigError(
            file=self.file,
            field=self.field,
            problem=self._by_limit(named) if self.limit else f"{self.said}; {named} {verb} it",
            fix=self.fix,
        )

    def of_step(self) -> str:
        """What ``validate`` warns an editor of at one of the steps."""
        if self.limit:
            return self._by_limit("this step")
        return f"{self.said}, so this step can't run until it has one"

    def problem(self, steps: Sequence[str]) -> str:
        """What ``validate`` notes of *steps*."""
        noun, it = ("step", "it has") if len(steps) == 1 else ("steps", "they have")
        if self.limit:
            return self._by_limit(f"{noun} {_quoted(steps)}")
        return f"{self.said}, so {noun} {_quoted(steps)} can't run until {it} one"

    def note(self, steps: Sequence[str]) -> str:
        """The line ``validate`` prints."""
        return f"note: {self.field}: {self.problem(steps)}; {self.fix}"


def _quoted(names: Sequence[str]) -> str:
    return ", ".join(f"`{name}`" for name in names)


def unset_params(sequence: SequenceConfig, file: Path) -> dict[str, UnsetParam]:
    """The params that *sequence* declares without a value."""
    return {
        name: UnsetParam(name, file, f"params.{name}")
        for name, value in sequence.params.items()
        if value is None
    }


def _needs(value: Any, unset: Mapping[str, UnsetParam]) -> list[UnsetParam]:
    """The params of *unset* that *value* refers to."""
    return list(dict.fromkeys(unset[name] for name in param_refs(value) if name in unset))


def _without_unset_loops(
    sweeps: Sequence[LayerT], unset: Mapping[str, UnsetParam]
) -> tuple[list[LayerT], dict[str, UnsetParam], list[UnsetParam]]:
    """A loop around steps (a sequence's or a call's ``sweeps``): the layers that have their
    values, the names that the others loop and so leave without one, and what those miss."""
    kept: list[LayerT] = []
    lost: dict[str, UnsetParam] = {}
    around: list[UnsetParam] = []
    for layer in sweeps:
        if found := _needs(layer, unset):
            around.extend(found)
            lost.update(dict.fromkeys(layer.root, found[0]))
        else:
            kept.append(layer)
    return kept, lost, around


def without_unset_loop(
    sequence: SequenceConfig, unset: Mapping[str, UnsetParam]
) -> tuple[SequenceConfig, dict[str, UnsetParam], list[UnsetParam]]:
    """*sequence* without the loops of its own that miss a value, so that it can be planned;
    the params its steps still miss; and what every one of its steps needs for those loops.

    A param that the sequence sweeps has its values from there.
    """
    kept, lost, around = _without_unset_loops(sequence.sweeps, unset)
    looped = swept_names(kept)
    inside = {name: one for name, one in unset.items() if name not in looped}
    inside.update((name, one) for name, one in lost.items() if name in sequence.params)
    if around:
        sequence = sequence.model_copy(update={"sweeps": kept})
    return sequence, inside, around


def without_unset_call(
    call: SequenceStepConfig,
    callee: SequenceConfig,
    unset: Mapping[str, UnsetParam],
    file: Path,
) -> tuple[SequenceStepConfig, dict[str, UnsetParam], list[UnsetParam]]:
    """*call*, written in *file*, without what it passes from the caller's *unset* params;
    the params of *callee* that no value reaches; and what every step of the call needs."""
    params = {name: raw for name, raw in call.params.items() if not _needs(raw, unset)}
    sweeps, lost, around = _without_unset_loops(call.sweeps, unset)
    inside = dict(lost)
    inside.update(
        (name, _needs(raw, unset)[0]) for name, raw in call.params.items() if name not in params
    )
    swept = swept_names(sweeps)
    given = {name for name, raw in params.items() if raw is not None} | swept
    for name, default in callee.params.items():
        # A call that writes the name and no value asks for one: the default does not stand in.
        empty = name in params and params[name] is None and name not in swept
        if empty or (default is None and name not in given and name not in inside):
            inside[name] = UnsetParam(name, file, f"{call.where}.params.{name}", callee.id)
    if len(params) < len(call.params) or around:
        call = call.model_copy(update={"params": params, "sweeps": sweeps})
    return call, {n: one for n, one in inside.items() if n in callee.params}, around


class Stripped(NamedTuple):
    """:func:`without_unset`'s answer: what to plan the step from, the params it misses, and
    the arguments of its test that those would have given."""

    sequence: SequenceConfig
    step: Any
    code: CodeLayers
    needed: list[UnsetParam]
    arguments: set[str]


def without_unset(
    sequence: SequenceConfig,
    step: CodeStep | PromptStep,
    code: CodeLayers,
    unset: Mapping[str, UnsetParam],
    *,
    auto_answers: bool = False,
) -> Stripped:
    """A step that refers to an *unset* param, without what does, so that it can be planned:
    a run that leaves the step out goes on. What is left is not checked as a whole.

    An auto answer counts only when auto answers are on (*auto_answers*)."""
    unchanged = Stripped(sequence, step, code, [], set())
    if not unset:
        return unchanged
    used: list[Any]
    of_limits: dict[str, list[str]] = {}  # the params that limits at the top alone bring
    if isinstance(step, PromptStep):
        auto = (
            step.auto_answer
            if "auto_answer" in step.model_fields_set
            else sequence.auto_answers.get(step.name)
        )
        used = [step.params, step.sweeps, auto if auto_answers else None]
    else:
        merged = _merged(sequence, step, code)[0]
        prompts = merged.get("prompts", {})
        answers = merged.get("auto_answers", {})
        limits = merged.get("limits", {})
        top = [name for name in sequence.limits if name in limits and name not in step.limits]
        used = [
            merged.get("params"),
            merged.get("sweeps"),
            {name: limit for name, limit in limits.items() if name not in top},
            {key: answer for key, answer in answers.items() if key in prompts}
            if auto_answers
            else None,
        ]
        for name in top:
            for one in _needs(limits[name], unset):
                of_limits.setdefault(one.name, []).append(name)
    needed = list(dict.fromkeys(one for value in used for one in _needs(value, unset)))
    direct = {one.name for one in needed}
    needed += [
        unset[name]._replace(limit=", ".join(names))
        for name, names in of_limits.items()
        if name not in direct
    ]
    if not needed:
        return unchanged

    def kept(values: Mapping[str, Any]) -> dict[str, Any]:
        return {name: value for name, value in values.items() if not _needs(value, unset)}

    sweeps = [layer for layer in step.sweeps if not _needs(layer, unset)]
    arguments = {name for name in step.params if name not in kept(step.params)}
    arguments |= swept_names(step.sweeps) - swept_names(sweeps)
    arguments |= set(code.params) - set(kept(code.params))
    update: dict[str, Any] = {}
    if len(kept(step.params)) < len(step.params):
        update["params"] = kept(step.params)
    if len(sweeps) < len(step.sweeps):
        update["sweeps"] = sweeps
    if isinstance(step, PromptStep):
        if step.prompt.limit is not None:
            update["prompt"] = step.prompt.model_copy(update={"limit": None})
    else:
        if len(kept(step.limits)) < len(step.limits):
            update["limits"] = kept(step.limits)
        if len(kept(sequence.limits)) < len(sequence.limits):
            sequence = sequence.model_copy(update={"limits": kept(sequence.limits)})
    return Stripped(
        sequence,
        step.model_copy(update=update),
        replace(code, params=kept(code.params), partial=True),
        needed,
        arguments,
    )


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
    for name, problem in _mistyped(entries, sequence.params):
        raise ConfigError(
            file=file,
            field=f"sweeps.{name}",
            problem=problem,
            fix=f"give `{name}` {kind_phrase(sequence.params[name])}",
        )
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


CallableCheck = Callable[[str], ConfigError | None]
"""The error of a ``callable:`` that certainly cannot run, else ``None``."""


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
    gaps: bool = False,
    unknown: bool = False,
    shared: Collection[str] = (),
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

    For the same entries of a step that is *judged* (not skipped), a ``characteristic:`` that no
    part in *parts* has is an error, and so is a planned vector that no band of the
    characteristic holds in any part that has it (Y23). A limit in *shared*, which a marker
    gives several tests, is not refused for an unknown one.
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
        # One named beside the limit's own numbers reads no band, and the reading errors on it.
        for char_id in unknown_characteristics(cfg, parts) if unknown and parts else ():
            refused = limit_name in own and limit_name not in shared
            if refused and char_id not in limit_characteristics(limit_name, cfg):
                raise unknown_characteristic_error(
                    parts[0], char_id, f"{where}.limits.{limit_name}"
                )
        for part in parts if limit_name in own else ():
            try:
                check_characteristic_units(limit_name, cfg, part)
            except ConfigError as error:
                raise ConfigError(
                    field=f"{where}.limits.{limit_name}.{error.field}",
                    problem=f"{error.problem} (part `{part.id}`)",
                    fix=error.fix,
                ) from error
        for char_id in sorted(limit_characteristics(limit_name, cfg)) if limit_name in own else ():
            declaring = [part for part in parts if char_id in part.characteristics]
            named = {row.characteristic for row in (cfg, *cfg.bands)}
            if (
                unknown
                and limit_name not in shared
                and parts
                and not declaring
                and char_id in named
                and any(_reads(limit_name, cfg, char_id, {**params, **row}) for row in vectors)
            ):
                raise unknown_characteristic_error(
                    parts[0], char_id, f"{where}.limits.{limit_name}"
                )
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
                if gaps:
                    _check_part_gap(
                        char_id, declaring, limit_name, cfg, vectors, params, file, where
                    )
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
                gap = ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"no band of limit `{limit_name}` holds the planned vector "
                        f"{describe_values({**params, **row})}; the bands apply when: {applies}"
                    ),
                    fix="add a band whose `when:` covers it, or give the limit its own low/high",
                )
                gap.gap_names = frozenset(name for band in cfg.bands for name in band.when)
                raise gap
    return notes


def _reads(
    limit_name: str, cfg: MeasurementLimitConfig, char_id: str, values: Mapping[str, Any]
) -> bool:
    """Whether the entry certainly reads *char_id* at *values*."""
    wanted = {name for band in cfg.bands for name in band.when}
    if not wanted <= values.keys() or any(is_output_ref(values[name]) for name in wanted):
        return False
    return char_id in characteristics_read(limit_name, cfg, values)


def _check_callables(
    limits: Mapping[str, MeasurementLimitConfig | None],
    own: Collection[str],
    vectors: Sequence[Mapping[str, Any]],
    params: Mapping[str, Any],
    check_callable: CallableCheck,
    file: Path,
    where: str,
) -> None:
    """No planned vector calls a ``callable:`` of this step's own entries that cannot run."""
    for limit_name, cfg in limits.items():
        if cfg is None or limit_name not in own:
            continue
        for row in vectors:
            values = {k: v for k, v in {**params, **row}.items() if not is_output_ref(v)}
            name = callable_read(cfg, values)
            if name and (found := check_callable(name)) is not None:
                raise ConfigError(
                    file=file,
                    field=f"{where}.limits.{limit_name}",
                    problem=found.problem,
                    fix=found.fix,
                )


def _check_part_gap(
    char_id: str,
    declaring: Sequence[PartDefinition],
    limit_name: str,
    cfg: MeasurementLimitConfig,
    vectors: Sequence[Mapping[str, Any]],
    params: Mapping[str, Any],
    file: Path,
    where: str,
) -> None:
    """At every known point, some candidate part must have a band the limit can read."""
    if not declaring or not all(part.characteristics[char_id].bands for part in declaring):
        return
    wanted = {
        name
        for part in declaring
        for band in part.characteristics[char_id].bands
        for name in band.when
    }
    for row in vectors:
        values = {**params, **row}
        if not wanted <= values.keys() or any(is_output_ref(values[name]) for name in wanted):
            continue
        if not _reads(limit_name, cfg, char_id, values):
            continue
        entry = select_band(cfg.bands, values) or cfg
        # A tolerance builds its own window around the nominal, so it does
        # not read either edge of the part's band.
        tolerance = entry.tolerance_abs is not None or entry.tolerance_pct is not None
        mismatch = None
        for part in declaring:
            char = part.characteristics[char_id]
            if char.get_spec_at(values) is None:
                continue
            if entry.comparator is not None and not tolerance:
                try:
                    derive_limit(char, values, comparator=entry.comparator, char_id=char_id)
                except ConfigError as exc:
                    mismatch = exc
                    continue
            break
        else:
            part = declaring[0]
            found = mismatch or band_gap_error(
                part.characteristics[char_id], values, char_id=char_id, part_id=part.id
            )
            error = ConfigError(
                file=file,
                field=f"{where}.limits.{limit_name}",
                problem=found.problem,
                fix=found.fix,
            )
            error.gap_names = frozenset(wanted)
            raise error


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
    skip: SkipChoice | None = None,
    validating: bool = False,
    check_callable: CallableCheck | None = None,
) -> tuple[EffectiveStep, list[dict[str, Any]], list[str]]:
    """One step in one pass: its effective configuration, the rows of its own sweeps, and
    the notes of the limit check.

    *values* is the pass's row of the sequence's loop. The planned vectors (that row plus
    each sweep row) are checked against the step's limit bands. *role_maps* are the
    ``roles:`` of the calls around the step, innermost first. *skip* is what the sequence, a
    call or the profile says of the step: a step that may not run is not judged against the
    part. A run leaves an unknown characteristic and a ``callable:`` to the step, so only the
    check (*validating*, *check_callable*) reports them beforehand.
    """
    judged = not code.may_skip and not _skips(skip, step, code.skipped)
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
                [{**values, **params, **row} for row in rows],
                file,
                params,
                parts=parts,
                own=_own_limits(sequence, step, code),
                maybe=maybe,
                where=step.where,
                gaps=judged,
                unknown=judged and validating,
                shared=code.shared_limits - set(step.limits),
            )
        )
        if judged and check_callable is not None and not code.partial:
            _check_callables(
                effective.entry.limits,
                _own_limits(sequence, step, code),
                [{**values, **row} for row in rows],
                params,
                check_callable,
                file,
                step.where,
            )
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    return effective, rows, notes


def _skips(skip: SkipChoice | None, step: CodeStep | PromptStep, in_code: bool = False) -> bool:
    """Whether the step is skipped: by *skip* or its own ``skip:``, else by its test's mark."""
    stated = skip.value if skip is not None else step.skip
    return in_code if stated is None else bool(stated)


def _own_limits(sequence: SequenceConfig, step: CodeStep, code: CodeLayers) -> set[str]:
    """The limit names that are this step's own: its entries, and its test's markers where the
    sequence's defaults do not replace them."""
    return set(step.limits) | (set(code.limits) - set(sequence.limits))


def _at_prompt_limit(error: ConfigError, step: PromptStep) -> ConfigError:
    """*error* naming the prompt's ``limit:``, where the check of limits says ``limits.<name>``."""
    checked = f"{step.where}.limits.{step.name}"
    if error.field is None or not error.field.startswith(checked):
        return error
    renamed = ConfigError(
        file=error.file,
        line=error.line,
        field=f"{step.where}.prompt.limit{error.field.removeprefix(checked)}",
        problem=error.problem,
        fix=error.fix,
    )
    renamed.gap_names = error.gap_names
    return renamed


def plan_prompt_step(
    sequence: SequenceConfig,
    step: PromptStep,
    values: Mapping[str, Any],
    file: Path,
    parts: Sequence[PartDefinition] = (),
    maybe: Collection[str] = (),
    judged: bool = False,
    check_callable: CallableCheck | None = None,
) -> tuple[dict[str, Any], list[SweepEntry]]:
    """One prompt step in one pass: its resolved params and its own sweep layers.

    The prompt's ``limit:`` is checked against the planned vectors (the rows of the
    layers) like a ``limits:`` entry. A run errors the step on a gap in the part's bands, a
    characteristic the part lacks and a ``callable:`` that cannot run, so only the check of a
    step that runs (*judged*) reports them beforehand.
    """
    try:
        layers = _step_sweeps(step, step.sweeps, {**sequence.params, **values})
        rows = sweep_rows(layers)
        params = _resolved_params(step.params, sequence, values)
        if step.prompt.limit is not None:
            check_when_names(
                step.name,
                {step.name: step.prompt.limit},
                [{**values, **params, **row} for row in rows],
                file,
                params,
                parts=parts,
                own={step.name},
                maybe=maybe,
                where=step.where,
                gaps=judged,
                unknown=judged,
            )
            if judged and check_callable is not None:
                _check_callables(
                    {step.name: step.prompt.limit},
                    {step.name},
                    [{**values, **row} for row in rows],
                    params,
                    check_callable,
                    file,
                    step.where,
                )
    except ConfigError as exc:
        raise _with_file(_at_prompt_limit(exc, step), file) from exc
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


# Arguments pytest supplies that no fixture definition names.
_BUILTIN_ARGUMENTS = frozenset({"request"})


def case_arguments(
    method: Callable[..., Any], parameters: Mapping[str, inspect.Parameter]
) -> Mapping[str, inspect.Parameter]:
    """The arguments of a ``unittest.TestCase`` method that need a value: not one a decorator
    passes. ``mock.patch`` passes its mocks first, which is how pytest reads them too. What
    another decorator passes can't be told (nor ``mock.patch.multiple``, which passes by name),
    so a method with one is asked for none."""
    wrapped = getattr(method, "__wrapped__", None)
    if wrapped is None:
        return parameters
    patchings = getattr(method, "patchings", [])
    by_position = [p for p in patchings if not p.attribute_name]
    if not patchings or len(by_position) < len(patchings) or hasattr(wrapped, "__wrapped__"):
        return {}
    mocked = sum(p.new is mock.DEFAULT for p in by_position)
    return dict(list(parameters.items())[mocked:])


def unfilled_arguments(
    step: CodeStep,
    parameters: Mapping[str, inspect.Parameter],
    supplied: Collection[str],
    is_fixture: Callable[[str], bool],
    name: str = "",
    all_fixtures_known: bool = True,
    unittest_method: bool = False,
) -> list[ConfigError]:
    """An error for each argument of a step's test that gets no value (Y21).

    *supplied* are the names the step's params, roles and sweeps give. *name* is how to name
    the step, its own name by default. Only a run knows every fixture. A method of a
    ``unittest.TestCase`` (*unittest_method*) gets none.
    """
    said = (
        "is not a fixture and gets no value"
        if all_fixtures_known
        else "gets no value, and no fixture with that name was found"
    )
    remove = "give it a default in the test"
    if unittest_method:
        said = "gets no value, and `unittest` gives a method no fixtures"
        remove = "remove the argument"
    errors = []
    for argument, parameter in parameters.items():
        if (
            argument in supplied
            or parameter.default is not inspect.Parameter.empty
            or parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD)
            or (not unittest_method and (argument in _BUILTIN_ARGUMENTS or is_fixture(argument)))
        ):
            continue
        errors.append(
            ConfigError(
                field=f"{step.where}.params.{argument}",
                problem=(
                    f"step {name or step.name!r}: argument `{argument}` of `{step.test}` {said}"
                ),
                fix=(
                    f"give it one under the step's `params:` (arguments: {', '.join(parameters)}), "
                    f"or {remove}"
                ),
            )
        )
    return errors


def unknown_sweep(
    step: CodeStep, parameters: Mapping[str, inspect.Parameter], swept: Iterable[str]
) -> ConfigError | None:
    """The error for the first name in *swept* that the step's test has no argument for. A
    test that takes ``vectors`` walks its sweeps itself, so any name is fine there."""
    if "vectors" in parameters:
        return None
    for name in swept:
        if name not in parameters:
            return ConfigError(
                field=f"{step.where}.sweeps.{name}",
                problem=f"step {step.name!r}: `{step.test}` has no argument `{name}`",
                fix=(
                    f"use one of its arguments: {', '.join(parameters) or 'none'}, "
                    "or take the `vectors` fixture to walk the sweeps yourself"
                ),
            )
    return None


def _check_test_arguments(
    step: CodeStep,
    func: Callable[..., Any],
    code: CodeLayers,
    effective: EffectiveStep,
    rows: Sequence[Mapping[str, Any]],
    roles: Collection[str],
    file: Path,
    name: str,
    given: Collection[str],
) -> list[StepWarning]:
    """The sweep names and arguments of one step's test in one pass: a name the test does not
    take raises, an argument with no value is a warning. Which fixtures there are is not
    all known without a run. *given* are the names the run's profile gives the step."""
    parameters = inspect.signature(func).parameters
    swept = dict.fromkeys(key for row in rows for key in row)
    if code.partial:  # what was not read may replace the sweeps the code states
        own = swept_names(step.sweeps)
        swept = {key: None for key in swept if key in own}
    error = unknown_sweep(step, parameters, swept)
    if error is not None:
        raise _with_file(error, file)
    if code.partial:  # what was not read may give an argument its value
        return []
    supplied = {*effective.params, *effective.roles, *given, *(key for row in rows for key in row)}
    known = {*code.fixtures, *roles}
    case = isinstance(getattr(func, "__self__", None), unittest.TestCase)
    if case:
        supplied -= set(effective.roles)
    return [
        StepWarning(
            step=name,
            problem=e.problem,
            fix=e.fix or "",
            argument=(e.field or "").rpartition(".")[2],
        )
        for e in unfilled_arguments(
            step,
            case_arguments(func, parameters) if case else parameters,
            supplied,
            known.__contains__,
            name,
            all_fixtures_known=False,
            unittest_method=case,
        )
    ]


def _near_names_in_code(step: CodeStep, name: str, code: CodeLayers) -> list[StepWarning]:
    """The condition names of the bands in the test's markers that are close to a declared
    one. The test is their place, so the lines of two steps that run it are the same."""
    found: list[StepWarning] = []
    for measurement, limit in code.limits.items():
        for index, band in enumerate((limit.bands or []) if limit is not None else []):
            for condition in band.when:
                if near := near_condition_name(condition):
                    where = f"limits.{measurement}.bands.{index}.when"
                    found.append(
                        StepWarning(
                            step=name,
                            problem=near[0],
                            fix=near[1],
                            in_test=f"{step.test}: {where}",
                        )
                    )
    return found


def _roles_not_taken(step: CodeStep, func: Callable[..., Any] | None) -> list[StepWarning]:
    """The roles under the step's ``roles:`` that nothing of the project can ask for. A warning:
    a fixture of an installed plugin can still take one."""
    if func is None:
        return []
    parameters = inspect.signature(func).parameters
    return [
        StepWarning(
            step=step.name,
            problem=f"`{step.test}` may not request the role `{role}`: no Python file of the "
            "project writes it",
            fix="The run stops unless a fixture of an installed plugin takes it",
        )
        for role in step.roles
        if role not in parameters and _named_nowhere(role)
    ]


def _named_nowhere(role: str) -> bool:
    """Whether no Python file of the project writes *role*, so that no test, fixture or
    ``instrument(...)`` call of it can ask for it."""
    root = get_project_root()
    if root is None:
        return False
    word = re.compile(rf"\b{re.escape(role)}\b")
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("venv", "node_modules")]
        for name in files:
            if name.endswith(".py"):
                try:
                    if word.search(Path(folder, name).read_text(encoding="utf-8")):
                        return False
                except (OSError, UnicodeDecodeError):
                    return False
    return True


def _check_connections(
    step: CodeStep, effective: EffectiveStep, fixtures: ConnectionSets | None, file: Path
) -> None:
    """A connection that no fixture of the project has stops the run."""
    if fixtures is None or getattr(step, "skip", None):
        return
    named = effective.entry.connections
    if isinstance(named, list):
        known = {name for connections in fixtures for name in connections}
        for name in named:
            if name not in known:
                raise ConfigError(
                    file=file,
                    field=f"{step.where}.connections",
                    problem=f"Fixture connection {name!r} not found in fixture config.",
                    fix=(
                        f"use one of the fixtures' connections: {', '.join(sorted(known))}"
                        if known
                        else "add it to a file in fixtures/"
                    ),
                )


def _misfit_warnings(
    step: CodeStep,
    effective: EffectiveStep,
    code: CodeLayers,
    fixtures: ConnectionSets | None,
    parts: Sequence[PartDefinition],
) -> Iterator[StepWarning]:
    """A warning where no listed connection measures a characteristic the step lists (Y404):
    a loop for it stops the test, and a lookup by name does not."""
    listed = effective.entry.connections or code.stated.get("connections")
    characteristics = effective.entry.characteristics or code.characteristics
    if fixtures is None or getattr(step, "skip", None) or not listed or not characteristics:
        return
    for part, connections in itertools.product(parts, fixtures):
        if not set(characteristics) <= part.characteristics.keys():
            continue
        try:
            fixture = FixtureDefinition(id="checked", connections=dict(connections))
            taken = declared_connections(listed, fixture)
        except ConnectionResolutionError:
            continue
        if misfit := function_misfit(taken, characteristics, SimpleNamespace(part=part)):
            yield StepWarning(
                step=step.name,
                problem=f"{step.where}.connections: {misfit.problem}",
                fix=misfit.fix or "",
                field=f"{step.where}.connections",
            )
            return


def takes_verify(func: Callable[..., Any]) -> bool:
    """Whether a step's function asks for the ``verify`` fixture."""
    try:
        return "verify" in inspect.signature(func).parameters
    except (TypeError, ValueError):
        return False


_JUDGES_FIX = "Use `test:` for a step that judges, or remove the judging from the code"


def action_judges_text(name: str, *, takes_verify: bool) -> str:
    """The warning for an ``action:`` step whose code judges: its verdict counts."""
    what = "takes `verify`, so it judges" if takes_verify else "judged (an `assert` or a `verify`)"
    return f"action {name!r} {what}; the verdict counts. {_JUDGES_FIX}"


def _check_bare_tolerance(
    sequence: SequenceConfig,
    step: CodeStep,
    func: Callable[..., Any],
    effective: EffectiveStep,
    code: CodeLayers,
    set_by_profile: Collection[str],
    parts: Iterable[PartDefinition],
) -> Iterator[StepWarning]:
    """Warn about a limit of the file that states only a tolerance, where a run would refuse
    it: the test names it, and nothing names or can bind a characteristic.
    Not certain (the name may be in a branch that does not run, or another profile may give the
    whole limit), so the file is not refused."""
    limits = effective.entry.limits
    if not isinstance(step, TestStepConfig) or step.skip:
        return
    listed = effective.entry.characteristics or code.characteristics
    if len(listed) == 1:
        return
    try:
        read = getattr(func, "tk_source", None)  # a test that was read, not imported
        source = read() if read else inspect.getsource(inspect.unwrap(func))
    except (OSError, TypeError, ValueError):
        return
    if "characteristic" in source or "connections" in source:
        return
    on_parts = {name for part in parts for name in part.characteristics}
    for name in sorted({*step.limits, *sequence.limits} - set(set_by_profile)):
        limit = limits.get(name)
        if name in on_parts:  # it takes the characteristic of its own name
            continue
        if limit is None or not any(map(bare_tolerance, (limit, *limit.bands))):
            continue
        if f'"{name}"' not in source and f"'{name}'" not in source:
            continue
        error = bare_tolerance_error()
        yield StepWarning(
            step=step.name,
            problem=f"the limit of `{name}` states a tolerance but no `nominal` and no "
            "`characteristic:`; the run errors where the step judges it",
            fix=error.fix or "",
        )


def _takes_verify_warning(name: str) -> StepWarning:
    problem = f"action {name!r} takes `verify`, so it judges; the verdict counts"
    return StepWarning(step=name, problem=problem, fix=_JUDGES_FIX)


def load_step_test(
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]],
    step: CodeStep,
    file: Path,
) -> tuple[Callable[..., Any] | None, CodeLayers]:
    """What *load_test* finds for the step; a test that does not resolve is a ``ConfigError``."""
    try:
        return load_test(step)
    except ConfigError as exc:
        raise step_test_error(step, exc, file) from exc
    except LookupError as exc:
        raise ConfigError(
            file=file,
            field=f"{step.where}.{_code_key(step)}",
            problem=f"step {step.name!r} runs {step.test!r}, which does not resolve ({exc})",
            fix=getattr(
                exc, "fix", "use `path/to/file.py::function` or `package.module::function`"
            ),
        ) from exc


def missing_test_warnings(
    sequence: SequenceConfig,
    file: Path,
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]],
) -> list[str]:
    """For each step whose test does not exist, what ``validate`` says of it."""
    found: list[str] = []
    for step in sequence.all_steps:
        if isinstance(step, (SequenceStepConfig, PromptStep)):
            continue
        try:
            load_step_test(load_test, step, file)
        except ConfigError as exc:
            found.append(str(exc))
    return found


def check_sequence(
    sequence: SequenceConfig,
    file: Path,
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]] | None = None,
    station_roles: Collection[str] | None = None,
    station: str = "",
    profile_roles: Mapping[str, str] | None = None,
    profile: str = "",
    parts: Sequence[PartDefinition] = (),
    counted: list[StepVectors] | None = None,
    given: Mapping[str, Collection[str]] | None = None,
    warned: list[StepWarning] | None = None,
    profiled_limits: Mapping[str, Collection[str]] | None = None,
    layer: Layer | None = None,
    connections: ConnectionSets | None = None,
    check_callable: CallableCheck | None = None,
    noted: dict[UnsetParam, dict[str, None]] | None = None,
    auto_answers: bool = False,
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
    applies it. *layer* is a profile laid over the sequence and every sequence it calls, as a
    run of that profile does: it gives its own ``profile_roles``, *profile* and
    *profiled_limits*, and a fault the profile states is the profile's.
    *parts* are the project's parts, for the condition names of their bands.
    *counted* takes the :class:`StepVectors` of every step, the called ones included.
    *noted* takes the params that no value reaches, with the steps that need each one; without
    it they are ``note:`` lines of the preview. *auto_answers* is whether the run has auto
    answers on.
    *given* are the names the run's profile gives each step, by step path, and
    *profiled_limits* the limits it sets, which are not judged by the file's.
    *warned* takes the :class:`StepWarning` behind every ``warning:`` line.
    *connections* are the names the project's fixtures give a connection; without them a
    step's ``connections:`` is not checked.
    *check_callable* looks at each ``callable:`` that a step's planned vectors call.

    A sweep name a step's test has no argument for is an error. An argument that gets no value
    is a ``warning:`` line, since which fixtures there are is only certain in a run.
    """
    # Imported here: profile_steps builds on this module.
    from testerkit.execution.profile_steps import skip_choices

    written_sequence = sequence
    replaced: dict[str, set[str]] = {}
    role_maps: list[Mapping[str, str]] | None = None  # as a run translates them, with a layer
    if layer is not None:
        # Imported here: profile_steps builds on this module.
        from testerkit.execution.profile_steps import check_profile_steps

        check_calls(sequence, file)
        with layer.blaming():
            check_profile_steps(layer.name, layer.profile, sequence, file, load_called)
            sequence, replaced = layer.top(sequence)
        profile, profile_roles = layer.name, layer.profile.roles
        role_maps = [dict(profile_roles)] if profile_roles else []
        profiled_limits = {key: set(entry.limits) for key, entry in layer.profile.steps.items()}
    with _blaming(layer):
        check_declared_roles(sequence, station_roles, station, file, profile, profile_roles)
        check_declared_params(sequence, file)
        check_requires(sequence, file)
    check_calls(sequence, file)
    skips = skip_choices(
        layer.name if layer is not None else "",
        layer.profile if layer is not None else None,
        written_sequence,
        file,
        load_called,
    )
    needs: dict[UnsetParam, dict[str, None]] = {}
    sequence, unset, around = without_unset_loop(sequence, unset_params(sequence, file))
    passes = _passes(sequence, file)
    loop_written = sweep_definitions(sequence.sweeps, None)
    previews: list[str] = []
    counted = [] if counted is None else counted
    warned = [] if warned is None else warned
    given = given or {}
    roles = {*(station_roles or ()), *sequence.roles}
    prompt_names: set[str] = set()
    all_read = True
    failed: list[ConfigError] = []  # each step is checked, whatever another one says
    for step in sequence.all_steps:
        with _collecting(failed), _blaming(layer):
            if isinstance(step, PromptStep):
                vectors: list[_Vectors] = []
                for p in passes:
                    stripped = without_unset(
                        p.sequence, step, CodeLayers(), unset, auto_answers=auto_answers
                    )
                    if not _skips(skips.get(step.name), step):
                        _note_needs(needs, step.name, [*around, *stripped.needed])
                    _, layers = plan_prompt_step(
                        stripped.sequence,
                        stripped.step,
                        p.row,
                        file,
                        parts,
                        judged=not _skips(skips.get(step.name), step),
                        check_callable=check_callable,
                    )
                    vectors.append(_Vectors(p.above, layers))
                written = [*loop_written, *sweep_definitions(step.sweeps, None)]
                counted.append(_preview(step.name, vectors, written))
                previews.extend(counted[-1].lines())
                continue
            if isinstance(step, SequenceStepConfig):
                previews.extend(
                    _call_previews(
                        step,
                        passes,
                        file,
                        file,
                        load_test,
                        loop_written,
                        step.name,
                        parts,
                        roles,
                        counted,
                        given,
                        warned,
                        layer,
                        replaced,
                        role_maps,
                        station_roles,
                        connections,
                        skips,
                        check_callable,
                        unset,
                        around,
                        needs,
                        auto_answers,
                    )
                )
                continue
            func: Callable[..., Any] | None = None
            code = CodeLayers()
            if load_test is not None:
                func, code = load_step_test(load_test, step, file)
            all_read = all_read and not code.partial
            vectors = []
            unfilled = _near_names_in_code(step, step.name, code)
            notes = [w.line() for w in unfilled]
            written: list[dict[str, Any]] = []
            written_step, written_code = step, code
            for p in passes:
                stripped = without_unset(
                    p.sequence, written_step, written_code, unset, auto_answers=auto_answers
                )
                step, code = stripped.step, stripped.code
                if not _skips(skips.get(step.name), step, code.skipped):
                    _note_needs(needs, step.name, [*around, *stripped.needed])
                effective, rows, pass_notes = plan_step(
                    stripped.sequence,
                    step,
                    code,
                    p.row,
                    file,
                    role_maps or (),
                    replaced.get(step.name, ()),
                    parts=parts,
                    maybe=fixture_arguments(func) if func is not None else (),
                    skip=skips.get(step.name),
                    validating=True,
                    check_callable=check_callable,
                )
                if func is not None:
                    resolve_step_params(
                        step,
                        stripped.sequence,
                        func,
                        effective.params,
                        file,
                        p.row,
                        # A param may replace a sweep that was not read.
                        effective.params if code.partial else effective.replaced,
                        rows,
                    )
                    found = _check_test_arguments(
                        step,
                        func,
                        code,
                        effective,
                        rows,
                        roles,
                        file,
                        step.name,
                        given.get(step.name, ()),
                    )
                    unfilled.extend(found)
                    notes.extend(w.line() for w in found)
                check_roles(sequence, step, effective.roles, station_roles, file)
                found = _roles_not_taken(step, func)
                unfilled.extend(found)
                notes.extend(w.line() for w in found)
                _check_connections(step, effective, connections, file)
                found = list(_misfit_warnings(step, effective, code, connections, parts))
                unfilled.extend(found)
                notes.extend(w.line() for w in found)
                for name in sorted(code.shared_limits - set(step.limits) - set(sequence.limits)):
                    if (limit := effective.entry.limits.get(name)) is not None and parts:
                        found = list(_unknown_warnings(name, limit, parts, step.name))
                        unfilled.extend(found)
                        notes.extend(w.line() for w in found)
                if func is not None and not code.partial:
                    set_by_profile = (profiled_limits or {}).get(step.name) or ()
                    found = list(
                        _check_bare_tolerance(
                            sequence, step, func, effective, code, set_by_profile, parts
                        )
                    )
                    unfilled.extend(found)
                    notes.extend(w.line() for w in found)
                notes.extend(pass_notes)
                _check_pictures(effective.entry.prompts, step.where, file, layer)
                prompt_names.update(effective.entry.prompts)
                written = effective.written_sweep_layers
                vectors.append(_Vectors(p.above, effective.entry.sweeps))
            if isinstance(step, ActionStep) and func is not None and takes_verify(func):
                warned.append(_takes_verify_warning(step.name))
                previews.append(warned[-1].line())
            previews.extend(dict.fromkeys(notes))
            warned.extend(dict.fromkeys(unfilled))
            if code.partial:
                counted.append(StepVectors(step=step.name, total=None))
            else:
                counted.append(_preview(step.name, vectors, [*loop_written, *written]))
            previews.extend(counted[-1].lines())
    raise_all(failed)
    for one, steps in needs.items():
        if noted is None:
            previews.append(one.note(list(steps)))
        else:
            noted.setdefault(one, {}).update(steps)
        warned.extend(
            StepWarning(step=name, problem=one.of_step(), fix=one.fix, field=one.field, note=True)
            for name in steps
        )
    if all_read:
        check_auto_answer_names(sequence, file, prompt_names)
    # A limit at the top may be for steps of one of the sequence's parts only: a warning.
    for name, limit in sequence.limits.items():
        if limit is None or not parts:
            continue
        for warning in _unknown_warnings(name, _as_the_params_give(limit, sequence), parts):
            previews.append(warning.line())
            warned.append(warning)
    return previews


def _note_needs(
    needs: dict[UnsetParam, dict[str, None]], step: str, unset: Sequence[UnsetParam]
) -> None:
    for one in unset:
        needs.setdefault(one, {})[step] = None


def _unknown_warnings(
    name: str,
    limit: MeasurementLimitConfig,
    parts: Sequence[PartDefinition],
    step: str = "",
) -> Iterator[StepWarning]:
    """A warning for each characteristic that *limit*, one that several tests or steps share,
    names and no part has: the test that judges by it is the one that errors."""
    for char_id in unknown_characteristics(limit, parts):
        error = unknown_characteristic_error(parts[0], char_id)
        yield StepWarning(
            step=step,
            problem=f"limits.{name}: {error.problem}",
            fix=error.fix or "",
            field=f"limits.{name}",
        )


def _as_the_params_give(limit: SequenceLimit, sequence: SequenceConfig) -> MeasurementLimitConfig:
    """*limit* with each ``characteristic: {param:}`` read from the sequence's params; ``None``
    where they give no name, or a loop of the sequence does, so nothing is said about it."""
    swept = {arg for entry in sequence.sweeps for arg in entry.root}

    def named(row: MeasurementLimitConfig) -> str | None:
        value: Any = row.characteristic
        if isinstance(value, ParamRef):
            value = None if value.param in swept else sequence.params.get(value.param)
        return value if isinstance(value, str) else None

    bands = [band.model_copy(update={"characteristic": named(band)}) for band in limit.bands]
    return limit.model_copy(update={"characteristic": named(limit), "bands": bands})


@contextmanager
def _collecting(failed: list[ConfigError]) -> Iterator[None]:
    """Keep the ``ConfigError`` of the block in *failed* and carry on."""
    try:
        yield
    except ConfigError as exc:
        failed.append(exc)


def _check_pictures(
    prompts: Mapping[str, PromptConfig | None], where: str, file: Path, layer: Layer | None
) -> None:
    """The pictures of a test step's prompts, its test's own included."""
    try:
        with _blaming(layer):
            check_prompt_pictures(prompts, f"{where}.prompts")
    except ConfigError as exc:
        raise _with_file(exc, file) from exc


def _blaming(layer: Layer | None, within: str = "") -> AbstractContextManager[None]:
    return nullcontext() if layer is None else layer.blaming(within)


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
    call: SequenceStepConfig,
    passes: Sequence[_Pass],
    caller_file: Path,
    run_file: Path,
    load_test: Callable[[CodeStep], tuple[Callable[..., Any] | None, CodeLayers]] | None,
    above_written: Sequence[Mapping[str, Any]],
    path: str,
    parts: Sequence[PartDefinition],
    roles: Collection[str],
    counted: list[StepVectors],
    given: Mapping[str, Collection[str]],
    warned: list[StepWarning],
    layer: Layer | None,
    replaced: dict[str, set[str]],
    role_maps: Sequence[Mapping[str, str]] | None,
    station_roles: Collection[str] | None,
    connections: ConnectionSets | None,
    skips: Mapping[str, SkipChoice],
    check_callable: CallableCheck | None,
    unset: Mapping[str, UnsetParam],
    around: Sequence[UnsetParam],
    needs: dict[UnsetParam, dict[str, None]],
    auto_answers: bool,
) -> list[str]:
    """The preview lines of a call step and of the called sequence's steps.

    A step's chain is the enclosing sequence's levels, each calling level's, the callee's own
    loop, then the step's own, outermost first. Only steps that loop somewhere get lines.
    *run_file* is the sequence the run is of, which a value error names.
    """
    callee, callee_file = load_called(call, caller_file)
    if layer is not None:
        with layer.blaming(f"{path}/"):
            callee, taken = layer.called(f"{path}/", callee)
        replaced.update(taken)
    if role_maps is not None:
        role_maps = [dict(call.roles), *role_maps]
    with _blaming(layer, f"{path}/"):
        check_declared_params(callee, callee_file)
        check_requires(callee, callee_file)
    call, unset, call_around = without_unset_call(call, callee, unset, caller_file)
    callee, unset, loop_around = without_unset_loop(callee, unset)
    around = [*around, *call_around, *loop_around]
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
    counted.append(_preview(path, vectors, written))
    previews = counted[-1].lines()
    roles = {*roles, *call.roles, *callee.roles}
    written = [*written, *sweep_definitions(callee.sweeps, None)]
    for step in callee.all_steps:
        with _blaming(layer, f"{path}/"):
            name = f"{path}/{step.name}"
            if isinstance(step, SequenceStepConfig):
                previews.extend(
                    _call_previews(
                        step,
                        inner,
                        callee_file,
                        run_file,
                        load_test,
                        written,
                        name,
                        parts,
                        roles,
                        counted,
                        given,
                        warned,
                        layer,
                        replaced,
                        role_maps,
                        station_roles,
                        connections,
                        skips,
                        check_callable,
                        unset,
                        around,
                        needs,
                        auto_answers,
                    )
                )
                continue
            vectors = []
            read = True
            if isinstance(step, PromptStep):
                own_written = sweep_definitions(step.sweeps, None)
                for p in inner:
                    stripped = without_unset(
                        p.sequence, step, CodeLayers(), unset, auto_answers=auto_answers
                    )
                    if not _skips(skips.get(name), step):
                        _note_needs(needs, name, [*around, *stripped.needed])
                    _, layers = plan_prompt_step(
                        stripped.sequence,
                        stripped.step,
                        p.row,
                        run_file,
                        parts,
                        judged=not _skips(skips.get(name), step),
                        check_callable=check_callable,
                    )
                    vectors.append(_Vectors(p.above, layers))
            else:
                func: Callable[..., Any] | None = None
                code = CodeLayers()
                if load_test is not None:
                    try:
                        func, code = load_test(step)
                    except LookupError:
                        counted.append(StepVectors(step=name, total=None))
                        continue  # the callee's own check reports it
                read = not code.partial
                if isinstance(step, ActionStep) and func is not None and takes_verify(func):
                    warned.append(_takes_verify_warning(name))
                    previews.append(warned[-1].line())
                own_written = []
                unfilled = _near_names_in_code(step, name, code)
                written_step, written_code = step, code
                for p in inner:
                    stripped = without_unset(
                        p.sequence, written_step, written_code, unset, auto_answers=auto_answers
                    )
                    step, code = stripped.step, stripped.code
                    read = not code.partial  # not counted without the values it misses
                    if not _skips(skips.get(name), step, code.skipped):
                        _note_needs(needs, name, [*around, *stripped.needed])
                    effective_child, rows, _ = plan_step(
                        stripped.sequence,
                        step,
                        code,
                        p.row,
                        run_file,
                        role_maps or (),
                        replaced.get(name, ()),
                        parts=parts,
                        maybe=fixture_arguments(func) if func is not None else (),
                        skip=skips.get(name),
                        validating=True,
                        check_callable=check_callable,
                    )
                    if func is not None:
                        resolve_step_params(
                            step,
                            stripped.sequence,
                            func,
                            effective_child.params,
                            run_file,
                            p.row,
                            effective_child.params if code.partial else effective_child.replaced,
                            rows,
                        )
                        unfilled += _check_test_arguments(
                            step,
                            func,
                            code,
                            effective_child,
                            rows,
                            roles,
                            run_file,
                            name,
                            given.get(name, ()),
                        )
                    if role_maps is not None:
                        check_roles(
                            p.sequence, step, effective_child.roles, station_roles, run_file
                        )
                    unfilled += _roles_not_taken(step, func)
                    _check_connections(step, effective_child, connections, run_file)
                    unfilled += _misfit_warnings(step, effective_child, code, connections, parts)
                    _check_pictures(effective_child.entry.prompts, name, run_file, layer)
                    own_written = effective_child.written_sweep_layers
                    vectors.append(_Vectors(p.above, effective_child.entry.sweeps))
                previews.extend(dict.fromkeys(w.line() for w in unfilled))
                warned.extend(dict.fromkeys(unfilled))
            if read:
                counted.append(_preview(name, vectors, [*written, *own_written]))
            else:
                counted.append(StepVectors(step=name, total=None))
            previews.extend(counted[-1].lines())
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


def _label(names: Sequence[str], size: int) -> str:
    """One level's label: ``vin(3)``, paired names in parentheses."""
    return f"{names[0]}({size})" if len(names) == 1 else f"({', '.join(names)})({size})"


def _tag(outer: Mapping[str, Any]) -> str:
    """The outer values that a term or a level's line belongs to."""
    return ", ".join(f"{k}={_show(v)}" for k, v in outer.items())


def _level_values(
    layer: SweepEntry, written: Mapping[str, Any], outer: dict[str, Any]
) -> LevelValues:
    """One level's values: the definition as written, then the resolved values when they
    differ from it."""
    names = list(layer.root)
    as_written = _paired([_show(written[n]) for n in names])
    resolved = _paired([_show(layer.root[n]) for n in names])
    text = as_written if as_written == resolved else f"{as_written} = {resolved}"
    return LevelValues(count=len(sweep_rows([layer])), text=text, outer=outer)


def _preview(
    name: str, passes: Sequence[_Vectors], definitions: Sequence[Mapping[str, Any]]
) -> StepVectors:
    """A step's vectors from those of each pass.

    One level per loop (keys of one layer are paired), then the total. A level whose values
    differ between passes has an entry for each, and the total is then a sum, each term naming
    the values of the outer levels that make it differ. *definitions* are the levels exactly
    as written (``{param:}`` kept, generators not expanded), one per level.
    """
    chains = [[*(layer for layer, _ in p.above), *p.own] for p in passes]
    if not chains or not chains[0]:
        return StepVectors(step=name, total=1)
    values = [[layer.root for layer in chain] for chain in chains]
    differs = [j for j in range(len(chains[0])) if any(v[j] != values[0][j] for v in values)]

    def outer(at: int, kept: Sequence[int]) -> dict[str, Any]:
        above = passes[at].above
        return {k: v for i in kept for k, v in above[i][1].items()}

    def determines(kept: Sequence[int]) -> bool:
        seen: dict[str, list[Any]] = {}
        return all(seen.setdefault(_tag(outer(at, kept)), v) == v for at, v in enumerate(values))

    # The outer levels whose values decide what differs, inner ones dropped first.
    kept = list(range(min(differs[-1], len(passes[0].above)))) if differs else []
    for level in reversed(kept.copy()):
        rest = [i for i in kept if i != level]
        if determines(rest):
            kept = rest

    levels: list[SweepLevel] = []
    for j, written in enumerate(definitions):
        names = list(chains[0][j].root)
        if j not in differs:
            shown = [_level_values(chains[0][j], written, {})]
            levels.append(SweepLevel(names=names, count=shown[0].count, shown=shown))
            continue
        found: dict[str, LevelValues] = {}
        for at, chain in enumerate(chains):
            entry = _level_values(chain[j], written, outer(at, kept))
            found.setdefault(f"{entry.count} {entry.text} {_tag(entry.outer)}", entry)
        levels.append(SweepLevel(names=names, count=None, shown=list(found.values())))

    terms: dict[str, VectorTerm] = {}
    for at, p in enumerate(passes):
        given = outer(at, kept)
        term = terms.setdefault(_tag(given), VectorTerm(count=0, outer=given))
        term.count += len(sweep_rows(p.own))
    if not differs:
        total = math.prod(len(sweep_rows([layer])) for layer in chains[0])
        return StepVectors(step=name, total=total, levels=levels)
    total = sum(term.count for term in terms.values())
    return StepVectors(step=name, total=total, levels=levels, terms=list(terms.values()))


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


def load_called(call: SequenceStepConfig, file: Path) -> tuple[SequenceConfig, Path]:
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


def sequences_run(sequence: SequenceConfig, file: Path) -> list[SequenceConfig]:
    """*sequence* and every sequence it calls, directly or through others, each once. A called
    one that does not load is left out: the check of the calls says why."""
    return [one for one, _ in _with_called(sequence, file)]


def sequence_files(sequence: SequenceConfig, file: Path) -> list[Path]:
    """*file*, which holds *sequence*, and the file of every sequence it calls."""
    return [path for _, path in _with_called(sequence, file)]


def _with_called(sequence: SequenceConfig, file: Path) -> list[tuple[SequenceConfig, Path]]:
    found = [(sequence, file)]
    seen = {file}
    for caller, caller_file in found:  # grows while it is walked
        for step in caller.all_steps:
            if not isinstance(step, SequenceStepConfig):
                continue
            try:
                callee, path = load_called(step, caller_file)
            except ValueError:
                continue
            if path not in seen:
                seen.add(path)
                found.append((callee, path))
    return found


def _swept_names(entries: Sequence[SequenceSweepEntry]) -> list[str]:
    return [name for entry in entries for name in entry.root]


def check_calls(sequence: SequenceConfig, file: Path, chain: Sequence[str] = ()) -> None:
    """Every call names a sequence, its params and sweep keys are the callee's declared names,
    and no sequence calls itself, directly or through others.
    """
    chain = (*chain, sequence.id)
    for step in sequence.all_steps:
        if not isinstance(step, SequenceStepConfig):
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
        try:
            # A value that no one has given yet has no type to check.
            unset = unset_params(sequence, file)
            written = [layer for layer in step.sweeps if not _needs(layer, unset)]
            swept = _resolve_sweeps(written, sequence.params)
        except ConfigError:
            swept = []  # the planning of the step says what is wrong
        found = [
            ("params", name, problem)
            for name, value in step.params.items()
            # An empty value is no value, not one of a wrong type (`without_unset_call`).
            if value is not None
            and (problem := check_interface_value(name, value, callee.params.get(name)))
        ]
        found += [("sweeps", *one) for one in _mistyped(swept, callee.params)]
        for where, name, problem in found:
            raise ConfigError(
                file=file,
                field=f"{step.where}.{where}.{name}",
                problem=f"step {step.name!r}: {problem}",
                fix=f"pass `{name}` {kind_phrase(callee.params[name])}, "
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
    call: SequenceStepConfig,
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
        layers = _step_sweeps(call, call.sweeps, defaults)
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
                field=f"roles.{role}",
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
            if value == []:
                raise ConfigError(
                    field=f"sweeps.{arg}",
                    problem=f"the sweep of `{arg}` has no values",
                    fix=f"give `{arg}` a value, or remove the sweep",
                )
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


def _step_sweeps(
    step: Step,
    sweeps: Sequence[SweepEntry | SequenceSweepEntry],
    defaults: Mapping[str, Any],
) -> list[SweepEntry]:
    """:func:`_resolve_sweeps` for one step's sweeps: a fault names the step."""
    try:
        return _resolve_sweeps(sweeps, defaults)
    except ConfigError as exc:
        raise ConfigError(
            file=exc.file,
            line=exc.line,
            field=f"{step.where}.{exc.field}",
            problem=f"step {step.name!r}: {exc.problem}",
            fix=exc.fix,
        ) from exc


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


def kind_phrase(value: Any) -> str:
    """ "a number", "text" and so on: the values a default of this kind takes. A whole number
    takes any number."""
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, str):
        return "text"
    return f"a {'number' if isinstance(value, (int, float)) else type_word(value)}"


def type_word(value: Any) -> str:
    """The kind of a value, in the words a config author uses."""
    if isinstance(value, bool):
        return "true or false"
    if isinstance(value, int):
        return "whole number"
    if isinstance(value, float):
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
        f"{default!r} makes it {kind_phrase(default)}"
    )


def _mistyped(
    entries: Sequence[SweepEntry], params: Mapping[str, Any]
) -> Iterator[tuple[str, str]]:
    """Each swept name whose value is of another type than the param's default, and what
    `check_interface_value` says of it."""
    for entry in entries:
        for row in sweep_rows([entry]):
            for name, value in row.items():
                problem = check_interface_value(name, value, params.get(name))
                if problem is not None:
                    yield name, problem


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
    rows: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """The values a step hands to its test: constants or resolved ``{param: name}``.

    *params* are the step's effective params (:attr:`EffectiveStep.params`: the test's own
    ``testerkit_params`` marker under the step's). *values* are this pass's sequence-loop
    values, which win over the declared defaults. A name the test has no argument for, or a
    value whose type differs from the argument's code default, is a :class:`ConfigError`; so
    is such a value in ``rows``, the step's vectors, for a name the step sweeps.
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
        _check_argument(name, value, arguments[name], field, file)
        resolved[name] = value
    own = swept_names(step.sweeps)
    for row in rows:
        for name, value in row.items():
            # ``null`` and lists go to the test as they are.
            if name in own and name in arguments and not isinstance(value, list | None):
                _check_argument(name, value, arguments[name], f"{step.where}.sweeps.{name}", file)
    return resolved


def _check_argument(
    name: str, value: Any, argument: inspect.Parameter, field: str, file: Path
) -> None:
    """Refuse a value of another type than the default of the test's argument."""
    default = argument.default
    # An ``{output:}`` is an earlier prompt's answer, known only when the run gets there.
    if default is inspect.Parameter.empty or default is None or is_output_ref(value):
        return
    if not _type_ok(value, default):
        raise ConfigError(
            file=file,
            field=field,
            problem=(
                f"{value!r} is {kind_phrase(value)}, but the test's default for "
                f"`{name}` ({default!r}) is {kind_phrase(default)}"
            ),
            fix=f"give `{name}` {kind_phrase(default)}",
        )
