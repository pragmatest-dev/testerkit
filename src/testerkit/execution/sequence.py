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
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from testerkit.config_errors import ConfigError
from testerkit.models.capability import describe_values, describe_when, select_band
from testerkit.models.names_and_units import project_names_and_units, resolve_dimension
from testerkit.models.sequence import SequenceConfig, SequenceStep
from testerkit.models.test_config import (
    GeneratorCall,
    MeasurementLimitConfig,
    ParamRef,
    PromptConfig,
    SweepEntry,
    TestEntry,
)
from testerkit.store import merge_definition
from testerkit.utils.generators import generate

__all__ = [
    "EffectiveStep",
    "check_declared_params",
    "check_sequence",
    "check_when_names",
    "effective_step",
    "plan_step",
    "resolve_step_params",
    "sequence_passes",
    "stated_fields",
    "sweep_rows",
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


class EffectiveStep(BaseModel):
    """One step's merged configuration.

    ``entry`` carries the marker fields (``marks`` as ``runner.markers``). A name the
    code declared but a layer removed with ``null`` is listed in ``removed_limits`` /
    ``removed_prompts`` so the runner can take it off the test's own markers.
    """

    entry: TestEntry
    params: dict[str, Any] = Field(default_factory=dict)
    auto_answers: dict[str, Any] = Field(default_factory=dict)
    roles: dict[str, str] = Field(default_factory=dict)
    removed_limits: list[str] = Field(default_factory=list)
    removed_prompts: list[str] = Field(default_factory=list)


def _layer(model: BaseModel) -> dict[str, Any]:
    """The fields a sequence or step states, as the dict :func:`merge_definition` takes.

    A sequence's ``params`` are its interface (names with defaults), not values handed to
    a test, and its ``sweeps`` loop the whole sequence, so only a step's are a layer.
    """
    names = (n for n in model.model_fields_set if n in _LAYER_FIELDS)
    return {
        name: getattr(model, name)
        for name in names
        if not (name in ("params", "sweeps") and isinstance(model, SequenceConfig))
    }


def stated_fields(sequence: SequenceConfig, step: SequenceStep) -> set[str]:
    """The marker fields the sequence's defaults or *step* state (each replaces the code's)."""
    return {*_layer(sequence), *_layer(step)} & set(_ENTRY_FIELDS)


def effective_step(
    sequence: SequenceConfig,
    step: SequenceStep,
    code_limits: dict[str, MeasurementLimitConfig],
    code_prompts: dict[str, PromptConfig],
    values: Mapping[str, Any] | None = None,
    code_sweeps: Sequence[SweepEntry] = (),
) -> EffectiveStep:
    """Merge code, sequence defaults and *step* into the step's effective configuration.

    *values* are this pass's sequence-loop values; they win over the declared defaults
    when a ``{param: name}`` in the step's sweeps resolves. *code_sweeps* are the test's
    own ``testerkit_sweeps`` entries: used when the step states no ``sweeps:``.
    """
    code_layer: dict[str, Any] = {}
    if code_limits:
        code_layer["limits"] = dict(code_limits)
    if code_prompts:
        code_layer["prompts"] = dict(code_prompts)
    if code_sweeps:
        code_layer["sweeps"] = list(code_sweeps)
    merged = merge_definition(code_layer, _layer(sequence), _KEYED_MAPS)
    merged = merge_definition(merged, _layer(step), _KEYED_MAPS)

    entry = TestEntry.model_validate(
        {
            **{name: merged[name] for name in _ENTRY_FIELDS if merged.get(name) is not None},
            "runner": {"markers": merged["marks"]} if merged.get("marks") else {},
        }
    )
    entry = entry.model_copy(
        update={"sweeps": _resolve_sweeps(entry.sweeps, {**sequence.params, **(values or {})})}
    )
    return EffectiveStep(
        entry=entry,
        params=merged.get("params", {}),
        auto_answers=merged.get("auto_answers", {}),
        roles=merged.get("roles", {}),
        removed_limits=sorted(set(code_limits) - set(entry.limits)),
        removed_prompts=sorted(set(code_prompts) - set(entry.prompts)),
    )


# --- params: the sequence's interface, `{param: name}` references, delivery to a test ---


def _walk_refs(value: Any) -> Iterator[str]:
    """Every param name referenced anywhere inside *value* (``{param: name}`` or ``ParamRef``)."""
    if isinstance(value, ParamRef):
        yield value.param
    elif isinstance(value, GeneratorCall):
        yield from _walk_refs(value.args)
    elif isinstance(value, SweepEntry):
        yield from _walk_refs(value.root)
    elif isinstance(value, dict):
        if set(value) == {"param"} and isinstance(value["param"], str):
            yield value["param"]
        else:
            for item in value.values():
                yield from _walk_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _walk_refs(item)


def _step_refs(step: SequenceStep) -> Iterator[str]:
    yield from _walk_refs(step.params)
    yield from _walk_refs(step.sweeps)


def check_declared_params(sequence: SequenceConfig, file: Path) -> None:
    """A sequence's own sweeps and its steps may reference only names it declares."""
    declared = sorted(sequence.params)
    layers = [("sweeps", _walk_refs(sequence.sweeps))]
    for step in sequence.steps:
        layers.append((f"steps.{step.name}", _step_refs(step)))
    for field, refs in layers:
        for name in refs:
            if name not in sequence.params:
                listed = ", ".join(declared) if declared else "none declared"
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=f"`{{param: {name}}}` is not a declared param of this sequence",
                    fix=f"declare `{name}` under the sequence's `params:`; declared: {listed}",
                )


