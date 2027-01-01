"""Sequence file models.

Schema for ``sequences/<id>.yaml``: an ordered list of test steps with their own
limits, params and sweeps, plus sequence-wide defaults. Loaded through
:mod:`testerkit.store`.
"""

from __future__ import annotations

import math
import re
import string
import threading
from collections.abc import Mapping
from contextvars import ContextVar
from typing import Annotated, Any, ClassVar, Literal, Self, get_args, get_origin

from pydantic import (
    AliasChoices,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    ModelWrapValidatorHandler,
    PrivateAttr,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    Tag,
    ValidationError,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema
from pydantic_core import ErrorDetails

from testerkit.config_errors import (
    USEFIXTURES_FIX,
    USEFIXTURES_PROBLEM,
    ConfigError,
    did_you_mean,
    raise_all,
)
from testerkit.models.config_problem import distinct_errors
from testerkit.models.test_config import (
    MeasurementLimitConfig,
    MockEntry,
    ParamRef,
    PromptConfig,
    RetryConfig,
    SequenceSweepEntry,
    check_parts_key,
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


def reject_propagate(data: Any) -> None:
    """``on_fail: propagate`` is gone: a call step takes ``continue`` or ``stop`` like any step."""
    if isinstance(data, dict) and data.get("on_fail") == "propagate":
        raise ConfigError(
            field="on_fail",
            problem="`on_fail: propagate` is no longer a value; `on_fail` is `continue` or `stop`",
            fix=(
                "use `stop` to end the caller when this call fails, or `continue` to carry on "
                "(a stop inside a called sequence ends only that call)"
            ),
        )


def reject_timeout_key(data: Any) -> None:
    """``timeout:`` is not a key anywhere; the step's clock is ``timeout_seconds:``."""
    if isinstance(data, dict) and "timeout" in data:
        raise ConfigError(
            field="timeout",
            problem="`timeout` is not a key",
            fix="use `timeout_seconds:` (a positive number of seconds)",
        )


def _check_timeout_seconds(value: Any) -> Any:
    """``timeout_seconds:`` is a positive number of seconds."""
    if value is None:
        return value
    if (
        isinstance(value, bool)
        or not isinstance(value, int | float)
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ConfigError(
            field="timeout_seconds",
            problem=f"`timeout_seconds:` must be a positive number of seconds; got {value!r}",
            fix="write a number above zero, e.g. `timeout_seconds: 30`",
        )
    if value > threading.TIMEOUT_MAX:
        raise ConfigError(
            field="timeout_seconds",
            problem=f"`timeout_seconds:` is longer than a timer can hold; got {value!r}",
            fix=f"write at most {int(threading.TIMEOUT_MAX)}, or leave the key out for no limit",
        )
    return value


#: A step's time limit in seconds (a positive number).
TimeoutSeconds = Annotated[float | None, BeforeValidator(_check_timeout_seconds)]


def _reject_old_keys(data: Any, replacements: dict[str, str]) -> None:
    if not isinstance(data, dict):
        return
    raise_all(
        [
            ConfigError(field=old, problem=f"`{old}` is no longer a key here", fix=f"use {new}")
            for old, new in replacements.items()
            if old in data
        ]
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


def _check_skip(value: Any) -> Any:
    """``skip:`` is ``true``, ``false`` or a reason; a blank reason is an error (Y218 (60))."""
    if isinstance(value, str) and value.strip() == "":
        raise ConfigError(
            field="skip",
            problem="`skip:` has an empty reason",
            fix="write the reason, or use `skip: true`",
        )
    return value


SkipValue = Annotated[bool | str | None, BeforeValidator(_check_skip)]


def check_marks(marks: Any) -> Any:
    """``marks`` is a list of single-key plugin marks; TesterKit marks, ``parametrize`` and
    ``skip`` error."""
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
        if name == "timeout":
            raise ConfigError(
                field="marks",
                problem="`timeout` cannot go in `marks:`",
                fix="use `timeout_seconds:` (TesterKit stops the step itself)",
            )
        if name == "parametrize":
            raise ConfigError(
                field="marks",
                problem="`parametrize` cannot go in `marks:`",
                fix="use `sweeps:`",
            )
        if name == "skip":
            raise ConfigError(
                field="marks",
                problem="`skip` cannot go in `marks:`",
                fix='use the `skip:` key (`skip: true` or `skip: "<reason>"`)',
            )
    return marks


def _check_fields(data: Any, *, old_keys: dict[str, str], step_level: bool) -> None:
    """Checks shared by a step and the sequence's own defaults."""
    if not isinstance(data, dict):
        return
    _reject_old_keys(data, old_keys)
    _check_limit_refs(data.get("limits"))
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
                problem=f"{where}: {names} is in more than one item under `sweeps:`",
                fix="name it in one item only; names that change together share an item",
            )


#: The keys a ``null`` clears an inherited setting through (Y218 (96)).
CLEARABLE_KEYS = ("on_fail", "on_error", "timeout_seconds")


def _without_unstated(model: BaseModel, data: Any, info: SerializationInfo) -> Any:
    if info.mode_is_json() and isinstance(data, dict):
        for key in CLEARABLE_KEYS:
            if key not in model.model_fields_set and data.get(key, False) is None:
                del data[key]
    return data


class Clearable(BaseModel):
    """A model with keys where a written ``null`` and a key left out differ."""

    @model_serializer(mode="wrap")
    def _omit_unstated(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo):
        """In JSON a ``null`` of such a key is a clear, so a key nobody stated is left out: what
        is read can be sent back to save without clearing anything."""
        return _without_unstated(self, handler(self), info)


class _Name(BaseModel):
    """The ``name:`` every step has."""

    name: str = Field(description="Name of the step in results and in `requires`.")
    #: The word of the list the step is written in, set by its sequence.
    _list_word: str = PrivateAttr(default="steps")
    #: ``(map, name)`` of this step's own entries that a profile's ``null`` takes away: nothing
    #: beneath the step need set them.
    _taken: frozenset[tuple[str, str]] = PrivateAttr(default=frozenset())
    #: The ``limits:`` maps that a profile's entry was laid over: the units they state still
    #: count (Y306).
    _under_limits: tuple[dict[str, Any], ...] = PrivateAttr(default=())

    @property
    def list_word(self) -> str:
        """``setup``, ``cleanup``, or the word the file uses for the list between them."""
        return self._list_word

    @property
    def where(self) -> str:
        """How an error names the step: ``<list>.<name>``."""
        return f"{self._list_word}.{self.name}"

    @field_validator("name", mode="before")
    @classmethod
    def _not_a_yaml_boolean(cls, name: Any) -> Any:
        if isinstance(name, bool):
            raise ConfigError(
                field="name",
                problem=(
                    f"a step name was read as the YAML boolean {name}: "
                    "`on`, `off`, `yes` and `no` are booleans"
                ),
                fix='write the name in quotes (`name: "off"`) or choose another name',
            )
        return name

    @field_validator("name")
    @classmethod
    def _check_name(cls, name: str) -> str:
        if not _NAME_PATTERN.fullmatch(name):
            raise ConfigError(
                field="name",
                problem=(
                    f"step name {name!r} must start with a letter or underscore and use only "
                    "letters, digits and underscores (no '/')"
                ),
                fix="rename the step (a `/` is how a path joins a call to its step: `call/step`)",
            )
        return name


class SequenceLimit(MeasurementLimitConfig):
    """A limit entry in a sequence file: its bounds and ``characteristic:`` may be
    ``{param: name}``, read from the sequence's params before the step runs (Y161)."""

    low: float | ParamRef | None = Field(  # type: ignore[assignment]
        default=None, description="Lowest value that passes."
    )
    high: float | ParamRef | None = Field(  # type: ignore[assignment]
        default=None, description="Highest value that passes."
    )
    nominal: float | str | ParamRef | None = Field(  # type: ignore[assignment]
        default=None,
        description=(
            "Expected value: compared with `EQ` and `NE`, or the middle of a tolerance. A "
            "text stated alone is the only answer that passes."
        ),
    )
    characteristic: str | ParamRef | None = Field(  # type: ignore[assignment]
        default=None,
        description=(
            "Characteristic of the part that the limit comes from, by its name in the part file."
        ),
    )
    bands: list[SequenceLimit] = Field(  # type: ignore[assignment]
        default_factory=list,
        description=(
            "Limits that each hold under their own conditions (`when`); the narrowest one "
            "that fits is used. Each is complete by itself; of the fields beside `bands`, "
            "only `unit` holds for it too."
        ),
    )


class _StepFields(BaseModel):
    """The fields a test step has."""

    model_config = ConfigDict(extra="forbid")

    limits: dict[str, SequenceLimit | None] = Field(
        default_factory=dict,
        description=(
            "Limits of the step's measurements, by the name of the measurement; `null` "
            "records the value without judging it."
        ),
    )
    params: dict[str, Any] = Field(
        default_factory=dict, description="Values that the test receives as arguments, by name."
    )
    sweeps: list[SequenceSweepEntry] = Field(
        default_factory=list,
        description="Values that the step is repeated with; every combination is one vector.",
    )
    mocks: list[MockEntry] = Field(
        default_factory=list, description="What is mocked in this step, and what the mock returns."
    )
    retry: RetryConfig | None = Field(
        default=None, description="How often and when the step is tried again."
    )
    prompts: dict[str, PromptConfig | None] = Field(
        default_factory=dict,
        description=(
            "Questions that the test asks the operator, by name; `null` removes an inherited one."
        ),
    )
    characteristics: list[str] = Field(
        default_factory=list,
        description=(
            "Characteristics of the part that the step tests, by name; the step uses the "
            "connections at their pins."
        ),
    )
    connections: list[str] | dict[str, Any] | None = Field(
        default=None,
        description=(
            "Connections that the step uses: a list of names from the fixture, or the "
            "channels of each instrument role."
        ),
    )
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the steps that must have ended as passed or done before this one "
            "runs; otherwise it is skipped."
        ),
    )
    roles: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Which instrument of the station the step uses for a role that the test names."
        ),
    )
    description: str | None = Field(default=None, description="What the step does, as free text.")
    auto_answers: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Answers that TesterKit gives by itself, by the name of the prompt, when a "
            "run uses auto answers."
        ),
    )
    marks: list[dict[str, Any]] = Field(
        default_factory=list,
        description="`pytest` marks of plugins, such as `flaky`, each with its value.",
    )
    skip: SkipValue = Field(default=None, description="`true` or a reason skips the step.")

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        reject_timeout_key(data)
        _check_fields(data, old_keys=_STEP_ONLY_OLD_KEYS | _OLD_KEYS, step_level=True)
        return data

    @field_validator("marks", mode="before")
    @classmethod
    def _check_marks(cls, marks: Any) -> Any:
        return check_marks(marks)

    @model_validator(mode="after")
    def _check_judged_once(self) -> Self:
        check_prompt_limits(self.prompts, self.limits)
        return self


