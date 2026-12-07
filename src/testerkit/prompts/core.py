"""Runner-agnostic operator prompt core.

The single entry point is :func:`ask`. Resolution order for *how* a prompt
is presented:

1. An explicit handler installed via :func:`set_prompt_handler` (e.g.
   ``testerkit.api.dialogs.register_as_prompt_handler()`` when the UI is
   active — routes prompts through the dialog queue + UI).
2. The default TTY handler — prints to ``stdout`` and reads ``stdin``.
3. ``PromptUnavailableError`` — no UI, no tty.

``TESTERKIT_AUTO_CONFIRM`` truthy (the ``--auto-confirm`` switch) comes before all of
these: the operator is not asked; a confirm is pressed Continue and any other prompt
answers with its stand-in.

Everything in this module is runner-agnostic. Pytest, OpenHTF, and plain
scripts all bind into the same handler ContextVar.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any
from uuid import uuid4

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    captured_as,
    get_current_context,
    get_current_run_scope,
    get_current_step,
)
from testerkit.execution.dialog_events import emit_dialog_opened, emit_dialog_responded
from testerkit.execution.run_scope import mark_judged
from testerkit.execution.sequence import _resolve as resolve_refs
from testerkit.execution.sidecar import resolve_limit
from testerkit.models.bounds import COMPARATOR_CHECKS
from testerkit.models.names_and_units import get_project_root
from testerkit.models.test_config import ParamRef, PromptConfig, is_param_ref
from testerkit.store import load_local_state, save_local_state
from testerkit.verbs import measure, verify

PromptHandler = Callable[[PromptConfig], Any]

TESTERKIT_AUTO_CONFIRM = "TESTERKIT_AUTO_CONFIRM"


class PromptUnavailableError(RuntimeError):
    """No way to ask the operator: no UI handler, no tty, no auto-confirm."""


class PromptCancelledError(PromptUnavailableError):
    """The operator stopped, cancelled or timed out a prompt: the run is terminated."""


_prompt_handler_var: ContextVar[PromptHandler | None] = ContextVar(
    "_prompt_handler_var", default=None
)


def set_prompt_handler(handler: PromptHandler | None) -> None:
    """Install (or clear) the active prompt handler.

    UI runners call this to route prompts through their own surface; tests
    use ``set_prompt_handler(None)`` in finally blocks to restore the
    default routing.
    """
    _prompt_handler_var.set(handler)


def get_prompt_handler() -> PromptHandler | None:
    """Return the currently installed prompt handler, if any."""
    return _prompt_handler_var.get()


class _NoStandIn:
    """Marks "the step states no stand-in answer" (``None`` is a value a stand-in may hold)."""

    def __repr__(self) -> str:
        return "NO_STAND_IN"


NO_STAND_IN = _NoStandIn()


_stand_in_var: ContextVar[Any] = ContextVar("_stand_in_var", default=NO_STAND_IN)


def current_stand_in() -> Any:
    """The stand-in answer of the prompt now being asked (``NO_STAND_IN`` when none)."""
    return _stand_in_var.get()


def auto_confirm_mode() -> str | None:
    """The auto-confirm switch: ``"confirm"``, ``"cancel"``, or ``None`` when off.

    The one place the env var is read. ``--auto-confirm`` sets it to ``confirm``; ``cancel``
    answers every prompt with Cancel. Empty, ``0`` and ``false`` (any case) are off; any
    other value is ``confirm``.
    """
    value = os.environ.get(TESTERKIT_AUTO_CONFIRM, "").strip().lower()
    if value in ("", "0", "false"):
        return None
    return "cancel" if value == "cancel" else "confirm"


_answered_by_var: ContextVar[str] = ContextVar("_answered_by_var", default="operator")


def answered_by() -> str:
    """Where the last answer came from: ``operator``; ``agent`` when an agent chose the
    answer itself; ``stand_in`` when the auto-confirm switch gave it. Set by :func:`ask` and
    the dialog bridge, read by :func:`record_answer`."""
    return _answered_by_var.get()


def mark_stand_in_answer() -> None:
    """Record that the answer being given now is a configured stand-in, not an operator's."""
    _answered_by_var.set("stand_in")


