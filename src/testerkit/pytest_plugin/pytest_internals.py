"""The pytest internals the sequence collector leans on, in one place.

pytest has no public API for three things a sequence file needs, so each use is one
small function here, and ``tests/test_pytest_plugin_internals.py`` pins every one of them
against the installed pytest. Nothing else in TesterKit reaches into pytest's private
attributes; when a pytest upgrade changes one of these, that test fails and this is the
only file to fix.

* :func:`fixture_is_defined` — is there a fixture of this name for a node? pytest decides
  that at setup; a sequence step needs to know at collection (Y21).
* :func:`load_conftests` — import every ``conftest.py`` from the project down to a folder,
  so a step's test file sees the same fixtures it sees when pytest runs it directly.
* :func:`blank_name` — give a directory, module or class node an empty name, so ``-k``
  matches a step by its own name only.
"""

from __future__ import annotations

from pathlib import Path

import pytest


def fixture_is_defined(node: pytest.Collector | pytest.Item, name: str) -> bool:
    """True when a fixture called *name* is visible to *node* (conftest, module, plugin)."""
    manager = node.session._fixturemanager  # type: ignore[attr-defined]
    return bool(manager.getfixturedefs(name, node))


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
