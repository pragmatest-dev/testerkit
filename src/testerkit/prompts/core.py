"""Runner-agnostic operator prompt core.

The single entry point is :func:`ask`. Resolution order for *how* a prompt
is presented:

1. An explicit handler installed via :func:`set_prompt_handler`.
2. The event-log relay: every run emits the question as ``PromptOpened`` and waits for an
   answer from the terminal (when stdin is one) or an offer from any other process (the
   operator UI, an agent through MCP, ``testerkit prompts answer``); the first valid answer
   wins (:mod:`testerkit.prompts.relay`).
3. ``PromptUnavailableError`` — no session to publish the question through and no terminal.

``TESTERKIT_USE_AUTO_ANSWERS`` truthy (the ``--use-auto-answers`` switch) comes before all of
these: the operator is not asked; a confirm is pressed Continue and any other prompt
gets its auto answer.

Everything in this module is runner-agnostic. Pytest, OpenHTF, and plain
scripts all bind into the same handler ContextVar.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, contextmanager, nullcontext
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any, NamedTuple
from uuid import UUID, uuid4

from testerkit.config_errors import ConfigError, show_config_warning
from testerkit.data._catalog_keys import FILE_URI_SCHEME
from testerkit.data._process import site_count as launch_site_count
from testerkit.data.events import PromptAnswer
from testerkit.data.files import run_file_store
from testerkit.env_vars import NO_WORDS, YES_WORDS
from testerkit.execution._state import (
    captured_as,
    get_current_context,
    get_current_run_scope,
    get_current_site_index,
    get_current_site_name,
    get_current_step,
)
from testerkit.execution.prompt_events import (
    emit_prompt_answered,
    emit_prompt_opened,
    picture_store,
    relay_target,
)
from testerkit.execution.prompt_images import keep_picture, read_picture
from testerkit.execution.run_scope import mark_judged
from testerkit.execution.sequence import _resolve as resolve_refs
from testerkit.execution.sidecar import resolve_limit
from testerkit.execution.sites import site_label
from testerkit.execution.step_timeout import paused_step_timeout
from testerkit.models.bounds import COMPARATOR_CHECKS
from testerkit.models.names_and_units import get_project_root
from testerkit.models.test_config import ParamRef, PromptConfig, is_param_ref
from testerkit.prompts.relay import OfferWatch, OpenPrompt, answer_problem, parse_number_text
from testerkit.store import load_local_state, save_local_state
from testerkit.utils.renamed_keywords import renamed_keywords
from testerkit.utils.waiting import readable
from testerkit.verbs import measure, verify

PromptHandler = Callable[[PromptConfig], Any]

TESTERKIT_USE_AUTO_ANSWERS = "TESTERKIT_USE_AUTO_ANSWERS"


class PromptUnavailableError(RuntimeError):
    """No way to ask the operator: no session to publish through, no tty, no auto answers."""


class PromptStoppedError(PromptUnavailableError):
    """The operator stopped the run at a prompt, or a prompt timed out: the run is terminated."""


class UnansweredInCIError(PromptStoppedError):
    """``CI`` is set and a prompt has no timeout and no auto answer: nothing would
    answer it. It stops the whole run the way a prompt timeout does, wherever it is asked
    (Y218 (120), (121)): no further test runs, nothing is retried, and the run's message names
    ``TESTERKIT_USE_AUTO_ANSWERS``.

    Carries the ``field`` / ``problem`` / ``fix`` of a configuration mistake, rendered as
    :class:`~testerkit.config_errors.ConfigError` renders one. At session start (no run yet) it
    ends pytest as a usage error; inside a test or fixture the run records ``terminated``
    with this text as its message. It is not a ``ConfigError`` (the family a prompt stop
    belongs to is :class:`PromptStoppedError`), so a handler for one never swallows the
    other: catch it before ``PromptUnavailableError`` where both are handled.
    """

    def __init__(self, *, field: str, problem: str, fix: str) -> None:
        self.field = field
        self.problem = problem
        self.fix = fix
        super().__init__(str(ConfigError(field=field, problem=problem, fix=fix)))


_prompt_handler_var: ContextVar[PromptHandler | None] = ContextVar(
    "_prompt_handler_var", default=None
)


def set_prompt_handler(handler: PromptHandler | None) -> None:
    """Install (or clear) the active prompt handler.

    A public extension point: a script or test that answers prompts itself installs one, and
    it comes before every other way of asking. ``set_prompt_handler(None)`` restores the
    default routing (the terminal and the event-log relay).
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
    phase's ``require_operator_answers``, Y285); without one no agent's own answer is
    accepted. Returns the token to hand :func:`reset_agent_answers_allowed`."""
    return _agent_answers_allowed_var.set(check)


def reset_agent_answers_allowed(token: Token) -> None:
    """Put back the rule :func:`set_agent_answers_allowed` replaced."""
    _agent_answers_allowed_var.reset(token)


def _agent_answers_allowed() -> bool:
    check = _agent_answers_allowed_var.get()
    return bool(check()) if check is not None else False


class _NoAutoAnswer:
    """Marks "the step states no auto answer" (``None`` is a value an auto answer may hold)."""

    def __repr__(self) -> str:
        return "NO_AUTO_ANSWER"


NO_AUTO_ANSWER = _NoAutoAnswer()


def auto_answers_mode() -> str | None:
    """The auto-answers switch: ``"on"``, ``"stop"``, or ``None`` when off.

    The one place the env var is read. ``--use-auto-answers`` sets it to ``1``; the values
    are those of :func:`auto_answers_mode_of`. During a run it is what it was at launch
    (:func:`hold_auto_answers`).

    Raises:
        ConfigError: the env var holds another word.
    """
    if _held_auto_answers:
        return _held_auto_answers[-1]
    return auto_answers_mode_of(os.environ.get(TESTERKIT_USE_AUTO_ANSWERS))


# One entry per run in this process, the innermost last (a nested run holds its own).
_held_auto_answers: list[str | None] = []


def hold_auto_answers() -> None:
    """Read the switch now and keep it until :func:`release_auto_answers`."""
    _held_auto_answers.append(auto_answers_mode_of(os.environ.get(TESTERKIT_USE_AUTO_ANSWERS)))


def release_auto_answers() -> None:
    _held_auto_answers.pop()


def auto_answers_is_set(value: str | None) -> bool:
    """Whether a value of the env var says anything: empty, or only spaces, is not set."""
    return bool((value or "").strip())


def auto_answers_mode_of(value: str | None) -> str | None:
    """:func:`auto_answers_mode` for a value of the env var read earlier (``None``: not set).

    ``1``, ``true``, ``yes`` and ``on`` are on; ``0``, ``false``, ``no`` and ``off`` are off;
    ``stop`` stops the run at every prompt; empty is not set. Case does not count.

    Raises:
        ConfigError: any other word.
    """
    if value is None or not auto_answers_is_set(value):
        return None
    word = value.strip().lower()
    if word in NO_WORDS:
        return None
    if word in YES_WORDS:
        return "on"
    if word == "stop":
        return "stop"
    if word == "cancel":
        raise ConfigError(
            field=TESTERKIT_USE_AUTO_ANSWERS,
            problem=f"{value!r} is now 'stop'",
            fix=f"set {TESTERKIT_USE_AUTO_ANSWERS}=stop",
        )
    raise ConfigError(
        field=TESTERKIT_USE_AUTO_ANSWERS,
        problem=f"{value!r} is not one of its values",
        fix="use 1, true, yes or on; 0, false, no or off; or stop",
    )


_answered_by_var: ContextVar[str] = ContextVar("_answered_by_var", default="operator")


def answered_by() -> str:
    """Where the last answer came from: ``operator``; ``agent_relayed`` when an agent passed on
    a person's answer; ``agent`` when an agent chose the answer itself; ``auto_answer`` when the
    auto-answers switch gave it. Set by :func:`ask` and an offer taken from the event log, read by
    :func:`record_answer`."""
    return _answered_by_var.get()


def mark_auto_answer() -> None:
    """Record that the answer being given now is an auto answer, not an operator's."""
    _answered_by_var.set("auto_answer")


