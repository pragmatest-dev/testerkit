"""The pytest internals the sequence collector leans on, in one place.

pytest has no public API for a handful of things a sequence file needs, so each use is one
small function here, and ``tests/test_pytest_plugin_internals.py`` pins every one of them
against the installed pytest. Nothing else in TesterKit reaches into pytest's private
attributes; when a pytest upgrade changes one of these, that test fails and this is the
only file to fix.

* :func:`fixture_is_defined` — is there a fixture of this name for a node? pytest decides
  that at setup; a sequence step needs to know at collection (Y21).
* :func:`fixture_wanted`, :func:`fixture_requesters`, :func:`override_fixture` — which
  fixtures a step item sets up, and a per-item replacement for one of them (a step's
  re-pointed role, Y156).
* :func:`skip_marks_apply` — will pytest skip this item for its ``skip`` / ``skipif`` marks?
  pytest decides that in its own setup hook, after the test's reservation has to be decided.
* :func:`make_output_tolerant` — keep going when the pipe that reads pytest's output closes
* :func:`restore_suspended_finalizers` — put back a rerun's set-aside teardowns when a stop
  ends the run in the wait before it
* :func:`merge_suspended_finalizers` — keep a rerun's fixture teardowns when pytest-rerunfailures
  sets the failed attempt's aside.
* :func:`needs_teardown_for`, :func:`teardown_to` — finish the teardown of an item pytest
  did not tear down for the item that runs next (it was told another item came next, and that
  one was passed over).
* :func:`take_stop_request`, :func:`is_set_up`, :func:`forget_failed_attempt` — hold a stop
  back until the cleanup steps have run: take pytest's stop flag off the session, ask whether an
  item is set up, and clear what pytest-rerunfailures remembers of an interrupted attempt.
* :func:`load_conftests` — import every ``conftest.py`` from the project down to a folder,
  so a step's test file sees the same fixtures it sees when pytest runs it directly.
* :func:`blank_name` — give a directory, module or class node an empty name, so ``-k``
  matches a step by its own name only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from _pytest.fixtures import FixtureDef
from _pytest.skipping import evaluate_skip_marks


def fixture_is_defined(node: pytest.Collector | pytest.Item, name: str) -> bool:
    """True when a fixture called *name* is visible to *node* (conftest, module, plugin)."""
    manager = node.session._fixturemanager  # type: ignore[attr-defined]
    return bool(manager.getfixturedefs(name, node))


def fixture_wanted(item: pytest.Item, name: str) -> bool:
    """True when *item* sets up fixture *name*, itself or through another fixture."""
    return name in item._fixtureinfo.names_closure  # type: ignore[attr-defined]


def fixture_requesters(item: pytest.Item, name: str) -> list[str]:
    """The fixtures *item* sets up that request *name* and live longer than one test."""
    info = item._fixtureinfo  # type: ignore[attr-defined]
    return [
        other
        for other in info.names_closure
        if other != name
        and any(
            name in definition.argnames and definition.scope != "function"
            for definition in info.name2fixturedefs.get(other, ())
        )
    ]


def override_fixture(item: pytest.Item, name: str, func: Callable[..., Any]) -> None:
    """Replace fixture *name* for *item* alone with a function-scoped fixture made by *func*.

    Every fixture and test argument that requests *name* while this item runs gets the value.
    """
    definition = FixtureDef(
        config=item.config,
        baseid=None,
        argname=name,
        func=func,
        scope="function",
        params=None,
        _ispytest=True,
    )
    # The item's request copied the table when the item was built, so both are updated.
    item._fixtureinfo.name2fixturedefs[name] = (definition,)  # type: ignore[attr-defined]
    item._request._arg2fixturedefs[name] = (definition,)  # type: ignore[attr-defined]


def skip_marks_apply(item: pytest.Item) -> bool:
    """True when *item*'s ``skip`` or ``skipif`` marks skip it.

    A condition that cannot be evaluated is not a skip here: pytest reports it when the test
    sets up.
    """
    try:
        return evaluate_skip_marks(item) is not None
    except (pytest.fail.Exception, TypeError):  # a bad mark is pytest's to report at setup
        return False


def merge_suspended_finalizers(session: pytest.Session) -> None:
    """Keep the teardown of a fixture a rerun set up, when pytest-rerunfailures has set aside the
    teardown of the failed attempt.

    The plugin sets a scope's teardown aside for the rerun and puts the *old* one back at the
    end, over the one the rerun filled: a class, module or session fixture first set up by the
    rerun (which a setup that failed early leaves for it) would never be torn down. This adds
    what the current attempt registered to what was set aside. Call it before the attempt's
    teardown. Does nothing when the plugin is not loaded or nothing is set aside.
    """
    plugin = sys.modules.get("pytest_rerunfailures")
    held = getattr(plugin, "suspended_finalizers", None)
    if not isinstance(held, dict) or not held:
        return
    stack = session._setupstate.stack  # type: ignore[attr-defined]
    for key, (old, _) in held.items():
        current = stack.get(key)
        if current is not None and current[0] is not old:
            old.extend(finalizer for finalizer in current[0] if finalizer not in old)


class _QuietOnBrokenPipe:
    """A terminal's output file that stops writing when the reader has gone."""

    def __init__(self, file: Any) -> None:
        self._file = file
        self._gone = False

    def write(self, text: str) -> int:
        if self._gone:
            return len(text)
        try:
            return self._file.write(text)
        except BrokenPipeError:
            self._gone = True
            return len(text)

    def flush(self) -> None:
        if not self._gone:
            try:
                self._file.flush()
            except BrokenPipeError:
                self._gone = True

    def __getattr__(self, name: str) -> Any:
        return getattr(self._file, name)


