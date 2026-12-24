"""A pipe that ties a process to the one that started it, and why a run was stopped.

The starter (``testerkit serve``, the MCP server, a multi-site orchestrator) holds the write
end; the process it starts has the read end as its standard input. When the starter ends in any
way, the operating system closes the pipe and the child stops itself: no process id, no polling,
no time limit. A starter that is still there writes ``stop <reason>`` or ``now <reason>`` into it.

A stop that comes this way is delivered as ``SIGTERM`` (``now`` as ``SIGQUIT``) to the main
thread, so it takes the path of a stop from the keyboard.
"""

from __future__ import annotations

import _thread
import contextlib
import os
import signal
import stat
import threading
import time
import weakref
from collections.abc import Callable
from typing import Any

from testerkit.execution import dead_output

#: Set by a starter: what its child's standard input is, and who the starter is.
LIFELINE_ENV = "_TESTERKIT_LIFELINE"

SERVE = "serve"
ASSISTANT = "assistant"
ORCHESTRATOR = "orchestrator"

#: How often to look again: for the terminal, and for a stop the main thread has not taken.
LOOK_SECONDS = 0.25

# Why a run was stopped, as its message says it.
STOPPED_BY_CTRL_C = "stopped with Ctrl-C"
STOPPED_BY_SIGTERM = "stopped by the system (SIGTERM)"
STOPPED_TERMINAL_CLOSED = "stopped: the terminal was closed"
STOPPED_SERVE_ENDED = "stopped: testerkit serve, which started this run, has ended"
STOPPED_ASSISTANT_GONE = "stopped: the assistant that started this run has gone"
STOPPED_ORCHESTRATOR_GONE = "stopped: the process that started this site has ended"

_GONE = {
    SERVE: STOPPED_SERVE_ENDED,
    ASSISTANT: STOPPED_ASSISTANT_GONE,
    ORCHESTRATOR: STOPPED_ORCHESTRATOR_GONE,
}


def signal_reason(signum: int) -> str | None:
    """Why a run stops when it gets *signum*."""
    if signum == signal.SIGINT:
        return STOPPED_BY_CTRL_C
    if signum == signal.SIGTERM:
        return STOPPED_BY_SIGTERM
    if signum == getattr(signal, "SIGHUP", None):
        return STOPPED_TERMINAL_CLOSED
    return None


# -- the starter's end -------------------------------------------------------------------------

# The pipes whose write end this process holds (weakly).
_held: weakref.WeakSet[Lifeline] = weakref.WeakSet()


class Lifeline:
    """The starter's end of one child's pipe."""

    def __init__(self) -> None:
        read, write = os.pipe()  # neither is inherited by a program this process runs
        self._read: int | None = read
        self._write: int | None = write
        with contextlib.suppress(OSError, AttributeError):
            os.set_blocking(write, False)  # a stop is never worth a blocked starter
        _held.add(self)

    @property
    def child_stdin(self) -> int:
        """What to give the child as its standard input."""
        assert self._read is not None
        return self._read

    def spawned(self) -> None:
        """The child has its end: close this process's copy of it."""
        read, self._read = self._read, None
        if read is not None:
            os.close(read)

    def stop(self, reason: str) -> None:
        """Ask the child to stop; its cleanup runs."""
        self._send(f"stop {reason}")

    def now(self, reason: str) -> None:
        """Ask the child to end now, without the rest of its cleanup."""
        self._send(f"now {reason}")

    def _send(self, line: str) -> None:
        if self._write is None:
            return
        with contextlib.suppress(OSError):  # the child has ended
            os.write(self._write, f"{line}\n".encode())

    def close(self) -> None:
        """Close both ends. A child still running reads that as the starter being gone."""
        self.spawned()
        write, self._write = self._write, None
        if write is not None:
            os.close(write)

    def __del__(self) -> None:
        with contextlib.suppress(OSError):
            self.close()


def _close_in_fork() -> None:
    """A forked child that kept a write end would hide that the starter has ended."""
    for lifeline in list(_held):
        lifeline.close()


# -- the child's end ---------------------------------------------------------------------------

_starter: str | None = None
_pipe: int | None = None
_requested: str | None = None


def starter() -> str | None:
    """Who started this process over a pipe (``serve``, ...); ``None``: nobody did."""
    return _starter


