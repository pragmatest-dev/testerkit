"""Sequence file models.

Schema for ``sequences/<id>.yaml``: an ordered list of test steps with their own
limits, params and sweeps, plus sequence-wide defaults. Loaded through
:mod:`testerkit.store`.
"""

from __future__ import annotations

import re
import string
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from testerkit.config_errors import USEFIXTURES_FIX, USEFIXTURES_PROBLEM, ConfigError
from testerkit.models.test_config import (
    MeasurementLimitConfig,
    MockEntry,
    ParamRef,
    PromptConfig,
    RetryConfig,
    SequenceSweepEntry,
    check_prompt_limits,
    is_param_ref,
)

_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

_OLD_KEYS: dict[str, str] = {
    "gate": "a `prompt:` step",
    "expect": "`limit:`",
    "confirm": "a `prompt:` step",
    "aliases": "`roles:`",
    "runner": "`marks:`",
}
_STEP_ONLY_OLD_KEYS: dict[str, str] = {"id": "`name:`"}
# A call step addresses the callee only through its declared params and roles (Y161).
_CALL_REMOVED_KEYS = (
    "limits",
    "retry",
    "prompts",
    "mocks",
    "characteristics",
    "connections",
    "marks",
    "auto_answers",
)


def _reject_old_keys(data: Any, replacements: dict[str, str]) -> None:
    if not isinstance(data, dict):
        return
    for old, new in replacements.items():
        if old in data:
            raise ConfigError(
                field=old,
                problem=f"`{old}` is no longer a key here",
                fix=f"use {new}",
            )


