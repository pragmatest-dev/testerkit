"""Shared timestamp utilities for UI components."""

from __future__ import annotations

from datetime import datetime, tzinfo
from importlib.resources import files
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import pytz
from nicegui import app, context, ui

from testerkit.data.models import ensure_utc

# Where the page's script leaves the browser's time zone for the server.
TIME_ZONE_COOKIE = "testerkit_tz"


def browser_zone() -> tzinfo | None:
    """The time zone of the browser that asked for the page; ``None``, the server's own, when
    there is no page or it has not said yet."""
    try:
        name = context.client.request.cookies.get(TIME_ZONE_COOKIE)
        name = name or app.storage.client.get(TIME_ZONE_COOKIE)
        return _zone_named(name) if name else None
    except (RuntimeError, AttributeError, ValueError, ZoneInfoNotFoundError):
        return None


async def ask_browser_zone() -> None:
    """Make ``browser_zone`` right on a browser's first page, whose request has no cookie yet.

    Raises:
        ClientConnectionTimeout: nothing connected (a link preview); NiceGUI then drops the page.
    """
    await context.client.connected(timeout=30)
    try:
        name = await ui.run_javascript(
            "return Intl.DateTimeFormat().resolvedOptions().timeZone", timeout=5
        )
    except TimeoutError:  # no answer: the zone stays unknown
        return
    app.storage.client[TIME_ZONE_COOKIE] = name


def _zone_named(name: str) -> ZoneInfo:
    """The zone *name*. Chrome gives older names (``Asia/Calcutta``) that a system may lack;
    pytz carries them all."""
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name not in pytz.all_timezones_set:
            raise
        with files(pytz).joinpath("zoneinfo", name).open("rb") as data:
            return ZoneInfo.from_file(data, key=name)


def local_time_text(ts: Any) -> str:
    """*ts* as ``YYYY-MM-DD HH:MM:SS`` in the browser's time zone, for text that cannot hold a
    :func:`~testerkit.ui.shared.components.format_datetime` span (chart labels, legends)."""
    if not ts:
        return ""
    try:
        moment = ensure_utc(ts) if isinstance(ts, datetime) else parse_iso_timestamp(str(ts))
    except ValueError:
        return str(ts)
    zone = browser_zone()
    local = moment.astimezone(zone)
    text = local.strftime("%Y-%m-%d %H:%M:%S")
    # When the clocks go back an hour comes twice: its times say which offset they have.
    wall = local.replace(tzinfo=None)
    offsets = {in_zone(wall.replace(fold=fold), zone).utcoffset() for fold in (0, 1)}
    return f"{text} {local:%z}" if len(offsets) > 1 else text


def in_zone(wall: datetime, zone: tzinfo | None) -> datetime:
    """The clock time *wall*, which has no offset, as a time in *zone*; ``None`` is the
    server's own."""
    return wall.replace(tzinfo=zone) if zone else wall.astimezone()


def parse_iso_timestamp(s: str) -> datetime:
    """Parse ISO 8601 string to a UTC-aware datetime, handling 'Z' suffix.

    Naive strings are assumed UTC (the server's storage convention) and
    stamped without shifting; aware strings are converted to UTC.
    """
    return ensure_utc(datetime.fromisoformat(s.replace("Z", "+00:00")))


def format_time_short(ts: str) -> str:
    """Extract HH:MM:SS from an ISO timestamp string."""
    return ts[11:19] if len(ts) >= 19 else ts
