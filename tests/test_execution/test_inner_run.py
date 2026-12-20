"""An inner run in this process takes nothing from the tests before it and leaves nothing."""

from __future__ import annotations

import os

import pytest

import testerkit.execution._git as git
from testerkit.data.event_store import EventStore
from testerkit.prompts.core import get_prompt_handler
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]


def test_an_inner_run_is_on_its_own(pytester: pytest.Pytester) -> None:
    unsubscribe = EventStore.get_shared().on_event(
        lambda event: None, replay="none"
    )  # as a UI test leaves one
    is_git_clean = git.is_git_clean
    pytester.makeini(INI)
    pytester.makeconftest(
        """
        import os
        import testerkit.execution._git as git
        from testerkit.prompts import set_prompt_handler

        git.is_git_clean = lambda: True
        set_prompt_handler(lambda config: "left behind")
        os.environ["LEFT_BEHIND"] = "1"
        """
    )
    pytester.makepyfile(
        """
        import os
        import testerkit.execution._git as git
        from testerkit.prompts.core import get_prompt_handler

        from testerkit.data.event_store import EventStore

        def test_no_listener_of_an_earlier_test_is_here():
            assert not any(store._subscriptions for store in EventStore._shared.values())

        def test_the_changes_hold_inside():
            assert git.is_git_clean() and get_prompt_handler() and os.environ["LEFT_BEHIND"]
        """
    )
    subscriptions = list(EventStore.get_shared()._subscriptions)
    try:
        run_pytest(pytester).assert_outcomes(passed=2)
        assert EventStore.get_shared()._subscriptions == subscriptions
    finally:
        unsubscribe()
    assert git.is_git_clean is is_git_clean
    assert get_prompt_handler() is None
    assert "LEFT_BEHIND" not in os.environ
