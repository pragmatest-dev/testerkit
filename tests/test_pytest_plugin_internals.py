"""Pins the pytest internals TesterKit uses, and what happens when a release drops one."""

from __future__ import annotations

import sys
import textwrap
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from testerkit.pytest_plugin.hooks import pytest_load_initial_conftests
from testerkit.pytest_plugin.pytest_internals import (
    fixture_is_defined,
    long_lived_fixtures_taking,
    merge_suspended_finalizers,
    skip_marks_apply,
    wider_requesters,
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


def test_wider_requesters_lists_the_fixtures_that_outlive_a_test(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(FIXTURES)
    item = pytester.getitem("def test_x(helper, rig): pass", "test_x")
    assert isinstance(item, pytest.Function)
    assert wider_requesters(item, "who") == ["rig"]


def test_long_lived_fixtures_taking_follows_other_fixtures(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makeconftest(
        """
import pytest

@pytest.fixture(scope="session")
def role():
    return 1

@pytest.fixture(scope="module")
def middle(role):
    return role

@pytest.fixture(scope="class")
def top(middle):
    return middle

@pytest.fixture
def per_test(role):
    return role
"""
    )
    item = pytester.getitem("def test_x(top, per_test): pass", "test_x")
    found = long_lived_fixtures_taking(item, {"role"}, ("class", "module", "session"))
    assert sorted(found) == [
        ("middle", "module", frozenset({"role"})),
        ("top", "class", frozenset({"role"})),
    ]


def test_merge_suspended_finalizers_adds_what_the_attempt_registered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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


def test_without_the_fixture_lookup_the_early_checks_pass_everything() -> None:
    """pytest then reports a missing fixture itself, when the step starts."""
    node: Any = SimpleNamespace(session=SimpleNamespace(), fixturenames=["helper", "rig"])
    assert fixture_is_defined(node, "no_such_fixture")
    assert wider_requesters(node, "who") == []


def test_without_the_settings_cache_a_project_that_sets_the_option_runs() -> None:
    pytest_load_initial_conftests(SimpleNamespace(getini=lambda name: True), None, [])


def test_without_the_settings_cache_the_run_stops_and_names_the_line_to_add() -> None:
    """Never a run whose passing asserts are recorded as ``done``."""
    with pytest.raises(pytest.UsageError, match="enable_assertion_pass_hook = true"):
        pytest_load_initial_conftests(SimpleNamespace(getini=lambda name: False), None, [])


def test_session_opens_before_identity_is_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    """The session is open before the first identity prompt can be dispatched."""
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


def test_skip_marks_apply_reads_skip_and_a_true_skipif(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    items = pytester.getitems(
        textwrap.dedent(
            """
            import pytest

            @pytest.mark.skip
            def test_skip(): pass

            @pytest.mark.skipif(True, reason="now")
            def test_skipif_true(): pass

            @pytest.mark.skipif(False, reason="never")
            def test_skipif_false(): pass

            @pytest.mark.skipif("1 == 2", reason="a string is left to pytest")
            def test_skipif_string(): pass

            def test_plain(): pass
            """
        )
    )
    assert {item.name: skip_marks_apply(item) for item in items} == {
        "test_skip": True,
        "test_skipif_true": True,
        "test_skipif_false": False,
        "test_skipif_string": False,
        "test_plain": False,
    }