def auto_answers_active() -> bool:
    """Whether the auto-answers switch is on (``--use-auto-answers`` sets the env var)."""
    return auto_answers_mode() is not None


def is_serial_field(field: str) -> bool:
    """Whether an input is a serial (``serial_number``, ``board_serial``, ...): a serial
    identifies one unit, so its answers are never offered again."""
    return "serial" in field.casefold()


_suggestions_var: ContextVar[tuple[str, ...]] = ContextVar("_suggestions_var", default=())
# The address of the kept picture of the prompt being asked, for its ``PromptOpened``.
_picture_var: ContextVar[str | None] = ContextVar("_picture_var", default=None)


def current_suggestions() -> list[str]:
    """The recent values offered with the prompt now being asked (newest first; often none).

    They go out with the question, for any answerer to show or offer (Y218 (113)).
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
    """Whether :func:`ask` will actually put the prompt in front of an operator: a handler,
    a terminal or a session to publish it through, and auto answers off."""
    return auto_answers_mode() is None and (
        _prompt_handler_var.get() is not None
        or sys.stdin.isatty()
        or relay_target(get_current_run_scope()) is not None
    )


def _recent_values(root: Path, field: str) -> list[str]:
    try:
        return load_local_state(root).suggestions(field)
    except (ConfigError, OSError):
        return []


def _remember(root: Path, field: str, answer: Any) -> None:
    """Record a person's answer; the file is tool state, so a failure never breaks a run."""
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


