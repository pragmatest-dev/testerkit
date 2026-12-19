"""What Ctrl-C, SIGTERM and Ctrl-\\ (SIGQUIT) do in a pytest process.

Stopping and ending a run are two actions. Ctrl-C and SIGTERM stop the run and always let its
cleanup finish: a press while a test body runs raises ``KeyboardInterrupt`` (until pytest has
taken the stop), a press during a teardown lets that teardown finish and then stops the run,
and a press once pytest is cleaning up only prints what is going on. SIGQUIT ends the run now:
instruments are disconnected (each on a thread of its own), the run is recorded ``ABORTED``
and the process exits without the rest of its cleanup.

A multi-site run's sites get a stop from the terminal and, forwarded, from their orchestrator;
the second signal of one press is ignored (a site tells by the signal's kind).
"""

from __future__ import annotations

import os
import signal
import socket
import sys
import threading
import time
from collections.abc import Callable
from typing import Any, Protocol

import pytest

# Windows has no SIGQUIT: there a stop ends the sites without cleanup and there is no Ctrl-\.
SIGQUIT: int | None = getattr(signal, "SIGQUIT", None)


class StopGate(Protocol):
    """What a sequence with setup and cleanup steps tells the stop handlers: it holds a stop
    back until its cleanup steps have run, so it decides whether a press may raise."""

    active: bool

    def take_interrupt(self) -> bool:
        """Whether the code running now may be interrupted."""
        ...

    def stop_arrived(self) -> None:
        """A stop came; the steps that clean up run once the code running now ends."""
        ...

    def running_cleanup_step(self) -> str | None:
        """The name of the cleanup step running now, if one is."""
        ...


# The session's stop-signal handlers, given back when the session closes.
STOP_SIGNALS_KEY: pytest.StashKey[StopSignals] = pytest.StashKey()

_live: StopSignals | None = None
_SKIP_HINT = "Ctrl-\\ ends the run now and skips the rest of cleanup."


def _disown_in_child() -> None:
    """A forked child (``multiprocessing``'s default on Linux) runs on its own: it gets the
    signals' default behaviour back and must never wake its parent's watcher."""
    if _live is not None:
        _live.disown()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_disown_in_child)


