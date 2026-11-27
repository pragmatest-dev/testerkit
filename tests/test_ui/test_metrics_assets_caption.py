"""The Assets tab says its Since and Until are UTC dates (docs/48, 2026-11-21).

Every other tab reads them as station days; Assets reads UTC event timestamps. The sentence
sits in the card caption (populated) and the empty-state text.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from testerkit.ui.pages import metrics_page

_SENTENCE = "On this tab Since and Until are UTC dates."


@pytest.fixture
def labels(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    seen: list[str] = []
    fake_ui = MagicMock()
    fake_ui.label.side_effect = lambda text="", *a, **k: seen.append(text) or MagicMock()
    monkeypatch.setattr(metrics_page, "ui", fake_ui)
    monkeypatch.setattr(metrics_page, "data_table", lambda **kwargs: None)
    return seen


def test_populated_caption_names_the_utc_dates(labels: list[str]) -> None:
    pairs: list[dict[str, Any]] = [
        {"role": "dmm", "resource_name": "TCPIP::1", "sessions": 1, "connected_s": 10.0}
    ]
    metrics_page._render_assets_body(MagicMock(), pairs)
    assert any(_SENTENCE in text for text in labels)


def test_empty_state_names_the_utc_dates(monkeypatch: pytest.MonkeyPatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        metrics_page,
        "render_empty_card",
        lambda container, title, message: messages.append(message),
    )
    metrics_page._render_assets_body(MagicMock(), [])
    assert len(messages) == 1 and _SENTENCE in messages[0]