@renamed_keywords({"stand_in": "auto_answer"})
def ask(
    config: PromptConfig, auto_answer: Any = NO_AUTO_ANSWER, *, field: str | None = None
) -> Any:
    """Present a prompt to the operator and return their response.

    With the auto-answers switch on, the operator is not asked: a confirm is pressed
    Continue and any other prompt gets its *auto_answer* (none is a
    ``ConfigError``). The caller records and judges the answer as it would a real one.
    An installed handler answers instead, and applies whatever rule it likes.

    *field* names the input a text, number or choice prompt is for. The last three values an
    operator answered for it are offered (``.testerkit/local.yaml`` of the project; read
    only when the prompt is shown): a text or number prompt lists them as recent values, a
    choice prompt lists them first among its choices. The new answer is remembered. A
    serial is never remembered, and neither is an auto answer. The operator always
    picks: an empty answer never takes a recent value.

    Returns:
        - ``confirm``: ``True`` once acknowledged.
        - ``choice``: the selected string from ``config.choices``.
        - ``text``: the operator's typed string.
        - ``number``: the operator's typed number, as a ``float``.
    """
    # The step's clock waits while a person does (a step's ``timeout_seconds``).
    with paused_step_timeout():
        return _ask_and_remember(config, auto_answer, field)


def _ask_and_remember(config: PromptConfig, written: Any, field: str | None) -> Any:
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
        answer = _ask(config, written, recent)
    finally:
        _suggestions_var.reset(token)
    if root is not None and field is not None and answered_by() in ("operator", "agent_relayed"):
        _remember(root, field, answer)
    return answer


def _newest_first(choices: list[str] | None, recent: list[str]) -> list[str] | None:
    if not choices or not recent:
        return choices
    first = [value for value in recent if value in choices]
    return first + [choice for choice in choices if choice not in first]


def _with_kept_picture(config: PromptConfig) -> tuple[PromptConfig, str | None]:
    """*config* and the address of its picture.

    The pictures a run's files and markers name were kept before its first step. One that
    only the code names is read now, and a run that is going is not ended for it: the question
    is asked without the picture and says so.
    """
    if config.image is None:
        return config, None
    store = picture_store(get_current_run_scope())
    try:
        if store is None:
            read_picture(config.image)
            return config, None
        return config, keep_picture(config.image, store)
    except (ConfigError, OSError) as exc:
        problem = exc.problem if isinstance(exc, ConfigError) else str(exc)
        show_config_warning(f"the prompt is asked without its picture: {problem}")
        message = f"{config.message} (The picture {config.image} can't be shown.)"
        return config.model_copy(update={"message": message, "image": None}), None


def _ask(config: PromptConfig, written: Any, recent: list[str]) -> Any:
    _answered_by_var.set("operator")
    handler = _prompt_handler_var.get()
    if handler is not None:
        return handler(config)

    config, picture = _with_kept_picture(config)
    token = _picture_var.set(picture)
    try:
        mode = auto_answers_mode()
        if mode is not None:
            if mode == "stop":
                with _recorded(config, automatic=True) as record:
                    record.stopped = True
                    raise PromptStoppedError(f"Prompt {config.message!r} stopped (auto answers).")
            with _recorded(config, automatic=True) as record:
                answer = auto_answer(config, written)
                mark_auto_answer()
                record.answer = answer
                return answer

        return _ask_interactively(config, recent)
    finally:
        _picture_var.reset(token)


class _OfferTaken(Exception):
    """An answer offered by another process was taken while the terminal was waiting."""

    def __init__(self, watch: OfferWatch) -> None:
        super().__init__("an offered answer was taken")
        self.watch = watch


class _TimedOut(Exception):
    """The prompt's timeout ran out."""


_WAKE = object()  # a wake-up call in the keyboard queue, not a typed line
_END_OF_INPUT = object()
_POLL_SECONDS = 0.1  # how often the reader looks at whether its prompt is still open
_WAIT_SLICE = 0.2  # the longest one wait on the queue lasts (so Ctrl-C is heard on Windows)


def _selectable(stream: Any) -> int | None:
    """The file descriptor of *stream* when ``select`` can wait on it (not on Windows)."""
    if os.name == "nt":
        return None
    try:
        return int(stream.fileno())
    except (AttributeError, OSError, ValueError):
        return None


class _Read(Enum):
    """What one look at the terminal found."""

    NOTHING = "nothing"  # no input within the wait
    LINES = "lines"  # input was read
    END = "end"  # end of input


class _Opened(NamedTuple):
    """One prompt's opening at the keyboard."""

    at: float  # when it opened: a line that arrived before is typed ahead
    taken: int  # how many questions another answerer had taken by then