class _TestKey(BaseModel):
    test: str = Field(
        description="Test that the step runs, such as `tests/test_rail.py::test_rail`."
    )


class _SequenceKey(BaseModel):
    sequence: str = Field(
        description=("Sequence that the step runs: its file name in `sequences/` without `.yaml`.")
    )


class TestStepConfig(Clearable, _StepFields, _TestKey, _Name):
    """One test step of a sequence."""

    __test__: ClassVar[bool] = False  # not a test for pytest to collect

    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after the step failed: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `continue`."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in the step: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `stop`."
        ),
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that the step may take before it is stopped, or one run of the sequence "
            "that the step calls; waiting for an operator doesn't count."
        ),
    )


class _ActionKey(BaseModel):
    action: str = Field(
        description=(
            "Python function that the step runs to do something, not to judge it, such as "
            "`tests/actions.py::warm_up`."
        )
    )


class ActionStep(Clearable, _StepFields, _ActionKey, _Name):
    """A step of code that does something and is not meant to judge.

    It runs exactly like a ``test:`` step and takes the same keys, except ``limits:``: it
    inherits the sequence's limits, and it records ``step_type`` ``action``. Code that judges
    anyway (``verify``, a plain ``assert``) counts, and a warning says to use ``test:``.
    """

    # An action states no limits of its own: the key is refused when the file loads.
    limits: SkipJsonSchema[dict[str, SequenceLimit | None]] = Field(
        default_factory=dict, exclude=True
    )
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after the step failed: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `continue`."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in the step: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `stop`."
        ),
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that the step may take before it is stopped, or one run of the sequence "
            "that the step calls; waiting for an operator doesn't count."
        ),
    )

    @model_validator(mode="before")
    @classmethod
    def _refuse_limits(cls, data: Any) -> Any:
        if isinstance(data, dict) and "limits" in data:
            raise ConfigError(
                field="limits",
                problem="an `action:` step takes no `limits:` (it is not meant to judge)",
                fix=(
                    "use `test:` for a step with limits, or remove `limits:` (the sequence's "
                    "own `limits:` apply to the action)"
                ),
            )
        return data

    @property
    def test(self) -> str:
        """What the step runs, as a ``test:`` step names it."""
        return self.action