def make_output_tolerant(config: pytest.Config) -> None:
    """Let the run go on when what reads its output (``| tee``) has gone: pytest's terminal
    writer would raise ``BrokenPipeError`` at its next line and end the loop."""
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    writer: Any = getattr(reporter, "_tw", None)
    file = getattr(writer, "_file", None)
    if file is not None and not isinstance(file, _QuietOnBrokenPipe):
        writer._file = _QuietOnBrokenPipe(file)


def restore_suspended_finalizers(item: pytest.Item) -> bool:
    """Put back the teardowns pytest-rerunfailures set aside for *item*'s rerun, when the rerun
    will not happen (a stop). True when there were some. It leaves what the rerun's own attempt
    set up in place, so one teardown covers both."""
    plugin = sys.modules.get("pytest_rerunfailures")
    held = getattr(plugin, "suspended_finalizers", None)
    if not getattr(item, "_finalizers_suspended", False) or not isinstance(held, dict) or not held:
        return False
    merge_suspended_finalizers(item.session)
    item._finalizers_suspended = False  # type: ignore[attr-defined]
    item.session._setupstate.stack.update(held)  # type: ignore[attr-defined]
    held.clear()
    return True


def needs_teardown_for(session: pytest.Session, item: pytest.Item | None) -> bool:
    """True when something is set up that *item* (None: the end of the run) is not under."""
    stack = list(session._setupstate.stack)  # type: ignore[attr-defined]
    return stack != (item.listchain() if item is not None else [])[: len(stack)]


def teardown_to(session: pytest.Session, item: pytest.Item | None) -> None:
    """Tear down everything that is set up and that *item* (None: the end of the run) is not
    under."""
    session._setupstate.teardown_exact(item)  # type: ignore[attr-defined]


def take_stop_request(session: pytest.Session) -> tuple[str, str] | None:
    """Take pytest's "stop after this item" flag off the session: ("fail" | "stop", reason).

    The public setters refuse to unset a flag, and pytest tears down every fixture as soon as
    one is set.
    """
    found: tuple[str, str] | None = None
    if session.shouldstop:
        found = ("stop", str(session.shouldstop))
        session._shouldstop = False  # type: ignore[attr-defined]
    if session.shouldfail:
        found = ("fail", str(session.shouldfail))
        session._shouldfail = False  # type: ignore[attr-defined]
    return found


def is_set_up(item: pytest.Item) -> bool:
    """True when pytest began to set up *item* and has not torn it down."""
    return item in item.session._setupstate.stack  # type: ignore[attr-defined]


def forget_failed_attempt(item: pytest.Item) -> None:
    """An interrupted attempt is the last one: pytest-rerunfailures must not set the session's
    teardown aside for another because an earlier attempt failed."""
    if hasattr(item, "_test_failed_statuses"):
        item._test_failed_statuses = {}  # type: ignore[attr-defined]


def load_conftests(config: pytest.Config, directory: Path) -> None:
    """Import every ``conftest.py`` from the project down to *directory*, once each."""
    config.pluginmanager._loadconftestmodules(  # type: ignore[attr-defined]
        directory,
        config.getoption("importmode"),
        config.rootpath,
        consider_namespace_packages=config.getini("consider_namespace_packages"),
    )


def blank_name(node: pytest.Collector) -> None:
    """Set *node*'s name to ``""``; its node id (built from its path) does not change."""
    node.name = ""