class _Keyboard:
    """The terminal's typed lines, read by a background thread into a queue while a prompt is
    open (Y218 (114), (119)).

    The thread reads only between :meth:`open` and :meth:`close`, so a test's own ``input()``
    or ``pdb`` owns stdin the rest of the time. Where ``select`` works on stdin it polls and
    stops with the prompt; elsewhere (Windows) one blocked ``readline`` may outlive the prompt
    and take one line, which waits for the next prompt (a line the operator finished for a
    question another answerer took is not told apart there, and can answer the next text,
    number or choice prompt). Each line carries when it arrived: a line already typed when a
    prompt opens is *typed ahead*. A text, number or choice prompt takes typed-ahead lines (a
    barcode scanner answering consecutive prompts); a confirm discards them, so a stray Enter
    cannot confirm a prompt nobody saw. From the moment another answerer takes a question
    (:meth:`taken_elsewhere`) every line is discarded until the next prompt appears (Y218
    (125)): no timing window decides which lines were meant for the taken question. When other
    questions are still open on this keyboard, the first of them shows itself again ("still
    waiting") and that re-show is the next prompt appearing (Y218 (132)). A question the
    keyboard answered itself keeps its typed-ahead lines for the next prompt.

    End of input is final on a pipe or file; on a terminal (Ctrl-D) the next prompt reads again.
    """

    def __init__(self, stream: Any) -> None:
        self.stream = stream
        self._fd = _selectable(stream)
        self._lines: queue.Queue[Any] = queue.Queue()  # (arrived, line) or an end-of-input mark
        self._partial = b""
        # The open count, the reading thread and the discard state (re-entrant: the drain in
        # open() stores lines through it). Always taken after ``_read_lock``, never before.
        self._lock = threading.RLock()
        self._read_lock = threading.Lock()  # one reader of the file descriptor at a time
        self._open = 0
        self._thread: threading.Thread | None = None
        self._eof = False
        self._discarding = False  # another answerer took a question: lines are not kept
        self._taken = 0  # how many questions another answerer has taken (readers compare)

    # -- reading ---------------------------------------------------------------------------

    def _put_text(self, text: str) -> None:
        with self._lock:
            if self._discarding:
                return
            self._lines.put((time.monotonic(), text.rstrip("\r\n")))

    def _take_available(self, wait: float) -> _Read:
        """Read what the terminal holds (waiting up to *wait* s).

        The wait is outside ``_read_lock``: a thread that waits while it holds the lock, again
        and again, keeps a prompt that opens or shows itself again out for seconds."""
        assert self._fd is not None
        try:
            ready = readable(self._fd, wait)
        except (OSError, ValueError):  # the stream was closed: the read below says so
            ready = True
        if not ready:
            return _Read.NOTHING
        with self._read_lock:
            return self._read_held(0)

    def _read_held(self, wait: float) -> _Read:
        """:meth:`_take_available` for a caller that already holds ``_read_lock``."""
        assert self._fd is not None
        try:
            if not readable(self._fd, wait):
                return _Read.NOTHING
            data = os.read(self._fd, 65536)
        except (OSError, ValueError):  # the stream was closed
            data = b""
        if not data:
            return _Read.END
        self._partial += data
        *whole, self._partial = self._partial.split(b"\n")
        for raw in whole:
            self._put_text(raw.decode(errors="replace"))
        return _Read.LINES

    def _end(self) -> None:
        self._eof = True
        self._lines.put(_END_OF_INPUT)

    def _poll_loop(self) -> None:
        while True:
            with self._lock:
                if self._open <= 0:
                    self._thread = None
                    return
            if self._take_available(_POLL_SECONDS) is _Read.END:
                self._end()
                with self._lock:
                    self._thread = None
                return

    def _block_loop(self) -> None:
        """Where ``select`` cannot wait on stdin: one blocked ``readline`` at a time, for as
        long as a prompt is open. The read in flight when the prompt closes may take the next
        line; it waits in the queue for the next prompt."""
        while True:
            with self._lock:
                if self._open <= 0:
                    self._thread = None
                    return
            try:
                line = self.stream.readline()
            except (OSError, ValueError):
                line = ""
            if line == "":
                self._end()
                with self._lock:
                    self._thread = None
                return
            self._put_text(line)

    def _drain(self) -> None:
        """Read everything the terminal already holds, without waiting. The caller holds
        ``_read_lock`` (then ``_lock``)."""
        while self._fd is not None and not self._eof:
            outcome = self._read_held(0)
            if outcome is _Read.END:
                self._end()
            elif outcome is _Read.NOTHING:
                return

    def _forget_end_of_input(self) -> None:
        """A terminal's Ctrl-D is not the end of the session: read again at the next prompt."""
        kept: list[Any] = []
        while True:
            try:
                item = self._lines.get_nowait()
            except queue.Empty:
                break
            if item is not _END_OF_INPUT:
                kept.append(item)
        for item in kept:
            self._lines.put(item)
        self._eof = False

    # -- one prompt ------------------------------------------------------------------------

    def open(self) -> _Opened:
        """A prompt opens: what is already typed is typed-ahead; reading starts. Returns the
        opening, to hand :meth:`reader` and :meth:`close`.

        Lock order everywhere: ``_read_lock`` before ``_lock`` (the reader thread, this method,
        :meth:`taken_elsewhere` and :meth:`_show_again` all take them so)."""
        with self._read_lock, self._lock:
            if self._eof and _is_terminal(self.stream):
                self._forget_end_of_input()
            self._open += 1
            self._drain()  # still discarding after a taken question: what was typed since goes
            self._discarding = False
            opened = _Opened(time.monotonic(), self._taken)
            if self._eof or self._thread is not None:
                return opened
            target = self._poll_loop if self._fd is not None else self._block_loop
            self._thread = threading.Thread(target=target, daemon=True, name="prompt-keyboard")
            self._thread.start()
            return opened

    def close(self, opened: _Opened) -> None:
        """The prompt of *opened* is over."""
        with self._lock:
            self._open -= 1
            last = self._open == 0
            thread = self._thread if last and self._fd is not None else None
        if thread is not None:
            thread.join(_POLL_SECONDS * 5)  # the poll sees the prompt is closed and stops

    def taken_elsewhere(self) -> None:
        """Another answerer took a question: lines are discarded (those already queued too)
        until the next prompt appears (Y218 (125), (132)). Wakes every open prompt's wait: the
        taken one ends, the others show themselves again."""
        with self._read_lock, self._lock:  # no line is added mid-purge
            self._discarding = True
            self._taken += 1
            self._purge(lambda _arrived: True)
            woken = max(self._open, 1)
        for _ in range(woken):
            self.wake()

    def _taken_count(self) -> int:
        with self._lock:
            return self._taken

    def _purge(self, doomed: Callable[[float], bool]) -> None:
        """Drop the queued lines for which ``doomed(arrived)`` holds (marks stay queued).
        The caller holds ``_read_lock`` (then ``_lock``, the order the reader thread takes
        them in) so no line is added while the queue is emptied and refilled."""
        kept: list[Any] = []
        while True:
            try:
                item = self._lines.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple) and doomed(item[0]):
                continue
            kept.append(item)
        for item in kept:
            self._lines.put(item)

    def _show_again(self, message: str) -> None:
        """A prompt still open after another was taken shows itself again; that is the next
        prompt appearing, so lines typed before it are discarded and later ones count."""
        with self._read_lock, self._lock:
            if self._discarding:
                self._drain()  # what was typed before now but not yet read is discarded too
                shown = time.monotonic()
                self._purge(lambda arrived: arrived < shown)
                self._discarding = False
        # Said after lines count again, so a line typed once it is read is never discarded.
        sys.stdout.write(f"\n[Still waiting: {message}]\n")
        sys.stdout.flush()

    @staticmethod
    def _say_answered_elsewhere() -> None:
        sys.stdout.write(
            "[Answered elsewhere: anything typed is discarded until the next prompt.]\n"
        )
        sys.stdout.flush()

    def wake(self) -> None:
        """End a prompt's wait so it looks at whether an offer was taken."""
        self._lines.put(_WAKE)

    def reader(
        self,
        watch: OfferWatch | None,
        deadline: float | None,
        *,
        opened: _Opened,
        typed_ahead: bool,
        message: str = "",
    ) -> Callable[[str], str]:
        """``input`` that gives way to an offer taken from another process or to the
        prompt's timeout; without *typed_ahead* it skips lines typed before the prompt opened
        (*opened*). When another question is taken while this one stays open it shows
        *message* again ("still waiting") with its prompt (Y218 (132)). That counts from the
        opening, not from the first read: a take in between has already started discarding what
        is typed, and only the re-show ends that."""
        seen = opened.taken

        def read(prompt: str = "") -> str:
            nonlocal seen
            sys.stdout.write(prompt)
            sys.stdout.flush()
            while True:
                if watch is not None and watch.taken.is_set():
                    sys.stdout.write("\n")
                    self._say_answered_elsewhere()
                    raise _OfferTaken(watch)
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    sys.stdout.write("\n")
                    raise _TimedOut
                taken = self._taken_count()
                if taken != seen:
                    seen = taken
                    self._show_again(message)
                    sys.stdout.write(prompt)
                    sys.stdout.flush()
                # Never an untimed wait: Ctrl-C is not heard in one on Windows.
                slice_seconds = _WAIT_SLICE if remaining is None else min(remaining, _WAIT_SLICE)
                try:
                    item = self._lines.get(timeout=slice_seconds)
                except queue.Empty:
                    continue
                if item is _WAKE:
                    continue
                if item is _END_OF_INPUT:
                    self._lines.put(_END_OF_INPUT)  # every later read ends too
                    if watch is None:
                        raise EOFError
                    # A closed keyboard no longer answers; an offer or the timeout still can.
                    sys.stdout.write("\n")
                    _wait_for_offer(watch, deadline)
                    self._say_answered_elsewhere()
                    raise _OfferTaken(watch)
                arrived, text = item
                if arrived < opened.at and not typed_ahead:
                    continue  # typed before this confirm appeared
                return str(text)

        return read


