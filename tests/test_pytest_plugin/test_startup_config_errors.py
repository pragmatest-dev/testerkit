"""A ``ConfigError`` raised while pytest starts prints as a usage error (exit 4).

Without this the error shows as an ``INTERNALERROR`` traceback; pytest prints only
its own ``UsageError`` cleanly. Each case checks the file or field, the ``Fix:``
line, and that no traceback is shown.
"""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_TEST = "def test_ok():\n    pass\n"


def _assert_clean_usage_error(result: pytest.RunResult) -> str:
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    output = result.stdout.str() + result.stderr.str()
    assert "Traceback" not in output
    assert "INTERNALERROR" not in output
    assert "Fix:" in output
    return output


def test_profile_with_addopts_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bad.yaml").write_text(
        textwrap.dedent(
            """
            runner:
              addopts: ["-x"]
            """
        )
    )

    result = pytester.runpytest("--test-profile=bad")

    output = _assert_clean_usage_error(result)
    assert "addopts" in output


def test_duplicate_key_in_project_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\nname: again\n")

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "testerkit.yaml" in output
    assert "duplicate key" in output


def test_broken_profile_file_is_a_usage_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_ok=_TEST)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "broken.yaml").write_text("description: one\ndescription: two\n")

    result = pytester.runpytest()

    output = _assert_clean_usage_error(result)
    assert "broken.yaml" in output
