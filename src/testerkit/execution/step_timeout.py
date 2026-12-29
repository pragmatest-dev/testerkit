"""The clocks of ``timeout_seconds``: one on an attempt of a step's body (Y218 (192)), and one on a
sequence (Y320).

A sequence's clock (:class:`SequenceClock`) is a deadline: sweeps, retries, delays and fixtures
count, a wait for a person or for an instrument does not, and a debugger turns it off. The plugin
says which of them may interrupt the step that runs (:func:`interrupt_by`). The step's clock arms
for whichever ends first and ends in :class:`SequenceTimeout` when that is a sequence's.

TesterKit enforces it itself. On POSIX in the main thread a signal timer interrupts the body
(``time.sleep`` and blocking reads included); elsewhere (Windows, a worker thread) a timer
thread raises the exception in the body's thread, which lands the next time that thread runs
Python code. :class:`StepTimeout` is not an ``Exception``: a driver's broad ``except Exception``
does not swallow it.

The body is interrupted once. Its own ``finally:`` blocks and ``with`` exits then run to the end,
with no second limit, so a ramp-down in a ``finally:`` is never cut short; cleanup that must have a
limit belongs in a ``cleanup:`` step with its own ``timeout_seconds``. A test that catches the
timeout and carries on runs until it ends and is still ERRORED with the timeout message. A new
sweep value restarts the clock; a prompt pauses it and resumes it with the time it had left, but
neither arms it again once it has fired for the value being run.

A Stop or Ctrl-C (SIGINT, SIGTERM) that interrupts the step switches the clock off the moment it
arrives, so a ``finally:`` that outlasts the limit while the Stop unwinds is never turned into a
timeout, on every platform. A stop that only notes itself (a cleanup step is running, so nothing is
interrupted) leaves the limit in force.

Taking an instrument lock holds the clock back (:func:`held_step_timeout`): time that runs out
during the take still ends a wait for a busy lock, and interrupts the body only once the lock is
taken and recorded. Saving holds it too (the event log and its file writer, the channel and file
stores) and interrupts right after: an exception raised as one of their locks is taken would
leave it taken for ever.

A debugger turns the limit off: a person looking around at a breakpoint is not a slow step, and an
exception raised inside a paused debugger hangs the run. It is checked as the time runs out, so a
debugger attached during the step counts too (Y254).

Limits: a call stuck in code that never returns to Python (a vendor library) is stopped only
when it returns; a step that sets its own SIGALRM timer replaces this one.
"""

from __future__ import annotations

import ctypes
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from types import TracebackType
from typing import Any

from testerkit.execution.lifeline import takes_stops
from testerkit.signals import STOP_SIGNALS

__all__ = [
    "SequenceClock",
    "SequenceTimeout",
    "through_subtest",
    "with_line_numbers",
    "StepTimeout",
    "interrupt_by",
    "reset_sequence_clocks",
    "suspended_step_timeout",
    "drop_step_timeout",
    "held_step_timeout",
    "paused_step_timeout",
    "restart_step_timeout",
    "step_timeout",
    "stop_step_timeout",
]


class StepTimeout(BaseException):  # noqa: N818  (not an Exception on purpose)
    """A step ran past its ``timeout_seconds``."""


def with_line_numbers(exc: BaseException) -> None:
    """Give every entry of *exc*'s tracebacks a line number, those of its causes included.

    A signal can interrupt Python between two lines, where Python has no line to name
    (``tb_lineno`` is ``None``). pytest counts with that number, so its report of the timeout would
    crash the session. Such an entry gets the line its function starts on."""
    seen: set[int] = set()
    todo: list[BaseException | None] = [exc]
    while todo:
        one = todo.pop()
        if one is None or id(one) in seen:
            continue
        seen.add(id(one))
        todo += [one.__cause__, one.__context__]
        entries = []
        entry = one.__traceback__
        while entry is not None:
            entries.append(entry)
            entry = entry.tb_next
        if all(e.tb_lineno is not None for e in entries):
            continue
        rebuilt: TracebackType | None = None
        for e in reversed(entries):
            line = e.tb_lineno if e.tb_lineno is not None else e.tb_frame.f_code.co_firstlineno
            rebuilt = TracebackType(rebuilt, e.tb_frame, e.tb_lasti, line)
        one.__traceback__ = rebuilt