def _wait_for_offer(watch: OfferWatch, deadline: float | None) -> None:
    """Wait until an offer is taken. Raises :class:`_TimedOut` at *deadline*. The wait is
    sliced: an untimed one cannot be interrupted by Ctrl-C on Windows."""
    while not watch.taken.wait(_WAIT_SLICE):
        if deadline is not None and time.monotonic() >= deadline:
            raise _TimedOut


def _is_terminal(stream: Any) -> bool:
    try:
        return bool(stream.isatty())
    except (AttributeError, ValueError):
        return False


_keyboard_lock = threading.Lock()
_keyboard: _Keyboard | None = None


def _keyboard_for(stream: Any) -> _Keyboard:
    """The one reader of *stream* (lines it has received stay queued across prompts)."""
    global _keyboard
    with _keyboard_lock:
        if _keyboard is None or _keyboard.stream is not stream:
            _keyboard = _Keyboard(stream)
        return _keyboard


def _unavailable(config: PromptConfig) -> PromptUnavailableError:
    return PromptUnavailableError(
        f"Cannot present prompt {config.message!r}: no terminal on stdin, no session to publish "
        "the question through, and TESTERKIT_USE_AUTO_ANSWERS is unset."
    )


_terminal_scope: Callable[[], AbstractContextManager[None]] = nullcontext


