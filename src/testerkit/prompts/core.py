"""Runner-agnostic operator prompt core.

The single entry point is :func:`ask`. Resolution order for *how* a prompt
is presented:

1. An explicit handler installed via :func:`set_prompt_handler` (e.g.
   ``testerkit.api.dialogs.register_as_prompt_handler()`` when the UI is
   active — routes prompts through the dialog queue + UI).
2. ``TESTERKIT_AUTO_CONFIRM`` truthy — non-interactive auto-resolution for
   CI / smoke runs (shared with the dialog manager's auto-respond).
3. The default TTY handler — prints to ``stdout`` and reads ``stdin``.
4. ``PromptUnavailableError`` — no UI, no tty, no auto-confirm.

Everything in this module is runner-agnostic. Pytest, OpenHTF, and plain
scripts all bind into the same handler ContextVar.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from testerkit.execution._state import get_current_context, get_current_step
from testerkit.execution.sidecar import resolve_limit
from testerkit.models.enums import Comparator
from testerkit.models.test_config import PromptConfig
from testerkit.verbs import measure, observe, verify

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


def ask(config: PromptConfig) -> Any:
    """Present a prompt to the operator and return their response.

    Returns:
        - ``confirm``: ``True`` once acknowledged.
        - ``choice``: the selected string from ``config.choices``.
        - ``text``: the operator's typed string.
        - ``number``: the operator's typed number, as a ``float``.
    """
    handler = _prompt_handler_var.get()
    if handler is not None:
        return handler(config)

    if os.environ.get(TESTERKIT_AUTO_CONFIRM):
        return _auto_confirm(config)

    if sys.stdin.isatty():
        return _tty_handler(config)

    raise PromptUnavailableError(
        f"Cannot present prompt {config.message!r}: no UI handler installed, "
        "stdin is not a tty, and TESTERKIT_AUTO_CONFIRM is unset."
    )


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
        idx = choice or 0
        return (config.choices or [])[idx]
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


def _auto_confirm(config: PromptConfig) -> Any:
    return select_value(
        config,
        confirmed=True,
        choice=0,
        value="",
    )


def _tty_handler(config: PromptConfig) -> Any:
    print(f"\n[Prompt] {config.message}")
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


def record_answer(name: str, config: PromptConfig, answer: Any, *, output: bool) -> None:
    """Record and judge the operator's *answer* to a prompt in the active step.

    *output* records the answer as a typed output of the step. A prompt with a ``limit:``
    is judged by the limit resolver, as ``verify`` is: a number is also a measurement
    named *name*, and a miss fails the step; a text answer is compared with ``EQ`` / ``NE``
    against the limit's text ``nominal`` and is not a measurement.
    """
    if get_current_context() is None:
        return
    if output:
        observe(name, answer, unit=config.unit)
    if config.limit is None:
        return
    limit = resolve_limit(config.limit, name=name)
    if limit is None:
        if isinstance(answer, float):
            measure(name, answer, unit=config.unit)
        return
    if isinstance(answer, float):
        verify(name, answer, limit)
        return
    step = get_current_step()
    if step is not None:
        _mark_judged(str(step.id))
    same = answer == limit.nominal
    if same != (limit.comparator == Comparator.EQ):
        raise AssertionError(
            f"{name}: answer {answer!r} is not as required ({limit.comparator.value} "
            f"{limit.nominal!r})"
        )


def _mark_judged(step_id: str) -> None:
    """Flag the step as judged, so a clean exit lands as PASSED rather than DONE."""
    try:
        from testerkit.pytest_plugin.hooks import mark_step_judgment_intent
    except ImportError:
        return  # non-pytest path; no flag to set
    mark_step_judgment_intent(step_id)
