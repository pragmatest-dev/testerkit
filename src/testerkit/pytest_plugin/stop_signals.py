"""What Ctrl-C, SIGTERM, a closed terminal and Ctrl-\\ (SIGQUIT) do in a pytest process.

Stopping and ending a run are two actions. Ctrl-C, SIGTERM and ``SIGHUP`` (the terminal closed)
stop the run and always let its cleanup finish. SIGQUIT ends the run now: instruments are
disconnected (each on a thread of its own), the run is recorded ``ABORTED`` and the process
exits without the rest of its cleanup.

A terminal that is gone does not always send ``SIGHUP`` (a background job whose shell has left
gets none), so a run of its own, not one another process started over a pipe
(:mod:`testerkit.execution.lifeline`), also looks four times a second for its terminal. Output
that went with the terminal is dropped before the run goes on. A process that ignores
``SIGHUP`` (``nohup``) keeps ignoring it and looks for no terminal.

The first reason a stop came with is kept (:func:`stop_reason`) and becomes the run's message.

One thread acts, the signal handlers only report. A handler decides nothing that needs a lock,
does no I/O and waits for nothing: it reads the phase, raises ``KeyboardInterrupt`` when the
table below says so, and posts what came in to the acting thread (a queue and one byte on a
socket). The acting thread owns everything else: ending the run, the status lines, the
disconnects. A signal that reaches a thread that is not the main one also wakes it, through the
wake-up descriptor, even while the main thread is blocked in a call. If the acting thread never
started or has died, a press raises ``KeyboardInterrupt`` as it does in plain pytest.

What the first stop (Ctrl-C, SIGTERM, ``SIGHUP``) does depends on the phase (``_RULES``; the one
place):

========  ===============================================  ==========  ========================
phase     where                                            first press  later presses
========  ===============================================  ==========  ========================
start     session start, collection, waiting for another   raise       report
          run or a calibration gate
between   between two tests                                raise       report
setup     fixture setup, waiting for a reservation         raise       report
call      the test body: steps, between two steps, prompts raise       report; the run stops
                                                                       when the test has ended
teardown  fixture teardown of a test                       defer: the  report
                                                           teardown
                                                           finishes,
                                                           then the run
                                                           stops
finish    the session's fixtures are torn down             report      report
closing   RunEnded, closing the stores                     report      report
cleanup   an orchestrator after its sites ended (shared    report      report
          instruments disconnect)
========  ===============================================  ==========  ========================

"Raise" is the first press only: a running attempt is interrupted once. Later presses only report,
and a test that swallowed the stop does not keep the run going: no next test starts, and the
run stops when that test (its teardown included) has ended. An orchestrator waiting for its
sites is not in a phase: its site runner forwards every press to the sites and reports.
SIGQUIT is the same in every phase: the run ends now. Whoever is closing the session when it
arrives keeps closing it (``ending``); the acting thread only disconnects the instruments.
"""

from __future__ import annotations

import errno
import os
import queue
import signal
import socket
import sys
import threading
import time
import weakref
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Protocol, TextIO

import pytest

from testerkit.execution import dead_output, lifeline
from testerkit.pytest_plugin import xdist_workers
from testerkit.signals import STOP_SIGNALS

# Windows has no SIGHUP.
SIGHUP: int | None = getattr(signal, "SIGHUP", None)

# Windows has no SIGQUIT: there is no Ctrl-\ there.
SIGQUIT: int | None = getattr(signal, "SIGQUIT", None)


class StopGate(Protocol):
    """What a sequence with setup and cleanup steps tells the stop handlers. While it is
    ``active`` the sequence, not the phase table, decides what a press does: it holds the stop
    until its cleanup steps have run, so ``StopSignals`` never ends the loop itself.

    ``take_interrupt`` and ``stop_arrived`` run in the signal handler, on the main thread: they
    must only read and set flags. Nothing that takes a lock or needs a ContextVar belongs in
    them; record the stop (the run's outcome, its message) where the sequence next runs.
    """

    active: bool

    def take_interrupt(self) -> bool:
        """Whether the code running now may be interrupted (a first press raises there)."""
        ...

    def stop_arrived(self) -> None:
        """A stop came; the cleanup steps run once the code running now ends."""
        ...

    def running_cleanup_step(self) -> str | None:
        """The name of the cleanup step running now, if one is (for the status line)."""
        ...


