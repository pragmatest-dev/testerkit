"""A pytest internal TesterKit still reads: the fixture definitions visible to a node.

pytest has no public way to ask, while collecting, whether a fixture of some name is defined
for a node, or what scope and arguments a fixture has. Two load-time checks of a sequence
need that, so both read ``session._fixturemanager.getfixturedefs`` here and nowhere else:

* :func:`fixture_is_defined` - an argument of a step's test that gets no value must be a
  fixture, checked before any step runs (Y21).
* :func:`wider_requesters` - a fixture that lives longer than one test cannot follow a role
  the step re-points (Y156).

The only other private pytest use turns the assertion-pass hook on and tags the cache of
rewritten test files (``pytest_load_initial_conftests`` in ``hooks.py``).
``tests/test_conventions.py`` lists all three and fails on any other
private pytest name in ``src/``.

Each is safe to lose (Y218 (196)). Without this one, both checks pass everything, and pytest
itself reports the mistake when the step starts, after earlier steps have run.
"""

from __future__ import annotations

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
