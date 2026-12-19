"""The pytest internals the sequence collector leans on, in one place.

pytest has no public API for five things a sequence file needs, so each use is one
small function here, and ``tests/test_pytest_plugin_internals.py`` pins every one of them
against the installed pytest. Nothing else in TesterKit reaches into pytest's private
attributes; when a pytest upgrade changes one of these, that test fails and this is the
only file to fix.

* :func:`fixture_is_defined` — is there a fixture of this name for a node? pytest decides
  that at setup; a sequence step needs to know at collection (Y21).
* :func:`fixture_wanted`, :func:`fixture_requesters`, :func:`override_fixture` — which
  fixtures a step item sets up, and a per-item replacement for one of them (a step's
  re-pointed role, Y156).
* :func:`long_lived_fixtures_taking` — which of the user's fixtures that live longer than one
  test take a given fixture (a role), directly or through other fixtures.
* :func:`skip_marks_apply` — will pytest skip this item for its ``skip`` / ``skipif`` marks?
  pytest decides that in its own setup hook, after the test's reservation has to be decided.
* :func:`merge_suspended_finalizers` — keep a rerun's fixture teardowns when pytest-rerunfailures
  sets the failed attempt's aside.
* :func:`load_conftests` — import every ``conftest.py`` from the project down to a folder,
  so a step's test file sees the same fixtures it sees when pytest runs it directly.
* :func:`blank_name` — give a directory, module or class node an empty name, so ``-k``
  matches a step by its own name only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Collection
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


def _is_testerkits(definition: FixtureDef[Any]) -> bool:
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
    info = item._fixtureinfo  # type: ignore[attr-defined]
    table = info.name2fixturedefs

    def active(name: str) -> FixtureDef[Any] | None:
        definitions = table.get(name)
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
    for name in info.names_closure:
        definition = active(name)
        if definition is None or _is_testerkits(definition) or definition.scope not in scopes:
            continue
        found = takes(name, set())
        if found:
            result.append((name, definition.scope, frozenset(found)))
    return result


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