def requested_reason() -> str | None:
    """The reason of the stop the starter asked for (or its end); ``None``: there is none."""
    return _requested


def attach() -> None:
    """In a process a starter started: move the pipe off standard input (the null device takes
    its place), forget the variable and watch the pipe."""
    global _starter, _pipe
    name = os.environ.pop(LIFELINE_ENV, None)
    if name not in _GONE:
        return
    try:
        if not stat.S_ISFIFO(os.fstat(0).st_mode):
            return  # not what the variable says: leave it alone
        pipe = os.dup(0)  # not inherited by what this process runs
        dead_output.forget(os.fstat(pipe))
        null = os.open(os.devnull, os.O_RDONLY)
        os.dup2(null, 0)
        os.close(null)
    except OSError:
        return
    _starter, _pipe = name, pipe
    watcher = threading.Thread(target=_watch, args=(pipe, name), daemon=True)
    watcher.name = "testerkit-lifeline"
    watcher.start()


def _watch(pipe: int, name: str) -> None:
    buffer = b""
    while True:
        try:
            data = os.read(pipe, 4096)
        except OSError:
            return  # closed by this process: nothing is known about the starter
        if not data:
            break
        *lines, buffer = (buffer + data).split(b"\n")
        for line in lines:
            verb, _, reason = line.decode(errors="replace").partition(" ")
            if verb == "stop":
                _request(reason, signal.SIGTERM)
            elif verb == "now" and hasattr(signal, "SIGQUIT"):
                deliver(signal.SIGQUIT)
    dead_output.drop()  # the starter read the output: before anything more is written
    _request(_GONE[name], signal.SIGTERM)


def _request(reason: str, signum: int) -> None:
    global _requested
    if _requested is None and reason:
        _requested = reason
    deliver(signum)


# How many times a stop handler of TesterKit's has run.
_handled = 0


def takes_stops(handler: Callable[..., Any]) -> Callable[..., Any]:
    """Mark *handler* as one that calls :func:`handled`, so a delivery to it is repeated."""
    handler._takes_stops = True  # type: ignore[attr-defined]
    return handler


def handled() -> None:
    """A stop reached the main thread: called first by each handler :func:`takes_stops` marks."""
    global _handled
    _handled += 1


def deliver(signum: int) -> None:
    """Send *signum* to the main thread, if something there handles it. A stop that comes before
    that is kept (:func:`requested_reason`) and taken when the handlers are in place.

    A signal that arrives just before the main thread enters a blocking call does not end the
    call, and its handler waits for it. So it is sent again until a handler of TesterKit's has
    run, after gaps that double; a handler of somebody else's gets it once."""
    handler = signal.getsignal(signum)
    if not callable(handler) or handler is signal.default_int_handler:
        return
    before = _handled
    _send_to_main(signum)
    if getattr(handler, "_takes_stops", False):
        repeat = threading.Thread(target=_repeat, args=(signum, before), daemon=True)
        repeat.name = "testerkit-stop-delivery"
        repeat.start()


def _repeat(signum: int, before: int) -> None:
    # The gap doubles because a repeat also interrupts a call that is already waiting, and one
    # that starts again on EINTR (vendor libraries may) then begins its wait anew: at a fixed gap
    # shorter than that wait it never ends. From here there is no telling a main thread about to
    # block from one that is blocked, and every signal gives the blocked one EINTR.
    gap = LOOK_SECONDS
    while True:
        time.sleep(gap)
        if _handled != before or not getattr(signal.getsignal(signum), "_takes_stops", False):
            return
        _send_to_main(signum)
        gap *= 2


def _send_to_main(signum: int) -> None:
    main = threading.main_thread().ident
    if main is None:
        return
    if hasattr(signal, "pthread_kill"):
        with contextlib.suppress(OSError, RuntimeError):
            signal.pthread_kill(main, signum)  # it also ends a blocking call
    else:
        _thread.interrupt_main(signal.Signals(signum))


def _forget_in_fork() -> None:
    global _starter, _pipe
    if _pipe is not None:
        with contextlib.suppress(OSError):
            os.close(_pipe)
    _pipe = _starter = None


def _after_fork_in_child() -> None:
    _close_in_fork()
    _forget_in_fork()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork_in_child)
