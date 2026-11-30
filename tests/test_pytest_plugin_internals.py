"""Pins the pytest internals TesterKit uses (``pytest_plugin/pytest_internals.py``).

If a pytest upgrade changes one of them, these fail and that module is the one place to fix.
"""

from __future__ import annotations

import textwrap

import pytest

from testerkit.pytest_plugin.pytest_internals import (
    blank_name,
    fixture_is_defined,
)

pytest_plugins = ["pytester"]

INI = "[pytest]\nasyncio_default_fixture_loop_scope = function\n"


def test_fixture_is_defined_sees_conftest_and_builtin_fixtures(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(
        """
        import pytest

        @pytest.fixture
        def from_conftest():
            return 1
        """
    )
    item = pytester.getitem("def test_x(from_conftest): pass", "test_x")
    assert fixture_is_defined(item, "from_conftest")
    assert fixture_is_defined(item, "tmp_path")
    assert not fixture_is_defined(item, "no_such_fixture")


def test_load_conftests_imports_the_chain_down_to_a_folder(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        **{
            "deep/conftest": "MARK = 'deep'\n",
            "deep/inner/conftest": "MARK = 'inner'\n",
        }
    )
    pytester.makeconftest(
        textwrap.dedent(
            """
            from pathlib import Path

            from testerkit.pytest_plugin.pytest_internals import load_conftests

            def pytest_sessionstart(session):
                load_conftests(session.config, Path("deep/inner").resolve())
                marks = sorted(
                    p.MARK for p in session.config.pluginmanager.get_plugins()
                    if hasattr(p, "MARK")
                )
                print("LOADED", marks)
            """
        )
    )
    result = pytester.runpytest_subprocess("-s", "--collect-only", "-p", "no:testerkit")
    assert "LOADED ['deep', 'inner']" in "\n".join(result.outlines)


def test_blank_name_keeps_the_node_id(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    item = pytester.getitem("def test_x(): pass", "test_x")
    module = item.parent
    assert isinstance(module, pytest.Module)
    before = module.nodeid
    blank_name(module)
    assert module.name == ""
    assert module.nodeid == before
    assert "test_x" in item.keywords