# Where a site (a worker) writes what it is doing, for the orchestrator's status lines.
STATUS_FILE_ENV = "_TESTERKIT_STATUS_FILE"

# The session's stop-signal handlers, given back when the session closes.
STOP_SIGNALS_KEY: pytest.StashKey[StopSignals] = pytest.StashKey()
STOP_SIGNALS_PLUGIN = "testerkit-stop-signals"

# What the first stop does in each phase: raise, defer or report (see the module
# docstring). A phase not named here reports.
_RULES: dict[str, str] = {
    "start": "raise",
    "between": "raise",
    "setup": "raise",
    "call": "raise",
    "teardown": "defer",
}

# The sessions that hold handlers now (weakly: a finished session is not kept alive), oldest first.
_live: list[weakref.ReferenceType[StopSignals]] = []


# The signals this module handles, and the forking thread's mask while it forks.
_FORK_SIGNALS = {*STOP_SIGNALS, *([SIGQUIT] if SIGQUIT is not None else [])}
_masks: list[set[int]] = []


def _before_fork() -> None:
    """Hold the signals back while a fork is under way. A signal that reached the child before
    it had put the default behaviour back (a parent that ends its helper right after starting
    it) would be dropped; held back, it is delivered once the child has them back."""
    if _live and hasattr(signal, "pthread_sigmask"):
        _masks.append(signal.pthread_sigmask(signal.SIG_BLOCK, _FORK_SIGNALS))


def _after_fork_in_parent() -> None:
    if _masks:
        signal.pthread_sigmask(signal.SIG_SETMASK, _masks.pop())


def _disown_in_child() -> None:
    """A forked child (``multiprocessing``'s default on Linux) runs on its own: it gets the
    signals' default behaviour back and must never wake its parent's acting thread."""
    for ref in reversed(list(_live)):
        stops = ref()
        if stops is not None:
            stops.disown()
    _after_fork_in_parent()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(
        before=_before_fork,
        after_in_parent=_after_fork_in_parent,
        after_in_child=_disown_in_child,
    )


def _exit_quietly(signum: int, frame: Any) -> None:  # noqa: ARG001
    os._exit(2)


def _exit_after(seconds: float, end: Callable[[int], object]) -> None:
    """Call *end* (``os._exit``) with exit code 2. ``time.sleep``, as a ``threading.Timer``
    follows the wall clock on some Pythons (uv's on Linux): a clock set forward ended the run
    too early."""
    time.sleep(seconds)
    end(2)


def _join_until(thread: threading.Thread, deadline: float) -> None:
    """Join *thread* until *deadline* on the monotonic clock; one ``join`` can return early when
    the wall clock is set forward."""
    while thread.is_alive() and (left := deadline - time.monotonic()) > 0:
        thread.join(left)


