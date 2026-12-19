"""A sequence's cleanup steps run as ordinary items after every way a run stops.

pytest stops a run in two ways: a flag on the session (``-x``, ``on_fail: stop``, an operator
Stop), which it reads right after an item, and an exception (Ctrl-C, SIGTERM, ``pytest.exit``)
that leaves the loop. Either one tears down the session's fixtures (the run, the instruments).

:class:`SequenceCleanup` holds both back while a sequence has setup or cleanup steps. The flag is
taken off the session and the exception is caught around the item; pytest's own loop then goes
on, every item that is not a cleanup step of a sequence that had started is passed over, and when
the loop is done the run ends the way it would have ended: the same flag or exception is put back.

A cleanup step runs whatever happened before it. Ctrl-C and SIGTERM never skip it, however
often they come; ending the run early is a separate action, outside this module, and the run
is then ABORTED: the rig may not be in a known state.
"""

from __future__ import annotations

import signal
import threading
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

import pytest

from testerkit.data.models import Outcome
from testerkit.execution._state import get_current_run_scope
from testerkit.execution.site_runner import is_orchestrator_mode
from testerkit.models.sequence import Section
from testerkit.prompts import PromptCancelledError
from testerkit.pytest_plugin.pytest_internals import (
    forget_failed_attempt,
    is_set_up,
    make_output_tolerant,
    needs_teardown_for,
    restore_suspended_finalizers,
    take_stop_request,
    teardown_to,
)

#: The name the plugin is registered under.
CLEANUP_PLUGIN = "testerkit-sequence-cleanup"

# The fixtures that open the run and connect its instruments: never interrupted half way,
# because a cleanup step would open a second run.
_RUN_FIXTURES = ("_run_scope", "_run_instruments")


class _EndOfRun(pytest.Item):
    """An item after the last step: pytest keeps what the last step is under set up through its
    teardown, and this one runs nothing."""

    def runtest(self) -> None:
        pass


class _PassOver:
    """Plays the end-of-run item through pytest's protocol without running it."""

    def __init__(self, item: pytest.Item) -> None:
        self._item = item

    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item) -> bool | None:
        return True if item is self._item else None


@dataclass(frozen=True)
class StepLevel:
    """Where a step sits in one of the sequences around it: the sequence's call path and
    iteration, the list it is in, and its name in that list."""

    path: str
    instance: tuple[int, ...]
    section: Section
    name: str

    @property
    def scope(self) -> tuple[str, tuple[int, ...]]:
        return (self.path, self.instance)


# One entry per sequence around the step, the run's own first.
STEP_LEVELS: pytest.StashKey[tuple[StepLevel, ...]] = pytest.StashKey()


def levels_of(item: pytest.Item) -> tuple[StepLevel, ...]:
    return item.stash.get(STEP_LEVELS, ())


def with_support(
    running: Iterable[int], levels: list[tuple[StepLevel, ...]], never: Iterable[int] = ()
) -> set[int]:
    """The steps (by position) that run when *running* do: those plus the setup and cleanup
    steps of every sequence they are in. A step in *never* is not added."""
    out, blocked = set(running), set(never)
    while True:
        scopes = {level.scope for i in out for level in levels[i]}
        more = {
            i
            for i, around in enumerate(levels)
            if i not in out
            and i not in blocked
            and any(level.section != "steps" and level.scope in scopes for level in around)
        }
        if not more:
            return out
        out |= more


