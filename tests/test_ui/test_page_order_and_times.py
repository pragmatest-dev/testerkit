"""The Events page lists the newest first with milliseconds, and text times on a page are in the
browser's time zone."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from testerkit.ui.pages.channels.detail import _axis_tick
from testerkit.ui.pages.events.list import _newest_first, event_rows
from testerkit.ui.shared import timestamps
from testerkit.ui.shared.components import format_session_label, local_time_init_script

_AT = "2026-03-10T09:00:00.123456+00:00"


def test_events_are_newest_first_with_milliseconds() -> None:
    events = [
        {"occurred_at": "2026-03-10T09:00:00+00:00"},
        {"occurred_at": _AT},
        {"occurred_at": "2026-03-10T08:59:59.900000+00:00"},
    ]

    rows = event_rows(_newest_first(events))

    assert [r["occurred_at"].split(">")[1].split("<")[0] for r in rows] == [
        "2026-03-10 09:00:00.123",
        "2026-03-10 09:00:00",
        "2026-03-10 08:59:59.900",
    ]
    assert all('data-ms="1"' in r["occurred_at"] for r in rows)


def _browser_in(name: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    cookies = {timestamps.TIME_ZONE_COOKIE: name} if name else {}
    client = SimpleNamespace(request=SimpleNamespace(cookies=cookies))
    monkeypatch.setattr(timestamps, "context", SimpleNamespace(client=client))


@pytest.mark.parametrize("cookie", ["America/Denver", None])
def test_the_hour_that_comes_twice_says_its_offset(
    cookie: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _browser_in(cookie, monkeypatch)
    with monkeypatch.context() as server:
        server.setenv("TZ", "America/Denver")
        time.tzset()
        ticks = [_axis_tick(f"2026-11-01T{hour}:30:00+00:00") for hour in ("06", "07", "08", "09")]
    time.tzset()

    assert ticks == [
        "2026-11-01 00:30:00",
        "2026-11-01 01:30:00 -0600",
        "2026-11-01 01:30:00 -0700",
        "2026-11-01 02:30:00",
    ]


@pytest.mark.parametrize("cookie", ["Asia/Kolkata", "Asia/Calcutta"])  # Chrome gives the old name
def test_text_times_are_in_the_browser_zone(cookie: str, monkeypatch: pytest.MonkeyPatch) -> None:
    _browser_in(cookie, monkeypatch)

    assert _axis_tick(_AT) == "2026-03-10 14:30:00"
    label = format_session_label({"occurred_at": _AT, "client": "pytest"})
    assert label == "2026-03-10 14:30:00 • pytest"
    assert timestamps.TIME_ZONE_COOKIE in local_time_init_script()