#: A step that runs code: a ``test:`` or an ``action:``. Everything but the verdict is shared.
CodeStep = TestStepConfig | ActionStep
CODE_STEPS = (TestStepConfig, ActionStep)


class SequenceStepConfig(Clearable, _SequenceKey, _Name):
    """A step that runs another sequence; it sets only what the callee declares (Y161).

    ``params`` and ``sweeps`` are keyed by the callee's params; ``roles`` maps the callee's
    role names to the caller's. ``on_fail`` acts on the call's result like any step's: ``stop``
    ends the caller when the call fails, ``continue`` carries on. A stop inside the call ends
    only the call.
    """

    model_config = ConfigDict(extra="forbid")

    params: dict[str, Any] = Field(
        default_factory=dict, description="Values for the params of the called sequence, by name."
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that one run of the called sequence may take, in place of the value at the "
            "top of its file; `null` removes that one."
        ),
    )
    sweeps: list[SequenceSweepEntry] = Field(
        default_factory=list,
        description=(
            "Values that the called sequence is repeated with; every combination is one vector."
        ),
    )
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the steps that must have ended as passed or done before this one "
            "runs; otherwise it is skipped."
        ),
    )
    roles: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Which instrument of the station the called sequence uses for each of its roles."
        ),
    )
    description: str | None = Field(default=None, description="What the step does, as free text.")
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after the step failed: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `continue`."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in the step: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `stop`."
        ),
    )
    skip: SkipValue = Field(
        default=None, description="`true` or a reason skips the called sequence with all its steps."
    )

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        reject_propagate(data)
        reject_timeout_key(data)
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


