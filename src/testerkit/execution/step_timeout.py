"""The clock on one attempt of one step's body (``timeout_seconds``, Y218 (192)).

TesterKit enforces it itself. On POSIX in the main thread a signal timer interrupts the body
(``time.sleep`` and blocking reads included); elsewhere (Windows, a worker thread) a timer
thread raises the exception in the body's thread, which lands the next time that thread runs
Python code. :class:`StepTimeout` is not an ``Exception``: a driver's broad ``except Exception``
does not swallow it.

Limits: a call stuck in code that never returns to Python (a vendor library) is stopped only
when it returns; a step that sets its own SIGALRM timer replaces this one.
"""

from __future__ import annotations

import ctypes
import signal
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from types import TracebackType

__all__ = [
    "StepTimeout",
    "paused_step_timeout",
    "restart_step_timeout",
    "step_timeout",
    "stop_step_timeout",
]


class StepTimeout(BaseException):  # noqa: N818  (not an Exception on purpose)
    """A step ran past its ``timeout_seconds``."""


def _message(name: str, limit: float) -> str:
    return f"step {name!r} ran past its limit of {limit:g} s (`timeout_seconds`)"


class _Clock:
    """One running clock: arms a timer, reads what is left, stops it."""

    def __init__(self, name: str, limit: float) -> None:
        self.name = name
        self.limit = limit
        self.message = _message(name, limit)
        self.fired = False
        self.active = False
        self._deadline = 0.0
        self._thread = threading.current_thread()
        self._use_signal = hasattr(signal, "setitimer") and (
            self._thread is threading.main_thread()
        )
        self._timer: threading.Timer | None = None
        # Only the timer thread and the stopping thread use it; the signal handler never does.
        self._lock = threading.Lock()
        self._saved: tuple[object, tuple[float, float], float] | None = None

    # --- arming ---

    def start(self) -> None:
        if self._use_signal:
            previous = signal.signal(signal.SIGALRM, self._on_signal)
            self._saved = (previous, signal.getitimer(signal.ITIMER_REAL), time.monotonic())
        self.active = True
        self._arm(self.limit)

    def _arm(self, seconds: float) -> None:
        self._deadline = time.monotonic() + seconds
        if self._use_signal:
            # Repeating, so a body that catches the exception is interrupted again.
            signal.setitimer(signal.ITIMER_REAL, seconds, self.limit)
        else:
            self._start_timer(seconds)

    def _start_timer(self, seconds: float) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(seconds, self._on_timer)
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
        if self.active:
            self._arm(left if left > 0 else self.limit)

    def stop(self) -> None:
        """End the clock and give back what was there before (an alarm, a handler)."""
        self.active = False
        self._disarm()
        if self._use_signal and self._saved is not None:
            previous, (remaining, interval), began = self._saved
            self._saved = None
            signal.signal(signal.SIGALRM, previous)  # type: ignore[arg-type]
            if remaining > 0:
                # An alarm that was set before the step carries on; late if it was due meanwhile.
                left = max(remaining - (time.monotonic() - began), 1e-6)
                signal.setitimer(signal.ITIMER_REAL, left, interval)

    # --- firing ---

    def _on_signal(self, _signum: int, _frame: object) -> None:
        if not self.active or _current is not self:
            # A clock whose step is over (a firing that raced its end): never raise from it.
            signal.setitimer(signal.ITIMER_REAL, 0)
            return
        self.fired = True
        raise StepTimeout(self.message)

    def _on_timer(self) -> None:
        if not self.active or _current is not self or self._thread.ident is None:
            return
        self.fired = True
        ctypes.pythonapi.PyThreadState_SetAsyncExc(
            ctypes.c_ulong(self._thread.ident), ctypes.py_object(StepTimeout)
        )
        # Raised again if the body caught it, as the signal clock does.
        if self.active:
            self._start_timer(self.limit)


_current: _Clock | None = None


class step_timeout:  # noqa: N801  (a context manager used like a function)
    """Run the ``with`` body under a clock of *limit* seconds (``None``: no clock).

    The body raises :class:`StepTimeout` when time runs out. A body that catches it and ends
    normally still ends in :class:`StepTimeout`; one that ends in any other exception (a
    Ctrl-C, an operator Stop) keeps that exception.
    """

    def __init__(self, limit: float | None, name: str) -> None:
        self._clock = _Clock(name, limit) if limit is not None else None
        self._outer: _Clock | None = None

    def __enter__(self) -> None:
        global _current
        if self._clock is None:
            return
        self._outer = _current
        _current = self._clock
        self._clock.start()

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
        # A firing while the clock is being stopped is the same timeout, not a second one.
        while True:
            try:
                clock.stop()
                break
            except StepTimeout:
                continue
        _current = self._outer
        if exc is None:
            if clock.fired:
                raise StepTimeout(clock.message)
            return False
        if isinstance(exc, StepTimeout) and not exc.args:
            exc.args = (clock.message,)
        return False


def restart_step_timeout() -> None:
    """Start the running clock over: a self-looping test's next sweep value gets its own."""
    clock = _current
    if clock is not None and clock.active:
        clock.resume(clock.limit)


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


@contextmanager
def paused_step_timeout() -> Iterator[None]:
    """Stop the running clock while a person is being waited for; it carries on with the time it
    had left. An exception leaves it stopped: the step is ending anyway."""
    clock = _current
    if clock is None or not clock.active:
        yield
        return
    left = clock.pause()
    yield
    clock.resume(left)
