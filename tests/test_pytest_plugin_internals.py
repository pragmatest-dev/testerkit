"""Pins the pytest internals TesterKit uses (``pytest_plugin/pytest_internals.py``).

If a pytest upgrade changes one of them, these fail and that module is the one place to fix.
"""

from __future__ import annotations

import sys
import textwrap

import pytest

from testerkit.pytest_plugin.pytest_internals import (
    blank_name,
    fixture_is_defined,
    fixture_requesters,
    fixture_wanted,
    needs_teardown_for,
    skip_marks_apply,
    teardown_to,
)

pytest_plugins = ["pytester"]

# ``-p no:testerkit``: these in-process sessions only inspect fixtures; the TesterKit plugin
# would open its stores and sockets and leave them for the garbage collector.
INI = "[pytest]\naddopts = -p no:testerkit\nasyncio_default_fixture_loop_scope = function\n"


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


FIXTURES = """
import pytest

@pytest.fixture(scope="session")
def who():
    return "session"

@pytest.fixture
def helper(who):
    return who

@pytest.fixture(scope="session")
def rig(who):
    return who
"""


def test_fixture_wanted_follows_the_closure(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(FIXTURES)
    item = pytester.getitem("def test_x(helper): pass", "test_x")
    assert fixture_wanted(item, "who")
    assert fixture_wanted(item, "helper")
    assert not fixture_wanted(item, "rig")


def test_skip_marks_apply_reads_skip_and_skipif(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    items = pytester.getitems(
        textwrap.dedent(
            """
            import pytest

            @pytest.mark.skip
            def test_skip(): pass

            @pytest.mark.skipif(True, reason="now")
            def test_skipif_true(): pass

            @pytest.mark.skipif("1 == 2", reason="never")
            def test_skipif_false(): pass

            @pytest.mark.skipif("nope(", reason="broken")
            def test_skipif_broken(): pass

            def test_plain(): pass
            """
        )
    )
    assert {item.name: skip_marks_apply(item) for item in items} == {
        "test_skip": True,
        "test_skipif_true": True,
        "test_skipif_false": False,
        "test_skipif_broken": False,
        "test_plain": False,
    }


def test_fixture_requesters_lists_the_wider_scoped_fixtures(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(FIXTURES)
    item = pytester.getitem("def test_x(helper, rig): pass", "test_x")
    assert fixture_requesters(item, "who") == ["rig"]


def test_override_fixture_changes_one_item_only(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(
        FIXTURES
        + textwrap.dedent(
            """
            from testerkit.pytest_plugin.pytest_internals import override_fixture

            def pytest_collection_modifyitems(items):
                for item in items:
                    if item.name == "test_over":
                        override_fixture(item, "who", lambda: "item")
            """
        )
    )
    pytester.makepyfile(
        """
        def test_over(who, helper):
            assert who == "item"
            assert helper == "item"

        def test_other(who, helper):
            assert who == "session"
            assert helper == "session"
        """
    )
    pytester.runpytest("-p", "no:testerkit").assert_outcomes(passed=2)


def test_session_opens_before_identity_is_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """The session is open before the first identity prompt can be dispatched."""
    from types import SimpleNamespace

    from testerkit.pytest_plugin import hooks

    calls: list[str] = []
    config = SimpleNamespace(getoption=lambda name, default=None: False)
    session = SimpleNamespace(config=config)
    monkeypatch.setattr(hooks, "_install_termination_handler", lambda: None)
    monkeypatch.setattr(hooks, "clear_answers", lambda: None)
    monkeypatch.setattr(hooks, "_resolve_and_install_site", lambda c: None)
    monkeypatch.setattr(hooks, "_check_station_wiring", lambda c: None)
    monkeypatch.setattr(hooks, "_open_session_for_pytest", lambda s: calls.append("open"))
    monkeypatch.setattr(hooks, "_resolve_identity", lambda c: calls.append("identity"))
    hooks.pytest_sessionstart(session)
    assert calls == ["open", "identity"]


def test_merge_suspended_finalizers_adds_what_the_attempt_registered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import ModuleType, SimpleNamespace

    from testerkit.pytest_plugin.pytest_internals import merge_suspended_finalizers

    def own() -> None: ...
    def fixture() -> None: ...

    old = [own]
    new = [own, fixture]
    plugin = ModuleType("pytest_rerunfailures")
    plugin.suspended_finalizers = {"node": (old, None)}  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pytest_rerunfailures", plugin)
    session = SimpleNamespace(_setupstate=SimpleNamespace(stack={"node": (new, None)}))
    merge_suspended_finalizers(session)  # type: ignore[arg-type]
    assert old == [own, fixture]


def test_teardown_to_tears_down_what_the_next_item_is_not_under(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    first, second = pytester.getitems(
        "def test_a(): pass\ndef test_b(): pass\n",
    )
    session = first.session
    session._setupstate.setup(first)  # type: ignore[attr-defined]
    assert needs_teardown_for(session, second)  # the first test's own node is not under the second
    assert needs_teardown_for(session, None)
    teardown_to(session, second)
    assert list(session._setupstate.stack) == second.listchain()[: len(first.listchain()) - 1]  # type: ignore[attr-defined]
    assert not needs_teardown_for(session, second)
    teardown_to(session, None)
    assert not session._setupstate.stack  # type: ignore[attr-defined]
    assert not needs_teardown_for(session, None)


def test_is_strict_xpass_reads_a_strict_xfail_that_passed(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(
        textwrap.dedent(
            """
            import pytest
            from testerkit.pytest_plugin.pytest_internals import is_strict_xpass

            @pytest.hookimpl(wrapper=True)
            def pytest_runtest_call(item):
                result = yield
                with open("seen.txt", "a") as out:
                    out.write(f"{item.name}={is_strict_xpass(item)}\\n")
                return result
            """
        )
    )
    pytester.makepyfile(
        textwrap.dedent(
            """
            import pytest

            @pytest.mark.xfail(strict=True)
            def test_strict(): pass

            @pytest.mark.xfail(strict=False)
            def test_loose(): pass

            def test_plain(): pass
            """
        )
    )
    pytester.runpytest_subprocess("-p", "no:testerkit")
    seen = sorted((pytester.path / "seen.txt").read_text().split())
    assert seen == ["test_loose=False", "test_plain=False", "test_strict=True"]