def set_terminal_scope(
    scope: Callable[[], AbstractContextManager[None]] | None,
) -> Callable[[], AbstractContextManager[None]]:
    """Install what runs around a prompt that shows itself at the terminal; a runner that
    captures output (pytest) uses it to hand the terminal back for the prompt (its output,
    its keyboard). ``None`` restores the default (nothing). Returns the scope it replaced."""
    global _terminal_scope
    previous = _terminal_scope
    _terminal_scope = scope or nullcontext
    return previous


def terminal_scope() -> AbstractContextManager[None]:
    """What a caller wraps around its own use of the terminal (output and keyboard): the
    installed terminal scope, which hands the terminal back from output capture."""
    return _terminal_scope()


def in_ci() -> bool:
    """Whether the standard ``CI`` environment variable is set (truthy)."""
    return os.environ.get("CI", "").strip().lower() not in ("", "0", "false")


def _ask_interactively(config: PromptConfig, recent: list[str]) -> Any:
    """Ask at the terminal and through the event log at once; the first valid answer wins.

    Every run publishes its question as ``PromptOpened`` (flushed at once) so any process on
    the project can answer it, and waits (Y218 (112)). A run with a terminal also takes typed
    answers; one without prints a line naming the question and how to answer. Only a run with
    neither a terminal nor a session to publish into has no way to ask. Under ``CI`` a prompt
    with no timeout fails at once (Y218 (120)): nobody is there to answer it.
    """
    if config.timeout_seconds is None and in_ci():
        rules = getattr(get_current_run_scope(), "phase_rules", None)
        use_switch = (
            f"set {TESTERKIT_USE_AUTO_ANSWERS}=1 (--use-auto-answers) with an auto answer, "
        )
        refused = ""
        if rules is not None and rules.requirement("require_operator_answers") is not None:
            use_switch = ""
            refused = (
                f". {TESTERKIT_USE_AUTO_ANSWERS} cannot answer it: phase {rules.phase!r} "
                "refuses auto answers"
            )
        raise UnansweredInCIError(
            field="prompt",
            problem=(
                f"the prompt {config.message!r} has no timeout_seconds and CI is set, so "
                "nothing would answer it"
            ),
            fix=(
                f"{use_switch}pass the answer up front (an identity flag, "
                f"--fixture-definition), or give "
                f"the prompt a timeout_seconds{refused}"
            ),
        )
    with _terminal_scope():
        return _ask_at_terminal_or_relay(config, recent)


def _ask_at_terminal_or_relay(config: PromptConfig, recent: list[str]) -> Any:
    keyboard = _keyboard_for(sys.stdin) if sys.stdin.isatty() else None
    relay = relay_target(get_current_run_scope())
    if keyboard is None and relay is None:
        raise _unavailable(config)
    # The keyboard opens before the question is published, so a line typed once another process
    # can see the question always counts as typed after it appeared.
    opened = keyboard.open() if keyboard is not None else None
    try:
        with _recorded(config, automatic=False, relayed=relay is not None) as record:
            watch = (
                OfferWatch(
                    relay[0],
                    session_id=relay[1],
                    prompt_id=record.prompt_id,
                    is_valid=lambda answer: _is_valid_answer(config, answer),
                    agent_answers_allowed=record.agent_answers_allowed,
                    opened_at=record.opened_at,
                    on_taken=keyboard.taken_elsewhere if keyboard is not None else None,
                )
                if relay is not None
                else None
            )
            deadline = (
                None
                if config.timeout_seconds is None
                else time.monotonic() + config.timeout_seconds
            )
            with watch if watch is not None else nullcontext():
                try:
                    if keyboard is not None and opened is not None:
                        read = keyboard.reader(
                            watch,
                            deadline,
                            opened=opened,
                            typed_ahead=config.prompt_type != "confirm",
                            message=config.message,
                        )
                        answer = _tty_handler(config, recent, read)
                    else:
                        assert watch is not None  # no terminal: the question went to the relay
                        shown = f"  (picture: {config.image})" if config.image else ""
                        print(
                            f"\n[Prompt] {config.message}{shown}  (waiting for an answer: "
                            f"testerkit prompts answer {record.prompt_id} "
                            f"{_ANSWER_OPTIONS[config.prompt_type]}, or the operator UI or an "
                            "agent)",
                            flush=True,
                        )
                        _wait_for_offer(watch, deadline)
                        raise _OfferTaken(watch)
                except _OfferTaken as taken:
                    answer = _take_offer(config, record, taken.watch)
                except _TimedOut:
                    record.timed_out = True
                    raise PromptStoppedError(f"Prompt {config.message!r} timed out.") from None
            record.answer = answer
            return answer
    finally:
        if keyboard is not None and opened is not None:
            keyboard.close(opened)


