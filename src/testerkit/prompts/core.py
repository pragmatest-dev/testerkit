"""Runner-agnostic operator prompt core.

The single entry point is :func:`ask`. Resolution order for *how* a prompt
is presented:

1. An explicit handler installed via :func:`set_prompt_handler`.
2. The event-log relay: the question is emitted as ``DialogOpened`` and answered from the
   terminal (when stdin is one) or by an offer from any other process (the operator UI,
   an agent through MCP, ``testerkit dialogs answer``); the first valid answer wins
   (:mod:`testerkit.prompts.relay`).
3. ``PromptUnavailableError`` — no session to ask through and no terminal.

``TESTERKIT_AUTO_CONFIRM`` truthy (the ``--auto-confirm`` switch) comes before all of
these: the operator is not asked; a confirm is pressed Continue and any other prompt
answers with its stand-in.

Everything in this module is runner-agnostic. Pytest, OpenHTF, and plain
scripts all bind into the same handler ContextVar.
"""

from __future__ import annotations

import os
import select
import sys
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, Token
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from testerkit.config_errors import ConfigError
from testerkit.data.events import DialogAnswer
from testerkit.execution._state import (
    captured_as,
    get_current_context,
    get_current_run_scope,
    get_current_site_name,
    get_current_step,
)
from testerkit.execution.dialog_events import (
    emit_dialog_opened,
    emit_dialog_responded,
    relay_target,
)
from testerkit.execution.run_scope import launched_session_id, mark_judged
from testerkit.execution.sequence import _resolve as resolve_refs
from testerkit.execution.sidecar import resolve_limit
from testerkit.models.bounds import COMPARATOR_CHECKS
from testerkit.models.names_and_units import get_project_root
from testerkit.models.test_config import ParamRef, PromptConfig, is_param_ref
from testerkit.prompts.relay import OfferWatch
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


_agent_answers_allowed_var: ContextVar[Callable[[], bool] | None] = ContextVar(
    "_agent_answers_allowed_var", default=None
)


def set_agent_answers_allowed(check: Callable[[], bool] | None) -> Token:
    """Install the run's rule for whether an agent may answer its prompts itself (the
    development phase or mock instruments, Y218 (86)); without one no agent's own answer is
    accepted. Returns the token to hand :func:`reset_agent_answers_allowed`."""
    return _agent_answers_allowed_var.set(check)


def reset_agent_answers_allowed(token: Token) -> None:
    """Put back the rule :func:`set_agent_answers_allowed` replaced."""
    _agent_answers_allowed_var.reset(token)


def _agent_answers_allowed() -> bool:
    check = _agent_answers_allowed_var.get()
    return bool(check()) if check is not None else False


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

    return _ask_interactively(config, recent)


class _OfferTaken(Exception):
    """An answer offered by another process was taken while the terminal was waiting."""


class _TimedOut(Exception):
    """The prompt's timeout ran out."""


def _ask_interactively(config: PromptConfig, recent: list[str]) -> Any:
    """Ask at the terminal and through the event log at once; the first valid answer wins.

    The question is emitted (and flushed) as ``DialogOpened`` so any process on the project
    can answer it. With no session to emit into, only a terminal can: no terminal either is
    :class:`PromptUnavailableError`.
    """
    tty = sys.stdin.isatty()
    relay = relay_target(get_current_run_scope())
    # A run with no terminal waits for an offer only when a launcher started it (it gave the
    # run a session and expects someone to answer); a run started by hand with no terminal
    # (CI) fails at once instead of waiting for nobody.
    if not tty and (relay is None or launched_session_id() is None):
        raise PromptUnavailableError(
            f"Cannot present prompt {config.message!r}: no terminal on stdin, the run was "
            "not started by `testerkit serve` or an MCP server (nobody is set to answer), "
            "and TESTERKIT_AUTO_CONFIRM is unset."
        )
    with _recorded(config, automatic=False, relayed=relay is not None) as record:
        watch = (
            OfferWatch(
                relay[0],
                session_id=relay[1],
                dialog_id=record.dialog_id,
                is_valid=lambda answer: _is_valid_answer(config, answer),
                agent_answers_allowed=record.agent_answers_allowed,
            )
            if relay is not None
            else None
        )
        deadline = (
            None if config.timeout_seconds is None else time.monotonic() + config.timeout_seconds
        )
        with watch if watch is not None else nullcontext():
            try:
                if tty:
                    answer = _tty_handler(config, recent, _line_reader(watch, deadline))
                else:
                    print(f"\n[Prompt] {config.message}")
                    print(
                        "  Waiting for an answer: the operator UI, an agent, or "
                        f"`testerkit dialogs answer {record.dialog_id}`."
                    )
                    assert watch is not None
                    timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
                    if not watch.taken.wait(timeout):
                        raise _TimedOut
                    raise _OfferTaken
            except _OfferTaken:
                assert watch is not None and watch.offer is not None
                answer = _take_offer(config, record, watch)
            except _TimedOut:
                record.timed_out = True
                raise PromptCancelledError(f"Prompt {config.message!r} timed out.") from None
        record.answer = answer
        return answer


def _take_offer(config: PromptConfig, record: _Exchange, watch: OfferWatch) -> Any:
    """The value the accepted offer gives; a cancel ends the prompt as an operator's Stop."""
    offer = watch.offer
    assert offer is not None
    if offer.answered_by == "agent":
        mark_agent_answer()
        record.answered_by = "agent"
    if offer.answer.cancelled:
        record.cancelled = True
        raise PromptCancelledError(f"Prompt {config.message!r} was cancelled.")
    return select_value(
        config,
        confirmed=offer.answer.confirmed,
        choice=offer.answer.choice,
        value=offer.answer.value,
    )


