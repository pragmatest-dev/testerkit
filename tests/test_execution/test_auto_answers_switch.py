"""The auto-answers switch has one reading: ``on`` / ``cancel`` / off (L3c review)."""

from __future__ import annotations

import pytest

from testerkit.prompts.core import (
    TESTERKIT_USE_AUTO_ANSWERS,
    auto_answers_active,
    auto_answers_mode,
)


@pytest.mark.parametrize(
    ("value", "mode"),
    [
        ("confirm", "on"),
        ("CONFIRM", "on"),
        ("cancel", "cancel"),
        ("Cancel", "cancel"),
        ("1", "on"),
        ("true", "on"),
        ("", None),
        ("0", None),
        ("false", None),
        ("False", None),
    ],
)
def test_the_switch_reads_one_way(monkeypatch: pytest.MonkeyPatch, value: str, mode: str) -> None:
    monkeypatch.setenv(TESTERKIT_USE_AUTO_ANSWERS, value)

    assert auto_answers_mode() == mode
    assert auto_answers_active() is (mode is not None)


def test_unset_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TESTERKIT_USE_AUTO_ANSWERS, raising=False)

    assert auto_answers_mode() is None


def test_the_old_option_gives_the_new_one(pytester: pytest.Pytester) -> None:
    result = pytester.runpytest("--auto-confirm")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*--auto-confirm is now --use-auto-answers*"])