def mark_agent_answer() -> None:
    """Record that the answer being given now is an agent's own, not an operator's (an
    answer an agent relays from the operator stays the operator's)."""
    _answered_by_var.set("agent")


def auto_confirm_active() -> bool:
    """Whether the auto-confirm switch is on (``--auto-confirm`` sets the env var)."""
    return auto_confirm_mode() is not None


def is_serial_field(field: str) -> bool:
    """Whether an input is a serial (``serial_number``, ``board_serial``, ...): a serial
    identifies one unit, so its answers are never offered again."""
    return "serial" in field.casefold()


_suggestions_var: ContextVar[tuple[str, ...]] = ContextVar("_suggestions_var", default=())


def current_suggestions() -> list[str]:
    """The recent values offered with the prompt now being asked (newest first; often none).

    A handler (the dialog bridge) reads them as it reads :func:`current_stand_in`.
    """
    return list(_suggestions_var.get())


def _remembered_root(config: PromptConfig, field: str | None) -> Path | None:
    """The project whose recents apply to this prompt; ``None`` when none do.

    Only a text, number or choice prompt of a named, non-serial input in a project.
    """
    if (
        field is None
        or is_serial_field(field)
        or config.prompt_type not in ("text", "number", "choice")
    ):
        return None
    return get_project_root()


def _prompt_is_shown() -> bool:
    """Whether :func:`ask` will actually put the prompt in front of an operator: a handler
    or a terminal, and no auto-confirm (which answers from a stand-in)."""
    return auto_confirm_mode() is None and (
        _prompt_handler_var.get() is not None or sys.stdin.isatty()
    )


def _recent_values(root: Path, field: str) -> list[str]:
    try:
        return load_local_state(root).suggestions(field)
    except (ConfigError, OSError):
        return []


def _remember(root: Path, field: str, answer: Any) -> None:
    """Record an operator's answer; the file is tool state, so a failure never breaks a run."""
    try:
        state = load_local_state(root)
    except (ConfigError, OSError):
        return
    if isinstance(answer, float) and answer.is_integer():
        answer = int(answer)
    state.remember(field, str(answer))
    try:
        save_local_state(root, state)
    except OSError:
        pass


def ask(config: PromptConfig, stand_in: Any = NO_STAND_IN, *, field: str | None = None) -> Any:
    """Present a prompt to the operator and return their response.

    With the auto-confirm switch on, the operator is not asked: a confirm is pressed
    Continue and any other prompt answers with its *stand_in* (no stand-in is a
    ``ConfigError``). The caller records and judges the answer as it would a real one.
    An installed handler (the dialog bridge) reads the stand-in with :func:`current_stand_in`
    and applies the same rule.

    *field* names the input a text, number or choice prompt is for. The last three values an
    operator answered for it are offered (``.testerkit/local.yaml`` of the project; read
    only when the prompt is shown): a text or number prompt lists them as recent values, a
    choice prompt lists them first among its choices. The new answer is remembered. A
    serial is never remembered, and neither is a stand-in's answer. The operator always
    picks: an empty answer never takes a recent value.

    Returns:
        - ``confirm``: ``True`` once acknowledged.
        - ``choice``: the selected string from ``config.choices``.
        - ``text``: the operator's typed string.
        - ``number``: the operator's typed number, as a ``float``.
    """
    root = _remembered_root(config, field)
    recent = (
        _recent_values(root, field)
        if root is not None and field is not None and _prompt_is_shown()
        else []
    )
    if config.prompt_type == "choice":
        # A choice is already a known set: recents only put the newest first.
        config = config.model_copy(update={"choices": _newest_first(config.choices, recent)})
        recent = []
    token = _suggestions_var.set(tuple(recent))
    try:
        answer = _ask(config, stand_in, recent)
    finally:
        _suggestions_var.reset(token)
    if root is not None and field is not None and answered_by() == "operator":
        _remember(root, field, answer)
    return answer


def _newest_first(choices: list[str] | None, recent: list[str]) -> list[str] | None:
    if not choices or not recent:
        return choices
    first = [value for value in recent if value in choices]
    return first + [choice for choice in choices if choice not in first]


