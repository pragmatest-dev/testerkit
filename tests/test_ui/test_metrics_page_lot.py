"""The metrics page's Lot filter reaches every tab's query.

The fetch helpers the tabs call take the Lot as their last argument. The data comes from
``tests/test_measurements_query/test_lot_filter.py`` (a unique part; LOT-A two production runs,
LOT-B a production and a development run, LOT-C one development run).
"""

from __future__ import annotations

import pytest

from testerkit.data.data_dir import resolve_data_dir
from testerkit.ui.pages.metrics_page import (
    _fetch_development_view,
    _fetch_pareto_data,
    _fetch_yield_data,
    _safe_metric_query,
)
from tests.test_measurements_query.test_lot_filter import lot_part  # noqa: F401  (fixture)


def _dir() -> str:
    return str(resolve_data_dir())


def test_yield_tab_filters_by_lot(lot_part: str) -> None:  # noqa: F811
    data = _fetch_yield_data(_dir(), None, [lot_part], None, None, None, "LOT-A")
    assert data is not None and data["total_runs"] == 2
    assert sum(t.total for t in data["trend_data"]) == 2
    assert _fetch_yield_data(_dir(), None, [lot_part], None, None, None, "LOT-NONE") is None


@pytest.mark.parametrize(
    ("group_by", "total_key", "expected"),
    [("part", "total", 2), ("step", "total", 2), ("measurement", "total", 2)],
)
def test_pareto_lenses_filter_by_lot(
    group_by: str,
    total_key: str,
    expected: int,
    lot_part: str,  # noqa: F811
) -> None:
    rows, *_ = _fetch_pareto_data(_dir(), group_by, None, [lot_part], None, None, None, "LOT-A")
    assert sum(r[total_key] for r in rows) == expected
    rows, *_ = _fetch_pareto_data(_dir(), group_by, None, [lot_part], None, None, None, "LOT-NONE")
    assert rows == []


@pytest.mark.parametrize("method", ["retest", "time_loss"])
def test_retest_and_time_loss_tabs_filter_by_lot(method: str, lot_part: str) -> None:  # noqa: F811
    assert _safe_metric_query(_dir(), None, [lot_part], None, None, None, method, "LOT-A")
    assert _safe_metric_query(_dir(), None, [lot_part], None, None, None, method, "LOT-NONE") == []


def test_development_chip_runs_under_the_lot(lot_part: str) -> None:  # noqa: F811
    assert _fetch_development_view(_dir(), None, [lot_part], None, None, None) == "hidden"
    assert _fetch_development_view(_dir(), None, [lot_part], None, None, None, "LOT-C") == "only"
