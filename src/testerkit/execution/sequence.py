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

from typing import Any

from pydantic import BaseModel, Field

from testerkit.models.sequence import SequenceConfig, SequenceStep
from testerkit.models.test_config import MeasurementLimitConfig, PromptConfig, TestEntry
from testerkit.store import merge_definition

__all__ = ["EffectiveStep", "effective_step"]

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
    """The fields a sequence or step states, as the dict :func:`merge_definition` takes."""
    return {name: getattr(model, name) for name in model.model_fields_set if name in _LAYER_FIELDS}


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
    return EffectiveStep(
        entry=entry,
        params=merged.get("params", {}),
        auto_answers=merged.get("auto_answers", {}),
        roles=merged.get("roles", {}),
        removed_limits=sorted(set(code_limits) - set(entry.limits)),
        removed_prompts=sorted(set(code_prompts) - set(entry.prompts)),
    )
