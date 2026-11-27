"""The Assets tab counts real connects: it queries the real event types and skips the
run-start declaration (``connected=False``)."""

from __future__ import annotations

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
        return self._by_type.get(event_type, [])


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
