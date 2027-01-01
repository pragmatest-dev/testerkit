"""/metrics names its station days with the Measurements page's label (docs/48, 2026-11-23).

The label shows as the Yield trend's x-axis name and the Period column / axis name on the
Retest and Time loss tabs. Assets reads UTC event timestamps, so it keeps its "UTC dates"
caption and carries no station label.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from testerkit.ui.pages import metrics_page

_LABELS = [
    "Day (station time, America/Los_Angeles)",
    "Day (station time, America/Los_Angeles; older runs in UTC)",
    "UTC day",
]


class _Capture:
    def __init__(self) -> None:
        self.charts: list[dict[str, Any]] = []
        self.columns: list[list[dict[str, Any]]] = []


@pytest.fixture
def capture(monkeypatch: pytest.MonkeyPatch) -> _Capture:
    cap = _Capture()
    fake_ui = MagicMock()
    fake_ui.echart.side_effect = lambda options, *a, **k: cap.charts.append(options) or MagicMock()
    monkeypatch.setattr(metrics_page, "ui", fake_ui)
    monkeypatch.setattr(
        metrics_page, "data_table", lambda **kwargs: cap.columns.append(kwargs["columns"])
    )
    return cap


def _period_label(columns: list[dict[str, Any]]) -> str:
    return next(c["label"] for c in columns if c["name"] == "period")


@pytest.mark.parametrize("label", _LABELS)
def test_yield_trend_axis_is_named_with_the_label(capture: _Capture, label: str) -> None:
    trend = [SimpleNamespace(period="2026-09-26", sequence_id="ict", passed=9, total=10)]
    metrics_page._render_trend_chart(MagicMock(), trend, label)
    assert capture.charts[0]["xAxis"]["name"] == label


@pytest.mark.parametrize("label", _LABELS)
def test_retest_period_is_named_with_the_label(capture: _Capture, label: str) -> None:
    rows = [
        SimpleNamespace(
            period="2026-09-26",
            station_hostname="bench",
            station_definition=None,
            total_serials=2,
            retested_count=1,
            retest_rate=50.0,
            avg_retries=1.0,
        )
    ]
    metrics_page._render_retest_body(MagicMock(), rows, label)
    assert capture.charts[0]["xAxis"]["name"] == label
    assert _period_label(capture.columns[0]) == label


@pytest.mark.parametrize("label", _LABELS)
def test_time_loss_period_is_named_with_the_label(capture: _Capture, label: str) -> None:
    rows = [
        SimpleNamespace(
            period="2026-09-26",
            station_hostname="bench",
            station_definition=None,
            total_time_seconds=3.0,
            pass_time_seconds=1.0,
            fail_time_seconds=1.0,
            error_time_seconds=1.0,
        )
    ]
    metrics_page._render_time_loss_body(MagicMock(), rows, label)
    assert capture.charts[0]["xAxis"]["name"] == label
    assert _period_label(capture.columns[0]) == label


def test_assets_carries_no_station_label(capture: _Capture) -> None:
    pairs: list[dict[str, Any]] = [
        {"role": "dmm", "resource_name": "TCPIP::1", "sessions": 1, "connected_s": 10.0}
    ]
    metrics_page._render_assets_body(MagicMock(), pairs)
    shown = repr(capture.columns) + repr(capture.charts)
    assert "station time" not in shown and "UTC day" not in shown


def test_label_is_read_for_the_filters(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    class _Q:
        def __init__(self, **_: Any) -> None: ...

        def __enter__(self) -> _Q:
            return self

        def __exit__(self, *_: Any) -> None: ...

        def station_day_label(self, **kw: Any) -> Any:
            seen.append(kw)
            return SimpleNamespace(label="UTC day")

    monkeypatch.setattr(metrics_page, "MeasurementsQuery", _Q)
    one = metrics_page._fetch_day_label("d", ["PN"], ["bench"], "2026-09-01", "2026-09-30")
    many = metrics_page._fetch_day_label("d", ["A", "B"], None, None, None)
    assert one == many == "UTC day"
    assert seen == [
        {
            "uut_part_number": ["PN"],
            "station_hostname": ["bench"],
            "station_definition": None,
            "since": "2026-09-01",
            "until": "2026-09-30",
        },
        {
            "uut_part_number": ["A", "B"],
            "station_hostname": None,
            "station_definition": None,
            "since": None,
            "until": None,
        },
    ]


class _CountingQuery:
    """A RunsQuery stand-in: `total` runs match, of which `passed` passed; records the filters."""

    seen: list[dict[str, Any]] = []
    passed = 0
    total = 0

    def __init__(self, **_: Any) -> None: ...

    def __enter__(self) -> _CountingQuery:
        return self

    def __exit__(self, *_: Any) -> None: ...

    def count(self, outcome: str | None = None, **filters: Any) -> int:
        type(self).seen.append(filters)
        if outcome is None:
            return type(self).total
        return type(self).passed if outcome == "passed" else 0


def test_run_level_counts_pass_the_filters_to_every_count(monkeypatch: pytest.MonkeyPatch) -> None:
    _CountingQuery.seen, _CountingQuery.passed, _CountingQuery.total = [], 2, 3
    monkeypatch.setattr(metrics_page, "RunsQuery", _CountingQuery)
    counts = metrics_page._fetch_run_level_counts(
        "d", ["production"], ["PN"], ["bench"], "2026-09-01", "2026-09-30", ["L1"]
    )
    assert counts == {"passed": 2, "failed": 0, "errored": 0, "other": 1}
    assert len(_CountingQuery.seen) == 4
    assert all(
        f
        == {
            "test_phase": ["production"],
            "uut_part_number": ["PN"],
            "station_hostname": ["bench"],
            "station_definition": None,
            "uut_lot_number": ["L1"],
            "profile_id": None,
            "sequence_id": None,
            "since": "2026-09-01",
            "until": "2026-09-30",
        }
        for f in _CountingQuery.seen
    )


def test_run_level_counts_filtered_to_zero_sum_to_zero_which_shows_the_empty_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _CountingQuery.seen, _CountingQuery.passed, _CountingQuery.total = [], 0, 0
    monkeypatch.setattr(metrics_page, "RunsQuery", _CountingQuery)
    counts = metrics_page._fetch_run_level_counts("d", None, ["nope"], None, None, None)
    assert sum(counts.values()) == 0 and counts  # not the error path's empty dict
