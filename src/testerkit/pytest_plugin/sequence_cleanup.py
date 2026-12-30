"""A sequence's cleanup steps run after every way a run stops.

A stop (Ctrl-C, SIGTERM, ``-x`` and ``--maxfail``, ``on_fail: stop`` and ``on_error: stop``, a
failed setup step, an operator Stop at a prompt, ``q`` at the debugger) is not handed to pytest
while steps are left.
:class:`SequenceCleanup` keeps it as the run's own state ("the run is stopping") and pytest's loop
goes on item by item:

* a setup or main step that has not started is skipped by pytest itself, before any fixture sets
  up for it, and its record stays not started;
* a cleanup step of a sequence that had started runs as the ordinary item it is, whatever
  happened before it and however often Ctrl-C is pressed;
* after the last item, pytest's own flag is raised, once: it ends the run its way (its message,
  its exit code) with every fixture already torn down in pytest's order.

A running step is interrupted once: the first Ctrl-C or SIGTERM raises ``KeyboardInterrupt`` in
the setup or the body of a step that is not cleanup. It leaves the phase as :class:`StopRequested`,
so pytest records the step as failed and runs its teardown. A later press, one between steps, in
a teardown or in a cleanup step only reports.

Ending the run early is a separate action, outside this module (Ctrl-\\): the run is then
``ABORTED``, and so is a run that something other than a stop ends with cleanup steps left
(``pytest.exit()``, ``--stepwise``, a crash inside pytest's own loop). An error between two steps (a
broken hook, a plugin) stops the run like any stop, is raised again after the cleanup steps, and
the run is ``ERRORED``.
"""

from __future__ import annotations

import bdb
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from typing import Any

import pytest

from testerkit.config_errors import warn
from testerkit.data.models import Outcome
from testerkit.execution._state import get_current_run_scope
from testerkit.execution.site_runner import is_orchestrator_mode
from testerkit.execution.step_timeout import suspended_step_timeout
from testerkit.execution.verify import is_failed_check
from testerkit.prompts import PromptStoppedError
from testerkit.pytest_plugin.pytest_internals import finish_interrupted_start
from testerkit.pytest_plugin.sequence_levels import levels_of
from testerkit.pytest_plugin.stop_signals import STOP_SIGNALS_KEY, stop_reason

#: The name the plugin is registered under.
CLEANUP_PLUGIN = "testerkit-sequence-cleanup"

# The fixtures that open the run and connect its instruments: never interrupted half way,
# because a cleanup step would open a second run.
_RUN_FIXTURES = ("_run_scope", "_run_instruments")

# What the cleanup note calls a step's recorded outcome.
_BROKE: dict[Outcome | None, str] = {Outcome.FAILED: "failed", Outcome.ERRORED: "errored"}


class StopRequested(BaseException):
    """A stop interrupted the step: what ``KeyboardInterrupt`` becomes where a step's setup or
    body ends. It is not a ``KeyboardInterrupt``, so pytest records the step as failed and runs
    its teardown, and nothing in pytest or a plugin takes it for the end of the session."""


class DebuggerQuit(StopRequested, bdb.BdbQuit):
    """``q`` at the debugger's prompt: a stop of the step. It is a ``BdbQuit`` too, so
    ``--pdb`` does not open the debugger again on it."""


# What pytest hands ``pytest.exit`` when its debugger is quit.
_DEBUGGER_QUIT = "Quitting debugger"


def request_stop(session: pytest.Session, reason: str, *, fail: bool = False) -> None:
    """Stop the run after *reason*: the cleanup steps still run, then pytest ends the run (as a
    failed one, for ``fail``, as an interrupted one otherwise). Without a sequence run, pytest's
    own flag is raised at once."""
    cleanup = session.config.pluginmanager.get_plugin(CLEANUP_PLUGIN)
    if isinstance(cleanup, SequenceCleanup) and cleanup.active:
        cleanup.stop_run(reason, fail=fail)
    elif fail:
        session.shouldfail = reason
    else:
        session.shouldstop = reason