def unused_params(sequence: SequenceConfig) -> list[str]:
    """Declared sequence params that no step (or the sequence's own sweeps) references."""
    used = set(_walk_refs(sequence.sweeps))
    for step in sequence.steps:
        used.update(_step_refs(step))
    return sorted(set(sequence.params) - used)


# --- sweeps: rows, the sequence loop, the vector preview ---


def sweep_rows(entries: Sequence[SweepEntry]) -> list[dict[str, Any]]:
    """The rows of resolved sweep layers.

    Keys in one layer step together; layers multiply, the first layer outermost. No layers
    give one empty row.
    """
    layers: list[list[dict[str, Any]]] = []
    for entry in entries:
        lists = {name: v for name, v in entry.root.items() if isinstance(v, list)}
        if len(lists) != len(entry.root):
            raise ValueError("sweep_rows takes sweeps whose references and generators are resolved")
        layers.append([dict(zip(lists, row, strict=True)) for row in zip(*lists.values())])
    return [{k: v for row in combo for k, v in row.items()} for combo in itertools.product(*layers)]


def _with_file(error: ConfigError, file: Path) -> ConfigError:
    """*error* carrying *file*, when it does not name one."""
    if error.file is not None:
        return error
    return ConfigError(
        file=file, line=error.line, field=error.field, problem=error.problem, fix=error.fix
    )


def _sequence_loop(sequence: SequenceConfig, file: Path) -> list[SweepEntry]:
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
    return sweep_rows(_sequence_loop(sequence, file))


def check_when_names(
    step: str,
    limits: Mapping[str, MeasurementLimitConfig | None],
    vectors: Sequence[Mapping[str, Any]],
    file: Path,
) -> None:
    """Every ``when:`` name of a limit's bands has a value source; no planned vector is in a gap.

    The planned *vectors* (the sequence loop's keys and the step's sweeps) supply the names
    (Y22). A planned vector that no band holds, with no fallback on the limit, is a load
    error (Y23).
    """
    names = project_names_and_units()
    supplied = {resolve_dimension(key, names) for row in vectors for key in row}
    for limit_name, cfg in limits.items():
        if cfg is None or not cfg.bands:
            continue
        field = f"steps.{step}.limits.{limit_name}.bands"
        for band in cfg.bands:
            for key in band.when:
                if resolve_dimension(key, names) not in supplied:
                    raise ConfigError(
                        file=file,
                        field=field,
                        problem=(
                            f"`when:` name `{key}` has no value source: no sweep of step "
                            f"`{step}` and no loop of the sequence supplies it"
                        ),
                        fix=f"sweep `{key}` on the step or the sequence, or remove it from `when:`",
                    )
        if cfg.has_direct_policy():
            continue
        for row in vectors:
            if select_band(cfg.bands, row) is None:
                applies = ", ".join(describe_when(band.when) for band in cfg.bands)
                raise ConfigError(
                    file=file,
                    field=field,
                    problem=(
                        f"no band of limit `{limit_name}` holds the planned vector "
                        f"{describe_values(row)}; the bands apply when: {applies}"
                    ),
                    fix="add a band whose `when:` covers it, or give the limit its own low/high",
                )