class StopSignals:
    """The stop handlers of one pytest session; also the plugin that tracks what it is doing.

    *end_run* records the run as ended and closes its session (it runs at most once, and never
    while the main thread closes the session). *targets* names what to disconnect and how.
    """

    def __init__(
        self,
        session: pytest.Session,
        *,
        end_run: Callable[[], None],
        targets: Callable[[], dict[str, Callable[[], None]]],
        grace: float,
        worker: bool,
    ) -> None:
        self._session = session
        self._end_run = end_run
        self._targets = targets
        self._grace = grace
        self._worker = worker
        self._pid = os.getpid()
        self._item = ""  # the test the run is at (or last was), by name
        self._phase = "start"
        self._doing = "the start of the session"
        self._stopped = False  # a stop was asked for
        self._raised = False  # the running attempt was interrupted (once per attempt)
        self._cleaning = False  # cleanup inside a test's call runs now (``cleaning_up``)
        self._taken = False  # pytest has the stop (KeyboardInterrupt reached its hook)
        self._skipping = False
        self.quit_pressed = False  # set by the handler, so the main thread sees it at once
        # Ends the processes whose session this one ends (xdist workers), within a bound.
        self.end_children: Callable[[], None] | None = None
        self._closed = False  # the run is recorded and closed; only the process is left to end
        self._released = False
        self._status_file = os.environ.get(STATUS_FILE_ENV) if worker else None
        self.gate: StopGate | None = None  # a sequence with cleanup steps decides, while active
        self._extra: list[Callable[[], dict[str, Callable[[], None]]]] = []
        # Whoever closes the session holds this; the other leaves it alone.
        self.ending = threading.Lock()
        self._previous: dict[int, Any] = {}
        self.reason: str | None = None  # why the run stops: the first stop's
        self._unwatch = threading.Event()  # ends the look for the terminal
        self._inbox: queue.SimpleQueue[tuple[int, str, str, str]] = queue.SimpleQueue()
        self._wire: tuple[socket.socket, socket.socket] | None = None
        self._owns_wakeup = False
        self._actor: threading.Thread | None = None
        # The newest status line waits here for the writer thread (older ones are stale).
        self._mail: tuple[str, threading.Event] | None = None
        self._mail_lock = threading.Lock()
        self._mail_ready = threading.Event()
        self._writer: threading.Thread | None = None
        # Where status lines go (``_keep_stderr``): a descriptor of its own, or a stream.
        self._stderr: int | TextIO | None = None

    @property
    def session_config(self) -> pytest.Config:
        return self._session.config

    # -- what the run is doing -------------------------------------------------------------

    def enter(self, phase: str, doing: str) -> None:
        """The run is now in *phase* (``_RULES``); *doing* is what a status line says it is at."""
        self._phase, self._doing = phase, doing
        if self._status_file is not None:
            self._publish(doing)

    @property
    def running(self) -> str:
        """What runs now, by name (a test, a step, a teardown): the one place status lines and
        a live line read it from. A site also keeps it in a file for its orchestrator."""
        return self._doing

    @contextmanager
    def cleaning_up(self) -> Iterator[None]:
        """Around cleanup that runs inside a test's call (a ``TestCase``'s ``tearDown``): a
        press waits for it, as in a fixture's teardown, in a sequence too."""
        was, self._cleaning = self._cleaning, True
        try:
            yield
        finally:
            self._cleaning = was

    def note_interrupted(self) -> None:
        """The running attempt was interrupted already (its timeout fired): a Ctrl-C does not
        raise in it again; the run stops once that test has ended."""
        self._raised = True

    @property
    def skipping(self) -> bool:
        """Ctrl-\\ is ending the run: nothing starts or connects any more."""
        return self._skipping

    def closed(self) -> None:
        """The run is recorded and closed. The handlers stay until pytest unconfigures: a press
        in the last moments is no stop (nothing is left to stop), so the process ends with the
        stopped run's own exit code, without a traceback, and Ctrl-\\ ends it now."""
        self._closed = True

    def pytest_unconfigure(self) -> None:
        if not self._released:
            self.release()

    def _hold_if_ending(self) -> None:
        """Ctrl-\\ is ending the run on its acting thread, which ends the process: the main
        thread starts nothing meanwhile."""
        if self._skipping and self._alive():
            threading.Event().wait()

    def _publish(self, doing: str) -> None:
        try:
            temp = f"{self._status_file}.tmp"
            with open(temp, "w") as handle:
                handle.write(doing)
            os.replace(temp, self._status_file)  # type: ignore[arg-type]
        except OSError:  # a status line is never worth a failed run
            pass

    def _take_controllers_stop(self) -> None:
        """An xdist worker is interrupted some seconds after its controller stopped, which the
        controller's note says at once: no test starts meanwhile."""
        if not self._stopped and (why := xdist_workers.noted_stop(self._session.config)):
            self._stopped, self.reason = True, why

    def _stop_if_asked(self) -> None:
        """A stop was asked for and pytest has not taken it (the test swallowed it, or it came
        in a teardown): take it now, here, between two units of work."""
        if self._stopped and not self._taken and not self._gated():
            self._raised = self._taken = True
            raise KeyboardInterrupt

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_collection(self, session: pytest.Session) -> Any:
        self.enter("start", "collecting the tests")
        try:
            self.take_pending_stop()
            return (yield)
        finally:
            self.enter("between", "between two tests")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> Any:
        result = yield
        self._stop_if_asked()
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        self._hold_if_ending()
        self._take_controllers_stop()
        self._stop_if_asked()  # no next test starts after a stop
        self._raised = False  # each attempt can be interrupted once
        self._item = item.nodeid
        try:
            return (yield)
        finally:
            self.enter("between", f"between two tests (after {item.nodeid})")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        self._hold_if_ending()
        self._stop_if_asked()  # no attempt starts after a stop, a retry's included
        self.enter("setup", f"setup of {item.nodeid}")
        return (yield)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Any:
        self.enter("call", f"the test {item.nodeid}")
        result = yield
        self._stop_if_asked()  # the test swallowed the stop: the run stops now it has ended
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_teardown(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        self.enter("teardown", f"teardown of {item.nodeid}")
        if not self._stopped:
            # This attempt is over: its timeout does not count against a retry, or its delay.
            self._raised = False
        result = yield
        # Whatever waits now (a retry's delay) is between two units of work: a press raises there.
        self.enter("between", f"between two tests (after {item.nodeid})")
        self._stop_if_asked()  # a stop that came meanwhile ends the run now the teardown is over
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> Any:
        after = f" (after {self._item})" if self._item else ""
        self.enter("finish", f"the fixtures' teardown{after}")
        return (yield)

    def pytest_keyboard_interrupt(self, excinfo: Any) -> None:  # noqa: ARG002
        self._stopped = self._raised = self._taken = True

    def acted(self) -> None:
        """A stop was taken by someone who ends the run (the orchestrator's site runner)."""
        self._stopped = self._raised = self._taken = True

    def add_disconnects(self, provider: Callable[[], dict[str, Callable[[], None]]]) -> None:
        """Also disconnect what *provider* names when the run is ended (shared instruments)."""
        self._extra.append(provider)

    # -- the handlers: report, never work ------------------------------------------------------

    def _gated(self) -> bool:
        return self.gate is not None and self.gate.active

    def _alive(self) -> bool:
        return self._actor is not None and self._actor.is_alive()

    def _decide(self) -> str:
        """What a Ctrl-C or SIGTERM does now: ``raise``, ``defer`` or ``report`` (the table in
        the module docstring). The one place that says whether a press may raise in the main
        thread."""
        if not self._alive():
            return "raise"  # nobody to report to: plain pytest's behaviour
        if self._cleaning:
            return "report" if self._stopped else "defer"
        gate = self.gate if self._gated() else None
        if gate is not None:
            # The sequence knows what runs now (the phase can lag behind it), and it, not this
            # module, ends the loop: a stop is held until its cleanup steps have run.
            action = "raise" if gate.take_interrupt() else "hold"
        else:
            action = _RULES.get(self._phase, "report")
        if action == "defer" and self._stopped:
            return "report"  # the stop is already waiting for this teardown to end
        # A running attempt is interrupted once, by its timeout or by Ctrl-C (``note_interrupted``):
        # its own ``finally`` finishes, then the run stops.
        if action == "raise" and self._raised:
            return "report"
        return action

    @lifeline.takes_stops
    def stop(self, signum: int, frame: Any) -> None:  # noqa: ARG002
        """The SIGINT, SIGTERM and SIGHUP handler."""
        lifeline.handled()
        if self._released or os.getpid() != self._pid:
            raise KeyboardInterrupt
        if signum == SIGHUP:
            # Before anything more is written. A process another one started keeps its pipes.
            dead_output.drop(terminals_only=lifeline.starter() is not None)
        if self._closed:
            return
        if self.reason is None:
            self.reason = lifeline.requested_reason() or lifeline.signal_reason(signum)
        action = self._decide()
        self._stopped = True
        if action == "raise":
            self._raised = True
        if self.gate is not None and self._gated():
            self.gate.stop_arrived()
        self._post(signum, action)
        if action == "raise":
            raise KeyboardInterrupt

    @lifeline.takes_stops
    def skip_cleanup(self, signum: int | None = None, frame: Any = None) -> None:  # noqa: ARG002
        """The SIGQUIT handler: wake the acting thread (start it again if it has died)."""
        lifeline.handled()
        if self._released or os.getpid() != self._pid:
            return
        self.quit_pressed = True
        if not self._alive():
            self._start_actor()
        self._post(SIGQUIT or 0, "quit")

    def _post(self, signum: int, action: str) -> None:
        self._inbox.put((signum, action, self._phase, self._doing))
        self._poke()

    def _poke(self) -> None:
        wire = self._wire
        if wire is not None:
            try:
                wire[1].send(b"\0")
            except OSError:  # a full or closed socket: the acting thread has a wake-up pending
                pass

    # -- the acting thread -------------------------------------------------------------------

    def install(self) -> None:
        """Take the handlers (where nobody has their own), start the acting thread and, where
        nobody holds it, take the wake-up descriptor.

        Python runs handlers on the main thread only, and a signal that reaches another thread
        does not wake a main thread blocked in a call (``time.sleep``, a socket read), so a
        handler alone waits for the call to end. Python writes every signal it receives to the
        wake-up descriptor, from the receiving thread; the acting thread reads that, so Ctrl-\\
        acts at once whichever thread the signal reaches.
        """
        self._keep_stderr()
        # A SIGHUP that is ignored (``nohup``) stays ignored.
        handlers: list[tuple[int, Any]] = [(signum, self.stop) for signum in STOP_SIGNALS]
        if SIGQUIT is not None:
            handlers.append((SIGQUIT, self.skip_cleanup))
        _live[:] = [ref for ref in _live if ref() is not None]
        _live.append(weakref.ref(self))
        self._start_actor()
        for signum, handler in handlers:
            previous = signal.getsignal(signum)
            if _is_default(previous, signum):
                self._previous[signum] = signal.SIG_DFL if _is_stale(previous) else previous
                signal.signal(signum, handler)
        self._session.config.pluginmanager.register(self, STOP_SIGNALS_PLUGIN)
        if SIGHUP in self._previous and self._looks_for_its_terminal():
            threading.Thread(
                target=self._watch_terminal, name="testerkit-terminal", daemon=True
            ).start()

    def take_pending_stop(self) -> None:
        """Take the stop the starter asked for (or its end) before the handlers were in place."""
        if lifeline.requested_reason() is not None and not self._stopped:
            self.stop(signal.SIGTERM, None)

    def _looks_for_its_terminal(self) -> bool:
        """A run of its own with a terminal. One started over a pipe belongs to its starter, and
        an xdist worker to its controller."""
        return (
            lifeline.starter() is None
            and not hasattr(self._session.config, "workerinput")
            and _has_terminal()
        )

    def _watch_terminal(self) -> None:
        while not self._unwatch.wait(lifeline.LOOK_SECONDS):
            if _terminal_gone():
                dead_output.drop()
                lifeline.deliver(SIGHUP or 0)
                return

    def _start_actor(self) -> None:
        if self._wire is None:
            reader, writer = socket.socketpair()
            writer.setblocking(False)
            self._wire = (reader, writer)
            # An event loop (asyncio, NiceGUI) uses the descriptor while it runs. Take it only
            # when nobody holds it.
            if SIGQUIT is not None:
                taken = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
                if taken != -1:
                    signal.set_wakeup_fd(taken)
                else:
                    self._owns_wakeup = True
        reader = self._wire[0]
        thread = threading.Thread(
            target=self._act, args=(reader,), name="testerkit-stop-signals", daemon=True
        )
        try:
            thread.start()
        except RuntimeError:  # no thread: Ctrl-C raises, as in plain pytest
            return
        self._actor = thread

    def _act(self, reader: socket.socket) -> None:
        """Read what came in and act on it, one thing at a time."""
        while True:
            try:
                data = reader.recv(64)
            except OSError:
                break
            if not data:
                break
            try:
                # SIGQUIT written by Python's own handler, from whichever thread it reached.
                # Act on it only while our handler is the one installed: an orchestrator
                # waiting for its sites, or user code, may have taken SIGQUIT over.
                if (
                    SIGQUIT is not None
                    and SIGQUIT in data
                    and signal.getsignal(SIGQUIT) == self.skip_cleanup
                ):
                    self._end_now()
                self._drain()
            except Exception:  # noqa: BLE001, S110 - a failed report never stops the actor
                pass
        reader.close()

    def _drain(self) -> None:
        while True:
            try:
                _, action, phase, doing = self._inbox.get_nowait()
            except queue.Empty:
                return
            if action == "quit":
                self._end_now()
            elif not self._worker:  # the orchestrator prints every site's
                self._say(
                    self._gate_status() if self._gated() else self._status(phase, action, doing)
                )

    def _gate_status(self) -> str:
        step = self.gate.running_cleanup_step() if self.gate is not None else None
        doing = (
            f"cleanup is finishing; now running step {step!r}"
            if step is not None
            else "the cleanup steps run once this step ends"
        )
        return f"Stop noted: {doing}. Stopping again does not skip it.{_skip_hint()}"

    @staticmethod
    def _status(phase: str, action: str, doing: str) -> str:
        hint = _skip_hint()
        if action == "raise":
            return f"Stopping: {doing} is interrupted, then its cleanup runs.{hint}"
        if action == "defer":
            return f"Stop noted: the run stops once this teardown ({doing}) has finished.{hint}"
        if phase in ("setup", "call"):
            return f"Stop noted: {doing} is still running; the run stops once it has ended.{hint}"
        if phase in ("start", "between"):
            return f"Stop noted: the run is stopping.{hint}"
        return f"Cleanup is still running ({doing}); stopping again does not skip it.{hint}"

    def _end_now(self) -> None:
        """End the run now: disconnect the instruments, record ``ABORTED``, exit 2.

        Runs on the acting thread only, so it waits for nothing the main thread may hold
        without a bound: a timer exits the process after the grace period whatever has not
        finished. The instruments come first, each on a thread of its own, so one blocked
        driver does not hold up the rest; printing comes last and never blocks the exit.
        """
        if os.getpid() != self._pid or self._skipping:
            return
        if self._closed:  # the run is recorded: end the process with its own exit code
            flush = threading.Thread(target=_flush_standard_streams, daemon=True)
            flush.start()
            flush.join(0.3)  # a reader that does not read must not hold the end
            os._exit(int(self._session.exitstatus))
        self._skipping = True
        # The children end first: their last events must be written before the session is
        # ended. ``ending`` is taken before, so the main thread cannot end it meanwhile.
        held = self.end_children is not None and self.ending.acquire(blocking=False)
        if held:
            try:
                self.end_children()  # type: ignore[misc]
            except BaseException:  # noqa: BLE001, S110 - the run still ends
                pass
        threading.Thread(target=_exit_after, args=(self._grace, os._exit), daemon=True).start()
        self._disconnect_all()
        # The main thread may be closing the session itself; it then ends the run its own way.
        if not held and not self.ending.acquire(blocking=False):
            return
        try:
            self._end_run()
        except BaseException:  # noqa: BLE001, S110 - the process ends either way
            pass
        printed = self._say("Ending the run now: the rest of cleanup was skipped.")
        printed.wait(0.3)
        os._exit(2)

    def _disconnect_all(self) -> None:
        names: dict[str, Callable[[], None]] = {}
        for provider in (self._targets, *self._extra):
            try:
                names.update(provider())
            except BaseException:  # noqa: BLE001, S110 - disconnect what can be found
                pass
        threads = [
            threading.Thread(target=_quietly, args=(fn,), name=f"disconnect {name}", daemon=True)
            for name, fn in names.items()
        ]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + self._grace * 0.6
        for thread in threads:
            _join_until(thread, deadline)

    # -- output: one writer thread, newest line wins -------------------------------------------

    def _say(self, text: str) -> threading.Event:
        """Hand *text* to the writer thread; the event is set once it was written or replaced.
        A paused terminal blocks the writer and nothing else."""
        done = threading.Event()
        with self._mail_lock:
            if self._mail is not None:
                self._mail[1].set()  # replaced before it was written
            self._mail = (text, done)
        self._mail_ready.set()
        if self._writer is None or not self._writer.is_alive():
            self._writer = threading.Thread(
                target=self._write_mail, name="testerkit-stop-output", daemon=True
            )
            self._writer.start()
        return done

    def _write_mail(self) -> None:
        while not self._released:
            self._mail_ready.wait()
            self._mail_ready.clear()
            with self._mail_lock:
                mail, self._mail = self._mail, None
            if mail is not None:
                self._write(mail[0])
                mail[1].set()

    def _keep_stderr(self) -> None:
        """Keep where ``sys.stderr`` goes now, while pytest's capture is off it (the session is
        starting).

        The writer thread writes there, so it never turns the capture off and on: doing that
        beside the main thread, which is closing the capture as the run ends, can leave a closed
        file as ``sys.stdout``, and the process then exits 1. A stream over a descriptor is kept
        as a copy of the descriptor, which the capture does not redirect; a stream without one
        (a caller of ``pytest.main`` collecting the output) is kept itself.
        """
        stream = sys.stderr
        if stream is None:  # no stderr at all (pythonw)
            return
        try:
            self._stderr = os.dup(stream.fileno())
        except (AttributeError, OSError, ValueError):
            self._stderr = stream

    def _close_stderr(self) -> None:
        kept, self._stderr = self._stderr, None
        if isinstance(kept, int):
            os.close(kept)

    def _write(self, text: str) -> None:
        """The controlling terminal, else stderr past pytest's capture."""
        try:
            with open("/dev/tty", "w") as tty:
                tty.write(text + "\n")
            return
        except OSError:
            pass
        # A copy of the descriptor for this write alone: ``release`` closes the kept one
        # without waiting for a write that nobody reads.
        with self._mail_lock:
            kept = self._stderr
            fd = os.dup(kept) if isinstance(kept, int) else None
        try:
            if fd is not None:
                data = (text + os.linesep).encode(errors="backslashreplace")
                while data:
                    data = data[os.write(fd, data) :]
            elif kept is not None and not isinstance(kept, int):
                print(text, file=kept, flush=True)
        except Exception:  # noqa: BLE001, S110 - a message never stops a stop
            pass
        finally:
            if fd is not None:
                os.close(fd)

    # -- giving them back ------------------------------------------------------------------

    def disown(self) -> None:
        """In a forked child: default handlers, and no write to the parent's descriptor."""
        self._pid = -1
        self._unwatch = threading.Event()  # no lock: a fork can copy the old one's held
        self._restore()
        self._close_stderr()  # no lock: a fork can copy it held
        if self._wire is not None:
            if self._owns_wakeup:
                signal.set_wakeup_fd(-1)
            for end in self._wire:
                end.close()
            self._wire = None
            self._owns_wakeup = False

    def release(self) -> None:
        """Give back the handlers and the wake-up descriptor this session took, so a session
        that ends in a process that goes on (an in-process pytester run) leaves nothing."""
        self._released = True
        self._unwatch.set()
        _live[:] = [ref for ref in _live if ref() not in (None, self)]
        self._session.config.pluginmanager.unregister(self)
        self._restore()
        if self._wire is not None:
            _, writer = self._wire
            if self._owns_wakeup:
                current = signal.set_wakeup_fd(-1)
                if current != writer.fileno():  # somebody else took it since: put it back
                    signal.set_wakeup_fd(current)
            writer.close()  # the acting thread reads the end and closes its side
            self._wire = None
            self._owns_wakeup = False
        self._mail_ready.set()  # the writer thread ends
        with self._mail_lock:
            self._close_stderr()

    def _restore(self) -> None:
        for signum, previous in self._previous.items():
            if signal.getsignal(signum) in (self.stop, self.skip_cleanup):
                # The run is recorded by now: a later Ctrl-\ ends the process quietly (the
                # default action is a core dump).
                quiet = signum == SIGQUIT and previous in (
                    signal.SIG_DFL,
                    signal.SIG_IGN,
                    _exit_quietly,
                )
                signal.signal(signum, _exit_quietly if quiet and self._pid != -1 else previous)
        self._previous.clear()


def stop_reason() -> str | None:
    """Why this process's run was stopped, as its message says it; ``None``: it was not."""
    for ref in reversed(list(_live)):
        stops = ref()
        if stops is not None:
            if stops.reason is None:
                return None
            # An xdist worker is interrupted by its controller, whose reason says more.
            return xdist_workers.noted_stop(stops.session_config) or stops.reason
    return None


def _open_terminal() -> int | None:
    """Try the process's terminal (POSIX): ``None`` when it opens, else the error number."""
    try:
        os.close(os.open("/dev/tty", os.O_RDONLY | os.O_NOCTTY))
    except OSError as exc:
        return exc.errno
    return None


def _has_terminal() -> bool:
    return _open_terminal() is None


def _terminal_gone() -> bool:
    """The process has no terminal (any more): it closed, or the shell that held it left."""
    return _open_terminal() in (errno.ENXIO, errno.EIO)


def _skip_hint() -> str:
    """How to end the run now; nothing where there is no Ctrl-\\ (Windows)."""
    if SIGQUIT is None:
        return ""
    return " Ctrl-\\ ends the run now and skips the rest of cleanup."


def _is_stale(handler: Any) -> bool:
    """A handler of a session that has been released: it must never be called or restored."""
    owner = getattr(handler, "__self__", None)
    return isinstance(owner, StopSignals) and owner._released


def _is_default(previous: Any, signum: int) -> bool:
    """Nobody has their own handler: the default, one of ours left behind, or (for SIGQUIT)
    the ignore a background job inherits."""
    if previous in (signal.SIG_DFL, signal.default_int_handler, _exit_quietly):
        return True
    if signum == SIGQUIT and previous == signal.SIG_IGN:
        return True
    return _is_stale(previous)


def _flush_standard_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001, S110 - the process ends either way
            pass


def _quietly(fn: Callable[[], None]) -> None:
    try:
        fn()
    except BaseException:  # noqa: BLE001, S110 - one failed disconnect never stops the rest
        pass