class PromptStep(Clearable, _Name):
    """A step that asks the operator: one prompt, optionally judged."""

    model_config = ConfigDict(extra="forbid")

    prompt: PromptConfig = Field(description="Question that the step asks the operator.")
    params: dict[str, Any] = Field(
        default_factory=dict, description="Values that the text of the prompt can use, by name."
    )
    sweeps: list[SequenceSweepEntry] = Field(
        default_factory=list,
        description="Values that the prompt is repeated with; every combination is one vector.",
    )
    requires: list[str] = Field(
        default_factory=list,
        description=(
            "Names of the steps that must have ended as passed or done before this one "
            "runs; otherwise it is skipped."
        ),
    )
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after the step failed: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `continue`."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in the step: `continue` or `stop`; left out, the "
            "setting of the sequence, and without one `stop`."
        ),
    )
    description: str | None = Field(default=None, description="What the step does, as free text.")
    level: Literal["run"] | None = Field(
        default=None, description="`run` saves the answer with the run, not only with the step."
    )
    auto_answer: Any = Field(
        default=None,
        description=("Answer that TesterKit gives by itself when a run uses auto answers."),
    )
    skip: SkipValue = Field(default=None, description="`true` or a reason skips the step.")

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        reject_timeout_key(data)
        if isinstance(data, dict) and "timeout_seconds" in data:
            raise ConfigError(
                field="timeout_seconds",
                problem="a prompt step cannot set `timeout_seconds:`; its prompt has its own",
                fix="set `timeout_seconds:` inside `prompt:`",
            )
        _check_fields(data, old_keys=_STEP_ONLY_OLD_KEYS | _OLD_KEYS, step_level=True)
        return data

    @model_validator(mode="after")
    def _check_prompt(self) -> Self:
        known = {*self.params, *(key for layer in self.sweeps for key in layer.root)}
        for field_name in _placeholders(self.prompt.message):
            if field_name not in known:
                listed = ", ".join(sorted(known)) or "none"
                raise ConfigError(
                    field=f"{_LIST_WORD.get()}.{self.name}.prompt.message",
                    problem=(
                        f"step {self.name!r}: `{{{field_name}}}` in the message is not a "
                        "param of this step"
                    ),
                    fix=f"use one of the step's params or sweep keys ({listed}), or remove it",
                )
        if "auto_answer" in self.model_fields_set:
            check_auto_answer(self.name, self.prompt, self.auto_answer)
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


