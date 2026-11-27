"""The capability detail view formats ranges from ``low`` / ``high``."""

from __future__ import annotations

from testerkit.ui.shared.components import _format_range


def test_a_two_sided_range_shows_both_edges() -> None:
    assert _format_range({"low": 0.0, "high": 10.0, "unit": "V"}) == "0.0–10.0 V"


def test_a_one_sided_range_shows_its_edge() -> None:
    assert _format_range({"low": 5}, "A") == "≥ 5 A"
    assert _format_range({"high": 5}, "A") == "≤ 5 A"


def test_an_empty_range_is_blank() -> None:
    assert _format_range({}) == ""
