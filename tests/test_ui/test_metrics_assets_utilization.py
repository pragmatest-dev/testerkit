"""The Assets tab counts real connects: it queries the real event types and skips the
run-start declaration (``connected=False``)."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

from testerkit.ui.pages import metrics_page


class _FakeStore:
    def __init__(self, by_type: dict[str, list[dict]]) -> None:
        self._by_type = by_type
        self.asked: list[str] = []

    def events(self, *, event_type: str, since: datetime | None = None) -> list[dict]:
        self.asked.append(event_type)
        rows = self._by_type.get(event_type, [])
        return [r for r in rows if since is None or r["occurred_at"] >= since]


@pytest.fixture(autouse=True)
def _utc_minus_7(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The computer is seven hours behind UTC: its evening is already the next day in UTC."""
    monkeypatch.setenv("TZ", "Etc/GMT+7")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_assets_counts_only_connected_emissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "events").mkdir()
    t0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    t1 = datetime(2026, 1, 1, 12, 0, 10, tzinfo=UTC)
    t2 = datetime(2026, 1, 1, 12, 1, 0, tzinfo=UTC)
    store = _FakeStore(
        {
            "fixture.instrument_connected": [
                # declared at run start: not a connect
                {
                    "session_id": "s1",
                    "role": "dmm",
                    "resource_name": "GPIB::1",
                    "connected": False,
                    "occurred_at": t0,
                },
                {
                    "session_id": "s1",
                    "role": "dmm",
                    "resource_name": "GPIB::1",
                    "connected": True,
                    "occurred_at": t1,
                },
            ],
            "fixture.instrument_disconnected": [
                {"session_id": "s1", "role": "dmm", "occurred_at": t2},
            ],
        }
    )
    monkeypatch.setattr(metrics_page.EventStore, "get_shared", lambda base: store)

    rows = metrics_page._compute_instrument_utilization(str(tmp_path), None, None)

    assert store.asked == ["fixture.instrument_connected", "fixture.instrument_disconnected"]
    assert len(rows) == 1
    assert rows[0]["role"] == "dmm"
    assert rows[0]["sessions"] == 1
    assert rows[0]["connected_s"] == 50.0  # t1 -> t2, not t0 -> t2


def _event(at: datetime, **extra: object) -> dict:
    return {
        "session_id": "s1",
        "role": "dmm",
        "resource_name": "GPIB::1",
        "occurred_at": at,
    } | extra


def _rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connects: list[datetime],
    disconnects: list[datetime],
    since: str | None = None,
    until: str | None = None,
) -> list[dict]:
    (tmp_path / "events").mkdir()
    store = _FakeStore(
        {
            "fixture.instrument_connected": [_event(at, connected=True) for at in connects],
            "fixture.instrument_disconnected": [_event(at) for at in disconnects],
        }
    )
    monkeypatch.setattr(metrics_page.EventStore, "get_shared", lambda base: store)
    return metrics_page._compute_instrument_utilization(str(tmp_path), since, until)


def _at(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    """A time on this computer's clock, January 2026, as the UTC instant events carry."""
    return datetime(2026, 1, day, hour, minute, second).astimezone(UTC)


def test_two_events_for_one_connection_count_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Connected, then named again as the run starts; later connected a second time.
    rows = _rows(
        tmp_path,
        monkeypatch,
        connects=[_at(1, 12), _at(1, 12, second=2), _at(1, 13)],
        disconnects=[_at(1, 12, second=10), _at(1, 13, second=5)],
    )
    assert rows[0]["connected_s"] == 15.0
    assert rows[0]["sessions"] == 1


def test_until_leaves_out_later_connections_and_cuts_an_open_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Open from 23:00 on the 1st until 01:00 on the 2nd; another at 00:30 on the 2nd or later.
    rows = _rows(
        tmp_path,
        monkeypatch,
        connects=[_at(1, 23), _at(3, 12)],
        disconnects=[_at(2, 1), _at(3, 13)],
        until="2026-01-01",
    )
    assert rows[0]["connected_s"] == 3600.0


@pytest.mark.parametrize(
    ("since", "until", "expected"),
    [
        (None, "2026-01-01", 60.0),  # the evening of the 1st, already the 2nd in UTC
        ("2026-01-02", None, 120.0),  # 00:30 on the 2nd
        ("2026-01-01", "2026-01-02", 180.0),
    ],
)
def test_since_and_until_are_days_of_this_computer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    since: str | None,
    until: str | None,
    expected: float,
) -> None:
    rows = _rows(
        tmp_path,
        monkeypatch,
        connects=[_at(1, 23, 30), _at(2, 0, 30)],
        disconnects=[_at(1, 23, 31), _at(2, 0, 32)],
        since=since,
        until=until,
    )
    assert rows[0]["connected_s"] == expected