def check_auto_answer(owner: str, prompt: PromptConfig, answer: Any) -> None:
    """An auto answer is a number for a number prompt and one of the ``choices`` for a choice
    prompt (a ``{param:}`` is read at run time, so it is not checked here)."""
    if is_param_ref(answer):
        return
    if prompt.prompt_type == "number":
        try:
            float(str(answer))
        except ValueError:
            raise ConfigError(
                field=f"{_LIST_WORD.get()}.{owner}",
                problem=f"{owner!r}: the auto answer {answer!r} is not a number",
                fix="give the number prompt a number, or a `{param: name}`",
            ) from None
        return
    if prompt.prompt_type != "choice" or not prompt.choices:
        return
    if answer not in prompt.choices:
        raise ConfigError(
            field=f"{_LIST_WORD.get()}.{owner}",
            problem=(f"{owner!r}: the auto answer {answer!r} is not one of the prompt's choices"),
            fix=f"use one of: {', '.join(prompt.choices)}",
        )


def _step_kind(value: Any) -> str:
    """Which step type a step is: exactly one of ``test:``, ``action:``, ``sequence:`` or
    ``prompt:``."""
    if isinstance(value, BaseModel):
        return {
            "TestStepConfig": "test",
            "ActionStep": "action",
            "SequenceStepConfig": "sequence",
            "PromptStep": "prompt",
        }[type(value).__name__]
    present = [
        key
        for key in ("test", "action", "sequence", "prompt")
        if isinstance(value, dict) and key in value
    ]
    if len(present) != 1:
        name = value.get("name", "<unnamed>") if isinstance(value, dict) else "<unnamed>"
        raise ConfigError(
            field=f"{_LIST_WORD.get()}.{name}",
            problem=(
                f"step {name!r} has "
                + ("none of" if not present else f"more than one of ({', '.join(present)}) among")
                + " `test:`, `action:`, `sequence:` and `prompt:`"
            ),
            fix=(
                "a step is exactly one of `test:` (a test), `action:` (code that does something "
                "and does not judge), `sequence:` (a call) or `prompt:`"
            ),
        )
    return present[0]


Step = Annotated[
    Annotated[TestStepConfig, Tag("test")]
    | Annotated[ActionStep, Tag("action")]
    | Annotated[SequenceStepConfig, Tag("sequence")]
    | Annotated[PromptStep, Tag("prompt")],
    Discriminator(_step_kind),
]


_STEP_CLASSES: dict[str, type[BaseModel]] = {
    "test": TestStepConfig,
    "action": ActionStep,
    "sequence": SequenceStepConfig,
    "prompt": PromptStep,
}


def _step_name(steps: Any, index: Any) -> str | None:
    """The name of the step at *index* of the list as it was given."""
    try:
        step = steps[index]
    except (IndexError, KeyError, TypeError):
        return None
    name = step.get("name") if isinstance(step, dict) else getattr(step, "name", None)
    return name if isinstance(name, str) and name else None


def _model_at(annotation: Any, path: list[str]) -> type[BaseModel] | None:
    """The model that reads the entry at *path* under *annotation*, or None when none does."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if not path:
            return annotation
        field = annotation.model_fields.get(path[0])
        return None if field is None else _model_at(field.annotation, path[1:])
    args = get_args(annotation)
    if get_origin(annotation) in (dict, list):
        return _model_at(args[-1], path[1:]) if path else None
    # A union: the member that is a model (``RetryConfig | None``).
    return next((model for arg in args if (model := _model_at(arg, path))), None)


def _unknown_key_fix(root: type[BaseModel], what: str, path: list[str]) -> str:
    """The fix for the unknown key at *path* under *root*, which is *what* (``a test step``):
    the nearest key and every key its own entry (*what*, or ``retry:``, a limit, a prompt
    in it) takes."""
    *parent, key = path
    fix = f"remove `{key}:` (or fix its spelling)"
    model = _model_at(root, parent)
    if model is None:
        return fix
    allowed = [
        word
        for name, field in model.model_fields.items()
        if not field.exclude
        for word in (
            field.validation_alias.choices
            if isinstance(field.validation_alias, AliasChoices)
            else [name]
        )
        if isinstance(word, str)
    ]
    owner = f"`{'.'.join(parent)}:`" if parent else what
    hint = did_you_mean(key, allowed)
    return (
        (f"did you mean {hint!r}? " if hint else "")
        + f"{fix}; {owner} takes: "
        + ", ".join(f"`{name}`" for name in allowed)
    )


def unknown_key_error(exc: ValidationError, root: type[BaseModel], what: str) -> ConfigError | None:
    """The errors for unknown keys in a file's own entries, with the keys that are allowed
    there, the first carrying the others; ``None`` when *exc* opens with something else, or a
    validator says more."""
    errors = exc.errors()
    if errors[0]["type"] != "extra_forbidden" or any(
        isinstance(e.get("ctx", {}).get("error"), ConfigError) for e in errors
    ):
        return None
    found: list[ConfigError] = []
    for error in distinct_errors(errors):
        loc = [str(part) for part in error["loc"]]
        unknown = error["type"] == "extra_forbidden"
        found.append(
            ConfigError(
                problem=error["msg"],
                field=".".join(loc),
                fix=_unknown_key_fix(root, what, loc) if unknown else None,
            )
        )
    first, *rest = found
    if rest:
        first = ConfigError(
            problem=f"{first.problem} (and {len(rest)} more)", field=first.field, fix=first.fix
        )
    first.also = tuple(rest)
    first.listed = (found[0], *rest)
    return first


def _step_error(exc: ValidationError, steps: Any) -> ConfigError:
    """The errors of a list of steps as ``ConfigError``s, the first carrying the others."""
    # A ConfigError raised inside a validator says more than a union branch's type error.
    errors = sorted(
        distinct_errors(exc.errors(), _as_located(steps)),
        key=lambda e: not isinstance(e.get("ctx", {}).get("error"), ConfigError),
    )
    first, *rest = [found for error in errors for found in _one_step_error(error, steps)]
    first.also = tuple(rest)
    return first


def _as_located(steps: Any) -> dict[int, Any] | None:
    """*steps* as Pydantic names a place in them: the step's place, then its kind."""
    if not isinstance(steps, list):
        return None
    return {place: dict.fromkeys(_STEP_CLASSES, step) for place, step in enumerate(steps)}