@contextmanager
def through_subtest(subtest: AbstractContextManager[Any]) -> Iterator[None]:
    """*subtest* (a ``subTest`` block) that a time limit still leaves: the block records any
    exception and goes on, which would run the rest of the test with no limit."""
    ended: StepTimeout | None = None
    with subtest:
        try:
            yield
        except StepTimeout as exc:
            ended = exc
            raise
    if ended is not None:
        raise ended


class SequenceTimeout(StepTimeout):
    """A sequence ran past its ``timeout_seconds``; raised in the step that was running."""


class SequenceClock:
    """The time one run of a sequence has, from when this is made."""

    def __init__(self, name: str, limit: float) -> None:
        self.message = f"sequence {name!r} ran past its limit of {limit:g} s (`timeout_seconds`)"
        self.deadline = time.monotonic() + limit
        # It interrupted a step.
        self.fired = False
        # A test stopped at a ``breakpoint()``: no limit from there on.
        self.off = False
        _clocks.append(self)

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def expired(self) -> bool:
        """Whether its time is up, which a debugger turns off (Y254)."""
        return not self.off and self.left() <= 0 and not _being_debugged()


# Every sequence clock of this run, and those that may interrupt what runs now.
_clocks: list[SequenceClock] = []
_in_force: tuple[SequenceClock, ...] = ()


def reset_sequence_clocks() -> None:
    global _in_force
    _clocks.clear()
    _in_force = ()


def interrupt_by(clocks: Iterable[SequenceClock]) -> None:
    """The sequence clocks around the step that runs now (none: nothing interrupts it)."""
    global _in_force
    _in_force = tuple(clocks)


def _message(name: str, limit: float) -> str:
    return f"step {name!r} ran past its limit of {limit:g} s (`timeout_seconds`)"


_DEBUGGERS = {"pydevd", "_pydevd_bundle", "_pydevd_frame_eval", "bdb", "pdb"}


def _being_debugged() -> bool:
    """A debugger is attached: debugpy (VS Code), PyCharm or pdb, not a coverage tool."""
    if sys.version_info >= (3, 12) and sys.monitoring.get_tool(sys.monitoring.DEBUGGER_ID):
        return True
    trace = sys.gettrace()
    module = getattr(trace, "__module__", None) or type(trace).__module__
    return trace is not None and module.partition(".")[0] in _DEBUGGERS


