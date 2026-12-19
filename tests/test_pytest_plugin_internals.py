"""Pins the one pytest internal TesterKit reads (``pytest_plugin/pytest_internals.py``).

If a pytest upgrade changes it, these fail and that module is the one place to fix.
"""

from __future__ import annotations

import pytest

from testerkit.pytest_plugin.pytest_internals import fixture_is_defined, wider_requesters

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