def _one_step_error(error: ErrorDetails, steps: Any) -> list[ConfigError]:
    """One error of a step, on a field that names the step, not its place in the list or its
    kind."""
    loc = [str(part) for part in error["loc"]]
    kind = loc[1] if len(loc) > 1 and loc[1] in _STEP_CLASSES else None
    if kind is not None:
        del loc[1]
    name = _step_name(steps, error["loc"][0]) if loc else None
    if name is not None:
        loc[0] = name
    inner = error.get("ctx", {}).get("error")
    if isinstance(inner, ConfigError):
        found = []
        for one in (inner, *inner.also):
            own = one.field
            if name is not None and own is not None:
                listed = f"{_LIST_WORD.get()}.{name}"  # a validator that names the step itself
                if own == listed or own.startswith(f"{listed}."):
                    own = own.removeprefix(listed).removeprefix(".")
            # A field validator's location already ends with the field it names.
            if not own or (loc and loc[-1] == own):
                own = None
            field = ".".join([*loc, own] if own else loc)
            found.append(ConfigError(problem=one.problem, field=field, fix=one.fix, line=one.line))
        return found
    problem = error["msg"].removeprefix("Value error, ")
    fix = "correct the value"
    if error["type"] == "extra_forbidden" and kind is not None:
        article = "an" if kind[0] in "aeiou" else "a"
        fix = _unknown_key_fix(_STEP_CLASSES[kind], f"{article} {kind} step", loc[1:])
    elif error["type"] == "missing":
        fix = f"add `{loc[-1]}:`"
    return [ConfigError(problem=problem, field=".".join(loc), fix=fix)]


CLEANUP_REQUIRES_FIX = (
    "remove `requires:` (and any `{output: ...}`) from the cleanup step; to run steps only "
    "together, put them in a sequence of their own and call it"
)

Section = Literal["setup", "main", "cleanup"]
SECTIONS: tuple[Section, ...] = ("setup", "main", "cleanup")

#: The two words a file may use for the list between ``setup:`` and ``cleanup:``.
MainWord = Literal["main", "steps"]
_BOTH_MAIN_WORDS = "`main:` and `steps:` are the same list; put all steps under one of them"

#: The word of the list being validated, for a step's own error to name it.
_LIST_WORD: ContextVar[str] = ContextVar("_LIST_WORD", default="steps")


def _main_word_schema(schema: dict[str, Any]) -> None:
    schema["properties"]["steps"] = schema["properties"]["main"] | {"title": "Steps"}
    schema["not"] = {"required": ["main", "steps"]}


