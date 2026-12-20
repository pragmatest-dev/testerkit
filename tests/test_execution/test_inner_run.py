"""An inner run in this process leaves nothing behind for the tests after it."""

from __future__ import annotations

import os

import pytest

import testerkit.execution._git as git
from testerkit.prompts.core import get_prompt_handler
from tests.test_execution.inner_run import INI, run_pytest

pytest_plugins = ["pytester"]


def test_what_a_project_replaces_is_put_back(pytester: pytest.Pytester) -> None:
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

        def test_the_changes_hold_inside():
            assert git.is_git_clean() and get_prompt_handler() and os.environ["LEFT_BEHIND"]
        """
    )
    run_pytest(pytester).assert_outcomes(passed=1)
    assert git.is_git_clean is is_git_clean
    assert get_prompt_handler() is None
    assert "LEFT_BEHIND" not in os.environ