def _is_valid_answer(config: PromptConfig, answer: DialogAnswer) -> bool:
    """Whether an offered answer answers this prompt (a cancel always does)."""
    if answer.cancelled:
        return True
    if config.prompt_type == "confirm":
        return answer.confirmed
    if config.prompt_type == "choice":
        return answer.choice is not None and 0 <= answer.choice < len(config.choices or [])
    if config.prompt_type == "text":
        return answer.value is not None
    if config.prompt_type == "number":
        try:
            parse_number(answer.value)
        except ValueError:
            return False
        return True
    return False


def _line_reader(watch: OfferWatch | None, deadline: float | None) -> Callable[[str], str]:
    """``input`` that also gives way to an offer taken from another process or to the
    prompt's timeout. With neither to watch (or no ``select`` on stdin) it is ``input``."""
    if (watch is None and deadline is None) or sys.platform == "win32":
        return input

    def read(prompt: str = "") -> str:
        sys.stdout.write(prompt)
        sys.stdout.flush()
        while True:
            if watch is not None and watch.taken.is_set():
                sys.stdout.write("\n")
                raise _OfferTaken
            if deadline is not None and time.monotonic() >= deadline:
                sys.stdout.write("\n")
                raise _TimedOut
            ready, _, _ = select.select([sys.stdin], [], [], 0.2)
            if ready:
                line = sys.stdin.readline()
                if line == "":
                    raise EOFError
                return line.rstrip("\n")

    return read


class _Exchange:
    """What a prompt answered (or how it ended), for its dialog events."""

    answer: Any = None
    cancelled: bool = False
    timed_out: bool = False
    answered_by: str = "operator"
    dialog_id: UUID
    agent_answers_allowed: bool = False


def _dialog_title(config: PromptConfig) -> str:
    """A multi-site run asks once per site; the dialog says which site it is for."""
    site = get_current_site_name()
    return f"Site {site}" if site else _DIALOG_TITLES[config.prompt_type]


@contextmanager
def _recorded(
    config: PromptConfig, *, automatic: bool, relayed: bool = False
) -> Iterator[_Exchange]:
    """Record a prompt as the ``DialogOpened`` / ``DialogResponded`` pair, each emitted into
    the run's event log, else (at session start) the session's. A *relayed* prompt's
    ``DialogOpened`` is flushed at once and carries what another process needs to answer it."""
    exchange = _Exchange()
    exchange.dialog_id = uuid4()
    dialog_type = _DIALOG_TYPES[config.prompt_type]
    run_scope = get_current_run_scope()
    step = get_current_step()
    exchange.agent_answers_allowed = relayed and _agent_answers_allowed()
    emit_dialog_opened(
        run_scope,
        dialog_id=exchange.dialog_id,
        dialog_type=dialog_type,
        title=_dialog_title(config),
        message=config.message,
        step_name=getattr(step, "name", None),
        choices=config.choices if config.prompt_type == "choice" else None,
        input_type=(
            ("number" if config.prompt_type == "number" else "text")
            if dialog_type == "input"
            else None
        ),
        agent_answers_allowed=exchange.agent_answers_allowed if relayed else None,
        flush=relayed,
    )
    started = time.monotonic()
    try:
        yield exchange
    except BaseException:
        if not exchange.timed_out:
            exchange.cancelled = True  # an interrupt or end of input is no answer
        raise
    finally:
        value: str | None = None
        choice: int | None = None
        answer = exchange.answer
        if exchange.timed_out:
            response_type = "timed_out"
        elif exchange.cancelled:
            response_type = "cancelled"
        else:
            if automatic:
                response_type = "auto_answered"
            elif exchange.answered_by == "agent":
                response_type = "agent_answered"  # an agent chose the answer itself (Y218 (83))
            else:
                response_type = "answered"
            if config.prompt_type == "choice" and answer in (config.choices or []):
                choice = (config.choices or []).index(answer)
            elif config.prompt_type in ("text", "number") and answer is not None:
                value = str(answer)
        emit_dialog_responded(
            run_scope,
            dialog_id=exchange.dialog_id,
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


def _tty_handler(
    config: PromptConfig,
    recent: list[str] | None = None,
    read: Callable[[str], str] = input,
) -> Any:
    print(f"\n[Prompt] {config.message}")
    if recent and config.prompt_type in ("text", "number"):
        print(f"  Recent: {', '.join(recent)}  (type one, or a new value)")
    if config.prompt_type == "confirm":
        read("Press Enter to continue...")
        return select_value(config, confirmed=True)
    if config.prompt_type == "choice" and config.choices:
        for i, choice in enumerate(config.choices, 1):
            print(f"  {i}. {choice}")
        while True:
            raw = read("Select option: ")
            try:
                selection = int(raw)
            except ValueError:
                print("Invalid selection, try again.")
                continue
            if 1 <= selection <= len(config.choices):
                return select_value(config, choice=selection - 1)
            print("Invalid selection, try again.")
    if config.prompt_type == "text":
        return select_value(config, value=read("Enter value: "))
    if config.prompt_type == "number":
        while True:
            try:
                return select_value(config, value=read("Enter a number: "))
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