class _Clock:
    """One running clock: arms a timer, reads what is left, stops it."""

    def __init__(self, name: str, limit: float | None, on_fire: Callable[[], None] | None) -> None:
        # Called as the clock fires, possibly in a signal handler: it may only set a flag.
        self._on_fire = on_fire
        self.name = name
        self.limit = limit
        # The message of whichever clock fires.
        self._own_message = "" if limit is None else _message(name, limit)
        self.message = self._own_message
        self._sequences = _in_force
        # The sequence clock the timer is armed for, when it ends before the step's own.
        self._armed_for: SequenceClock | None = None
        # It fired during the body (the step ends in the timeout, whatever the body does next).
        self.fired = False
        # It fired for the value being run: not armed again until a new value restarts it.
        self._spent = False
        # The thread clock posted its exception (it may not have landed yet).
        self._posted = False
        self.active = False
        # How many blocks the body is in that must not be split, one inside another; a firing is
        # noted in ``_due`` meanwhile.
        self.holds = 0
        self._due = False
        self._noted = False  # ``_on_fire`` has been told of the firing that is due
        self._deadline = 0.0
        self._thread = threading.current_thread()
        self._main = self._thread is threading.main_thread()
        self._use_signal = hasattr(signal, "setitimer") and self._main
        self._timer: threading.Timer | None = None
        # Only the timer thread and the stopping thread use it; the signal handler never does.
        # Reentrant: a firing (or a Ctrl-C) can land just after the stopping thread took it and
        # before its ``with`` began, which leaves it taken; stopping again must not wait for it.
        self._lock = threading.RLock()
        self._saved: tuple[object, tuple[float, float], float] | None = None
        # The Stop handlers (SIGINT, SIGTERM) in place before the clock wrapped them.
        self._stop_handlers: dict[int, tuple[Any, Any]] = {}

        # The exception the thread clock raises: the same one, with the message built in. Its
        # creation is its landing: from then on there is nothing left to take back.
        def landing(kind: type[StepTimeout]) -> type[StepTimeout]:
            return type(
                kind.__name__, (kind,), {"__init__": lambda this, *_args: self._landed(this)}
            )

        self._exceptions = {kind: landing(kind) for kind in (StepTimeout, SequenceTimeout)}

    def _landed(self, exc: StepTimeout) -> None:
        self._posted = False
        StepTimeout.__init__(exc, self.message)

    def _kind(self) -> type[StepTimeout]:
        return StepTimeout if self.message == self._own_message else SequenceTimeout

    def error(self) -> StepTimeout:
        return self._kind()(self.message)

    def _target(self, seconds: float) -> float:
        """What to arm the timer for: *seconds* of the step's own, or less when a sequence's
        time ends first. Infinite: nothing to arm."""
        self._armed_for = None
        for clock in self._sequences:
            if not clock.off and clock.left() < seconds:
                seconds, self._armed_for = clock.left(), clock
        return max(seconds, 1e-6)

    def _fire(self) -> None:
        self.fired = True
        self._spent = True
        if self._armed_for is not None:
            self._armed_for.fired = True
            self.message = self._armed_for.message
        else:
            self.message = self._own_message

    # --- arming ---

    def start(self, *, later: bool = False) -> None:
        """Start the clock; with *later*, armed only when a suspension ends."""
        if self._use_signal:
            previous = signal.signal(signal.SIGALRM, self._on_signal)
            self._saved = (previous, signal.getitimer(signal.ITIMER_REAL), time.monotonic())
        if self._main:
            self._wrap_stop_signals()
        self.active = True
        if not later:
            self._arm(self._full())

    def _full(self) -> float:
        return float("inf") if self.limit is None else self.limit

    def _wrap_stop_signals(self) -> None:
        """A Stop or Ctrl-C goes to whoever handled it; the clock ends only if that interrupts."""
        for signum in STOP_SIGNALS:
            handler = signal.getsignal(signum)
            if not callable(handler):
                continue

            def stopping(num: int, frame: Any, handler: Any = handler) -> None:
                try:
                    handler(num, frame)
                except BaseException:
                    # The step is being interrupted (a Ctrl-C, a Stop): a ``finally:`` that
                    # outlasts the limit must not turn it into a timeout. A handler that only
                    # notes the stop (cleanup is running) interrupts nothing: the limit stays.
                    self._end_for_stop()
                    raise

            if getattr(handler, "_takes_stops", False):
                takes_stops(stopping)
            signal.signal(signum, stopping)
            self._stop_handlers[signum] = (handler, stopping)

    def _end_for_stop(self) -> None:
        """No lock here: this runs in a signal handler, on the thread that may hold it."""
        self.active = False
        if self._use_signal:
            signal.setitimer(signal.ITIMER_REAL, 0)
        elif self._timer is not None:
            self._timer.cancel()

    def _restore_stop_signals(self) -> None:
        for signum, (handler, stopping) in self._stop_handlers.items():
            # Not over a handler someone installed meanwhile (the cleanup plugin's, say).
            if signal.getsignal(signum) is stopping:
                signal.signal(signum, handler)
        self._stop_handlers = {}

    def _arm(self, seconds: float, *, fresh: bool = False) -> None:
        """Arm the clock for *seconds*: never again once it fired for the value being run, unless
        *fresh* (a new value) says it is a new one."""
        if self._use_signal:
            if fresh:
                self._spent = False
            elif self._spent:
                return
            self._deadline = time.monotonic() + seconds
            target = self._target(seconds)
            signal.setitimer(signal.ITIMER_REAL, 0 if target == float("inf") else target)
        else:
            self._start_timer(seconds, fresh)

    def _start_timer(self, seconds: float, fresh: bool) -> None:
        with self._lock:
            if not self.active:
                return
            if fresh:
                self._spent = False
            elif self._spent:
                return
            self._deadline = time.monotonic() + seconds
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            target = self._target(seconds)
            if target == float("inf"):
                return
            self._timer = threading.Timer(target, self._on_timer)
            self._timer.daemon = True
            self._timer.start()

    def _disarm(self) -> None:
        if self._use_signal:
            signal.setitimer(signal.ITIMER_REAL, 0)
            return
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None

    def pause(self) -> float:
        """Stop the clock; the seconds it had left."""
        self._disarm()
        return max(self._deadline - time.monotonic(), 0.0)

    def resume(self, left: float) -> None:
        """Carry on with *left* seconds (a prompt ended); never once it has fired."""
        if self.active:
            self._arm(left if left > 0 else self._full())

    def restart(self) -> None:
        """A new sweep value: a full limit again, even if the one before ran out."""
        if self.active and not any(clock.fired for clock in self._sequences):
            self._arm(self._full(), fresh=True)

    def stop(self) -> None:
        """End the clock and give back what was there before (an alarm, a handler)."""
        with self._lock:
            self.active = False
            if self._posted and self._thread.ident is not None:
                # The thread clock posted its exception but the body ended before it landed:
                # take it back, so it does not surface after the step (``fired`` still ends the
                # step in the timeout).
                ctypes.pythonapi.PyThreadState_SetAsyncExc(
                    ctypes.c_ulong(self._thread.ident), ctypes.py_object()
                )
                self._posted = False
        self._disarm()
        if self._main:
            self._restore_stop_signals()
        if self._use_signal and self._saved is not None:
            previous, (remaining, interval), began = self._saved
            self._saved = None
            signal.signal(signal.SIGALRM, previous)  # type: ignore[arg-type]
            if remaining > 0:
                # An alarm that was set before the step carries on; late if it was due meanwhile.
                left = max(remaining - (time.monotonic() - began), 1e-6)
                signal.setitimer(signal.ITIMER_REAL, left, interval)

    # --- holding ---

    def hold(self) -> None:
        """Note a firing from now on, not raise it."""
        with self._lock:  # the timer thread posts under it: from here on it only notes
            if not self.holds:
                self._noted = False
            self.holds += 1
            if self._posted and self._thread.ident is not None:  # posted, not landed: take back
                ctypes.pythonapi.PyThreadState_SetAsyncExc(
                    ctypes.c_ulong(self._thread.ident), ctypes.py_object()
                )
                self._posted = False
                self._due = self._noted = True  # posting it told ``_on_fire``

    def due(self) -> bool:
        """It fired while held."""
        return self._due

    def release(self, holds: int) -> None:
        """Leave a held block, back to *holds* blocks. Leaving the outermost one raises what fired
        meanwhile, unless a stop has ended the clock since."""
        with self._lock:
            self.holds = holds
            if holds:
                return
            due, self._due = self._due, False
        if due and self.active:
            if not self._noted:
                self._note_fired()
            raise self.error()

    # --- firing ---

    def _on_signal(self, _signum: int, _frame: object) -> None:
        if not self.active or _current is not self:
            # A clock whose step is over (a firing that raced its end): never raise from it.
            signal.setitimer(signal.ITIMER_REAL, 0)
            return
        # One shot: nothing a restart armed in the same instant may fire later.
        signal.setitimer(signal.ITIMER_REAL, 0)
        if _being_debugged():
            return
        self._fire()
        if self.holds:
            self._due = True
            return
        self._note_fired()
        raise self.error()

    def _note_fired(self) -> None:
        if self._on_fire is not None:
            self._on_fire()

    def _on_timer(self) -> None:
        with self._lock:
            # Under the lock that ``stop`` takes: nothing is raised once the clock is stopped.
            if not self.active or _current is not self or self._thread.ident is None:
                return
            if _being_debugged():
                return
            self._fire()
            if self.holds:
                self._due = True
                return
            self._posted = True
            self._note_fired()
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(self._thread.ident), ctypes.py_object(self._exceptions[self._kind()])
            )