def _contains_param_ref(value: Any) -> bool:
    if is_param_ref(value):
        return True
    if isinstance(value, dict):
        return any(_contains_param_ref(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_param_ref(v) for v in value)
    return False


_LIMIT_REF_FIELDS = ("low", "high", "nominal", "characteristic")


def _check_limit_refs(limits: Any, path: str = "limits") -> None:
    """``{param: name}`` goes only in a limit's bounds and ``characteristic:`` (Y161)."""
    entries = limits.items() if isinstance(limits, dict) else enumerate(limits or [])
    for key, entry in entries:
        if not isinstance(entry, dict):
            continue
        where = f"{path}.{key}"
        for field_name, value in entry.items():
            if field_name == "bands" and isinstance(value, list):
                _check_limit_refs(value, f"{where}.bands")
            elif field_name not in _LIMIT_REF_FIELDS and _contains_param_ref(value):
                raise ConfigError(
                    field=f"{where}.{field_name}",
                    problem="`{param: ...}` is allowed only in a limit's `low`, `high`, "
                    "`nominal` and `characteristic`",
                    fix="write the value, or take the limit from the part with `characteristic:`",
                )


def _check_marks(marks: Any) -> Any:
    """``marks`` is a list of single-key plugin marks; TesterKit marks and ``parametrize`` error."""
    if marks is None:
        return marks
    if not isinstance(marks, list):
        raise ValueError("`marks` is a list of single-key mappings, e.g. [{timeout: 600}]")
    for entry in marks:
        if not isinstance(entry, dict) or len(entry) != 1:
            raise ValueError(f"each `marks` entry is a single-key mapping; got {entry!r}")
        (name,) = entry
        if name.startswith("testerkit_"):
            raise ConfigError(
                field="marks",
                problem=f"`{name}` is a TesterKit mark and cannot go in `marks:`",
                fix=f"use the `{name.removeprefix('testerkit_')}:` key",
            )
        if name == "usefixtures":
            raise ConfigError(field="marks", problem=USEFIXTURES_PROBLEM, fix=USEFIXTURES_FIX)
        if name == "parametrize":
            raise ConfigError(
                field="marks",
                problem="`parametrize` cannot go in `marks:`",
                fix="use `sweeps:`",
            )
    return marks


def _check_fields(data: Any, *, old_keys: dict[str, str], step_level: bool) -> None:
    """Checks shared by a step and the sequence's own defaults."""
    if not isinstance(data, dict):
        return
    _reject_old_keys(data, old_keys)
    _check_limit_refs(data.get("limits"))
    params = data.get("params")
    sweeps = data.get("sweeps")
    if isinstance(sweeps, list):
        seen: set[str] = set()
        repeated: set[str] = set()
        for layer in sweeps:
            if isinstance(layer, dict):
                repeated |= seen & layer.keys()
                seen |= layer.keys()
        if repeated:
            names = ", ".join(sorted(repeated))
            where = f"step {data.get('name')!r}" if step_level else "the sequence"
            raise ConfigError(
                field="sweeps",
                problem=f"{where}: {names} is in more than one sweep layer",
                fix="name each key in one layer only; keys that step together share a layer",
            )
    if step_level and isinstance(params, dict) and isinstance(sweeps, list):
        swept = {
            name for layer in sweeps if isinstance(layer, dict) for name in layer if name in params
        }
        if swept:
            names = ", ".join(sorted(swept))
            raise ConfigError(
                field="sweeps",
                problem=f"{names} is in both `params:` and `sweeps:` of this step",
                fix="a name is either a constant (`params:`) or a loop (`sweeps:`), not both",
            )


class _Name(BaseModel):
    """The ``name:`` every step has."""

    name: str

    @field_validator("name")
    @classmethod
    def _check_name(cls, name: str) -> str:
        if not _NAME_PATTERN.fullmatch(name):
            raise ValueError(
                f"step name {name!r} must start with a letter or underscore and use only "
                "letters, digits and underscores (no '/')"
            )
        return name


class SequenceLimit(MeasurementLimitConfig):
    """A limit entry in a sequence file: its bounds and ``characteristic:`` may be
    ``{param: name}``, read from the sequence's params before the step runs (Y161)."""

    low: float | ParamRef | None = None  # type: ignore[assignment]
    high: float | ParamRef | None = None  # type: ignore[assignment]
    nominal: float | str | ParamRef | None = None  # type: ignore[assignment]
    characteristic: str | ParamRef | None = None  # type: ignore[assignment]
    bands: list[SequenceLimit] = Field(default_factory=list)  # type: ignore[assignment]


class _StepFields(BaseModel):
    """The fields a test step has."""

    model_config = ConfigDict(extra="forbid")

    # ``name: null`` removes an entry inherited from the sequence or the test's code (Y79).
    limits: dict[str, SequenceLimit | None] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    sweeps: list[SequenceSweepEntry] = Field(default_factory=list)
    mocks: list[MockEntry] = Field(default_factory=list)
    retry: RetryConfig | None = None
    prompts: dict[str, PromptConfig | None] = Field(default_factory=dict)
    characteristics: list[str] = Field(default_factory=list)
    connections: list[str] | dict[str, Any] | None = None
    requires: list[str] = Field(default_factory=list)
    roles: dict[str, str] = Field(default_factory=dict)
    description: str | None = None
    auto_answers: dict[str, Any] = Field(default_factory=dict)
    marks: list[dict[str, Any]] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        _check_fields(data, old_keys=_STEP_ONLY_OLD_KEYS | _OLD_KEYS, step_level=True)
        return data

    @field_validator("marks", mode="before")
    @classmethod
    def _check_marks(cls, marks: Any) -> Any:
        return _check_marks(marks)

    @model_validator(mode="after")
    def _check_judged_once(self) -> Self:
        check_prompt_limits(self.prompts, self.limits)
        return self


class _TestKey(BaseModel):
    test: str


class _SequenceKey(BaseModel):
    sequence: str


class SequenceStep(_StepFields, _TestKey, _Name):
    """One test step of a sequence."""

    on_fail: Literal["continue", "stop"] | None = None


class CallStep(_SequenceKey, _Name):
    """A step that runs another sequence; it sets only what the callee declares (Y161).

    ``params`` and ``sweeps`` are keyed by the callee's params; ``roles`` maps the callee's
    role names to the caller's. ``on_fail`` says how far a stop inside the call reaches:
    ``propagate`` (unset) passes it up to the caller, ``continue`` ends only the call, ``stop``
    stops the run if the call fails.
    """

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(default_factory=dict)
    sweeps: list[SequenceSweepEntry] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    roles: dict[str, str] = Field(default_factory=dict)
    description: str | None = None
    on_fail: Literal["continue", "stop", "propagate"] | None = None

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in _CALL_REMOVED_KEYS:
                if key in data:
                    raise ConfigError(
                        field=key,
                        problem=(
                            f"a call step cannot set `{key}:`; the called sequence sets its own"
                        ),
                        fix=(
                            f"set `{key}:` in the called sequence, or pass a value through its "
                            "`params:`"
                        ),
                    )
        _check_fields(data, old_keys=_STEP_ONLY_OLD_KEYS | _OLD_KEYS, step_level=True)
        return data


class PromptStep(_Name):
    """A step that asks the operator: one dialog, optionally judged."""

    model_config = ConfigDict(extra="forbid")

    prompt: PromptConfig
    params: dict[str, Any] = Field(default_factory=dict)
    sweeps: list[SequenceSweepEntry] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    on_fail: Literal["continue", "stop"] | None = None
    description: str | None = None
    # ``run``: the answer lands on the run record (Y153).
    level: Literal["run"] | None = None
    # A CI stand-in answer (Y112); a test step's is ``auto_answers:``.
    auto_answer: Any = None

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        _check_fields(data, old_keys=_STEP_ONLY_OLD_KEYS | _OLD_KEYS, step_level=True)
        return data

    @model_validator(mode="after")
    def _check_prompt(self) -> Self:
        known = {*self.params, *(key for layer in self.sweeps for key in layer.root)}
        for field_name in _placeholders(self.prompt.message):
            if field_name not in known:
                listed = ", ".join(sorted(known)) or "none"
                raise ConfigError(
                    field=f"steps.{self.name}.prompt.message",
                    problem=(
                        f"step {self.name!r}: `{{{field_name}}}` in the message is not a "
                        "param of this step"
                    ),
                    fix=f"use one of the step's params or sweep keys ({listed}), or remove it",
                )
        if "auto_answer" in self.model_fields_set:
            check_stand_in(self.name, self.prompt, self.auto_answer)
        return self


def _placeholders(message: str) -> list[str]:
    """The ``{name}`` fields of *message* (``{{`` is a literal brace)."""
    try:
        parsed = list(string.Formatter().parse(message))
    except ValueError as exc:
        raise ConfigError(
            field="prompt.message",
            problem=f"the message has unbalanced braces ({exc})",
            fix="write `{{` and `}}` for literal braces",
        ) from exc
    return [name.split(".")[0].split("[")[0] for _, name, _, _ in parsed if name is not None]


def check_stand_in(owner: str, prompt: PromptConfig, answer: Any) -> None:
    """A CI stand-in is a number for a number prompt and one of the ``choices`` for a choice
    prompt (a ``{param:}`` is read at run time, so it is not checked here)."""
    if is_param_ref(answer):
        return
    if prompt.prompt_type == "number":
        try:
            float(str(answer))
        except ValueError:
            raise ConfigError(
                field=f"steps.{owner}",
                problem=f"{owner!r}: the stand-in answer {answer!r} is not a number",
                fix="give the number prompt a number, or a `{param: name}`",
            ) from None
        return
    if prompt.prompt_type != "choice" or not prompt.choices:
        return
    if answer not in prompt.choices:
        raise ConfigError(
            field=f"steps.{owner}",
            problem=f"{owner!r}: the stand-in answer {answer!r} is not one of the prompt's choices",
            fix=f"use one of: {', '.join(prompt.choices)}",
        )


def _step_kind(value: Any) -> str:
    """Which step type a step is: exactly one of ``test:``, ``sequence:`` or ``prompt:``."""
    if isinstance(value, BaseModel):
        return {"SequenceStep": "test", "CallStep": "sequence", "PromptStep": "prompt"}[
            type(value).__name__
        ]
    present = [
        key for key in ("test", "sequence", "prompt") if isinstance(value, dict) and key in value
    ]
    if len(present) != 1:
        name = value.get("name", "<unnamed>") if isinstance(value, dict) else "<unnamed>"
        raise ConfigError(
            field=f"steps.{name}",
            problem=(
                f"step {name!r} has "
                + ("none of" if not present else f"more than one of ({', '.join(present)}) among")
                + " `test:`, `sequence:` and `prompt:`"
            ),
            fix="a step is exactly one of `test:` (a test), `sequence:` (a call) or `prompt:`",
        )
    return present[0]


Step = Annotated[
    Annotated[SequenceStep, Tag("test")]
    | Annotated[CallStep, Tag("sequence")]
    | Annotated[PromptStep, Tag("prompt")],
    Discriminator(_step_kind),
]


class SequenceConfig(BaseModel):
    """Schema for ``sequences/<id>.yaml``: sequence-wide defaults and the ordered steps."""

    model_config = ConfigDict(extra="forbid")

    id: SkipJsonSchema[str] = Field(exclude=True)
    roles: list[str] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    sweeps: list[SequenceSweepEntry] = Field(default_factory=list)
    limits: dict[str, SequenceLimit | None] = Field(default_factory=dict)
    retry: RetryConfig | None = None
    prompts: dict[str, PromptConfig | None] = Field(default_factory=dict)
    mocks: list[MockEntry] = Field(default_factory=list)
    marks: list[dict[str, Any]] = Field(default_factory=list)
    auto_answers: dict[str, Any] = Field(default_factory=dict)
    on_fail: Literal["continue", "stop"] | None = None
    steps: list[Step] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        _check_fields(data, old_keys=_OLD_KEYS, step_level=False)
        return data

    @field_validator("marks", mode="before")
    @classmethod
    def _check_marks(cls, marks: Any) -> Any:
        return _check_marks(marks)

    @model_validator(mode="after")
    def _check_judged_once(self) -> Self:
        check_prompt_limits(self.prompts, self.limits)
        return self

    @model_validator(mode="after")
    def _check_unique_step_names(self) -> Self:
        seen: set[str] = set()
        for step in self.steps:
            if step.name in seen:
                raise ConfigError(
                    field="steps",
                    problem=f"step name {step.name!r} is used twice",
                    fix="give each step a different `name:`",
                )
            seen.add(step.name)
        return self