def plan_step(
    sequence: SequenceConfig,
    step: SequenceStep,
    code_limits: dict[str, MeasurementLimitConfig],
    code_prompts: dict[str, PromptConfig],
    values: Mapping[str, Any],
    file: Path,
    code_sweeps: Sequence[SweepEntry] = (),
) -> tuple[EffectiveStep, list[dict[str, Any]]]:
    """One step in one pass: its effective configuration and the rows of its own sweeps.

    *values* is the pass's row of the sequence's loop. The planned vectors (that row plus
    each sweep row) are checked against the step's limit bands.
    """
    try:
        effective = effective_step(
            sequence, step, code_limits, code_prompts, values, code_sweeps=code_sweeps
        )
    except ConfigError as exc:
        raise _with_file(exc, file) from exc
    rows = sweep_rows(effective.entry.sweeps)
    check_when_names(step.name, effective.entry.limits, [{**values, **row} for row in rows], file)
    return effective, rows


def check_sequence(sequence: SequenceConfig, file: Path) -> list[str]:
    """Resolve and check the sequence's planned vectors; one preview line per swept step.

    A line reads ``vin(3) × load(2) = 6 vectors, outer: vin``: the layers outermost first
    (the sequence's own loop, then the step's sweeps), each with its length.
    """
    check_declared_params(sequence, file)
    loop = _sequence_loop(sequence, file)
    previews: list[str] = []
    for step in sequence.steps:
        try:
            effective = effective_step(sequence, step, {}, {})
        except ConfigError as exc:
            raise _with_file(exc, file) from exc
        layers = [*loop, *effective.entry.sweeps]
        check_when_names(step.name, effective.entry.limits, sweep_rows(layers), file)
        if not layers:
            continue
        sizes = [len(sweep_rows([layer])) for layer in layers]
        dims = " × ".join(
            f"{'+'.join(layer.root)}({size})" for layer, size in zip(layers, sizes, strict=True)
        )
        count = math.prod(sizes)
        noun = "vector" if count == 1 else "vectors"
        previews.append(f"{step.name}: {dims} = {count} {noun}, outer: {'+'.join(layers[0].root)}")
    return previews


def _resolve(value: Any, defaults: dict[str, Any]) -> Any:
    """Replace ``{param: name}`` references by the param's value, then expand generators."""
    if isinstance(value, ParamRef):
        return defaults[value.param]
    if isinstance(value, GeneratorCall):
        return generate(value.name, _resolve(value.args, defaults))
    if isinstance(value, dict):
        if set(value) == {"param"} and isinstance(value["param"], str):
            return defaults[value["param"]]
        return {k: _resolve(v, defaults) for k, v in value.items()}
    if isinstance(value, list):
        return [_resolve(v, defaults) for v in value]
    return value


def _resolve_sweeps(sweeps: list[SweepEntry], defaults: dict[str, Any]) -> list[SweepEntry]:
    """Resolve every reference in the sweeps before anything expands."""
    resolved: list[SweepEntry] = []
    for entry in sweeps:
        dims: dict[str, Any] = {}
        for arg, values in entry.root.items():
            try:
                value = _resolve(values, defaults)
            except ValueError as exc:
                problem, _, fix = str(exc).partition(". Fix: ")
                raise ConfigError(field=f"sweeps.{arg}", problem=problem, fix=fix or None) from exc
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


def _type_ok(value: Any, default: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, type(default))


def resolve_step_params(
    step: SequenceStep,
    sequence: SequenceConfig,
    func: Callable[..., Any],
    code_params: dict[str, Any],
    file: Path,
    values: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The values a step hands to its test: constants or resolved ``{param: name}``.

    *values* are this pass's sequence-loop values, which win over the declared defaults.

    *code_params* (the test's ``testerkit_params`` marker) sit under the step's own. A name
    the test has no argument for, or a value whose type differs from the argument's code
    default, is a :class:`ConfigError`.
    """
    arguments = inspect.signature(func).parameters
    accepted = ", ".join(arguments) or "none"
    merged = {**code_params, **step.params}
    resolved: dict[str, Any] = {}
    for name, raw in merged.items():
        field = f"steps.{step.name}.params.{name}"
        if name not in arguments:
            raise ConfigError(
                file=file,
                field=field,
                problem=f"`{step.test}` has no argument `{name}`",
                fix=f"use one of its arguments: {accepted}",
            )
        value = _resolve(raw, {**sequence.params, **(values or {})})
        default = arguments[name].default
        if default is not inspect.Parameter.empty and default is not None:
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