_current: _Clock | None = None


class step_timeout:  # noqa: N801  (a context manager used like a function)
    """Run the ``with`` body under a clock of *limit* seconds (``None``: no clock).

    The body raises :class:`StepTimeout` once when time runs out (its ``finally:`` blocks then
    run to the end, with no second limit). A body that catches it and ends
    normally still ends in :class:`StepTimeout`; one that ends in any other exception (a
    Ctrl-C, an operator Stop) keeps that exception. *on_fire* is called as the time runs out,
    so whoever handles Ctrl-C knows the body has been interrupted. With *later*, nothing is
    armed until a :func:`suspended_step_timeout` block inside ends.
    """

    def __init__(
        self,
        limit: float | None,
        name: str,
        *,
        on_fire: Callable[[], None] | None = None,
        later: bool = False,
    ) -> None:
        self._later = later
        timed = limit is not None or bool(_in_force)
        self._clock = _Clock(name, limit, on_fire) if timed else None
        self._outer: _Clock | None = None

    def __enter__(self) -> None:
        global _current
        if self._clock is None:
            return
        self._outer = _current
        _current = self._clock
        try:
            self._clock.start(later=self._later)
        except BaseException:
            # A limit so small that it fired while arming: end the clock here, the ``with``
            # body never began and ``__exit__`` will not run.
            stop_step_timeout()
            _current = self._outer
            raise

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> bool:
        global _current
        clock = self._clock
        if clock is None:
            return False
        # The one firing may land while the clock is being stopped: finish stopping it.
        while True:
            try:
                clock.stop()
                break
            except StepTimeout:
                continue
        _current = self._outer
        if exc is None:
            if clock.fired:
                raise clock.error()
            return False
        if isinstance(exc, StepTimeout) and not exc.args:
            exc.args = (clock.message,)
        return False


