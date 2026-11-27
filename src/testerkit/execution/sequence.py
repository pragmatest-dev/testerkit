"""Resolve a sequence step's effective configuration.

A step's effective config is layered: the test's own code markers, then the
sequence's top-level defaults, then the step (§1.5; later wins). One function
merges the layers following Y79:

* ``limits``, ``params``, ``prompts``, ``auto_answers`` merge by key: a named entry
  replaces the inherited entry whole, a new name adds, ``name: null`` removes.
* ``sweeps``, ``mocks``, ``marks``, ``retry``, ``characteristics``, ``connections``
  and ``roles`` replace whole.

The keyed merge is :func:`testerkit.store.merge_definition` (the rule ``base:`` uses).
Runner-neutral: the pytest plugin reads the code markers off the test and applies the
result as markers.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from testerkit.config_errors import ConfigError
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
    "effective_step",
    "resolve_step_params",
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
    a test, so only a step's ``params`` are a layer.
    """
    names = (n for n in model.model_fields_set if n in _LAYER_FIELDS)
    return {
        name: getattr(model, name)
        for name in names
        if not (name == "params" and isinstance(model, SequenceConfig))
    }


def effective_step(
    sequence: SequenceConfig,
    step: SequenceStep,
    code_limits: dict[str, MeasurementLimitConfig],
    code_prompts: dict[str, PromptConfig],
) -> EffectiveStep:
    """Merge code, sequence defaults and *step* into the step's effective configuration."""
    code_layer: dict[str, Any] = {}
    if code_limits:
        code_layer["limits"] = dict(code_limits)
    if code_prompts:
        code_layer["prompts"] = dict(code_prompts)
    merged = merge_definition(code_layer, _layer(sequence), _KEYED_MAPS)
    merged = merge_definition(merged, _layer(step), _KEYED_MAPS)

    entry = TestEntry.model_validate(
        {
            **{name: merged[name] for name in _ENTRY_FIELDS if merged.get(name) is not None},
            "runner": {"markers": merged["marks"]} if merged.get("marks") else {},
        }
    )
    entry = entry.model_copy(update={"sweeps": _resolve_sweeps(entry.sweeps, sequence.params)})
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
        resolved.append(SweepEntry.model_validate(dims))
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
) -> dict[str, Any]:
    """The values a step hands to its test: constants or resolved ``{param: name}``.

    *code_params* (the test's ``testerkit_params`` marker) sit under the step's own. A name
    the test has no argument for, or a value whose type differs from the argument's code
    default, is a :class:`ConfigError`.
    """
    arguments = inspect.signature(func).parameters
    accepted = ", ".join(arguments) or "none"
    merged = {**code_params, **step.params}
    values: dict[str, Any] = {}
    for name, raw in merged.items():
        field = f"steps.{step.name}.params.{name}"
        if name not in arguments:
            raise ConfigError(
                file=file,
                field=field,
                problem=f"`{step.test}` has no argument `{name}`",
                fix=f"use one of its arguments: {accepted}",
            )
        value = _resolve(raw, sequence.params)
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
        values[name] = value
    return values