def _ask(config: PromptConfig, stand_in: Any, recent: list[str]) -> Any:
    _answered_by_var.set("operator")
    handler = _prompt_handler_var.get()
    if handler is not None:
        token = _stand_in_var.set(stand_in)
        try:
            return handler(config)
        finally:
            _stand_in_var.reset(token)

    mode = auto_confirm_mode()
    if mode is not None:
        if mode == "cancel":
            with _recorded(config, automatic=True) as record:
                record.cancelled = True
                raise PromptCancelledError(f"Prompt {config.message!r} cancelled (auto-confirm).")
        with _recorded(config, automatic=True) as record:
            answer = auto_answer(config, stand_in)
            mark_stand_in_answer()
            record.answer = answer
            return answer

    if sys.stdin.isatty():
        with _recorded(config, automatic=False) as record:
            answer = _tty_handler(config, recent)
            record.answer = answer
            return answer

    raise PromptUnavailableError(
        f"Cannot present prompt {config.message!r}: no UI handler installed, "
        "stdin is not a tty, and TESTERKIT_AUTO_CONFIRM is unset."
    )


class _Exchange:
    """What a prompt answered (or how it ended), for its dialog events."""

    answer: Any = None
    cancelled: bool = False


@contextmanager
def _recorded(config: PromptConfig, *, automatic: bool) -> Iterator[_Exchange]:
    """Record a prompt answered at the terminal or by the auto-confirm switch as the same
    ``DialogOpened`` / ``DialogResponded`` pair the dialog path emits. Each is emitted
    into the run's event log, else (at session start) the session's."""
    dialog_id = uuid4()
    dialog_type = _DIALOG_TYPES[config.prompt_type]
    title = _DIALOG_TITLES[config.prompt_type]
    run_scope = get_current_run_scope()
    emit_dialog_opened(
        run_scope, dialog_id=dialog_id, dialog_type=dialog_type, title=title, message=config.message
    )
    started = time.monotonic()
    exchange = _Exchange()
    try:
        yield exchange
    except BaseException:
        exchange.cancelled = True  # an interrupt or end of input is no answer
        raise
    finally:
        value: str | None = None
        choice: int | None = None
        answer = exchange.answer
        if exchange.cancelled:
            response_type = "cancelled"
        else:
            response_type = "auto_answered" if automatic else "answered"
            if config.prompt_type == "choice" and answer in (config.choices or []):
                choice = (config.choices or []).index(answer)
            elif config.prompt_type in ("text", "number") and answer is not None:
                value = str(answer)
        emit_dialog_responded(
            run_scope,
            dialog_id=dialog_id,
            dialog_type=dialog_type,
            response_type=response_type,
            duration_seconds=time.monotonic() - started,
            value=value,
            choice=choice,
        )


_DIALOG_TYPES = {"confirm": "confirm", "choice": "choice", "text": "input", "number": "input"}
_DIALOG_TITLES = {"confirm": "Confirm", "choice": "Select", "text": "Input", "number": "Input"}


def select_value(
    config: PromptConfig,
    *,
    confirmed: bool = False,
    choice: int | None = None,
    value: str | None = None,
) -> Any:
    """Reduce a prompt result into the value :func:`ask` should return.

    Both the TTY handler and the dialog-bridge dispatcher in
    :mod:`testerkit.api.dialogs.manager` end with the same prompt_type
    fan-out; this helper is the single place that mapping lives.
    """
    if config.prompt_type == "confirm":
        return confirmed
    if config.prompt_type == "choice":
        if choice is None:
            raise ValueError(f"no choice was selected for {config.message!r}")
        return (config.choices or [])[choice]
    if config.prompt_type == "text":
        return value
    if config.prompt_type == "number":
        return parse_number(value)
    raise ValueError(f"unknown prompt_type: {config.prompt_type!r}")


def parse_number(value: str | None) -> float:
    """The number an operator typed; anything else is a ``ValueError`` saying so."""
    try:
        return float((value or "").strip())
    except ValueError:
        raise ValueError(f"a number prompt needs a number; got {value!r}") from None