def ask_open_prompt(
    prompt: OpenPrompt, label: str, is_open: Callable[[], bool], *, data_dir: Path
) -> PromptAnswer | None:
    """Ask another process's open question at this terminal, shown as ``[label] message``
    (a multi-site parent asks for its sites, Y218 (148)), with the keyboard rules of a run's
    own prompt: a confirm takes only what is typed after it appears, text, number and choice
    keep typed-ahead lines (Y218 (119)). Returns the typed answer, or ``None`` when
    *is_open* turns false first (another answerer took the question): typing is then
    discarded until the next prompt appears (Y218 (125), (132)). The caller offers the
    answer."""
    config = PromptConfig(
        message=prompt.message,
        prompt_type=prompt.type,
        choices=prompt.choices if prompt.type == "choice" else None,
    )
    keyboard = _keyboard_for(sys.stdin)
    watch = _ClosedWatch()
    finished = threading.Event()

    def follow() -> None:
        while not finished.wait(_POLL_SECONDS):
            if not is_open():
                watch.taken.set()
                keyboard.taken_elsewhere()
                return

    watcher = threading.Thread(target=follow, daemon=True, name="prompt-open")
    opened = keyboard.open()
    watcher.start()
    try:
        read = keyboard.reader(
            watch,  # type: ignore[arg-type]  # duck-typed: the reader needs only ``taken``
            None,
            opened=opened,
            typed_ahead=config.prompt_type != "confirm",
            message=f"[{label}] {config.message}",
        )
        picture = _saved_path(prompt.image, data_dir)
        result = _tty_handler(config, prompt.suggestions, read, label, picture)
    except _OfferTaken:
        return None
    finally:
        finished.set()
        watcher.join()
        keyboard.close(opened)
    if config.prompt_type == "confirm":
        return PromptAnswer(confirmed=True)
    if config.prompt_type == "choice":
        return PromptAnswer(choice=(config.choices or []).index(result))
    return PromptAnswer(value=str(result))


def _saved_path(uri: str | None, data_dir: Path) -> str | None:
    """Where the run's files store under *data_dir* has the picture at *uri*; the address when
    that is not on this computer."""
    if uri is None:
        return None
    path = run_file_store(data_dir)._backend.local_path(uri.removeprefix(FILE_URI_SCHEME))
    return uri if path is None else str(path)


class _ClosedWatch:
    """What the keyboard reader waits on for a question that is not this process's own: set
    when the question closes."""

    def __init__(self) -> None:
        self.taken = threading.Event()


def _take_offer(config: PromptConfig, record: _Exchange, watch: OfferWatch) -> Any:
    """The value the accepted offer gives; a stop ends the run."""
    offer = watch.offer
    assert offer is not None
    _answered_by_var.set(offer.answered_by)
    record.answered_by = offer.answered_by
    if offer.answer.stopped:
        record.stopped = True
        raise PromptStoppedError(f"The run was stopped at prompt {config.message!r}.")
    return select_value(
        config,
        confirmed=offer.answer.confirmed,
        choice=offer.answer.choice,
        value=offer.answer.value,
    )


def _is_valid_answer(config: PromptConfig, answer: PromptAnswer) -> bool:
    """Whether an offered answer answers this prompt (a stop always does)."""
    return answer_problem(config.prompt_type, answer, choices=config.choices) is None


def _input_type(config: PromptConfig) -> str | None:
    """``text`` or ``number`` for a prompt of that type; ``None`` for other prompts."""
    if config.prompt_type not in ("text", "number"):
        return None
    return config.prompt_type


class _Exchange:
    """What a prompt answered (or how it ended), for its prompt events."""

    answer: Any = None
    stopped: bool = False
    timed_out: bool = False
    answered_by: str = "operator"
    prompt_id: UUID
    opened_at: datetime
    agent_answers_allowed: bool = False


def _prompt_title(config: PromptConfig) -> str:
    """A multi-site run asks once per site; the prompt says which site it is for (its name,
    else its index)."""
    site = get_current_site_name()
    if site or launch_site_count() > 1:
        return f"Site {site_label(site, get_current_site_index())}"
    return _PROMPT_TITLES[config.prompt_type]


@contextmanager
def _recorded(
    config: PromptConfig, *, automatic: bool, relayed: bool = False
) -> Iterator[_Exchange]:
    """Record a prompt as the ``PromptOpened`` / ``PromptAnswered`` pair, each emitted into
    the run's event log, else (at session start) the session's. A *relayed* prompt's
    ``PromptOpened`` is flushed at once and carries what another process needs to answer it."""
    exchange = _Exchange()
    exchange.prompt_id = uuid4()
    prompt_type = config.prompt_type
    run_scope = get_current_run_scope()
    step = get_current_step()
    exchange.agent_answers_allowed = relayed and _agent_answers_allowed()
    exchange.opened_at = datetime.now(UTC)
    emit_prompt_opened(
        run_scope,
        prompt_id=exchange.prompt_id,
        prompt_type=prompt_type,
        title=_prompt_title(config),
        message=config.message,
        step_name=getattr(step, "name", None),
        choices=config.choices if config.prompt_type == "choice" else None,
        input_type=_input_type(config),
        agent_answers_allowed=exchange.agent_answers_allowed if relayed else None,
        suggestions=current_suggestions() or None,
        image=_picture_var.get(),
        flush=relayed,
    )
    started = time.monotonic()
    try:
        yield exchange
    except BaseException:
        if not exchange.timed_out:
            exchange.stopped = True  # an interrupt or end of input is no answer
        raise
    finally:
        value: str | None = None
        choice: int | None = None
        answer = exchange.answer
        if exchange.timed_out:
            response_type = "timed_out"
        elif exchange.stopped:
            response_type = "stopped"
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
        emit_prompt_answered(
            run_scope,
            prompt_id=exchange.prompt_id,
            prompt_type=prompt_type,
            response_type=response_type,
            duration_seconds=time.monotonic() - started,
            value=value,
            choice=choice,
            flush=relayed,
        )