class SequenceConfig(Clearable):
    """Schema for ``sequences/<id>.yaml``: sequence-wide defaults and the ordered steps.

    The list between ``setup:`` and ``cleanup:`` is ``main``; a file may call it ``steps:``.
    """

    model_config = ConfigDict(extra="forbid", json_schema_extra=_main_word_schema)

    #: The word this sequence was given for ``main``, if it was given one.
    _given_word: MainWord | None = PrivateAttr(default=None)

    id: SkipJsonSchema[str] = Field(exclude=True)
    description: str | None = Field(
        default=None, description="What the sequence tests, as free text; not saved with results."
    )
    parts: list[str] | None = Field(
        default=None,
        description="Parts that the sequence is for, by file name; left out, any part.",
    )
    roles: list[str] = Field(
        default_factory=list,
        description="Instrument roles that a call of this sequence can assign.",
    )
    reserve: list[str] = Field(
        default_factory=list,
        description=(
            "Roles of the instruments that the sequence keeps from before its first step "
            "until after its last."
        ),
    )
    params: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Params of the sequence with their values, which steps, a profile or a call can use."
        ),
    )
    sweeps: list[SequenceSweepEntry] = Field(
        default_factory=list,
        description=(
            "Values that the whole sequence is repeated with; every combination is one vector."
        ),
    )
    limits: dict[str, SequenceLimit | None] = Field(
        default_factory=dict, description="Limits for all steps, by the name of the measurement."
    )
    retry: RetryConfig | None = Field(
        default=None,
        description=(
            "How often and when each step is tried again, where a step doesn't say otherwise."
        ),
    )
    prompts: dict[str, PromptConfig | None] = Field(
        default_factory=dict,
        description="Questions that the tests ask the operator, by name, for all steps.",
    )
    mocks: list[MockEntry] = Field(
        default_factory=list, description="What is mocked in all steps, and what the mock returns."
    )
    marks: list[dict[str, Any]] = Field(
        default_factory=list,
        description=(
            "`pytest` marks of plugins for all steps, such as `flaky`, each with its value."
        ),
    )
    auto_answers: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Answers that TesterKit gives by itself for all steps, by the name of the prompt."
        ),
    )
    on_fail: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after a step failed: `continue` or `stop`; left out, `continue`."
        ),
    )
    on_error: Literal["continue", "stop"] | None = Field(
        default=None,
        description=(
            "What happens after an error in a step: `continue` or `stop`; left out, `stop`."
        ),
    )
    timeout_seconds: TimeoutSeconds = Field(
        default=None,
        description=(
            "Seconds that the whole sequence may take, from its first setup step to the end of "
            "its last step; cleanup steps are never cut off by it."
        ),
    )
    setup: list[Step] = Field(
        default_factory=list, description="Steps that run first, such as switching on the supply."
    )
    main: list[Step] = Field(
        default_factory=list,
        validation_alias=AliasChoices("main", "steps"),
        description=(
            "Steps that test the unit, in order; `main` and `steps` are the same list, "
            "and a file uses one of them."
        ),
    )
    cleanup: list[Step] = Field(
        default_factory=list,
        description=(
            "Steps that run last, whatever happened before, such as switching off the supply."
        ),
    )

    @property
    def main_word(self) -> MainWord:
        """The word for ``main`` in this sequence: the one it was written with."""
        return self._given_word or "steps"

    def with_main_word_of(self, other: SequenceConfig) -> SequenceConfig:
        """This sequence, written with *other*'s word, if *other* was given one."""
        if other._given_word is None:
            return self
        copy = self.model_copy()
        copy._given_word = other._given_word
        return copy

    def keyed_word(self, key: str) -> str:
        """Field name *key* as this sequence writes it: ``main`` is its word."""
        return self.main_word if key == "main" else key

    def keyed_as_written(self, data: dict[str, Any]) -> dict[str, Any]:
        """*data*, keyed by field names, under the words this sequence writes."""
        return {self.keyed_word(key): value for key, value in data.items()}

    @staticmethod
    def in_word_of(content: dict[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
        """A change *content* that names the list by one word, renamed to the word *current*
        uses, so that it changes that list. With both words it is left to be refused."""
        sent = [word for word in get_args(MainWord) if word in content]
        held = [word for word in get_args(MainWord) if word in current]
        if len(sent) != 1 or len(held) != 1:
            return content
        return {held[0] if key == sent[0] else key: value for key, value in content.items()}

    @property
    def all_steps(self) -> list[Step]:
        """Every step in the order it runs: setup, main, cleanup."""
        return [*self.setup, *self.main, *self.cleanup]

    def section_of(self, name: str) -> Section:
        """The list step *name* is in: ``setup``, ``main`` or ``cleanup``."""
        for section in ("setup", "cleanup"):
            if any(step.name == name for step in getattr(self, section)):
                return section  # type: ignore[return-value]
        return "main"

    def listed_steps(self) -> list[tuple[Section, int, Step]]:
        """Every step with the list it is in and its position there, in running order."""
        return [
            (section, index, step)
            for section in SECTIONS
            for index, step in enumerate(getattr(self, section))
        ]

    @model_validator(mode="before")
    @classmethod
    def _check_raw(cls, data: Any) -> Any:
        reject_timeout_key(data)
        check_parts_key(data)
        _check_fields(data, old_keys=_OLD_KEYS, step_level=False)
        return data

    @model_validator(mode="wrap")
    @classmethod
    def _read_main_word(cls, data: Any, handler: ModelWrapValidatorHandler[Self]) -> Self:
        given: MainWord | None = None
        if isinstance(data, dict):
            written = [word for word in get_args(MainWord) if word in data]
            if len(written) > 1:
                raise ConfigError(problem=_BOTH_MAIN_WORDS)
            given = written[0] if written else None
        token = _LIST_WORD.set(given or "steps")
        try:
            sequence = handler(data)
        except ValidationError as exc:
            error = unknown_key_error(exc, cls, "a sequence")
            if error is None:
                raise
            raise error from exc
        finally:
            _LIST_WORD.reset(token)
        if given:
            sequence._given_word = given
        for section, _, step in sequence.listed_steps():
            step._list_word = sequence.keyed_word(section)
        return sequence

    @model_serializer(mode="wrap")
    def _omit_unstated(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo):
        data = _without_unstated(self, handler(self), info)
        return self.keyed_as_written(data) if isinstance(data, dict) else data

    @field_validator("setup", "main", "cleanup", mode="wrap")
    @classmethod
    def _locate_step_errors(
        cls, value: Any, handler: ValidatorFunctionWrapHandler, info: ValidationInfo
    ) -> Any:
        """A step's error names its field by the step's name (``steps.rail.limits``) and
        carries a fix."""
        assert info.field_name is not None
        word = _LIST_WORD.get()
        token = _LIST_WORD.set(word if info.field_name == "main" else info.field_name)
        try:
            return handler(value)
        except ValidationError as exc:
            raise _step_error(exc, value) from exc
        finally:
            _LIST_WORD.reset(token)

    @field_validator("marks", mode="before")
    @classmethod
    def _check_marks(cls, marks: Any) -> Any:
        return check_marks(marks)

    @model_validator(mode="after")
    def _check_judged_once(self) -> Self:
        check_prompt_limits(self.prompts, self.limits)
        return self

    @model_validator(mode="after")
    def _check_reserve(self) -> Self:
        seen: set[str] = set()
        for role in self.reserve:
            if role in seen:
                raise ConfigError(
                    field="reserve",
                    problem=f"`{role}` is listed twice",
                    fix="list each role once under `reserve:`",
                )
            seen.add(role)
            if self.roles and role not in self.roles:
                raise ConfigError(
                    field="reserve",
                    problem=f"`{role}` is not one of the sequence's `roles:`",
                    fix=f"add `{role}` to `roles:`, or remove it from `reserve:`",
                )
        return self

    @model_validator(mode="after")
    def _check_unique_step_names(self) -> Self:
        seen: set[str] = set()
        for step in self.all_steps:
            if step.name in seen:
                raise ConfigError(
                    field=_LIST_WORD.get(),
                    problem=f"step name {step.name!r} is used twice",
                    fix=(
                        "give each step a different `name:` (the names of `setup:`, "
                        f"`{_LIST_WORD.get()}:` and `cleanup:` share one set)"
                    ),
                )
            seen.add(step.name)
        return self

    @model_validator(mode="after")
    def _check_cleanup_steps(self) -> Self:
        """Every cleanup step runs: none can stop the run or wait for another step."""
        for step in self.cleanup:
            for key in ("on_fail", "on_error"):
                if getattr(step, key) == "stop":
                    raise ConfigError(
                        field=f"cleanup.{step.name}.{key}",
                        problem=(
                            f"cleanup step {step.name!r} says `{key}: stop`; every cleanup step "
                            "runs, so one cannot stop the others"
                        ),
                        fix=f"remove `{key}:` from the cleanup step",
                    )
            if step.requires:
                raise ConfigError(
                    field=f"cleanup.{step.name}.requires",
                    problem=(
                        f"cleanup step {step.name!r} requires "
                        f"{', '.join(repr(name) for name in step.requires)}; every cleanup "
                        "step runs, whether or not another step did"
                    ),
                    fix=CLEANUP_REQUIRES_FIX,
                )
        return self