def resolve_stand_in(value: Any, values: Mapping[str, Any]) -> Any:
    """A stand-in as configured: a plain value, or ``{param: name}`` read from *values*."""
    if isinstance(value, ParamRef):
        name = value.param
    elif is_param_ref(value):
        name = value["param"]
    else:
        return value
    if name not in values:
        raise ConfigError(
            field=name,
            problem=f"a stand-in answer takes `{{param: {name}}}`, which is not a param here",
            fix=f"use one of: {', '.join(sorted(values)) or 'none declared'}",
        )
    return resolve_refs(value, values)


def auto_answer(config: PromptConfig, stand_in: Any = NO_STAND_IN) -> Any:
    """The answer the auto-confirm switch gives: Continue for a confirm, else the stand-in.

    A prompt with no stand-in is a ``ConfigError`` naming the step; a choice stand-in must be
    one of the ``choices``. The first choice and the empty string are never supplied.
    """
    if config.prompt_type == "confirm":
        return True
    step = get_current_step()
    owner = f"step {step.name!r}" if step is not None else "a prompt"
    if isinstance(stand_in, _NoStandIn):
        raise ConfigError(
            field=step.name if step is not None else None,
            problem=f"{owner}: prompt {config.message!r} has no stand-in answer for auto-confirm",
            fix="add `auto_answer:` (a prompt step) or `auto_answers: {<prompt name>: <value>}` "
            "(a test step), or run without --auto-confirm so the operator is asked",
        )
    if config.prompt_type == "choice" and stand_in not in (config.choices or []):
        raise ConfigError(
            field=step.name if step is not None else None,
            problem=f"{owner}: the stand-in answer {stand_in!r} is not one of the prompt's choices",
            fix=f"use one of: {', '.join(config.choices or [])}",
        )
    if config.prompt_type == "number":
        return parse_number(str(stand_in))
    return str(stand_in) if config.prompt_type == "text" else stand_in


def _tty_handler(config: PromptConfig, recent: list[str] | None = None) -> Any:
    print(f"\n[Prompt] {config.message}")
    if recent and config.prompt_type in ("text", "number"):
        print(f"  Recent: {', '.join(recent)}  (type one, or a new value)")
    if config.prompt_type == "confirm":
        input("Press Enter to continue...")
        return select_value(config, confirmed=True)
    if config.prompt_type == "choice" and config.choices:
        for i, choice in enumerate(config.choices, 1):
            print(f"  {i}. {choice}")
        while True:
            raw = input("Select option: ")
            try:
                selection = int(raw)
            except ValueError:
                print("Invalid selection, try again.")
                continue
            if 1 <= selection <= len(config.choices):
                return select_value(config, choice=selection - 1)
            print("Invalid selection, try again.")
    if config.prompt_type == "text":
        return select_value(config, value=input("Enter value: "))
    if config.prompt_type == "number":
        while True:
            try:
                return select_value(config, value=input("Enter a number: "))
            except ValueError:
                print("Not a number, try again.")
    return None


def record_answer(
    name: str, config: PromptConfig, answer: Any, *, output: bool, level: str | None = None
) -> None:
    """Record and judge the operator's *answer* to a prompt in the active step.

    *output* records the answer as a typed output of the step (of the run, with
    ``level="run"``). A prompt with a ``limit:``
    is judged by the limit resolver, as ``verify`` is: a number is also a measurement
    named *name*, and a miss fails the step; a text answer is compared with ``EQ`` / ``NE``
    against the limit's text ``nominal`` and is not a measurement.
    """
    context = get_current_context()
    if context is None:
        return
    is_number = config.prompt_type == "number"
    if is_number and isinstance(answer, int) and not isinstance(answer, bool):
        answer = float(answer)
    if output:
        # The answer is marked by where it came from: a stand-in, or the operator.
        with captured_as(answered_by()):
            context.observe(name, answer, unit=config.unit, level=level)
    if config.limit is None:
        return
    limit = resolve_limit(config.limit, name=name)
    if limit is None:
        if is_number:
            measure(name, answer, unit=config.unit)
        return
    if is_number:
        verify(name, answer, limit)
        return
    step = get_current_step()
    if step is not None:
        mark_judged(str(step.id))
    if not COMPARATOR_CHECKS[limit.comparator.value](limit, answer):
        raise AssertionError(
            f"{name}: answer {answer!r} is not as required ({limit.comparator.value} "
            f"{limit.nominal!r})"
        )
