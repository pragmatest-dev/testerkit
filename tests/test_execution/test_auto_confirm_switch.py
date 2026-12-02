"""The auto-confirm switch has one reading: ``confirm`` / ``cancel`` / off (L3c review)."""

from __future__ import annotations

import pytest

from testerkit.prompts.core import TESTERKIT_AUTO_CONFIRM, auto_confirm_active, auto_confirm_mode


@pytest.mark.parametrize(
    ("value", "mode"),
    [
        ("confirm", "confirm"),
        ("CONFIRM", "confirm"),
        ("cancel", "cancel"),
        ("Cancel", "cancel"),
        ("1", "confirm"),
        ("true", "confirm"),
        ("", None),
        ("0", None),
        ("false", None),
        ("False", None),
    ],
)
def test_the_switch_reads_one_way(monkeypatch: pytest.MonkeyPatch, value: str, mode: str) -> None:
    monkeypatch.setenv(TESTERKIT_AUTO_CONFIRM, value)

    assert auto_confirm_mode() == mode
    assert auto_confirm_active() is (mode is not None)


def test_unset_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TESTERKIT_AUTO_CONFIRM, raising=False)

    assert auto_confirm_mode() is None