def _exit_quietly(signum: int, frame: Any) -> None:  # noqa: ARG001
    os._exit(2)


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
        self._seen: set[int] = set()
        self._stopped = False  # a stop was asked for
        self._acted = False  # pytest has taken it (KeyboardInterrupt reached its hook)
        self._pending = False  # a stop arrived during a teardown; it ends that teardown
        self._kind: str | None = None  # setup / call / teardown / finish
        self._doing = "cleanup"
        self._skipping = False
        self.gate: StopGate | None = None
        self._extra: list[Callable[[], dict[str, Callable[[], None]]]] = []
        # Whoever closes the session holds this; the other leaves it alone.
        self.ending = threading.Lock()
        self._previous: dict[int, Any] = {}
        self._wakeup: tuple[socket.socket, socket.socket] | None = None

    # -- what the run is doing -------------------------------------------------------------

    def _enter(self, kind: str, doing: str) -> None:
        self._kind, self._doing = kind, doing

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        # A test swallowed the stop: no next test starts (a sequence with cleanup steps holds
        # the stop itself and starts the cleanup steps).
        if self._stopped and not self._acted and not self._gated():
            raise KeyboardInterrupt
        return (yield)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        self._enter("setup", f"setup of {item.nodeid}")
        try:
            return (yield)
        finally:
            self._kind = None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Any:
        self._enter("call", f"the test {item.nodeid}")
        try:
            return (yield)
        finally:
            self._kind = None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_teardown(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        self._enter("teardown", f"teardown of {item.nodeid}")
        try:
            result = yield
        finally:
            self._kind = None
        if self._pending:  # a stop came meanwhile: the teardown finished, now the run stops
            self._pending = False
            raise KeyboardInterrupt
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> Any:
        self._enter("finish", "the fixtures' teardown")
        return (yield)

    def _gated(self) -> bool:
        return self.gate is not None and self.gate.active

    def pytest_keyboard_interrupt(self, excinfo: Any) -> None:  # noqa: ARG002
        self._stopped = self._acted = True

    def acted(self) -> None:
        """A stop was taken by someone who ends the run (the orchestrator's site runner)."""
        self._stopped = self._acted = True

    def add_disconnects(self, provider: Callable[[], dict[str, Callable[[], None]]]) -> None:
        """Also disconnect what *provider* names when the run is ended (shared instruments)."""
        self._extra.append(provider)

    # -- Ctrl-C and SIGTERM ----------------------------------------------------------------

    def stop(self, signum: int, frame: Any) -> None:  # noqa: ARG002
        first = not self._stopped
        # A site gets a press from the terminal and, forwarded, from its orchestrator; the
        # other kind of signal right after the first is the same press.
        same_press = self._worker and not first and signum not in self._seen
        self._seen.add(signum)
        self._stopped = True
        if same_press:
            return
        gate = self.gate if self._gated() else None
        if gate is not None:
            if not self._acted and gate.take_interrupt():
                gate.stop_arrived()  # a test swallowing the stop is held to it at the next step
                raise KeyboardInterrupt
            gate.stop_arrived()
            if self._worker:
                return  # the orchestrator prints the status of every site
            step = gate.running_cleanup_step()
            doing = (
                f"cleanup is finishing; now running step {step!r}"
                if step is not None
                else "the cleanup steps run once this step ends"
            )
            self._tell(f"Stop noted: {doing}. Stopping again does not skip it. {_SKIP_HINT}")
            return
        if not self._acted and self._kind not in ("teardown", "finish"):
            raise KeyboardInterrupt  # a test body (or setup) swallowing it is raised in again
        if self._worker:
            return  # the orchestrator prints the status of every site
        if self._acted or self._kind == "finish":
            self._tell(
                f"Cleanup is still running ({self._doing}); stopping again does not skip it. "
                f"{_SKIP_HINT}"
            )
        else:
            self._pending = True
            self._tell(
                f"Stop noted: the run stops once this teardown ({self._doing}) has finished. "
                f"{_SKIP_HINT}"
            )

    # -- Ctrl-\ ----------------------------------------------------------------------------

    def install(self) -> None:
        """Take the handlers (where nobody has their own) and, where possible, the wake-up
        descriptor, so Ctrl-\\ acts at once whichever thread the signal reaches.

        Python runs handlers on the main thread only, and a signal that reaches another thread
        does not wake a main thread blocked in a call (``time.sleep``, a socket read), so a
        handler alone waits for the call to end. Python writes every signal it receives to the
        wake-up descriptor, from the receiving thread; a thread of its own reads that and acts.
        The handler stays as well, for when somebody else owns the descriptor.
        """
        global _live  # noqa: PLW0603
        handlers: list[tuple[int, Any]] = [(signal.SIGINT, self.stop), (signal.SIGTERM, self.stop)]
        if SIGQUIT is not None:
            handlers.append((SIGQUIT, self.skip_cleanup))
        for signum, handler in handlers:
            previous = signal.getsignal(signum)
            # An ignored SIGQUIT is what a background job inherits, not a choice.
            ours = (signal.SIG_DFL, signal.default_int_handler)
            if previous in ours or (signum == SIGQUIT and previous == signal.SIG_IGN):
                self._previous[signum] = previous
                signal.signal(signum, handler)
        self._session.config.pluginmanager.register(self, "testerkit-stop-signals")
        _live = self
        if SIGQUIT is None:
            return
        quit_signal: int = SIGQUIT
        reader, writer = socket.socketpair()
        writer.setblocking(False)
        # An event loop (asyncio, NiceGUI) uses the descriptor while it runs. Take it only
        # when nobody holds it.
        taken = signal.set_wakeup_fd(writer.fileno(), warn_on_full_buffer=False)
        if taken != -1:
            signal.set_wakeup_fd(taken)
            reader.close()
            writer.close()
            return

        def watch() -> None:
            while True:
                data = reader.recv(64)
                if not data:
                    reader.close()
                    return
                # Act only while our handler is the one installed: the orchestrator of a
                # multi-site run, or user code, may have taken SIGQUIT over.
                if quit_signal in data and signal.getsignal(quit_signal) == self.skip_cleanup:
                    self.skip_cleanup(quit_signal, None)

        self._wakeup = (reader, writer)
        threading.Thread(target=watch, name="testerkit-skip-cleanup", daemon=True).start()

    def skip_cleanup(self, signum: int, frame: Any) -> None:  # noqa: ARG002
        """End the run now: disconnect the instruments, record ``ABORTED``, exit 2.

        Runs on the watcher thread or in the handler, so it waits for nothing the main thread
        may hold without a bound: a timer exits the process after the grace period whatever has
        not finished. The instruments come first, each on a thread of its own, so one blocked
        driver does not hold up the rest; printing comes last and never blocks the exit.
        """
        if os.getpid() != self._pid or self._skipping:
            return
        self._skipping = True
        timer = threading.Timer(self._grace, os._exit, args=(2,))
        timer.daemon = True
        timer.start()
        self._disconnect_all()
        # The main thread may be closing the session itself; it then ends the run its own way.
        if not self.ending.acquire(blocking=False):
            return
        try:
            self._end_run()
        except BaseException:  # noqa: BLE001, S110 - the process ends either way
            pass
        printer = self._tell("Ending the run now: the rest of cleanup was skipped.")
        printer.join(0.3)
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
            thread.join(max(deadline - time.monotonic(), 0.0))

    def _tell(self, text: str) -> threading.Thread:
        """Print *text* from a thread of its own: a paused terminal must never hold up a stop."""
        thread = threading.Thread(target=self._write, args=(text,), daemon=True)
        thread.start()
        return thread

    def _write(self, text: str) -> None:
        """The controlling terminal, else the real stderr past pytest's capture."""
        try:
            with open("/dev/tty", "w") as tty:
                tty.write(text + "\n")
            return
        except OSError:
            pass
        try:
            capture = self._session.config.pluginmanager.get_plugin("capturemanager")
            if capture is not None:
                with capture.global_and_fixture_disabled():
                    print(text, file=sys.stderr, flush=True)
            else:
                print(text, file=sys.stderr, flush=True)
        except Exception:  # noqa: BLE001, S110 - a message never stops a stop
            pass

    # -- giving them back ------------------------------------------------------------------

    def disown(self) -> None:
        """In a forked child: default handlers, and no write to the parent's descriptor."""
        self._pid = -1
        self._restore()
        if self._wakeup is not None:
            signal.set_wakeup_fd(-1)
            for end in self._wakeup:
                end.close()
            self._wakeup = None

    def release(self) -> None:
        """Give back the handlers and the wake-up descriptor this session took, so a session
        that ends in a process that goes on (an in-process pytester run) leaves nothing."""
        global _live  # noqa: PLW0603
        if _live is self:
            _live = None
        self._session.config.pluginmanager.unregister(self)
        self._restore()
        if self._wakeup is not None:
            _, writer = self._wakeup
            current = signal.set_wakeup_fd(-1)
            if current != writer.fileno():  # somebody else took it since: put it back
                signal.set_wakeup_fd(current)
            writer.close()  # the watcher reads the end and closes its side
            self._wakeup = None

    def _restore(self) -> None:
        for signum, previous in self._previous.items():
            if signal.getsignal(signum) in (self.stop, self.skip_cleanup):
                # The run is recorded by now: a later Ctrl-\ ends the process quietly (the
                # default action is a core dump).
                quiet = signum == SIGQUIT and previous in (signal.SIG_DFL, signal.SIG_IGN)
                signal.signal(signum, _exit_quietly if quiet and self._pid != -1 else previous)
        self._previous.clear()


def _quietly(fn: Callable[[], None]) -> None:
    try:
        fn()
    except BaseException:  # noqa: BLE001, S110 - one failed disconnect never stops the rest
        pass
