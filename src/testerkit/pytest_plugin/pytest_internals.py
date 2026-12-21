"""A pytest internal TesterKit still reads: the fixture definitions visible to a node.

pytest has no public way to ask, while collecting, whether a fixture of some name is defined
for a node, or what scope and arguments a fixture has. Two load-time checks of a sequence
need that, and so does a class's reservation, so all read
``session._fixturemanager.getfixturedefs`` here and nowhere else:

* :func:`fixture_is_defined` - an argument of a step's test that gets no value must be a
  fixture, checked before any step runs (Y21).
* :func:`wider_requesters` - a fixture that lives longer than one test cannot follow a role
  the step re-points (Y156).
* :func:`long_lived_fixtures_taking` - which of the user's fixtures that live longer than one
  test take a given fixture (a role), directly or through other fixtures.

:func:`skip_marks_apply` reads public marks only: will the test's ``skip`` / ``skipif`` marks
skip it, so a step's reservation leaves out what is skipped.

One more reads a private pytest name, for the reservation a test takes before its fixtures
set up:

* :func:`merge_suspended_finalizers` - keep a rerun's fixture teardowns when
  pytest-rerunfailures sets the failed attempt's aside (``session._setupstate``).

The only other private pytest use turns the assertion-pass hook on and tags the cache of
rewritten test files (``pytest_load_initial_conftests`` in ``hooks.py``).
``tests/test_conventions.py`` lists them all and fails on any other
private pytest name in ``src/``.

Each is safe to lose (Y218 (196), (200)). Without the fixture lookup, both checks pass
everything, and pytest itself reports the mistake when the step starts, after earlier steps
have run. Without ``_setupstate``, a rerun after a failed reservation may leave a class, module
or session fixture its attempt set up without a teardown.
"""

from __future__ import annotations

import sys
from collections.abc import Collection
from typing import Any

import pytest


def _definitions(node: pytest.Collector | pytest.Item, name: str) -> tuple[Any, ...] | None:
    """The definitions of fixture *name* visible to *node* (conftest, module, class, plugin).

    ``None`` when this pytest cannot be asked.
    """
    try:
        manager = node.session._fixturemanager  # type: ignore[attr-defined]
        return tuple(manager.getfixturedefs(name, node) or ())
    except (AttributeError, TypeError):
        return None


def fixture_is_defined(node: pytest.Collector | pytest.Item, name: str) -> bool:
    """True when a fixture called *name* is visible to *node*, or when pytest cannot be asked."""
    definitions = _definitions(node, name)
    return definitions is None or bool(definitions)


def wider_requesters(item: pytest.Function, name: str) -> list[str]:
    """The fixtures *item* sets up that request *name* and live longer than one test."""
    return [
        other
        for other in item.fixturenames
        if other != name
        and any(
            name in definition.argnames and definition.scope != "function"
            for definition in _definitions(item, other) or ()
        )
    ]


def _is_testerkits(definition: Any) -> bool:
    """True for a fixture TesterKit's own plugin defines (the role fixtures, ``pins``, the run)."""
    return str(getattr(definition.func, "__module__", "")).startswith("testerkit.")


def long_lived_fixtures_taking(
    item: pytest.Item, wanted: Collection[str], scopes: Collection[str]
) -> list[tuple[str, str, frozenset[str]]]:
    """The user's fixtures of *item* in one of *scopes* that take any of *wanted*.

    Returns ``(fixture name, scope, the wanted names it takes)``. A fixture takes a name when it
    requests it, or requests another fixture (of any scope) that takes it. TesterKit's own
    fixtures never count by themselves: only a user's fixture that takes one of *wanted*.
    """

    def active(name: str) -> Any:
        definitions = _definitions(item, name)
        return definitions[-1] if definitions else None

    def takes(name: str, seen: set[str]) -> set[str]:
        definition = active(name)
        if definition is None or name in seen or _is_testerkits(definition):
            return set()
        seen.add(name)
        found: set[str] = set()
        for arg in definition.argnames:
            if arg in wanted:
                found.add(arg)
            else:
                found |= takes(arg, seen)
        return found

    result: list[tuple[str, str, frozenset[str]]] = []
    if not isinstance(item, pytest.Function):
        return result
    for name in item.fixturenames:
        definition = active(name)
        if definition is None or _is_testerkits(definition) or definition.scope not in scopes:
            continue
        found = takes(name, set())
        if found:
            result.append((name, definition.scope, frozenset(found)))
    return result


def skip_marks_apply(item: pytest.Item) -> bool:
    """True when *item* carries a ``skip`` mark, or a ``skipif`` mark whose condition is ``True``.

    A condition given as a string is not evaluated here, so such a test counts as not skipped:
    it reserves what it takes, and pytest skips it at setup.
    """
    if item.get_closest_marker("skip") is not None:
        return True
    for mark in item.iter_markers("skipif"):
        conditions = mark.args or (mark.kwargs.get("condition"),)
        if any(isinstance(condition, bool) and condition for condition in conditions):
            return True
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
    stack = getattr(getattr(session, "_setupstate", None), "stack", None)
    if not isinstance(stack, dict):
        return
    for key, (old, _) in held.items():
        current = stack.get(key)
        if current is not None and current[0] is not old:
            old.extend(finalizer for finalizer in current[0] if finalizer not in old)
