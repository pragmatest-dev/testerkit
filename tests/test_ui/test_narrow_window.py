"""A narrow window folds the sidebar behind a button and shortens the run page's tables."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from math import inf, nan
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit import ui as testerkit_ui
from testerkit.analysis.steps_query import StepRow
from testerkit.data.models import RunSummary
from testerkit.data.outcome_colors import outcome_number_class
from testerkit.ui.editor.marks import reading_places
from testerkit.ui.pages.results import detail
from testerkit.ui.shared import layout
from testerkit.ui.shared.components import data_table

_CSS = (Path(testerkit_ui.__file__).parent / "static/global.css").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_the_header_button_opens_the_folded_sidebar() -> None:
    async with user_simulation(root=lambda: layout.create_layout("Any page")) as user:
        await user.open("/")
        drawer = next(iter(user.find(ui.left_drawer).elements))
        assert drawer.props["show-if-above"]  # the window's width decides
        assert drawer.props["breakpoint"] == str(layout._SIDEBAR_FOLDS_AT)
        buttons = [
            b
            for b in user.find(ui.button).elements
            if "testerkit-menu-button" in b.classes and b.props["aria-label"] == "Menu"
        ]
        assert len(buttons) == 1
        before = drawer.value
        user.find(ui.button).click()
        assert drawer.value is not before


def test_the_stylesheet_folds_at_the_same_width() -> None:
    at = layout._SIDEBAR_FOLDS_AT
    assert re.search(rf"max-width: {at}px\) {{\s*\.q-header\.testerkit-header {{ left: 0", _CSS)
    assert re.search(rf"min-width: {at + 1}px\) {{\s*\.testerkit-menu-button", _CSS)


async def test_a_short_window_keeps_rows_of_a_table_and_scrolls_the_page() -> None:
    assert re.search(r"\.testerkit-page \{[^}]*overflow: auto !important", _CSS)
    assert re.search(r"\.testerkit-data-table \{ --rows: 1; min-height: calc\(", _CSS)
    assert re.search(r"\.testerkit-run > \.q-tab-panels \{ min-height: ", _CSS)
    async with user_simulation(root=lambda: data_table([], [], row_key="id")) as user:
        await user.open("/")
        table = next(iter(user.find(ui.table).elements))
        assert "min-h-0" not in table.classes  # it would let the table shrink to nothing


def test_a_phone_keeps_the_step_its_outcome_and_its_duration() -> None:
    hidden = {c["name"]: c.get("classes") for c in detail._STEP_COLUMNS}
    assert [n for n, c in hidden.items() if c not in ("gt-xs", "gt-sm")] == [
        "step_name",
        "outcome",
        "duration_seconds",
    ]
    for column in detail._STEP_COLUMNS:  # a heading goes with its cells
        if column.get("classes") in ("gt-xs", "gt-sm"):
            assert column["headerClasses"] == column["classes"]


def _rows(*measured: tuple[str, str, object, float | None, float | None]) -> list[dict]:
    measurements = [
        {"step_path": step, "step_name": step, "step_index": i, "measurement_name": name}
        | {"measurement_value": value, "limit_low": low, "limit_high": high}
        for i, (step, name, value, low, high) in enumerate(measured)
    ]
    run = RunSummary(test_run_id="a", session_id="s", started_at=datetime(2026, 1, 1, tzinfo=UTC))
    return detail._site_meas_rows(
        [detail._RunData(run, [], measurements, detail._saved([], []))], {}
    )


def test_a_step_is_named_above_its_measurements_only_when_their_names_do_not_say_it() -> None:
    rows = _rows(
        ("rail", "rail", 3.3, None, None),
        ("power_up", "v3", 3.3, None, None),
        ("power_up", "v5", 5.0, None, None),
        ("hot", "v3", 3.3, None, None),
        ("test_leak", "leak", 0.1, None, None),  # another name, but the only one of its kind
    )
    assert [(r["heading"], r["under"]) for r in rows] == [
        ("", False),
        ("power_up", True),
        ("", True),
        ("hot", True),
        ("", False),
    ]


def test_a_line_names_the_conditions_of_a_sweep() -> None:
    vectors = [StepRow(step_path="load", vector_index=v, inputs={"vin": v + 3}) for v in (0, 1)]
    measured = [
        {"step_path": "load", "vector_index": v, "measurement_name": "load"} for v in (0, 1)
    ]
    rows = detail._build_meas_rows(measured, detail._saved([], vectors))
    assert [r["conditions"] for r in rows] == ["(vin=3)", "(vin=4)"]


def test_a_reading_has_its_place_between_its_limits() -> None:
    assert reading_places(3.0, 3.6, 3.3) == (pytest.approx(16.7), pytest.approx(83.3), 50.0)
    low, high, above = reading_places(3.0, 3.6, 9.9) or (0, 0, 0)
    assert low < high < above == 100.0
    start, high, reading = reading_places(None, 2.0, 1.3) or (0, 0, 0)
    assert start == 0.0 < reading < high < 100.0
    assert reading_places(-inf, 5, 3) == reading_places(None, 5, 3)
    assert reading_places(3, inf, 4) == reading_places(3, None, 4)
    assert reading_places(-inf, inf, 3) is None is reading_places(3, 5, nan)
    for low, high in ((3, 5), (None, 5), (3, None)):
        assert (reading_places(low, high, inf) or ())[2:] == (100.0,)
        assert (reading_places(low, high, -inf) or ())[2:] == (0.0,)
    places = [r["places"] for r in _rows(("a", "a", True, 0, 2), ("b", "b", 1.0, None, None))]
    assert places == [None, None]  # nothing to draw for a yes or no, or without limits


def test_a_reading_that_nothing_judged_does_not_look_passed() -> None:
    measured = [
        {"measurement_name": o, "measurement_value": 9.9, "measurement_outcome": o}
        for o in ("passed", "done", "failed", "errored")
    ]
    saved = detail._Saved(files={}, captures={}, labels={})
    colors = {r["name"]: r["outcome_color"] for r in detail._build_meas_rows(measured, saved)}
    assert len(set(colors.values())) == 4
    assert colors["done"] == outcome_number_class("done")
    # The icon too: a check only for a pass, and no green by default.
    assert "passed: 'check', done: 'circle'" in detail._MEAS_LINE
    assert "#15803d" not in _CSS