def restart_step_timeout() -> None:
    """Start the running clock over: a self-looping test's next sweep value gets its own."""
    clock = _current
    if clock is not None:
        clock.restart()


def stop_step_timeout() -> None:
    """Stop whatever clock is still running (safe to call again): a last guard for the code
    that runs a step, in case a firing escaped the ``with`` that owned the clock."""
    global _current
    clock, _current = _current, None
    while clock is not None:
        try:
            clock.stop()
            return
        except StepTimeout:
            continue


def drop_step_timeout() -> None:
    """No limit for the value being run: its test stopped at a ``breakpoint()``. Nor for the
    sequences around it."""
    for clock in _clocks:
        clock.off = True
    if _current is not None:
        _current.pause()


@contextmanager
def held_step_timeout() -> Iterator[Callable[[], bool] | None]:
    """Hold this thread's running clock for the block, for code an exception must not split.

    Yields whether time has run out meanwhile (``None``: no clock here), so a wait inside the
    block can end itself. :class:`StepTimeout` is raised as the block ends, the outermost one
    where blocks are nested. It works as a decorator too.
    """
    clock = _current
    if clock is None or clock._thread is not threading.current_thread():
        yield None
        return
    holds = clock.holds
    try:
        clock.hold()
        yield clock.due
    finally:
        clock.release(holds)


@contextmanager
def suspended_step_timeout() -> Iterator[None]:
    """Nothing interrupts the block, and the step's own clock stands still; a sequence's time
    goes on. An exception leaves the clock stopped: the step is ending anyway."""
    clock = _current
    if clock is None or not clock.active:
        yield
        return
    left = clock.pause()
    yield
    clock.resume(left)


@contextmanager
def paused_step_timeout() -> Iterator[None]:
    """Stop every clock while a person or an instrument is being waited for; each carries on
    with the time it had left."""
    began = time.monotonic()
    with suspended_step_timeout():
        try:
            yield
        finally:
            for clock in _clocks:
                clock.deadline += time.monotonic() - began