_PROMPT_TITLES = {"confirm": "Confirm", "choice": "Select", "text": "Input", "number": "Input"}
# What to add to ``testerkit prompts answer <id>``, as the waiting line shows it.
_ANSWER_OPTIONS = {
    "confirm": "--confirm",
    "choice": "--choice <index from 0>",
    "text": "--value <text>",
    "number": "--value <number>",
}


def select_value(
    config: PromptConfig,
    *,
    confirmed: bool = False,
    choice: int | None = None,
    value: str | None = None,
) -> Any:
    """Reduce a prompt result into the value :func:`ask` should return.

    The terminal and an answer offered through the event log end with the same prompt_type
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
    number = parse_number_text(value)
    if number is None:
        raise ValueError(f"a number prompt needs a number; got {value!r}")
    return number


def resolve_auto_answer(value: Any, values: Mapping[str, Any]) -> Any:
    """An auto answer as configured: a plain value, or ``{param: name}`` read from *values*."""
    if isinstance(value, ParamRef):
        name = value.param
    elif is_param_ref(value):
        name = value["param"]
    else:
        return value
    if name not in values:
        raise ConfigError(
            field=name,
            problem=f"an auto answer takes `{{param: {name}}}`, which is not a param here",
            fix=f"use one of: {', '.join(sorted(values)) or 'none declared'}",
        )
    return resolve_refs(value, values)


@renamed_keywords({"stand_in": "written"})
def auto_answer(config: PromptConfig, written: Any = NO_AUTO_ANSWER) -> Any:
    """The answer the auto-answers switch gives: Continue for a confirm, else *written*.

    A prompt with none is a ``ConfigError`` naming the step; the one for a choice must be
    one of the ``choices``. The first choice and the empty string are never supplied.
    """
    if config.prompt_type == "confirm":
        return True
    step = get_current_step()
    owner = f"step {step.name!r}" if step is not None else "a prompt"
    if isinstance(written, _NoAutoAnswer):
        raise ConfigError(
            field=step.name if step is not None else None,
            problem=f"{owner}: prompt {config.message!r} has no auto answer",
            fix="add `auto_answer:` (a prompt step) or `auto_answers: {<prompt name>: <value>}` "
            "(a test step), or run without --use-auto-answers so the operator is asked",
        )
    if config.prompt_type == "choice" and written not in (config.choices or []):
        raise ConfigError(
            field=step.name if step is not None else None,
            problem=(f"{owner}: the auto answer {written!r} is not one of the prompt's choices"),
            fix=f"use one of: {', '.join(config.choices or [])}",
        )
    if config.prompt_type == "number":
        try:
            return parse_number(str(written))
        except ValueError as exc:
            raise ConfigError(
                field=step.name if step is not None else None,
                problem=f"{owner}: the auto answer {written!r} is not a number",
                fix="give a number, such as 3.3",
            ) from exc
    return str(written) if config.prompt_type == "text" else written


def _tty_handler(
    config: PromptConfig,
    recent: list[str] | None = None,
    read: Callable[[str], str] = input,
    label: str = "Prompt",
    picture: str | None = None,
) -> Any:
    print(f"\n[{label}] {config.message}")
    if shown := picture or config.image:
        print(f"  Picture: {shown}")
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
        # The answer is marked by where it came from: an auto answer, or the operator.
        reading = context._reading
        with captured_as(answered_by()):
            context.observe(name, answer, unit=config.unit, level=level)
        # Saving the answer is no reading; a measurement made from it below is one (Y417).
        context._reading = reading
    if config.limit is None:
        return
    try:
        limit = resolve_limit(config.limit, name=name)
    except ConfigError as exc:
        run_scope = get_current_run_scope()
        if is_number and run_scope is not None:
            run_scope.measure(name, answer, unit=config.unit, refused=exc)  # recorded, then raised
        raise
    if limit is None:
        if is_number:
            measure(name, answer, unit=config.unit)
        return
    if is_number:
        verify(name, answer, limit, unit=config.unit)
        return
    step = get_current_step()
    if step is not None:
        mark_judged(str(step.id))
    if not COMPARATOR_CHECKS[limit.comparator.value](limit, answer):
        raise AssertionError(
            f"{name}: answer {answer!r} is not as required ({limit.comparator.value} "
            f"{limit.nominal!r})"
        )