@contextmanager
def restartable(fixturedef: Any, request: pytest.FixtureRequest) -> Iterator[None]:
    """Around a fixture's start: one that is interrupted can start again, for the cleanup step
    that needs it. What it had registered by then runs here, and a stop waits for that."""
    try:
        yield
    except BaseException:
        signals = request.session.stash.get(STOP_SIGNALS_KEY, None)
        waits = signals.cleaning_up() if signals is not None else nullcontext()
        with waits, suspended_step_timeout():
            try:
                finish_interrupted_start(fixturedef, request)
            except BaseException as exc:  # noqa: BLE001 - the interruption is what is raised
                warn(
                    f"fixture {fixturedef.argname!r}: cleanup after its interrupted start "
                    f"raised {type(exc).__name__}: {exc}"
                )
        raise


def _in_cleanup(item: pytest.Item) -> bool:
    return any(level.section == "cleanup" for level in levels_of(item))


class SequenceCleanup:
    """Holds a stop until the cleanup steps have run, and names the cleanup steps that broke."""

    def __init__(
        self,
        *,
        ended: Callable[[pytest.Item], bool],
        will_skip: Callable[[pytest.Item], bool],
        on_stop: Callable[[pytest.Item | None, BaseException], None],
        recorded: Callable[[pytest.Item], Outcome | None],
        on_crash: Callable[[pytest.Item, BaseException], None],
    ) -> None:
        self._on_crash = on_crash
        # The first error raised outside a step's phases, raised again once cleanup is done.
        self._crash: BaseException | None = None
        self._ended = ended
        self._will_skip = will_skip
        self._on_stop = on_stop
        self._recorded = recorded
        # Whether this is a sequence run that acts: not one only listing its steps, nor the
        # orchestrator of several sites (each site's process runs the steps).
        self.active = False
        # Why the run stops (and whether pytest then ends it as failed), once something has
        # stopped it.
        self._stop: tuple[str, bool] | None = None
        # The sequences (call path and iteration) a step of which has started: only their
        # cleanup steps run after a stop.
        self._started: set[tuple[str, tuple[int, ...]]] = set()
        self._started_before_item: set[tuple[str, tuple[int, ...]]] = set()
        # The first setup step that failed in each sequence iteration, and what happened.
        self._setup_failed: dict[tuple[str, tuple[int, ...]], tuple[str, str]] = {}
        self._items: list[pytest.Item] = []
        self._finished: set[pytest.Item] = set()
        self._previous: pytest.Item | None = None
        self._session: pytest.Session | None = None
        # ``--maxfail`` as given: pytest is told none, and the run counts failures itself.
        self._maxfail = 0
        # Whether a stop may interrupt the code running now, and whether one arrived (in a signal
        # handler, where nothing but a flag is set) that the run has not taken yet.
        self._interruptible = False
        self._pending = False
        # The cleanup steps that errored or failed, by path.
        self._broken: dict[str, str] = {}
        # The report just made, with the step and how its phase broke (None: it did not).
        self._made: tuple[pytest.TestReport, pytest.Item, str | None] | None = None

    # --- which steps run ---

    def exempt(self, item: pytest.Item, depth: int = 0) -> bool:
        """Whether *item* runs although the sequence at *depth* has stopped: it is in the
        cleanup of a sequence (that one or one inside it) that had started."""
        return any(
            level.section == "cleanup" and level.scope in self._started
            for level in levels_of(item)[depth:]
        )

    def passes_over(self, item: pytest.Item) -> bool:
        """Whether *item* does not start: its call ended, or the run is stopping."""
        return self._ended(item) or (self._stop is not None and not self.exempt(item))

    def setup_reason(self, item: pytest.Item) -> str | None:
        """Why *item* is skipped: a setup step of a sequence around it failed."""
        for level in levels_of(item):
            failed = self._setup_failed.get(level.scope)
            if failed is None or level.section == "cleanup":
                continue
            if level.section == "main" or level.name != failed[0]:
                return f"setup step {failed[0]!r} {failed[1]}"
        return None

    def note_failure(self, item: pytest.Item, what: str, *, depth: int | None = None) -> None:
        """A step around *item* failed or errored (*what*): a setup step skips what follows it.
        With *depth*, only the levels above it: the call that sits there failed."""
        for level in levels_of(item)[:depth]:
            if level.section == "setup":
                self._setup_failed.setdefault(level.scope, (level.name, what))

    # --- the stop ---

    @property
    def stopping(self) -> bool:
        """Whether the run is stopping, or a stop has come that it has not taken yet."""
        return self._stop is not None or self._pending

    def ends_wait(self, item: pytest.Item) -> bool:
        """Whether a stop ends the wait before *item* is tried again: it does not start then."""
        self._take_pending()
        return self.passes_over(item)

    def stop_run(self, reason: str, *, fail: bool = False) -> None:
        """The run is stopping: nothing more starts but the cleanup steps."""
        if self._stop is None:
            self._stop = (reason, fail)

    def _take_pending(self) -> None:
        """A stop that arrived in a signal handler becomes the run's state."""
        if self._pending and self._stop is None:
            self._noticed(None, KeyboardInterrupt())

    def _noticed(self, item: pytest.Item | None, exc: BaseException) -> None:
        if self._stop is None:
            self._stop = (stop_reason() or _STOPPED, False)
            self._on_stop(item, exc)

    def _raise_flag(self, session: pytest.Session) -> None:
        """Hand the stop to pytest, after the last item: it ends the run in its own way."""
        if self._stop is None or self._crash is not None:
            return
        reason, fail = self._stop
        if fail:
            session.shouldfail = reason
        else:
            session.shouldstop = reason

    def _cleanup_unfinished(self) -> bool:
        """Whether a cleanup step of a sequence that had started has not finished."""
        return any(
            item not in self._finished
            and any(
                level.section == "cleanup" and level.scope in self._started
                for level in levels_of(item)
            )
            for item in self._items
        )

    # --- what the stop handlers ask (see ``stop_signals.StopGate``) ---

    def take_interrupt(self) -> bool:
        """Whether the code running now may be interrupted: a setup or body of a step that is
        not cleanup, with no stop taken yet."""
        return self._interruptible and self._stop is None

    def stop_arrived(self) -> None:
        """A stop came (in the signal handler: a flag and nothing else). The run learns of it
        where the sequence next runs: before the next step and after the loop."""
        self._pending = True

    def running_cleanup_step(self) -> str | None:
        running = self._previous
        if running is None or not _in_cleanup(running):
            return None
        return getattr(running, "originalname", None) or running.name

    @contextmanager
    def _window(self, item: pytest.Item) -> Iterator[None]:
        """A first signal interrupts the setup or body of a step that is not cleanup, and leaves
        it as :class:`StopRequested`."""
        if self._stop is not None or _in_cleanup(item):
            yield
            return
        self._interruptible = True
        try:
            if self._pending:
                raise KeyboardInterrupt
            yield
        except KeyboardInterrupt as exc:
            self._noticed(item, exc)
            raise StopRequested(str(exc) or "stopped") from exc
        finally:
            self._interruptible = False

    @contextmanager
    def reserving(self, item: pytest.Item) -> Iterator[None]:
        """Around a step's wait for its instruments, which comes before the step started: a stop
        in it leaves the sequences of the step as they were before the step. A rerun of a step
        that already ran is no such wait: its sequences have started."""
        try:
            yield
        except KeyboardInterrupt:
            if getattr(item, "execution_count", 1) <= 1:
                self._started = set(self._started_before_item)
            raise

    # --- hooks ---

    def pytest_collection_finish(self, session: pytest.Session) -> None:
        self._items = list(session.items)
        self._session = session
        self.active = (
            bool(self._items)
            and not session.config.option.collectonly
            and not is_orchestrator_mode(session.config)
        )
        if not self.active:
            return
        # pytest is told no limit and ends the run itself when the cleanup steps are done.
        self._maxfail = session.config.option.maxfail
        session.config.option.maxfail = 0
        signals = session.stash.get(STOP_SIGNALS_KEY, None)
        if signals is not None:
            signals.gate = self

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> Any:
        try:
            result = yield
        except BaseException as exc:
            # A press (KeyboardInterrupt) is an operator stop; the loop's own ``Interrupted``
            # (``--stepwise``, a flag some other plugin set) is not.
            if self.active and (
                not isinstance(exc, KeyboardInterrupt) or isinstance(exc, session.Interrupted)
            ):
                self._ended_early()
            raise
        if not self.active:
            return result
        if self._crash is not None:
            self._ended_early()
            raise self._crash
        self._take_pending()
        if self._stop is not None and not (session.shouldstop or session.shouldfail):
            # A stop after the last item: pytest ends the run as it does for one in the loop.
            reason, fail = self._stop
            raise session.Failed(reason) if fail else session.Interrupted(reason)
        self._ended_early()
        return result

    def _ended_early(self) -> None:
        """The loop ended with cleanup steps still to run (``pytest.exit()``, ``--stepwise``, a
        stop that was not ours): cleanup did not run, so the run reads ABORTED."""
        scope = get_current_run_scope()
        if scope is not None and self._cleanup_unfinished():
            scope.record_external_outcome(Outcome.ABORTED)
            scope.record_run_message("the run ended before its cleanup steps ran")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        if not self.active:
            return (yield)
        self._take_pending()
        if not self.passes_over(item):
            self._previous = item
            self._started_before_item = set(self._started)
            if not self._will_skip(item):
                self._started.update(level.scope for level in levels_of(item))
        try:
            result = yield
        except (pytest.exit.Exception, KeyboardInterrupt):
            raise
        except BaseException as exc:  # pytest.fail() and SystemExit are no Exception
            self._crashed(item, nextitem, exc)
            result = True
        self._finished.add(item)
        if nextitem is None:
            self._take_pending()
            self._raise_flag(item.session)
        return result

    def _crashed(self, item: pytest.Item, nextitem: pytest.Item | None, exc: BaseException) -> None:
        """An error outside *item*'s phases (a broken hook, a plugin) would end the run here and
        skip the cleanup steps: the run stops instead, and the error is raised after them."""
        if self._crash is None:
            self._crash = exc
        self.stop_run("an error between two steps", fail=True)
        self._on_crash(item, exc)
        # Tear the step's fixtures down, or pytest refuses to set up the next step.
        try:
            item.ihook.pytest_runtest_teardown(item=item, nextitem=nextitem)
        except (pytest.exit.Exception, KeyboardInterrupt):
            raise
        except BaseException:  # noqa: BLE001, S110 - the first error is the one raised
            pass

    @pytest.hookimpl(tryfirst=True, specname="pytest_runtest_setup")
    def pytest_runtest_setup_skip(self, item: pytest.Item) -> None:
        """Skip, as pytest's own skip marks do (before any fixture sets up), a step that does
        not start: pytest then tears down for it as for any skipped item."""
        if self.active and self.passes_over(item):
            reason = "its call ended" if self._ended(item) else "the run is stopping"
            pytest.skip(f"not started: {reason}")

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        if not self.active:
            return (yield)
        # A stop that came since the protocol began (before a retry, say) passes the step over:
        # raised from here, before pytest's own setup, the teardowns would be lost.
        self._take_pending()
        with self._window(item):
            return (yield)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Any:
        if not self.active:
            return (yield)
        with self._window(item):
            return (yield)

    def pytest_enter_pdb(self, pdb: Any) -> None:
        """``q`` at the debugger's prompt stops the run, so the cleanup steps run; pytest would
        end the run there and then."""
        if not self.active:
            return
        quit_run = pdb.do_quit

        def do_quit(arg: str) -> Any:
            try:
                return quit_run(arg)
            except pytest.exit.Exception as exc:
                self._noticed(self._previous, exc)
                raise DebuggerQuit(exc.msg) from exc

        def do_eof(arg: str) -> bool:
            # End of input is not ``q``: a breakpoint nobody can type at errors its step. Python
            # 3.14 hands it to ``do_quit``; earlier versions do this.
            pdb.message("")
            pdb.set_quit()
            return True

        pdb.do_quit = pdb.do_q = pdb.do_exit = do_quit
        pdb.do_EOF = do_eof

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_exception_interact(self, node: pytest.Item | pytest.Collector) -> Any:
        """The prompt ``--pdb`` opens after a failure: quitting it stops the run the same way."""
        try:
            return (yield)
        except (DebuggerQuit, pytest.exit.Exception) as exc:
            if not (self.active and isinstance(node, pytest.Item)):
                raise
            # pytest itself ends the run when this prompt's input ends.
            if not isinstance(exc, DebuggerQuit) and exc.msg != _DEBUGGER_QUIT:
                raise
            self._noticed(node, exc)
            return None

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_fixture_setup(self, fixturedef: Any) -> Any:
        """Opening the run is never interrupted half way. A stop that comes then ends the run
        before its first step started: nothing of that step's sequences has a cleanup to run."""
        if not self.active or fixturedef.argname not in _RUN_FIXTURES:
            return (yield)
        was, self._interruptible = self._interruptible, False
        result = yield
        self._interruptible = was
        if was and self._pending:
            self._interruptible = False
            self._started = self._started_before_item
            raise KeyboardInterrupt
        return result

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
        report = yield
        if self.active:
            self._made = (report, item, self._how_it_broke(item, call))
        return report

    @staticmethod
    def _how_it_broke(item: pytest.Item, call: pytest.CallInfo[Any]) -> str | None:
        """``failed`` or ``errored`` for a cleanup step's phase that raised, ``None`` otherwise:
        a stop (at a prompt too) and a skip are not breakage."""
        if call.excinfo is None or not _in_cleanup(item):
            return None
        if issubclass(call.excinfo.type, pytest.skip.Exception | KeyboardInterrupt | StopRequested):
            return None
        if issubclass(call.excinfo.type, PromptStoppedError):
            return None
        is_check = call.when == "call" and is_failed_check(call.excinfo.value)
        return "failed" if is_check else "errored"

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if self.active:
            self._count_failures()
        made, self._made = self._made, None
        if made is None or made[0] is not report or not report.failed:
            return
        item = made[1]
        if not _in_cleanup(item):
            return
        # The note says what the step's record says; a step a stop ended is recorded as neither,
        # so its phase answers.
        how = _BROKE.get(self._recorded(item), made[2])
        if how is None:
            return
        self._add_broken("/".join(level.name for level in levels_of(item)), how)

    def note_broken(self, path: str, how: str) -> None:
        """The call at *path* under `cleanup:` broke: noted unless a step of it already is."""
        if not any(name == path or name.startswith(f"{path}/") for name in self._broken):
            self._add_broken(path, how)

    def _add_broken(self, path: str, how: str) -> None:
        if self._broken.get(path) != "errored":
            self._broken[path] = how
        scope = get_current_run_scope()
        if scope is not None:
            scope.set_cleanup_note(
                "; ".join(f"cleanup step {name!r} {what}" for name, what in self._broken.items())
            )

    def _count_failures(self) -> None:
        """``-x`` and ``--maxfail``: the run stops once pytest has counted that many failures."""
        session = self._session
        if session is not None and self._maxfail and session.testsfailed >= self._maxfail:
            self.stop_run(f"stopping after {session.testsfailed} failures", fail=True)

    def pytest_terminal_summary(self, terminalreporter: Any) -> None:
        """Say plainly at the end of the run which cleanup steps broke."""
        if not self._broken:
            return
        terminalreporter.write_sep("=", "cleanup did not finish cleanly", red=True, bold=True)
        for name, what in self._broken.items():
            terminalreporter.write_line(f"cleanup step {name!r} {what}", red=True)
        terminalreporter.write_line(
            "The rig may not be in a safe state: check what these steps were to switch off.",
            red=True,
        )


_STOPPED = "stopped by the operator"
