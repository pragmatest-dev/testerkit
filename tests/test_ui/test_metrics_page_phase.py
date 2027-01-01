"""The metrics page's phase handling (D28 P2).

The page used to force ``production`` as the initial Phase (and ``["all"]`` for an empty Phase
filter). Now it starts with no phase picked and passes ``None`` to the queries, so the
development rule decides, and a "development hidden" chip reports when the rule hid development.
The chip's data is scoped by a unique ``uut_part_number`` on the canonical singleton runs daemon.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from testerkit.data.data_dir import resolve_data_dir
from testerkit.ui.pages.metrics_page import (
    _DEVELOPMENT_HIDDEN_LABEL,
    _DEVELOPMENT_ONLY_NOTE,
    _development_banner_visibility,
    _fetch_development_view,
    _include_development,
    _initial_filter_state,
    _phase_options,
    _phase_query_arg,
)
from tests.test_measurements_query.test_development_rule import _ingest

_NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)


def test_page_opens_with_no_phase_picked() -> None:
    """The initial Phase is empty: the forced ``production`` default is gone."""
    phases, since = _initial_filter_state([], "", now=_NOW)
    assert phases == []
    assert since == "2026-10-20"  # the 30-day window default stays


def test_page_keeps_phases_and_since_from_the_url() -> None:
    """A phase the address names is offered and kept, though no saved run has it."""
    phases, since = _initial_filter_state(["validation", "bogus"], "2026-01-02", now=_NOW)
    assert phases == ["validation", "bogus"]
    assert since == "2026-01-02"
    assert "bogus" in _phase_options(["production"], ["validation", "bogus"])


def test_no_phase_picked_reaches_the_query_as_none() -> None:
    assert _phase_query_arg([]) is None
    assert _phase_query_arg(["development"]) == ["development"]


def _view(part: str, phase: list[str] | None) -> str:
    return _fetch_development_view(str(resolve_data_dir()), phase, [part], None, None, None)


def test_chip_reports_whether_the_rule_hid_development() -> None:
    mixed = _ingest(f"TEST-PAGE-MIX-{uuid4().hex[:8]}", ["production", "production", "development"])
    dev_only = _ingest(f"TEST-PAGE-DEV-{uuid4().hex[:8]}", ["development", "development"])

    assert _DEVELOPMENT_HIDDEN_LABEL == "development hidden"
    assert _view(mixed, None) == "hidden"  # production exists in view: development hidden
    assert _view(dev_only, None) == "only"  # only development in view: shown, with a note
    assert _view(mixed, ["development"]) == "none"  # a picked phase: the rule is not in play
    assert _view(mixed, ["all"]) == "none"
    assert _view(f"TEST-PAGE-NONE-{uuid4().hex[:8]}", None) == "none"  # an empty view: no note


def test_clicking_the_chip_includes_development_and_lands_in_the_url() -> None:
    """The click sets Phase to the "all" value; the page reopens on it from ``phase=all``, and
    the queries then see no phase filter, so the chip goes away."""
    mixed = _ingest(f"TEST-PAGE-CLICK-{uuid4().hex[:8]}", ["production", "development"])
    picked = _include_development()
    assert picked == ["all"]
    phases, _ = _initial_filter_state(picked, "2026-01-01", now=_NOW)
    assert phases == ["all"]  # a kept URL value, not dropped as unknown
    assert _phase_query_arg(picked) == ["all"]
    assert _view(mixed, picked) == "none"  # nothing hidden any more: no chip


def test_note_shows_only_when_development_is_all_there_is() -> None:
    assert (
        _DEVELOPMENT_ONLY_NOTE == "Showing development runs. None are production or validation yet."
    )
    assert _development_banner_visibility("hidden", "Yield") == (True, False)
    assert _development_banner_visibility("only", "Yield") == (False, True)
    assert _development_banner_visibility("none", "Yield") == (False, False)


def test_the_assets_tab_shows_neither_chip_nor_note() -> None:
    """Assets ignores the Phase filter, so the rule's state is not shown there."""
    for view in ("hidden", "only", "none"):
        assert _development_banner_visibility(view, "Assets") == (False, False)  # type: ignore[arg-type]


def test_the_phase_choices_are_development_and_the_phases_in_the_data() -> None:
    options = _phase_options(["burn-in", "development"])
    assert options == ["all", "development", "burn-in"]
    phases, _ = _initial_filter_state(["burn-in"], "2026-01-01", now=_NOW)
    assert phases == ["burn-in"]  # a project's own phase in the URL is kept