class SequenceCleanup:
    """Holds a stop back until the cleanup steps have run, and tears down for the passed-over."""

    def __init__(
        self,
        *,
        ended: Callable[[pytest.Item], bool],
        will_skip: Callable[[pytest.Item], bool],
        on_interrupt: Callable[[pytest.Item | None, Any], None],
        release: Callable[[pytest.Item], None],
        stop_handlers: Iterable[Callable[..., Any]],
    ) -> None:
        self._ended = ended
        self._will_skip = will_skip
        self._on_interrupt = on_interrupt
        self._release = release
        # The handlers a first signal replaces: pytest's own and TesterKit's SIGTERM one. A
        # handler of the user's own stays.
        self._stop_handlers = (signal.default_int_handler, *stop_handlers)
        # False for a run with no setup or cleanup step: nothing here acts then.
        self.active = False
        # How the run ends once cleanup is done: ("fail" | "stop", reason) or ("raise", exc).
        self._stop: tuple[str, Any] | None = None
        self._started: set[tuple[str, tuple[int, ...]]] = set()
        self._started_before_item: set[tuple[str, tuple[int, ...]]] = set()
        # The first setup step that failed in each sequence iteration, and what happened.
        self._setup_failed: dict[tuple[str, tuple[int, ...]], tuple[str, str]] = {}
        self._items: list[pytest.Item] = []
        self._finished: set[pytest.Item] = set()
        self._previous: pytest.Item | None = None
        self._in_teardown = False
        self._setup_reported = False
        # Whether a stop may interrupt the code running now, and whether one arrived while it
        # could not.
        self._interruptible = False
        self._pending = False
        # The cleanup steps that errored or failed, by name.
        self._broken: dict[str, str] = {}
        self._config: pytest.Config | None = None
        self._end: pytest.Item | None = None

    # --- which steps run ---

    def exempt(self, item: pytest.Item, depth: int = 0) -> bool:
        """Whether *item* runs although the sequence at *depth* has stopped: it is in the
        cleanup of a sequence (that one or one inside it) that had started."""
        return any(
            level.section == "cleanup" and level.scope in self._started
            for level in levels_of(item)[depth:]
        )

    def passes_over(self, item: pytest.Item) -> bool:
        if item is self._end:
            return False
        return self._ended(item) or (self._stop is not None and not self.exempt(item))

    def setup_reason(self, item: pytest.Item) -> str | None:
        """Why *item* is skipped: a setup step of a sequence around it failed."""
        for level in levels_of(item):
            failed = self._setup_failed.get(level.scope)
            if failed is None or level.section == "cleanup":
                continue
            if level.section == "steps" or level.name != failed[0]:
                return f"setup step {failed[0]!r} {failed[1]}"
        return None

    def note_failure(self, item: pytest.Item, what: str) -> None:
        for level in levels_of(item):
            if level.section == "setup":
                self._setup_failed.setdefault(level.scope, (level.name, what))

    # --- the stop ---

    def _take_flags(self, session: pytest.Session) -> None:
        request = take_stop_request(session)
        if request is not None and self._stop is None:
            self._stop = request

    def _interrupted(self, item: pytest.Item | None, exc: BaseException) -> None:
        if self._stop is None or self._stop[0] != "raise":
            self._stop = ("raise", exc)
            self._on_interrupt(item, exc)

    def _cleanup_unfinished(self) -> bool:
        """Whether a cleanup step of a sequence that had started has not finished."""
        return any(
            i not in self._finished
            and any(
                level.section == "cleanup" and level.scope in self._started
                for level in levels_of(i)
            )
            for i in self._items
        )

    def _on_signal(self, signum: int, _frame: Any) -> None:
        """Ctrl-C and SIGTERM stop the run and never skip cleanup, however often they come."""
        scope = get_current_run_scope()
        if self._interruptible:
            self._interruptible = False
            raise KeyboardInterrupt
        self._pending = True
        self._say_stop_received()
        # The run may close in the teardown running now, so it learns of the stop here.
        if scope is not None:
            scope.record_external_outcome(Outcome.TERMINATED)
            scope.record_run_message("KeyboardInterrupt")

    def _say_stop_received(self) -> None:
        """Say, at every stop received while code that cannot be interrupted runs, what the
        run is doing."""
        reporter = (
            self._config.pluginmanager.get_plugin("terminalreporter") if self._config else None
        )
        if reporter is None:
            return
        running = self._previous
        in_cleanup = running is not None and any(x.section == "cleanup" for x in levels_of(running))
        if in_cleanup and running is not None:
            name = getattr(running, "originalname", None) or running.name
            what = f"cleanup is finishing; now running step {name!r}. Stopping does not skip it"
        else:
            what = "the cleanup steps run once this step ends"
        reporter.write_line(f"Stop received: {what}.", yellow=True)

    @contextmanager
    def _may_interrupt(self, item: pytest.Item) -> Iterator[None]:
        """A first signal interrupts a setup or body of a step that is not cleanup."""
        if self._stop is not None or any(x.section == "cleanup" for x in levels_of(item)):
            yield
            return
        self._interruptible = True
        if self._pending:
            self._interruptible = False
            raise KeyboardInterrupt
        try:
            yield
        finally:
            self._interruptible = False

    def _install_handlers(self) -> dict[int, Any]:
        """Take over SIGINT and SIGTERM where they raise ``KeyboardInterrupt``; the old
        handlers by signal. Nothing is taken over off the main thread."""
        before: dict[int, Any] = {}
        if threading.current_thread() is not threading.main_thread():
            return before
        for signum in (signal.SIGINT, signal.SIGTERM):
            if signal.getsignal(signum) in self._stop_handlers:
                before[signum] = signal.signal(signum, self._on_signal)
        return before

    # --- teardown pytest did not do ---

    def _next_to_run(self, item: pytest.Item) -> pytest.Item | None:
        later = self._items[self._items.index(item) + 1 :]
        return next((i for i in later if not self.passes_over(i)), None)

    def _report(
        self,
        item: pytest.Item,
        teardown: Callable[[], None],
        *,
        always: bool,
        setup_reported: bool = True,
    ) -> None:
        call = pytest.CallInfo.from_call(
            teardown, when="teardown", reraise=(pytest.exit.Exception, KeyboardInterrupt)
        )
        if always or call.excinfo is not None:
            # Plugins that make reports (pytest-rerunfailures) expect a setup report before a
            # teardown one; a step interrupted in its setup has none, so pytest's own is used.
            if setup_reported:
                report = item.ihook.pytest_runtest_makereport(item=item, call=call)
            else:
                report = pytest.TestReport.from_item_and_call(item, call)
            item.ihook.pytest_runtest_logreport(report=report)

    def catch_up(self, item: pytest.Item | None) -> None:
        """Tear down what the item that ran last left set up and *item* (None: the end of the
        loop) is not under. pytest tore it down only as far as the item that came next, and
        that one was passed over."""
        previous = self._previous
        if previous is not None and needs_teardown_for(previous.session, item):
            self._report(previous, lambda: teardown_to(previous.session, item), always=False)

    def _finish_interrupted(self, item: pytest.Item) -> None:
        following = self._next_to_run(item)
        if restore_suspended_finalizers(item):
            # A rerun was waiting to set up: what the failed attempt left for it goes now.
            self._report(
                item,
                lambda: teardown_to(item.session, following),
                always=False,
                setup_reported=True,
            )
            self._release(item)
        elif is_set_up(item) and not self._in_teardown:
            forget_failed_attempt(item)
            self._report(
                item,
                lambda: item.ihook.pytest_runtest_teardown(item=item, nextitem=following),
                always=True,
                setup_reported=self._setup_reported,
            )
        else:
            self._release(item)

    # --- hooks ---

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtestloop(self, session: pytest.Session) -> Any:
        self._items = list(session.items)
        self._config = session.config
        self.active = any(x.section != "steps" for i in self._items for x in levels_of(i))
        # The orchestrator of several sites runs no step itself; each site's process does this.
        if (
            not self.active
            or session.config.option.collectonly
            or is_orchestrator_mode(session.config)
        ):
            self.active = False
            result = yield
            self.catch_up(None)
            return result
        before = self._install_handlers()
        make_output_tolerant(session.config)
        # The last step that runs gets a next item, so pytest keeps the session's fixtures (the
        # run) set up through its teardown: a cleanup step that breaks there still counts.
        end = _EndOfRun.from_parent(session, name="end-of-run")
        session.items.append(end)
        session.config.pluginmanager.register(_PassOver(end), "testerkit-end-of-run")
        self._end = end
        try:
            result = yield
            self.catch_up(None)
            if self._pending:
                self._interrupted(None, KeyboardInterrupt())
        except BaseException as exc:
            if not isinstance(exc, KeyboardInterrupt | pytest.exit.Exception):
                self._ended_unfinished()
            raise
        finally:
            for signum, handler in before.items():
                signal.signal(signum, handler)
            session.config.pluginmanager.unregister(name="testerkit-end-of-run")
            if end in session.items:
                session.items.remove(end)
        if self._stop is None:
            return result
        how, what = self._stop
        if how == "fail":
            session.shouldfail = what
            raise session.Failed(what)
        if how == "stop":
            session.shouldstop = what
            raise session.Interrupted(what)
        raise what

    def _ended_unfinished(self) -> None:
        """The run left its loop through an error with cleanup steps still to run (a broken
        output, a crash in a plugin): cleanup was cut short, so the run reads ABORTED."""
        scope = get_current_run_scope()
        if scope is not None and self._cleanup_unfinished():
            scope.record_external_outcome(Outcome.ABORTED)

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item: pytest.Item, nextitem: pytest.Item | None) -> Any:
        if item is self._end:
            return (yield)
        if not self.active:
            if not self.passes_over(item):
                self.catch_up(item)
                self._previous = item
            return (yield)
        if self._pending and self._stop is None:
            self._interrupted(None, KeyboardInterrupt())
        if not self.passes_over(item):
            self.catch_up(item)
            self._previous = item
            self._in_teardown = False
            self._started_before_item = set(self._started)
            if not self._will_skip(item):
                self._started.update(level.scope for level in levels_of(item))
        try:
            result = yield
        except (KeyboardInterrupt, pytest.exit.Exception) as exc:
            self._interrupted(item, exc)
            self._finish_interrupted(item)
            result = True
        self._finished.add(item)
        self._take_flags(item.session)
        if self._pending:
            self._interrupted(None, KeyboardInterrupt())
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Any:
        if not self.active:
            return (yield)
        self._in_teardown = self._setup_reported = False  # a rerun sets up again
        with self._may_interrupt(item):
            return (yield)

    @contextmanager
    def reserving(self, item: pytest.Item) -> Iterator[None]:
        """Around a step's wait for its instruments, which comes before the step starts: a stop
        in it leaves the sequences of the step as they were before the step. A rerun of a step
        that already ran is no such wait: its sequences have started."""
        try:
            yield
        except KeyboardInterrupt:
            if getattr(item, "execution_count", 1) <= 1:
                self._started = set(self._started_before_item)
            raise

    @contextmanager
    def body(self, item: pytest.Item) -> Iterator[None]:
        """Around the step's own code: the recording before and after it is not interrupted."""
        if not self.active:
            yield
            return
        with self._may_interrupt(item):
            yield

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_fixture_setup(self, fixturedef: Any) -> Any:
        """Opening the run is never interrupted half way. A stop that comes then ends the run
        before its first step started: nothing of that step's sequences has a cleanup to run."""
        if fixturedef.argname not in _RUN_FIXTURES:
            return (yield)
        was, self._interruptible = self._interruptible, False
        result = yield
        self._interruptible = was
        if was and self._pending:
            self._interruptible = False
            self._started = self._started_before_item
            raise KeyboardInterrupt
        return result

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_teardown(self, item: pytest.Item) -> Any:
        self._in_teardown = True
        return (yield)

    # pytest reads the session's flags between an item's call and its teardown (and tears
    # everything down when one is set), so they are taken off as soon as a phase is reported.
    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_makereport(self, item: pytest.Item, call: pytest.CallInfo[Any]) -> Any:
        report = yield
        self._setup_reported = True
        if self.active:
            self._take_flags(item.session)
            report._testerkit_broke = self._how_it_broke(item, call)  # type: ignore[attr-defined]
        return report

    @staticmethod
    def _how_it_broke(item: pytest.Item, call: pytest.CallInfo[Any]) -> str | None:
        """ "failed" or "errored" for a cleanup step's phase that raised, None otherwise: a
        stop (at a prompt too) and a skip are not breakage."""
        if call.excinfo is None or not any(x.section == "cleanup" for x in levels_of(item)):
            return None
        if issubclass(call.excinfo.type, pytest.skip.Exception | KeyboardInterrupt):
            return None
        if issubclass(call.excinfo.type, PromptCancelledError):
            return None
        is_check = call.when == "call" and issubclass(call.excinfo.type, AssertionError)
        return "failed" if is_check else "errored"

    def _note_broken_cleanup(self, item: pytest.Item, report: pytest.TestReport) -> None:
        """Name the cleanup steps that ended errored or failed (their last attempt) in the run's
        message, after the reason a stop gave: whether cleanup worked is not what the run's
        outcome says."""
        how = getattr(report, "_testerkit_broke", None)
        if how is None or not report.failed:
            return
        path = "/".join(level.name for level in levels_of(item))
        if self._broken.get(path) != "errored":
            self._broken[path] = how
        scope = get_current_run_scope()
        if scope is not None:
            scope.set_cleanup_note(
                "; ".join(f"cleanup step {name!r} {what}" for name, what in self._broken.items())
            )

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

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_logreport(self, report: pytest.TestReport) -> Any:
        result = yield
        if self.active and self._previous is not None:
            self._take_flags(self._previous.session)
            self._note_broken_cleanup(self._previous, report)
        return result
