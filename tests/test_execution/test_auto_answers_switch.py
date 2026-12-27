"""The auto-answers switch has one reading: ``on`` / ``stop`` / off (L3c review)."""

from __future__ import annotations

import pytest

from testerkit.config_errors import ConfigError
from testerkit.prompts.core import (
    TESTERKIT_USE_AUTO_ANSWERS,
    auto_answers_active,
    auto_answers_mode,
)


@pytest.mark.parametrize(
    ("value", "mode"),
    [
        ("1", "on"),
        ("true", "on"),
        ("YES", "on"),
        ("On", "on"),
        ("stop", "stop"),
        ("Stop", "stop"),
        ("", None),
        ("0", None),
        ("False", None),
        ("no", None),
        ("OFF", None),
    ],
)
def test_the_switch_reads_one_way(monkeypatch: pytest.MonkeyPatch, value: str, mode: str) -> None:
    monkeypatch.setenv(TESTERKIT_USE_AUTO_ANSWERS, value)

    assert auto_answers_mode() == mode
    assert auto_answers_active() is (mode is not None)


def test_unset_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TESTERKIT_USE_AUTO_ANSWERS, raising=False)

    assert auto_answers_mode() is None


@pytest.mark.parametrize(
    ("value", "says"), [("cancel", "is now 'stop'"), ("confirm", "is not one of its values")]
)
def test_another_word_is_an_error(monkeypatch: pytest.MonkeyPatch, value: str, says: str) -> None:
    monkeypatch.setenv(TESTERKIT_USE_AUTO_ANSWERS, value)

    with pytest.raises(ConfigError, match=says):
        auto_answers_mode()


@pytest.mark.parametrize("options", [[], ["--use-auto-answers"]])
def test_another_word_ends_the_launch(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, options: list[str]
) -> None:
    monkeypatch.setenv(TESTERKIT_USE_AUTO_ANSWERS, "cancel")

    result = pytester.runpytest(*options)

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*is now 'stop'*"])


def test_only_spaces_is_not_set_so_the_profile_counts(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(TESTERKIT_USE_AUTO_ANSWERS, "  ")
    pytester.makefile(".yaml", testerkit="name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "bench.yaml").write_text("use_auto_answers: true\n")
    pytester.makepyfile(
        "from testerkit.prompts.core import auto_answers_active\n\n"
        "def test_on():\n    assert auto_answers_active()\n"
    )

    result = pytester.runpytest("--test-profile=bench")

    result.assert_outcomes(passed=1)


def test_the_old_option_gives_the_new_one(pytester: pytest.Pytester) -> None:
    result = pytester.runpytest("--auto-confirm")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*--auto-confirm is now --use-auto-answers*"])
