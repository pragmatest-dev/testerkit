"""A pytest internal TesterKit still reads: the fixture definitions visible to a node.

pytest has no public way to ask, while collecting, whether a fixture of some name is defined
for a node, or what scope and arguments a fixture has. Two load-time checks of a sequence
need that, so both read ``session._fixturemanager.getfixturedefs`` here and nowhere else:

* :func:`fixture_is_defined` - an argument of a step's test that gets no value must be a
  fixture, checked before any step runs (Y21).
* :func:`wider_requesters` - a fixture that lives longer than one test cannot follow a role
  the step re-points (Y156).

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
