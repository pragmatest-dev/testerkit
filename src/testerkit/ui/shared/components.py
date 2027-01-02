"""Reusable UI components.

This module contains shared UI components used across pages.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import logging
import re
import time
import uuid
from collections.abc import Callable, Collection, Coroutine, Mapping, Sequence
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar
from urllib.parse import quote, urlencode

from nicegui import events, run, ui

from testerkit.api.runner import served_project_root
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data._json_numbers import nested_text
from testerkit.data._session_members import session_running
from testerkit.data.channels.models import WiringFilter
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.index_wait import IndexStatus, indexes_being_built
from testerkit.data.outcome_colors import outcome_classes
from testerkit.data.run_ids import short_run_id
from testerkit.instruments.locks import ReservationError, ResourceInUse
from testerkit.models.config_problem import ConfigProblem
from testerkit.store import detect_file_type
from testerkit.ui.shared.theme import load_theme
from testerkit.ui.shared.timestamps import local_time_text

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from uuid import UUID

    from testerkit.connect import StationConnection


_Read = TypeVar("_Read")


def index_being_built(store: str) -> IndexStatus | None:
    """The status of *store*'s index while it is not built; ``None`` once it is."""
    return indexes_being_built(resolve_data_dir()).get(store)


def look_up(
    store: str, read: Callable[[], _Read], found: Callable[[_Read], object] = bool
) -> tuple[_Read, IndexStatus | None]:
    """What a page for one thing reads, and the status of *store*'s index when it found
    nothing because the index is not built: the page then says so, not "not found"."""
    result = read()
    if found(result):
        return result, None
    status = index_being_built(store)
    if status is None:
        result = read()  # the build may have ended since the first read
    return result, status


def render_index_building(store: str, status: IndexStatus) -> None:
    """The card in place of what the index has not read yet. The page loads again when the
    index is built."""
    holder = ui.column().classes("testerkit-holder w-full")

    def draw(now: IndexStatus) -> None:
        holder.clear()
        render_no_data_card(
            holder,
            title=f"The {store} index is still being built.",
            reason=f"{now.counts().capitalize()}. This page loads again when the index is built."
            f"{now.unreadable_advice()}",
            icon="hourglass_empty",
        )

    async def look() -> None:
        building = await run.io_bound(indexes_being_built, resolve_data_dir())
        if building is None:  # while shutting down
            return
        if store in building:
            draw(building[store])
        else:
            timer.deactivate()
            ui.navigate.reload()

    draw(status)
    timer = ui.timer(2.0, look)


def channel_stream_label(
    channel_id: str,
    instrument_role: str | None,
    instrument_channel: str | None,
    uut_pin: str | None,
    site_index: int | None = None,
    site: str | None = None,
    *,
    site_names: Mapping[int, str] | None = None,
) -> str:
    """The label of one stream: its name, then its wiring (``v_sense · TP1``).

    A UUT pin wins; with no pin the instrument role and channel (``v_sense ·
    dmm:ch1``); with no wiring at all, just the name. A stream of a multi-site launch
    ends with its site's number (``v_sense · TP1 @ Site 0``), or with its name where the
    caller has it from a run (``site_names``). ``site`` is the text 0.7 saved for a site
    with a name.
    """
    if uut_pin:
        label = f"{channel_id} · {uut_pin}"
    elif instrument_role and instrument_channel:
        label = f"{channel_id} · {instrument_role}:{instrument_channel}"
    elif instrument_role or instrument_channel:
        label = f"{channel_id} · {instrument_role or instrument_channel}"
    else:
        label = channel_id
    if site_index is not None:
        site = (site_names or {}).get(site_index) or f"Site {site_index}"
    return f"{label} @ {site}" if site else label


def channel_href(
    channel_id: str,
    wiring: WiringFilter | None = None,
    session_id: str = "",
    kind: str = "",
) -> str:
    """The channel detail page's link: the name, then the wiring filters it is
    narrowed by (an empty value is kept: it means "has none"), the kind and the session."""
    params = dict(wiring.to_query_params()) if wiring is not None else {}
    if kind:
        params["kind"] = kind
    if session_id:
        params["session_id"] = session_id
    path = f"/channels/{quote(channel_id, safe='.')}"
    return f"{path}?{urlencode(params)}" if params else path


def time_axis_unit(span: float) -> tuple[str, float]:
    """The unit that reads best for a time axis ``span`` seconds long, and what to multiply
    seconds by: 0.0002 s is ``("µs", 1e6)``."""
    for unit, scale in (("s", 1.0), ("ms", 1e3), ("µs", 1e6)):
        if span * scale >= 1:
            return unit, scale
    return "ns", 1e9


def format_datetime(dt: datetime | str | None, *, milliseconds: bool = False) -> str:
    """Render a UTC timestamp as a browser-local-time string.

    Returns an HTML ``<span>`` with the raw ISO-8601 UTC value as
    ``data-utc``; the global formatter script in
    :func:`local_time_init_script` converts to the browser's locale
    on page load (and on Quasar table virtual-scroll, via a
    MutationObserver). Stored value stays UTC throughout the
    backend; only display is local.

    Returning HTML rather than a plain string lets the caller drop
    it straight into a label, table cell slot, or info_field
    without each site reinventing the JS hook.
    """
    if not dt:
        return ""
    if isinstance(dt, datetime):
        # Treat naive datetimes as UTC (the backend's storage
        # convention). Aware datetimes get normalized to UTC ISO.
        if dt.tzinfo is None:
            iso = dt.isoformat() + "Z"
        else:
            iso = dt.astimezone(UTC).isoformat().replace("+00:00", "Z")
    else:
        iso = str(dt)
    # Server-side fallback so text appears immediately even before
    # the JS converter runs (e.g. in non-JS contexts like reports).
    end = 23 if milliseconds and iso[19:20] == "." else 19
    fallback = iso[:end].replace("T", " ")
    ms = ' data-ms="1"' if milliseconds else ""
    return f'<span class="testerkit-time" data-utc="{iso}"{ms}>{fallback}</span>'


def format_file_size(size_bytes: int) -> str:
    """Render a byte count as a short human-readable string (B / KB / MB / GB).

    Shared across the ``/files`` list and detail pages so the same
    threshold logic and precision applies wherever a file size is
    rendered. Sub-KB stays as integer bytes; KB and MB use one and
    two decimal places respectively; GB stays at two decimals.
    """
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.2f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"


def format_percent(part: int, whole: int) -> str:
    """``part`` of ``whole`` as a whole percentage, rounded; "—" when there is no whole."""
    return f"{part / whole:.0%}" if whole else "—"


def format_number(value: Any, *, precision: int = 6) -> str:
    """Render a measurement/limit number without IEEE-754 display noise.

    Floats use ``g`` format (``precision`` significant figures), which strips
    trailing zeros and the float-repr artifacts (``0.060000000000000005`` →
    ``0.06``). ``None`` renders as an em dash; non-numbers pass through ``str``.
    Shared so every numeric display (measurement values, limits, capability
    indices) formats consistently.
    """
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{precision}g}"
    if isinstance(value, list | dict):
        return nested_text(value)
    return str(value)


def format_values(values: dict[str, Any] | None) -> str:
    """A step's inputs or outputs on one line: ``iload=0.1, vin=3.3``."""
    return ", ".join(f"{k}={format_number(v)}" for k, v in sorted((values or {}).items()))


def format_session_label(session_event: dict) -> str:
    """Render an operator-readable label for a SessionStarted event.

    Format: ``<YYYY-MM-DD HH:MM:SS> • <client>``, the time in the browser's zone.
    Operators recognize "what was running when" — never UUIDs. The ``client`` field
    distinguishes pytest / jupyter / connect.py / etc.

    Used by the Events page session filter and the Channels detail
    session filter. Both surfaces previously displayed UUID prefixes;
    this collapses on the same human-anchor convention.
    """
    ts = session_event.get("occurred_at") or session_event.get("timestamp")
    ts_label = local_time_text(ts) or "(unknown time)"
    client = session_event.get("client") or "?"
    return f"{ts_label} • {client}"


def session_filter_banner(session_id: str, clear_path: str) -> None:
    """Render the "filtered to session X" status banner.

    Used by pages that accept ``?session_id=<id>`` as a URL-only
    navigation filter — the session is reached via a deep-link from
    another page that already knows it (e.g.
    ``/results/{run_id}`` → ``/events?session=...``), NEVER by an
    operator picking from a dropdown or typing a UUID. The banner is
    the only affordance for clearing the scoping; there is no
    add/change widget. Renders nothing when ``session_id`` is empty
    so the page reads clean in its default state.

    The label is built from the canonical SessionStarted-event
    metadata via :func:`format_session_label` (timestamp + client)
    plus the UUT serial when available — operators recognize the
    run by what was being tested, not by UUID. The UUID never
    appears in the rendered banner.

    Args:
        session_id: The active session UUID (from the URL param).
            Empty string renders nothing.
        clear_path: The path to navigate to when "Clear" is clicked.
            Typically the same page without the ``?session=`` param.
    """
    if not session_id:
        return
    label, found = lookup_session_label(session_id)
    if not found and (status := index_being_built("events")) is not None:
        render_index_building("events", status)
        return

    # Banner styling diverges by lookup outcome: known sessions get the
    # ``accent`` "filtered to run" card; an unknown session_id (stale
    # bookmark, deleted session, typo in the URL) gets a ``warn`` "session
    # not found" card with explicit copy so operators can tell
    # "filtered, no rows match" apart from "filter targets a session
    # that doesn't exist."
    if found:
        card_classes = "w-full bg-accent-soft border border-accent"
        icon_classes = "text-accent"
        label_classes = "text-sm text-accent"
        text = f"Filtered to run: {label}"
    else:
        card_classes = "w-full bg-warn-soft border border-warn"
        icon_classes = "text-warn"
        label_classes = "text-sm text-warn"
        text = (
            "Session not found — the filtered session may have been removed. "
            "Clear the filter to see all rows."
        )

    with ui.card().classes(card_classes).props('data-testid="session-filter-banner"'):
        with ui.row().classes("items-center justify-between w-full p-2"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("link").classes(icon_classes)
                ui.label(text).classes(label_classes)
            ui.button(
                "Clear",
                icon="close",
                on_click=lambda: ui.navigate.to(clear_path),
            ).classes("testerkit-button").props("flat dense color=primary")


def lookup_session_label(session_id: str) -> tuple[str, bool]:
    """Look up the operator-readable label for ``session_id``.

    Returns ``(label, found)``. SessionStarted events are immutable
    once written; caching it by session_id keeps live-refresh pages
    (``/channels`` ticks every 2 s) from hammering ``query_sessions``
    on every render. Cache miss only hits the daemon once per session.

    ``found=False`` means the session_id wasn't in the sessions index
    — the caller renders a distinct "session not found" banner so
    operators can tell stale bookmarks apart from empty filters.

    **Cache invariants** (public contract — relied on by every page
    that surfaces a session label):

    * ``SessionStarted`` is immutable once written, so a ``found=True``
      result is correct for the lifetime of the server process.
    * A ``found=False`` result is sticky for the same lifetime — if a
      session_id starts as unknown and later appears in the sessions
      index (e.g. delayed materialization), the cache will not refresh.
      Acceptable because the materialization race is bounded and
      operators reload the page rarely. Restart the server (or call
      ``_session_facts.cache_clear()``) to flush.
    """
    try:
        session = _session_facts(session_id)
    except _NotReadYet:
        return "(unknown)", False
    if session is None:
        return "(unknown)", False
    base = format_session_label(session)
    uut = session.get("uut_serial_number") or ""
    return (f"{uut} · {base}" if uut else base), True


class _NotReadYet(Exception):
    """A session not found in an index that is still being built: not an answer to keep."""


@lru_cache(maxsize=256)
def _session_facts(session_id: str) -> dict | None:
    """The session's ``SessionStarted`` event; the label is made from it for each browser."""
    from testerkit.ui.shared.services import query_sessions

    try:
        for s in query_sessions().get("sessions") or []:
            if str(s.get("session_id")) == session_id:
                return s
    except (OSError, RuntimeError):
        pass
    if index_being_built("events") is not None:
        raise _NotReadYet  # lru_cache keeps no exception
    return None


def lookup_run_label(run_id: str) -> tuple[str, bool]:
    """Look up an operator-readable label for ``run_id``.

    Returns ``(label, found)``. The label combines ``uut_serial_number`` and
    the run's start time so a pending-prompt list reads as e.g.
    ``"UUT001 · 2026-06-06 07:42:13"`` instead of an opaque UUID
    prefix. Same cache-invariant story as :func:`lookup_session_label`
    — runs are immutable once started, so a ``found=True`` result is
    correct for the process lifetime and a ``found=False`` result is
    sticky (restart the server or call ``_run_facts.cache_clear()`` to flush).
    """
    facts = _run_facts(run_id)
    if facts is None:
        return short_run_id(run_id), False
    uut, started_at = facts
    ts = local_time_text(started_at)
    return (f"{uut} · {ts}" if uut else ts), True


@lru_cache(maxsize=256)
def _run_facts(run_id: str) -> tuple[str, datetime | None] | None:
    """The run's serial number and start."""
    from testerkit.ui.shared.services import get_recent_runs

    try:
        # ``get_recent_runs`` is the cheapest path that surfaces the
        # operator-readable fields we want; querying by run_id alone
        # would need a separate RunsQuery roundtrip per call. A small
        # recent-window scan is fine — the bell only fires on runs that
        # are still in flight, which are by definition recent.
        for r in get_recent_runs(limit=200, include_incomplete=True):
            if (r.run_id or "") == run_id:
                return r.uut_serial_number or "", r.started_at
    except (OSError, RuntimeError):
        pass
    return None


def local_time_init_script() -> str:
    """Return the JS that converts every ``.testerkit-time`` span on the
    page to browser-local-time.

    Runs once on DOMContentLoaded and re-runs on DOM mutations (so
    rows added by Quasar's virtual-scroll get formatted as they
    appear). Idempotent: each span is converted at most once,
    flagged via ``data-formatted``.
    """
    return """
    (() => {
      if (window.__testerkit_time_init) return;
      window.__testerkit_time_init = true;
      // For the times the server writes as plain text.
      document.cookie = 'testerkit_tz='
        + Intl.DateTimeFormat().resolvedOptions().timeZone + '; path=/; SameSite=Lax';
      const pad = (n) => String(n).padStart(2, '0');
      const fmt = (el) => {
        if (el.dataset.formatted) return;
        const utc = el.dataset.utc;
        if (!utc) return;
        const d = new Date(utc);
        if (isNaN(d.getTime())) return;
        // Same ``YYYY-MM-DD HH:MM:SS`` format we'd produce server-side,
        // but in the browser's local timezone. Locale-default
        // formatting (toLocaleString) drifts to ``1/3/26, 11:39 AM``
        // which breaks scanning and sortability — keep ISO-ish.
        // Seconds matter for ordering bursts of events that land in
        // the same minute (especially in the Gantt / step list).
        el.textContent =
          d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
          + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())
          + ':' + pad(d.getSeconds())
          + (el.dataset.ms ? '.' + String(d.getMilliseconds()).padStart(3, '0') : '');
        el.title = utc;
        el.dataset.formatted = '1';
      };
      const sweep = () => {
        document.querySelectorAll('.testerkit-time:not([data-formatted])').forEach(fmt);
      };
      sweep();
      const obs = new MutationObserver(() => sweep());
      obs.observe(document.body, {childList: true, subtree: true});
    })();
    """


def local_date_input_init_script() -> str:
    """Return the JS that installs browser-local date/datetime conversion helpers
    and initializes UTC→local display for :func:`utc_date_input` widgets.

    Functions installed on ``window``:

    Date-only:

    * ``window.testerkitLocalToUtcDate(dateStr)`` — converts a YYYY-MM-DD or
      YYYY/MM/DD date string interpreted as **browser-local midnight** to the
      corresponding UTC date as YYYY-MM-DD.  This is the *input edge*: the
      operator picks or types a local date; the browser converts to the UTC
      equivalent before the server uses it for queries.
    * ``window.testerkitUtcToLocalDate(dateStr)`` — inverse: a UTC YYYY-MM-DD
      date string to the browser-local date as YYYY-MM-DD.  Exposed for
      symmetry (e.g. initialising a picker from a UTC date stored in the URL).

    Datetime (full timestamp):

    * ``window.testerkitLocalToUtcDateTime(dtStr)`` — converts a local datetime
      string (e.g. ``"2026-01-15T08:30:00"``) to a UTC ISO-8601 string.
    * ``window.testerkitUtcToLocalDateTime(utcDtStr)`` — inverse: UTC ISO-8601
      string to a local ``YYYY-MM-DDTHH:MM:SS`` string for display.

    All four functions are safe to call with an empty string or ``null``/
    ``undefined`` (return ``''``).  Malformed input falls back to returning
    the original string unchanged.

    Also installs a MutationObserver sweep that localizes the initial displayed
    value of every ``<div class="testerkit-date-utc" data-utc="YYYY-MM-DD">``
    wrapper created by :func:`utc_date_input`.  Mirrors :func:`local_time_init_script`
    which does the same for ``.testerkit-time`` display spans — Python emits the
    UTC value; conversion is entirely in this JS layer.

    Called from :func:`~testerkit.ui.shared.layout.create_layout` so all functions
    and the observer are available on every page that hosts date inputs.
    """
    return r"""
    window.testerkitLocalToUtcDate = function(localDateStr) {
      if (!localDateStr) return '';
      try {
        var parts = String(localDateStr).split(/[-\/]/);
        if (parts.length < 3) return String(localDateStr);
        var y = parseInt(parts[0], 10);
        var m = parseInt(parts[1], 10) - 1;
        var d = parseInt(parts[2], 10);
        if (isNaN(y) || isNaN(m) || isNaN(d)) return String(localDateStr);
        var midnight = new Date(y, m, d, 0, 0, 0);
        var pad = function(n) { return String(n).padStart(2, '0'); };
        return midnight.getUTCFullYear() + '-'
          + pad(midnight.getUTCMonth() + 1) + '-'
          + pad(midnight.getUTCDate());
      } catch(e) { return String(localDateStr); }
    };
    window.testerkitUtcToLocalDate = function(utcDateStr) {
      if (!utcDateStr) return '';
      try {
        var parts = String(utcDateStr).split('-');
        if (parts.length < 3) return String(utcDateStr);
        var y = parseInt(parts[0], 10);
        var m = parseInt(parts[1], 10) - 1;
        var d = parseInt(parts[2], 10);
        if (isNaN(y) || isNaN(m) || isNaN(d)) return String(utcDateStr);
        var utcMidnight = new Date(Date.UTC(y, m, d, 0, 0, 0));
        var pad = function(n) { return String(n).padStart(2, '0'); };
        return utcMidnight.getFullYear() + '-'
          + pad(utcMidnight.getMonth() + 1) + '-'
          + pad(utcMidnight.getDate());
      } catch(e) { return String(utcDateStr); }
    };
    window.testerkitLocalToUtcDateTime = function(dtStr) {
      if (!dtStr) return '';
      try {
        var d = new Date(dtStr);
        if (isNaN(d.getTime())) return String(dtStr);
        return d.toISOString();
      } catch(e) { return String(dtStr); }
    };
    window.testerkitUtcToLocalDateTime = function(utcDtStr) {
      if (!utcDtStr) return '';
      try {
        var d = new Date(utcDtStr);
        if (isNaN(d.getTime())) return String(utcDtStr);
        var pad = function(n) { return String(n).padStart(2, '0'); };
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate())
          + 'T' + pad(d.getHours()) + ':' + pad(d.getMinutes())
          + ':' + pad(d.getSeconds());
      } catch(e) { return String(utcDtStr); }
    };
    (function() {
      if (window.__testerkit_date_input_init) return;
      window.__testerkit_date_input_init = true;
      function convertDateInputs() {
        document.querySelectorAll('.testerkit-date-utc[data-utc]').forEach(function(el) {
          if (el.dataset.localConverted) return;
          var utcDate = el.dataset.utc;
          if (!utcDate) { el.dataset.localConverted = '1'; return; }
          var localDate = window.testerkitUtcToLocalDate(utcDate);
          if (!localDate || localDate === utcDate) { el.dataset.localConverted = '1'; return; }
          var native = el.querySelector('.q-field__native') || el.querySelector('input');
          if (!native) return;
          native.value = localDate;
          el.dataset.localConverted = '1';
        });
      }
      setTimeout(convertDateInputs, 300);
      var obs = new MutationObserver(function() { setTimeout(convertDateInputs, 100); });
      function startObs() { obs.observe(document.body, {childList: true, subtree: true}); }
      if (document.body) { startObs(); }
      else { document.addEventListener('DOMContentLoaded', startObs); }
    })();
    """


class UtcDateHandle:
    """Handle returned by :func:`utc_date_input` / :func:`utc_datetime_input`.

    ``.value`` is always the UTC ``YYYY-MM-DD`` (or ISO datetime) string, or
    ``None`` when no date is set.  The browser SHOWS and EDITS local dates;
    this handle exposes only the UTC value that the Python server uses.

    Call :meth:`clear` to programmatically reset the widget and its value.
    """

    def __init__(self) -> None:
        self.value: str | None = None
        # Internal reference to the text-input widget so clear() can reset it.
        # Not part of the public API.
        self._input: Any = None

    def clear(self) -> None:
        """Reset ``.value`` to ``None`` and clear the displayed input."""
        self.value = None
        if self._input is not None:
            self._input.set_value("")


def _parse_emitted_utc(args: Any) -> str | None:
    """Extract the single UTC string a date-input ``js_handler`` ``emit()``'d.

    NiceGUI may deliver the emitted value as a bare value or a 1-element list.
    Returns the UTC string, or ``None`` for empty/cleared input.
    """
    if isinstance(args, list):
        args = args[0] if args else ""
    return (str(args) if args else "") or None


async def _invoke_change_callback(on_change: Callable[..., Any] | None, event: Any) -> None:
    """Call ``on_change`` and AWAIT it if it returns a coroutine.

    Awaiting here — rather than scheduling a bare task (``asyncio.ensure_future``)
    — keeps the callback running WITHIN the NiceGUI client/slot context the
    event handler was invoked in, so ``ui.run_javascript`` / ``push_url_state``
    and tab refreshes work. Scheduling it loose silently breaks them.
    """
    if on_change is None:
        return
    result = on_change(event)
    if inspect.isawaitable(result):
        await result


def utc_date_input(
    label: str,
    *,
    value: str | None = None,
    on_change: Callable[..., Any] | None = None,
    classes: str = "w-40",
) -> UtcDateHandle:
    """Date input whose ``.value`` is always UTC ``YYYY-MM-DD`` (or ``None``).

    The browser SHOWS and EDITS the **browser-local** date; all
    local↔UTC conversion happens in JS via the functions installed by
    :func:`local_date_input_init_script` (injected by
    :func:`~testerkit.ui.shared.layout.create_layout` — the same injection
    :func:`format_datetime` relies on for display spans).  The Python server
    sees and stores **only UTC**; it never performs timezone math.

    Mirrors the display path: ``format_datetime`` emits a UTC ``data-utc``
    span that JS localizes; ``utc_date_input`` emits a UTC ``data-utc``
    input that JS localizes, and JS converts the operator's local pick to
    UTC before the server receives it.

    Args:
        label: Input field label shown to the operator.
        value: Initial UTC ``YYYY-MM-DD`` date string (e.g. from a URL
            query param or server-computed default).  ``None`` leaves the
            input blank.
        on_change: Called after each accepted change.  ``handle.value``
            already holds the new UTC string when ``on_change`` fires.
            May be a plain callable or an ``async def``; coroutines are
            scheduled automatically.
        classes: Tailwind width class (default ``w-40``).

    Returns:
        A :class:`UtcDateHandle` whose ``.value`` is always UTC or ``None``.

    Example::

        since_handle = utc_date_input("Since", value=since, on_change=refresh)
        # later:
        query(since=since_handle.value)   # UTC, ready for the server
    """
    handle = UtcDateHandle()
    handle.value = value or None

    uid = "ldui-" + uuid.uuid4().hex[:8]  # unique CSS class for cross-widget JS ref

    async def _py_handler(e: Any) -> None:
        handle.value = _parse_emitted_utc(e.args)
        await _invoke_change_callback(on_change, e)

    # Text-input handler: operator typed a local date → convert → emit UTC.
    _text_js = "(...args) => emit(args[0] ? window.testerkitLocalToUtcDate(args[0]) : '')"

    # Date-picker handler: operator picked a local date from the calendar →
    # convert → emit UTC, then also update the text input's displayed value to
    # the local date so the operator sees their pick.  We set native.value
    # directly (without dispatching a synthetic 'input' event) so Vue's
    # reactive system does not trigger the text-input's update:model-value
    # handler — avoiding a double-emit.
    _date_js = (
        "(...args) => {"
        "  var local = args[0] || '';"
        "  var utc = local ? window.testerkitLocalToUtcDate(local) : '';"
        "  emit(utc);"
        "  var native = document.querySelector('." + uid + " .q-field__native')"
        "              || document.querySelector('." + uid + " input');"
        "  if (native && local) { native.value = local; }"
        "}"
    )

    # Wrap in a native <div> so that .props('data-utc=...') becomes a real
    # HTML attribute in the DOM.  Quasar's q-input root element is a <label>;
    # arbitrary data-* props passed to it via NiceGUI are NOT forwarded to
    # the DOM — but a plain ui.element("div") IS a native element whose
    # props become attributes.  The MutationObserver sweep installed by
    # local_date_input_init_script() queries .testerkit-date-utc[data-utc] and
    # uses that attribute to look up the UTC value to convert for display.
    with ui.element("div").classes(f"testerkit-date-utc {uid}").props(f'data-utc="{value or ""}"'):
        _inp = ui.input(label, value=value or "").classes(classes)
        handle._input = _inp
        with _inp:
            with _inp.add_slot("append"):
                ui.icon("event").on("click", lambda: _date_menu.open()).classes("cursor-pointer")
            with ui.menu() as _date_menu:
                _date_picker = ui.date(value=value or None).props("mask='YYYY-MM-DD'")
                _date_picker.on("update:model-value", _py_handler, js_handler=_date_js)

        _inp.on("update:model-value", _py_handler, js_handler=_text_js)

    return handle


class StationDateHandle(UtcDateHandle):
    """Handle returned by :func:`station_date_input`: ``.value`` is the date exactly as picked
    (``YYYY-MM-DD``), or ``None`` when no date is set. It is a station day, not a UTC date."""


_STATION_DATE = re.compile(r"^(\d{4})[-/](\d{2})[-/](\d{2})$")


def parse_station_date(text: str) -> str | None:
    """A typed or picked date as ``YYYY-MM-DD``, unconverted; ``None`` for blank text.
    ``YYYY/MM/DD`` is accepted. Anything else, including a date that does not exist, raises
    ``ValueError``."""
    text = text.strip()
    if not text:
        return None
    match = _STATION_DATE.match(text)
    if match is None:
        raise ValueError(f"not a date (YYYY-MM-DD): {text!r}")
    year, month, day = (int(part) for part in match.groups())
    try:
        return date(year, month, day).isoformat()
    except ValueError as exc:
        raise ValueError(f"not a date (YYYY-MM-DD): {text!r}") from exc


def station_date_input(
    label: str,
    *,
    value: str | None = None,
    on_change: Callable[..., Any] | None = None,
    classes: str = "w-40",
) -> StationDateHandle:
    """Date input for a **station day**: ``.value`` is the date as picked or typed
    (``YYYY-MM-DD``) or ``None``, never converted by the viewer's time zone.

    Summary days are each station's local calendar date, so a Since / Until picked here is
    compared to those days as it stands (unlike :func:`utc_date_input`, which turns the
    viewer's local date into the UTC date). Text that is not yet a whole date, while typing, is
    ignored and does not fire ``on_change``.

    Args:
        label: Input field label shown to the operator.
        value: Initial ``YYYY-MM-DD`` date (e.g. from a URL query param); ``None`` leaves the
            input blank.
        on_change: Called after each accepted change; ``handle.value`` already holds the new
            date. May be a plain callable or an ``async def``.
        classes: Tailwind width class (default ``w-40``).
    """
    handle = StationDateHandle()
    handle.value = value or None

    async def _accept(e: Any, *, from_picker: bool) -> None:
        args = e.args[0] if isinstance(e.args, list) and e.args else e.args
        try:
            parsed = parse_station_date(str(args or ""))
        except ValueError:
            return  # a partial date while typing: keep the last accepted value
        handle.value = parsed
        # Keep the text box and the calendar showing the same date.
        if from_picker:
            _inp.set_value(parsed or "")
        else:
            _date_picker.set_value(parsed)
        await _invoke_change_callback(on_change, e)

    async def _from_picker(e: Any) -> None:
        await _accept(e, from_picker=True)

    async def _from_text(e: Any) -> None:
        await _accept(e, from_picker=False)

    _inp = ui.input(label, value=value or "").classes(classes)
    handle._input = _inp
    with _inp:
        with _inp.add_slot("append"):
            ui.icon("event").on("click", lambda: _date_menu.open()).classes("cursor-pointer")
        with ui.menu() as _date_menu:
            _date_picker = ui.date(value=value or None).props("mask='YYYY-MM-DD'")
            _date_picker.on("update:model-value", _from_picker)
    _inp.on("update:model-value", _from_text)
    return handle


def utc_datetime_input(
    label: str,
    *,
    value: str | None = None,
    on_change: Callable[..., Any] | None = None,
    classes: str = "w-48",
) -> UtcDateHandle:
    """Datetime text input whose ``.value`` is always a UTC ISO datetime string (or ``None``).

    Symmetric sibling of :func:`utc_date_input` for full timestamps.  Uses
    ``window.testerkitLocalToUtcDateTime`` / ``window.testerkitUtcToLocalDateTime``
    from the same JS layer injected by :func:`local_date_input_init_script`.

    The operator types or edits a local ``YYYY-MM-DDTHH:MM:SS`` value;
    the JS handler converts to UTC ISO-8601 before Python receives it.
    No calendar popup — for date-only pickers use :func:`utc_date_input`.

    Args:
        label: Input field label.
        value: Initial UTC ISO datetime string (e.g. ``"2026-01-15T00:00:00Z"``).
        on_change: Called after each accepted change.  ``handle.value`` holds
            the new UTC ISO string when called.  May be sync or async.
        classes: Tailwind width class (default ``w-48``).

    Returns:
        A :class:`UtcDateHandle` whose ``.value`` is always UTC or ``None``.
        (The handle type is shared with :func:`utc_date_input`.)

    Note:
        No page in the current TesterKit operator UI uses ``utc_datetime_input``
        end-to-end.  The conversion functions are verified in the JS layer via
        ``window.testerkitLocalToUtcDateTime`` / ``window.testerkitUtcToLocalDateTime``.
        Integrate it the same way as :func:`utc_date_input` when a full-timestamp
        filter is needed.
    """
    handle = UtcDateHandle()
    handle.value = value or None

    async def _py_handler(e: Any) -> None:
        handle.value = _parse_emitted_utc(e.args)
        await _invoke_change_callback(on_change, e)

    _inp = (
        ui.input(label, value=value or "")
        .classes(f"{classes} testerkit-datetime-utc")
        .props(f'data-utc="{value or ""}"')
    )
    handle._input = _inp
    _inp.on(
        "update:model-value",
        _py_handler,
        js_handler="(...args) => emit(args[0] ? window.testerkitLocalToUtcDateTime(args[0]) : '')",
    )
    return handle


def info_field(label: str, value: str) -> None:
    """Render a read-only label/value pair (small label on top, bold value below).

    ``value`` may be plain text or HTML — :func:`format_datetime`
    emits a ``<span class="testerkit-time">`` so the browser-local
    formatter can rewrite it on load. ``ui.html`` accepts both.
    """
    with ui.column().classes("gap-0"):
        ui.label(label).classes("text-xs text-muted")
        ui.html(value or "", sanitize=False).classes("font-semibold")


def render_no_data_card(
    container: Any,
    *,
    title: str,
    reason: str = "",
    icon: str | None = None,
    emphasis: str = "default",
) -> None:
    """Render a standardized empty-state card.

    Every list page that may have zero rows uses this so the empty
    state reads the same everywhere: a title (italic, ``text-muted`` by
    default; ``text-warn`` when ``emphasis="warning"``), an optional small
    icon, and an optional one- or two-sentence ``reason`` line in
    smaller muted text below.

    Replaces the per-page hand-rolled empty-state cards (each had
    slightly different padding, font weights, or label classes) so
    operators see one visual idiom across /channels, /events, /files,
    /uuts, /results.

    Args:
        container: The NiceGUI container (column / card / row) the
            card renders into. The caller is responsible for entering
            ``with`` the container if needed; this function uses it
            via ``with container:``.
        title: One-line title. Italic and ``text-muted`` by default,
            ``text-warn`` when ``emphasis="warning"`` (used for missing-
            directory / lost-data states distinct from "empty").
        reason: Optional supporting copy explaining the cause and a
            concrete next step. Rendered as ``text-sm text-muted`` below
            the title. Empty string skips the line.
        icon: Optional Quasar icon name (e.g. ``"memory"``,
            ``"folder"``). Rendered above the title in ``text-muted``.
        emphasis: ``"default"`` (``text-muted``) or ``"warning"`` (``text-warn``).
            Warning emphasis distinguishes "data may have been lost"
            from "nothing has been recorded yet".
    """
    title_classes = (
        "text-warn italic font-medium" if emphasis == "warning" else ("text-muted italic")
    )
    with container, ui.card().classes("w-full p-6 text-center"):
        if icon:
            ui.icon(icon).classes("text-4xl text-muted")
        ui.label(title).classes(title_classes + (" mt-2" if icon else ""))
        if reason:
            ui.label(reason).classes("text-sm text-muted")


class HeaderProblems(NamedTuple):
    """The "N with problems" chip of :func:`page_header`."""

    total: int
    active: bool
    on_click: Callable[[], Any]


def page_header(
    title: str,
    *,
    icon: str | None = None,
    badge: str | None = None,
    actions: list[tuple[str, str, Callable[[], Any]]] | None = None,
    problems: HeaderProblems | None = None,
    testid: str | None = None,
    unusable: str = "",
    beside: Callable[[], Any] | None = None,
    buttons: Callable[[], Any] | None = None,
) -> None:
    """TesterKit design-system page-header strip.

    Standard layout for the top of every list / detail page —
    icon + title on the left, optional badge, optional action
    buttons on the right. Same shape across the site so users
    learn the pattern once. ``problems`` renders the "N with problems" chip between the
    title and the actions (nothing when the count is 0); ``testid`` sets the strip's
    ``data-testid``. With ``unusable``, the actions are disabled and it says why beside them.
    ``beside`` draws more next to the title; ``buttons`` draws a page's own buttons on the right.
    """
    load_theme()
    actions = actions or []
    strip = ui.row().classes("items-center justify-between w-full")
    if testid:
        strip.props(f'data-testid="{testid}"')
    with strip:
        with ui.row().classes("items-center gap-2"):
            if icon:
                ui.icon(icon, size="18px").classes("text-muted")
            ui.label(title).classes("testerkit-title")
            if badge:
                ui.badge(badge).props("outline")
            if beside:
                beside()
        if problems is not None:
            problems_chip(problems.total, active=problems.active, on_click=problems.on_click)
        if actions:
            with ui.row().classes("items-center gap-2"):
                if unusable:
                    ui.label(unusable).classes("text-sm text-muted")
                for label, action_icon, on_click in actions:
                    button = ui.button(label, icon=action_icon, on_click=on_click).classes(
                        "testerkit-button"
                    )
                    button.props("color=primary dense")
                    button.set_enabled(not unusable)
        if buttons:
            with ui.row().classes("items-center gap-2"):
                buttons()


def filter_row(classes: str = "w-full") -> ui.row:
    """A row of filters: fields and their buttons on one line of sight, two fields in a row on a
    phone."""
    return ui.row().classes(f"testerkit-filters items-start gap-3 flex-wrap {classes}")


def refresh_button(on_click: Callable[..., Any]) -> ui.button:
    """The **Refresh** of a filter row: outlined, since it isn't the page's main action."""
    return (
        ui.button("Refresh", icon="refresh", on_click=on_click)
        .classes("testerkit-button")
        .props("outline")
    )


def stat_card(value: str, label: str, color_class: str = "text-text") -> None:
    """TesterKit stat card — big value on top, small label below.

    Uniform shape for the KPI cards used in the run-detail
    Overview tab, dashboard summaries, etc. ``value`` may be plain
    text or HTML (e.g. a :func:`format_datetime` ``<span>`` that
    the global browser-local-time sweep formats on load).
    """
    with ui.column().classes("items-start gap-0"):
        ui.html(value, sanitize=False).classes(f"testerkit-stat {color_class}")
        ui.label(label).classes("text-xs text-muted")


class _PageShell(ui.column):
    """The page shell. A ``testerkit.yaml`` that does not load, found while the page is built
    inside it, ends the page with the definition-error card (file, problem, fix) instead of a
    traceback: whatever was built before the error is cleared, and the card replaces it. The
    error is handled, so the code after the ``with`` block still runs."""

    def __exit__(self, exc_type, exc, tb):  # type: ignore[no-untyped-def]
        super().__exit__(exc_type, exc, tb)
        if isinstance(exc, ConfigError):
            with self:
                self.clear()
                config_error_card_for(exc, "definition")
            # Swallow it: re-raising would replace the card with NiceGUI's bare 500 page.
            return True
        return None


def page_layout(*, padding: str = "px-6 py-4", gap: str = "gap-3"):
    """TesterKit design-system page shell — viewport-bound flex column.

    Every page that hosts tables / scrollable panels uses this. The
    shell constrains the page area to the visible viewport (header
    excluded) so any ``data_table`` inside scrolls its own rows
    instead of pushing the rest of the page off-screen.

    Pages that flow naturally (docs, long forms) shouldn't use this
    — they should behave like a regular scrolling page.

    Usage::

        @ui.page("/results")
        def results_page():
            create_layout("Results")
            with page_layout():
                # banner, tabs, data_table, etc.
                ...
    """
    load_theme()
    return _PageShell().classes(f"testerkit-page {padding} {gap}")


def info_field_link(label: str, value: str | None, base_path: str) -> None:
    """Render a read-only label/value pair where value is a link."""
    with ui.column().classes("gap-1"):
        ui.label(label).classes("text-xs text-muted")
        if value:
            ui.link(value, f"{base_path}/{value}").classes(
                "font-semibold text-accent hover:underline"
            )
        else:
            ui.label("-").classes("font-semibold")


# ---------------------------------------------------------------------------
# Summary banner — every detail page's pinned header strip
# ---------------------------------------------------------------------------


def status_chip_classes(status: str) -> str:
    """Return the Tailwind chip classes for a display status string.

    Use after :func:`display_status` to color the badge: the input
    is the same lowercased display label (``passed``, ``running``,
    ``waiting``, etc.) the function emits.
    """
    return outcome_classes(status)


def display_status(
    *,
    started_at,
    ended_at,
    outcome: str | None,
    parent_ended_at=None,
) -> str:
    """Compute the display status from raw row fields.

    * ``Running`` — ``started_at`` set, ``ended_at`` not set.
    * No outcome, in a run that has ended (``parent_ended_at`` set) — ``Not Started``.
    * No outcome otherwise — ``Waiting``: a run or a site that has not begun. A step
      still to come has no status (:func:`status_row_fields`).
    * Otherwise — the outcome, title-cased.

    Pass ``parent_ended_at`` only for step rows; runs are top-level
    and don't have a parent.
    """
    if started_at and not ended_at and outcome != "aborted":
        if parent_ended_at is None:
            return "Running"
        outcome = outcome or "aborted"  # cut off with its run: no end
    if not outcome:
        return "Waiting" if parent_ended_at is None else "Not Started"
    return outcome.title()


def render_summary_banner(
    title: str,
    *,
    badge: str | None = None,
    fields: list[tuple[str, str, str | None]] | None = None,
    actions: list[tuple[str, str, Callable[[], Any]]] | None = None,
    sticky: bool = True,
) -> None:
    """Render the pinned header strip every detail page uses.

    Args:
        title: The big-text identifier — "Test Run Summary",
            "Station bench-01", etc.
        badge: Optional outcome label. Mapped to a Tailwind chip
            via :func:`outcome_classes`; unknown values get
            the neutral chip.
        fields: ``(label, value, link_base or None)`` triples. A
            non-empty ``link_base`` renders as a link to
            ``{link_base}/{value}``; otherwise plain text. Rows
            wrap so wide screens collapse to one line.
        actions: ``(label, icon, on_click)`` triples — buttons
            anchored to the right of the title row (Back, Edit,
            etc.). All flat+dense.
        sticky: Pin the banner to the top of the scrollable
            content area (default). Set False for non-tabbed
            pages where pinning isn't needed.
    """
    fields = fields or []
    actions = actions or []
    sticky_classes = " sticky top-0 z-10 bg-raised" if sticky else ""
    with ui.card().classes(f"w-full{sticky_classes}"):
        with ui.card_section().classes("py-2 px-3"):
            with ui.row().classes("items-center justify-between w-full"):
                with ui.row().classes("items-center gap-3"):
                    ui.label(title).classes("text-base font-semibold")
                    if badge is not None:
                        chip = outcome_classes(badge)
                        ui.label(badge.upper()).classes(
                            f"px-2 py-0.5 rounded text-xs font-medium {chip}"
                        )
                if actions:
                    with ui.row().classes("items-center gap-1"):
                        for label, icon, on_click in actions:
                            ui.button(label, icon=icon, on_click=on_click).classes(
                                "testerkit-button"
                            ).props("flat dense")

        if fields:
            with ui.card_section().classes("py-2 px-3"):
                with ui.row().classes("flex-wrap gap-x-10 gap-y-2 w-full"):
                    for label, value, link_base in fields:
                        if link_base:
                            info_field_link(label, value or "", link_base)
                        else:
                            info_field(label, value or "")


def render_empty_card(container: Any, title: str, message: str) -> None:
    """Render an empty-state card with title and message."""
    with container:
        with ui.card().classes("w-full"):
            ui.label(title).classes("text-lg font-semibold mb-4")
            ui.label(message).classes("text-muted italic")


def render_skeleton(container: Any, height: str = "h-32") -> None:
    """Drop a Tailwind-pulse skeleton into container.

    Call before issuing any data fetch so the user sees the layout
    shape immediately. Caller clears + replaces when real data lands.
    """
    container.clear()
    with container, ui.card().classes("w-full"), ui.card_section():
        ui.element("div").classes(f"animate-pulse bg-sunken rounded {height} w-full")


# Sentinel values that mean "no filter active" — these never get
# written to the URL even when the widget holds them. Both ``0`` (int)
# and ``"0"`` (str) are listed because filter widgets vary: ``ui.input``
# returns str, ``ui.number`` / ``ui.select`` may return int. Treating
# both as the same "no limit / default" sentinel keeps the URL clean
# regardless of which widget the filter is wired to. NB: this means
# operators cannot filter on a literal value of zero — fine for every
# filter shipped today (limits are 1..10000, no zero-valued IDs are
# user-facing), but worth re-evaluating if a future page introduces a
# meaningful zero filter.
_URL_STATE_OMIT_VALUES: tuple[Any, ...] = (None, "", "(any)", "All", 0, "0")


def subscribe_with_refresh(
    event_store: Any,
    event_types: list[str],
    refresh: Callable[[], Any],
    *,
    debounce_seconds: float = 0.25,
    replay: str = "none",
    run_id: UUID | None = None,
    session_id: UUID | None = None,
    drawn_at: datetime | None = None,
) -> Callable[[], None]:
    """Subscribe to ``event_types`` and debounce-call ``refresh`` on each.

    Replaces ``ui.timer(seconds, refresh)`` polling on pages where
    a fresh-state cue is event-driven. Coalesces bursts (a multi-site
    session fires N RunStarted events back-to-back) so ``refresh``
    runs at most once per ``debounce_seconds`` instead of per event.

    Args:
        event_store: A :class:`testerkit.data.event_store.EventStore`
            instance scoped to the same results dir the page reads.
        event_types: Event type strings the page cares about, e.g.
            ``["run.started", "run.ended"]``. One subscription per
            type — single-type filter on the EventStore side avoids
            piping every event through the UI thread just to drop it.
        refresh: Callable with no args; the page's existing refresh
            function. Runs on the NiceGUI event loop (safe to mutate
            UI state).
        debounce_seconds: Minimum gap between successive ``refresh``
            calls. Default 0.25s — fast enough to feel live, slow
            enough that a 50-event burst lands as one refresh.
        replay: The store's catch-up strategy on subscribe. The default
            ``"none"`` hears only new events (a page that has just drawn
            itself has no use for history); ``"matching"`` replays every
            past matching event, which is unbounded on a long-lived store.
        run_id: Scope the subscription to one run's events.
        session_id: Scope the subscription to one session's events.
        drawn_at: When the page took its snapshot (capture ``datetime.now(UTC)``
            BEFORE the first draw). The subscription then replays only events
            received since that instant, so an event landing between the draw
            and this call still triggers a refresh. Bounded by the draw-to-
            subscribe gap, never by history. Overrides ``replay``.

    Returns:
        Unsubscribe callable. The page should call it on disconnect
        to release the subscriptions and the pending timer.
    """
    import asyncio as _asyncio  # used by loop.call_later in _on_event
    import time as _time

    from testerkit.ui.shared.event_binding import ui_subscribe

    # Capture the NiceGUI client at subscription time (inside the page handler).
    # Used to restore slot context when scheduling async refresh from background
    # threads (EventStore callbacks). Without this, ui.run_javascript raises
    # "slot stack is empty" because ensure_future creates a context-free Task.
    _client: Any = None
    try:
        from nicegui import context as _ctx

        _client = _ctx.client
    except RuntimeError:
        pass

    state: dict[str, Any] = {"last_run": 0.0, "pending": False, "closed": False, "timer": None}
    tasks: set[_asyncio.Task[Any]] = set()
    loop = _asyncio.get_event_loop()

    def _start(make: Callable[[], Coroutine[Any, Any, Any]]) -> None:
        """Run one async refresh as a task on the subscribe-time loop, cancelled on teardown."""
        if state["closed"]:
            return
        task = loop.create_task(make(), name="subscribe_with_refresh")
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def _trigger() -> None:
        if state["closed"]:
            return
        state["pending"] = False
        state["last_run"] = _time.monotonic()
        try:
            if inspect.iscoroutinefunction(refresh):
                if _client is not None:
                    # Wrap in captured client context so ui.run_javascript works.
                    # call_soon_threadsafe is safe from both event-loop and
                    # background-thread callers.
                    async def _in_ctx() -> None:
                        with _client:
                            await refresh()

                    loop.call_soon_threadsafe(_start, _in_ctx)
                else:
                    # No NiceGUI context (tests, CLI). Best-effort schedule.
                    loop.call_soon_threadsafe(_start, refresh)
            else:
                # Sync refresh: call directly.
                refresh()
        except Exception:  # noqa: BLE001 — never let a broken refresh kill the subscription
            pass

    def _on_event(_evt: dict) -> None:
        if state["closed"]:
            return
        now = _time.monotonic()
        gap = now - state["last_run"]
        if gap >= debounce_seconds:
            _trigger()
            return
        if state["pending"]:
            return
        # Schedule a deferred refresh that lands at the end of the
        # debounce window, so a burst collapses to one tick.
        state["pending"] = True
        delay = debounce_seconds - gap
        state["timer"] = loop.call_later(delay, _trigger)

    unsubs: list[Callable[[], None]] = []
    for event_type in event_types:
        unsubs.append(
            ui_subscribe(
                event_store,
                _on_event,
                event_type=event_type,
                run_id=run_id,
                session_id=session_id,
                since=drawn_at,
                replay="matching" if drawn_at is not None else replay,
            )
        )

    def _cleanup() -> None:
        state["closed"] = True
        if state["timer"] is not None:
            state["timer"].cancel()
        for task in list(tasks):
            task.cancel()
        for unsub in unsubs:
            try:
                unsub()
            except Exception:  # noqa: BLE001
                pass

    # Auto-unsubscribe when this client (page) disconnects — fires on
    # tab close AND on internal navigation away from the page (after
    # reconnect_timeout). Without this, every page navigation leaks
    # event subscribers; over a session, each event fires N stale
    # callbacks pointing at deleted UI elements.
    # Only registers if called from inside a NiceGUI page handler;
    # in tests / non-UI contexts the cleanup callable is the
    # caller's responsibility.
    try:
        from nicegui import context as _ctx

        _ctx.client.on_disconnect(_cleanup)
        _ctx.client.on_delete(_cleanup)
    except RuntimeError:
        # No client context (test, background thread, etc.). Caller
        # uses the returned _cleanup directly.
        pass

    return _cleanup


def multi_select_filter(
    label: str,
    options: list[str] | dict[str, str],
    value: list[str] | str | None,
    on_change: Callable[[list[str]], Any],
    *,
    placeholder: str = "All",
    classes: str = "w-56",
) -> ui.select:
    """Canonical filter widget — multi-select, autocomplete, chip display.

    Every filter on every page goes through this helper. Single-
    select dropdowns and free-text inputs for facets that have a
    known value set are an anti-pattern: an operator can't pick
    "Phase=production AND Phase=qual" with a single-select, and
    typing a free-text value invites typos.

    Quasar's ``q-select`` with ``multiple use-chips with-input``:

    * **Multi-select** — pick zero, one, or many values. The
      callback receives the *list* (empty list = "no filter,
      match all").
    * **Filter-while-typing** — operator types to narrow the
      dropdown ("dmm" filters to dmm-prefixed options).
    * **Chip display** — selected values render as removable
      chips inside the input so the operator sees their picks
      at a glance.

    Args:
        label: Field label shown above the input.
        options: Either a flat list of value strings, or a
            ``{value: display_label}`` map for human-readable
            labels with raw values still queryable.
        value: Initial selection — list of values, single string,
            or None.
        on_change: Callback receiving the selected list. Empty
            list means "no filter applied"; the page should pass
            ``None`` to its query method in that case.
        placeholder: Empty-state hint inside the input.
        classes: Tailwind class string for sizing. Default ``w-56``.

    Returns:
        The underlying ``ui.select`` so callers can attach extra
        bindings if needed (rarely).
    """
    if isinstance(value, str):
        initial: list[str] = [value] if value else []
    elif value is None:
        initial = []
    else:
        initial = list(value)

    def hint(chosen: list[str]) -> str:
        # A space keeps the line, so that the table below does not move.
        return "\u00a0" if chosen else placeholder

    def changed(e: events.ValueChangeEventArguments) -> Any:
        chosen = list(e.value or [])
        sel.props(f'hint="{hint(chosen)}"')
        return on_change(chosen)  # NiceGUI awaits what an async callback gives

    sel = (
        ui.select(
            options,  # type: ignore[arg-type]
            multiple=True,
            value=initial,
            label=label,
            with_input=True,
            on_change=changed,
        )
        .classes(f"testerkit-multi {classes}")
        .props(f'use-chips clearable hint="{hint(initial)}"')
    )
    return sel


def push_url_state(path: str, params: dict[str, Any], *, keep: Collection[str] = ()) -> None:
    """Mirror filter state into the URL via ``history.replaceState``.

    Single source of truth for "page filter changed → reflect in
    URL". Used by every page with filters so deep links are
    bookmarkable and shareable.

    ``params`` keys map to query-string keys; values are either a
    bare scalar or a list. Sentinel "no-filter" values
    (``None``, empty string, ``"(any)"``, ``"All"``, ``0``) are
    omitted from the URL so a default-state page stays at its bare
    URL instead of carrying noise.

    List values render as repeated keys (``?k=a&k=b``) — matching
    FastAPI's ``query_params.getlist`` decoding so the page can
    round-trip multi-value filters cleanly.

    ``keep`` names keys whose no-filter values (``"0"``, ``0``) are still written, for a
    switch whose off position is itself a choice (the Launch page's ``mock=0``).
    """
    parts: list[str] = []
    for key, value in params.items():
        if isinstance(value, (list, tuple)):
            for item in value:
                if item in _URL_STATE_OMIT_VALUES and key not in keep:
                    continue
                parts.append(f"{quote(key)}={quote(str(item))}")
        else:
            if value in _URL_STATE_OMIT_VALUES and key not in keep:
                continue
            parts.append(f"{quote(key)}={quote(str(value))}")

    qs = "&".join(parts)
    new_url = f"{path}{'?' + qs if qs else ''}"
    ui.run_javascript(f"history.replaceState(null, '', {json.dumps(new_url)})")


_LIVE_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-pass-soft text-pass"
_OPEN_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-warn-soft text-warn"
_IDLE_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-sunken text-muted"
_CLOSED_CLS = "px-2 py-0.5 rounded text-xs font-semibold bg-sunken text-muted"


class LiveBadge:
    """Live indicator driven by channel lifecycle and sample activity.

    Follows the live-UI rule (``docs/_internal/explorations/live-ui-pattern.md``):
    the state setters write only plain Python fields, so they are safe to
    call from any thread — a background Flight reader or an event callback —
    while a ``ui.timer`` on the UI loop is the only code that renders. Four
    states, recomputed each tick:

    - ``● live``   — started, samples arriving within ``idle_after`` seconds.
    - ``◐ open``   — started, not closed, but no recent sample (the channel
      is open but quiet — distinct from never having started).
    - ``○ closed`` — the channel or its session has closed; terminal.
    - ``○ idle``   — nothing known yet (no start, no samples).

    Usage::

        badge = LiveBadge()                       # renders itself in place
        channel_data(ch_id).subscribe(lambda s: badge.ping())
        # lifecycle from channel.started / channel.ended events:
        badge.mark_started(); badge.mark_closed()
    """

    def __init__(self, *, idle_after: float = 5.0) -> None:
        self._idle_after = idle_after
        self._last_sample: float | None = None
        self._started = False
        self._closed = False
        self._label = ui.label()
        self._render()
        # The only renderer — runs on the UI loop, auto-cancelled on disconnect.
        ui.timer(1.0, self._render)

    def ping(self) -> None:
        """Register a received sample (thread-safe: plain field write)."""
        self._last_sample = time.monotonic()

    def mark_started(self) -> None:
        """Lifecycle: channel is open — a (re)start clears a prior close."""
        self._started = True
        self._closed = False

    def mark_closed(self) -> None:
        """Lifecycle: ``channel.ended`` / session ended — terminal."""
        self._closed = True

    def _fresh(self) -> bool:
        return self._last_sample is not None and (
            time.monotonic() - self._last_sample < self._idle_after
        )

    def _render(self) -> None:
        if self._closed:
            text, cls = "○ closed", _CLOSED_CLS
        elif self._fresh():
            text, cls = "● live", _LIVE_CLS
        elif self._started:
            text, cls = "◐ open", _OPEN_CLS
        else:
            text, cls = "○ idle", _IDLE_CLS
        if self._label.text != text:
            self._label.text = text
            self._label.classes(replace=cls)


def _format_range(r: dict[str, Any], unit: str = "") -> str:
    """Format a low/high range dict as a human-readable string."""
    u = r.get("unit") or unit
    rmin, rmax = r.get("low"), r.get("high")
    if rmin is not None and rmax is not None:
        return f"{rmin}–{rmax} {u}".strip()
    if rmin is not None:
        return f"≥ {rmin} {u}".strip()
    if rmax is not None:
        return f"≤ {rmax} {u}".strip()
    return ""


def _accuracy_words(accuracy: dict[str, Any], unit: str) -> str:
    parts = []
    if accuracy.get("pct_reading") is not None:
        parts.append(f"±{accuracy['pct_reading']}% of reading")
    if accuracy.get("pct_range") is not None:
        parts.append(f"±{accuracy['pct_range']}% of range")
    if accuracy.get("absolute") is not None:
        parts.append(f"±{accuracy['absolute']} {accuracy.get('unit') or unit}".strip())
    return f"accuracy {' '.join(parts)}" if parts else ""


def _resolution_words(resolution: dict[str, Any], unit: str) -> str:
    if resolution.get("digits") is not None:
        return f"{resolution['digits']} digits"
    if resolution.get("bits") is not None:
        return f"{resolution['bits']}-bit"
    if resolution.get("value") is not None:
        return f"resolution {resolution['value']} {resolution.get('unit') or unit}".strip()
    return ""


def _condition_words(condition: dict[str, Any]) -> str:
    """What a band's condition names: one value, a list of values, or a range."""
    unit = condition.get("unit") or ""
    if condition.get("value") is not None:
        return f"{format_number(condition['value'])} {unit}".strip()
    if condition.get("values"):
        found = ", ".join(str(format_number(v)) for v in condition["values"])
        return f"{found} {unit}".strip()
    return _format_range(condition)


def _when_words(when: dict[str, Any]) -> str:
    """The conditions a band holds under: ``temperature 85, load 0.1–1 A``."""
    parts = []
    for name, value in when.items():
        words = _condition_words(value) if isinstance(value, dict) else value
        parts.append(f"{name} {words}")
    return f"at {', '.join(parts)}" if parts else ""


def value_words(entry: dict[str, Any], unit: str = "") -> str:
    """Everything one signal, condition, control, attribute or band says, each number with
    its unit, on one line."""
    unit = entry.get("unit") or unit
    parts = [_when_words(entry.get("when") or {})]
    for key in ("low", "nominal", "high", "typical", "value"):
        if entry.get(key) is not None:
            word = "" if key == "value" else f"{key} "
            parts.append(f"{word}{entry[key]} {unit}".strip())
    if entry.get("range"):
        parts.append(_format_range(entry["range"], unit))
    if entry.get("options"):
        parts.append(f"{', '.join(str(o) for o in entry['options'])} {unit}".strip())
    if entry.get("default") is not None:
        parts.append(f"default {entry['default']} {unit}".strip())
    if entry.get("accuracy"):
        parts.append(_accuracy_words(entry["accuracy"], unit))
    if entry.get("resolution"):
        parts.append(_resolution_words(entry["resolution"], unit))
    if entry.get("qualifier"):
        parts.append(str(entry["qualifier"]))
    return " · ".join(p for p in parts if p)


def render_capability_detail(cap: dict[str, Any]) -> None:
    """Render a capability's signals, conditions, controls, attributes and bands, one line each.

    Args:
        cap: A part characteristic or instrument capability, as ``model_dump(mode="json")``.
    """
    unit = cap.get("unit") or ""

    def line(text: str, indent: str = "ml-2") -> None:
        ui.label(text).classes(f"text-sm font-mono break-words max-w-full {indent}")

    def bands(found: list[dict[str, Any]], own: str, indent: str) -> None:
        for band in found:
            line(value_words(band, own), indent)

    for section in ("signals", "conditions", "controls", "attributes"):
        entries = cap.get(section) or {}
        if not entries:
            continue
        ui.label(section.capitalize()).classes("text-xs text-muted font-semibold mt-2")
        for name, entry in entries.items():
            own = entry.get("unit") or (entry.get("range") or {}).get("unit") or unit
            line(" · ".join(filter(None, (name, value_words(entry, own)))))
            bands(entry.get("bands") or [], own, "ml-6")
    if cap.get("bands"):
        ui.label("Bands").classes("text-xs text-muted font-semibold mt-2")
        bands(cap["bands"], unit, "ml-2")


# ---------------------------------------------------------------------------
# Table helpers — reduce boilerplate for styled Quasar tables
# ---------------------------------------------------------------------------

STICKY_TABLE_CSS = """
.testerkit-sticky-table {
    overflow: auto;
}
.testerkit-sticky-table tr th {
    position: sticky;
    top: 0;
    z-index: 2;
    background: var(--tk-surface-raised);
}
"""


def table_col(
    name: str,
    label: str = "",
    *,
    width: str | None = None,
    align: str = "left",
) -> dict:
    """Build a column definition dict for ``ui.table``."""
    col: dict[str, Any] = {
        "name": name,
        "label": label or name.title(),
        "field": name,
        "align": align,
    }
    if width:
        col["style"] = f"width: {width}"
    return col


def table_cell_slot(table: ui.table, col: str, css_class: str) -> None:
    """Add a simple styled cell slot to a table.

    For cells that just wrap the value in a ``<span class="...">``::

        table_cell_slot(table, "time", "cell-muted")
    """
    table.add_slot(
        f"body-cell-{col}",
        f"""
        <q-td :props="props">
            <span class="{css_class}">{{{{ props.value }}}}</span>
        </q-td>
    """,
    )


def testerkit_table(
    columns: list[dict],
    rows: list[dict] | None = None,
    *,
    row_key: str = "idx",
    per_page: int = 5,
) -> ui.table:
    """Create a dense flat table with standard testerkit styling.

    Pass ``per_page=0`` to show all rows (no pagination limit).
    """
    load_theme()
    pagination = {"rowsPerPage": 0} if per_page == 0 else {"rowsPerPage": per_page}
    return (
        ui.table(
            columns=columns,
            rows=rows or [],
            row_key=row_key,
            pagination=pagination,
        )
        .classes("w-full testerkit-table")
        .props("dense flat hide-pagination")
    )


def attach_status_chip(
    table: ui.table,
    column: str = "status",
    *,
    with_prompt_badge: bool = False,
    unseen: str = "",
) -> None:
    """Render a colored chip for any table column whose value is a
    display status (``passed``, ``running``, ``waiting``, …).

    Each row in the table needs two fields:

    * ``<column>`` — the human-readable status label
      (e.g. ``"Passed"``, ``"Running"``)
    * ``<column>_class`` — the Tailwind classes from
      :func:`status_chip_classes`

    Use :func:`status_row_fields` to build both at once.

    When ``with_prompt_badge=True``, the cell also renders a ``warn``
    bell + numeric badge to the right of the chip whenever the row
    carries ``prompt_count > 0``. The bell is clickable: it navigates
    straight to ``/results/{full_run_id}`` so the operator can answer
    the prompt in one click without first opening the run detail
    page. Adds a fourth required row field:

    * ``full_run_id`` — the UUID of the run, used for the ``Go``
      target. Bell renders only when the row also has ``prompt_count
      > 0``; a row with ``prompt_count == 0`` keeps the original
      chip-only layout.

    A row whose label is empty has no chip; ``unseen`` is the text a screen reader gets
    in its place.
    """
    # Vue's mustache ``{{ ... }}`` collides with ``str.format``'s
    # placeholder syntax — ``.format()`` would collapse the doubles
    # to single braces and Vue would never interpolate. Build the
    # template via concat so the mustaches reach Vue intact.
    chip = (
        f'<span v-if="props.value" :class="props.row.{column}_class" '
        'class="px-2 py-0.5 rounded text-xs font-medium">'
        "{{ props.value }}"
        "</span>"
        f'<span v-else class="sr-only">{unseen}</span>'
    )
    if with_prompt_badge:
        badge = (
            '<a v-if="props.row.prompt_count > 0" '
            ':href="`/results/${props.row.full_run_id}`" '
            'class="inline-flex items-center gap-1 ml-2 text-warn '
            'hover:text-warn cursor-pointer" '
            'title="Operator prompt waiting — click to answer">'
            '<q-icon name="notification_important" size="xs"/>'
            '<span v-if="props.row.prompt_count > 1" '
            'class="text-xs font-medium">{{ props.row.prompt_count }}</span>'
            "</a>"
        )
        template = f'<q-td :props="props">{chip}{badge}</q-td>'
    else:
        template = f'<q-td :props="props">{chip}</q-td>'
    table.add_slot(f"body-cell-{column}", template)


def status_row_fields(
    *,
    started_at,
    ended_at,
    outcome: str | None,
    parent_ended_at=None,
    column: str = "status",
) -> dict[str, str]:
    """Build the ``<column>`` + ``<column>_class`` fields for a step's row.

    One call covers what every row needs to render through
    :func:`attach_status_chip` — the human label and its color
    classes, computed via :func:`display_status` and
    :func:`status_chip_classes` so the rest of the codebase doesn't
    repeat the lookup. A step still to come, in a run that is going, has an empty label.
    """
    if not (started_at or outcome or parent_ended_at):
        return {column: "", f"{column}_class": ""}
    label = display_status(
        started_at=started_at,
        ended_at=ended_at,
        outcome=outcome,
        parent_ended_at=parent_ended_at,
    )
    return {
        column: label,
        f"{column}_class": status_chip_classes(label),
    }


TableSort = tuple[str, bool]
"""A sorted column's name and whether it is descending."""


def table_sort(table: ui.table) -> TableSort | None:
    """The sort the viewer chose on a :func:`data_table`; ``None`` for the default order."""
    by = table.pagination.get("sortBy")
    return (str(by), bool(table.pagination.get("descending"))) if by else None


def sort_from_url(column: str, direction: str, allowed: Collection[str]) -> TableSort | None:
    """``?sort=<column>&dir=asc|desc``; ``None`` for a column that does not sort."""
    return (column, direction == "desc") if column in allowed else None


def sort_url_params(sort: TableSort | None) -> dict[str, str]:
    """A sort as :func:`push_url_state` takes it."""
    column, descending = sort or ("", False)
    return {"sort": column, "dir": ("desc" if descending else "asc") if column else ""}


def data_table(
    columns: list[dict],
    rows: list[dict],
    *,
    row_key: str,
    on_row_click: Callable[[dict], Any] | None = None,
    time_columns: list[str] | None = None,
    total_rows: int | None = None,
    fetch_page: Callable[[int, int, TableSort | None], tuple[list[dict], int]] | None = None,
    sort: TableSort | None = None,
    on_sort: Callable[[TableSort | None], None] | None = None,
) -> ui.table:
    """Canonical TesterKit table — every list view goes through this.

    Always fills the available content area, scrolls internally with
    a sticky header, and uses Quasar's virtual-scroll for large
    datasets. The page (or tab panel) just needs to be a flex
    column — global.css makes every ``.q-page`` exactly that, so
    callers don't need to set up any container plumbing.

    Single shared component: any improvement here — chip filters,
    row-detail panels, column visibility menu, export, etc. — lands
    everywhere at once. Page authors don't choose layout, they pick
    columns + rows.

    Args:
        columns: Quasar q-table column defs.
        rows: Row dicts.
        row_key: Unique-per-row column name.
        on_row_click: Optional ``(row_dict) -> None`` callback. The
            wrapper handles Quasar event-args unwrapping.
        time_columns: Names of columns whose cell values are HTML
            from :func:`format_datetime` (i.e. ``<span class="testerkit-time">``
            wrappers). Quasar renders cells as text by default, so
            we install a ``v-html`` body-cell slot for these so the
            global browser-local-time sweep can pick them up.

    With ``fetch_page``, a click on a sortable heading sorts all rows: it is called with
    ``(page, rows_per_page, sort)`` and a new sort starts at page 1. ``sort`` is the one
    the table opens with; ``on_sort`` is told each new one.

    Returns the underlying ``ui.table`` so callers can attach extra
    slots (badge cells, etc.) when needed.
    """
    # Server-side pagination per the Quasar QTable contract:
    # https://quasar.dev/vue-components/table/#server-side-pagination
    # https://nicegui.io/documentation/table
    #
    # ``pagination`` carries ``page`` / ``rowsPerPage`` /
    # ``rowsNumber``. Setting ``rowsNumber`` flips QTable into
    # server-side mode — the @request event fires on every page /
    # rows-per-page / sort change, and we re-fetch from the daemon.
    #
    # Two modes:
    #   * ``fetch_page`` provided → true server-side pagination.
    #     ``rows`` is the first page; later pages come from the
    #     callback ``(page, rows_per_page, sort) -> (rows, total)``.
    #   * ``fetch_page`` None → client-side pagination over ``rows``;
    #     ``total_rows`` (if passed) seeds the footer's "of N".
    load_theme()
    pagination: dict[str, Any] = {"page": 1, "rowsPerPage": 50}
    if sort is not None:
        pagination["sortBy"], pagination["descending"] = sort
    if total_rows is not None:
        pagination["rowsNumber"] = int(total_rows)
    elif fetch_page is not None:
        pagination["rowsNumber"] = len(rows)  # placeholder until first request
    table = (
        ui.table(
            columns=columns,
            rows=rows,
            row_key=row_key,
            pagination=pagination,
        )
        .classes("w-full flex-1 testerkit-data-table")  # global.css has its smallest height
        .props("flat bordered :rows-per-page-options='[10, 25, 50, 100, 0]'")
    )

    if fetch_page is not None:

        def _on_request(e: Any) -> None:
            """Fire on page / rows-per-page / sort change."""
            new_p = dict(e.args.get("pagination", {}))
            page = int(new_p.get("page", 1) or 1)
            rpp = int(new_p.get("rowsPerPage", 50) or 50)
            by = new_p.get("sortBy")
            new_sort = (str(by), bool(new_p.get("descending"))) if by else None
            resorted = new_sort != table_sort(table)
            if resorted:
                page = new_p["page"] = 1
            try:
                page_rows, total = fetch_page(page, rpp, new_sort)
            except Exception:  # noqa: BLE001 — keep table responsive on transient daemon errors
                return
            new_p["rowsNumber"] = int(total)
            table.pagination.update(new_p)
            table.update_rows(page_rows)
            if resorted and on_sort is not None:
                on_sort(new_sort)

        table.on("request", _on_request)

    for col in time_columns or ():
        table.add_slot(
            f"body-cell-{col}",
            '<q-td :props="props"><span v-html="props.value"></span></q-td>',
        )

    if on_row_click is not None:
        table.on(
            "row-click",
            lambda e, cb=on_row_click: cb(e.args[1]),
            # a click in a row's selection cell ticks the row; it does not open it
            js_handler=(
                "(evt, row, index) => {"
                " if (evt.target.closest('td.q-table--col-auto-width')) return;"
                " emit(evt, row, index); }"
            ),
        )
    return table


# ---------------------------------------------------------------------------
# Definition files that did not load — list-page rows, chip, status cell, card
# ---------------------------------------------------------------------------

_PROBLEMS_FILTER_VALUE = "problems"
_STATUS_SLOT_TEMPLATE = """
<q-td :props="props">
    <span v-if="props.value === 'error'" class="text-fail font-semibold">
        <q-icon name="warning" size="xs" class="q-mr-xs" />Error
    </span>
    <span v-else-if="props.value === 'ok'" class="text-pass">
        <q-icon name="check_circle" size="xs" class="q-mr-xs" />OK
    </span>
    <q-chip v-else dense square
        :class="props.value === 'observed_only' ? 'bg-warn text-on-accent' : 'bg-sunken text-text'">
        {{ props.value === 'observed_only' ? 'Observed' : 'Configured' }}
    </q-chip>
</q-td>
"""


def problems_filter_active(status: str) -> bool:
    """True when the page URL carries ``?status=problems``."""
    return status == _PROBLEMS_FILTER_VALUE


def problems_filter_state(active: bool) -> str:
    """The ``status`` value to mirror into the URL (empty omits it)."""
    return _PROBLEMS_FILTER_VALUE if active else ""


def problems_toggle_url(path: str, *, problems_only: bool, filter: str = "All") -> str:
    """The page URL with the ``?status=problems`` filter switched on or off."""
    params = []
    if not problems_only:
        params.append(f"status={_PROBLEMS_FILTER_VALUE}")
    if filter != "All":
        params.append(f"filter={filter}")
    return path + ("?" + "&".join(params) if params else "")


def problem_one_line(problem: ConfigProblem) -> str:
    """The first line of the problem, prefixed with its field."""
    first = problem.problem.splitlines()[0] if problem.problem else ""
    first = first.replace("Extra inputs are not permitted", "unknown key")
    return f"{problem.field}: {first}" if problem.field else first


def with_problem_columns(
    columns: list[dict], *, status_field: str, has_problems: bool
) -> list[dict]:
    """Add the Status (if missing) and Problem columns; only when some file has problems."""
    if not has_problems:
        return columns
    result = list(columns)
    if not any(col["field"] == status_field for col in result):
        result.insert(
            0,
            {
                "name": status_field,
                "label": "Status",
                "field": status_field,
                "align": "left",
                "sortable": True,
            },
        )
    result.append({"name": "problem", "label": "Problem", "field": "problem", "align": "left"})
    return result


def problem_table_rows(
    problems: list[ConfigProblem],
    columns: list[dict],
    *,
    status_field: str,
    id_field: str = "id",
) -> list[dict]:
    """One row per broken file: name from its file name, a one-line problem, "—" elsewhere."""
    rows = []
    for problem in problems:
        row: dict[str, Any] = {col["field"]: "—" for col in columns}
        row[id_field] = problem.id
        row[status_field] = "error"
        path = _project_relative(problem.file)
        row["problem"] = f"{_problem_location(problem)}: {problem_one_line(problem)}"
        row["row_key"] = path
        rows.append(row)
    return rows


def _project_relative(file: str) -> str:
    """*file* relative to the project folder, or as given outside it."""
    path, root = Path(file), served_project_root()
    return str(path.relative_to(root)) if path.is_relative_to(root) else file


def _problem_location(problem: ConfigProblem) -> str:
    """The project-relative file, with the line when the problem has one."""
    path = _project_relative(problem.file)
    return f"{path}:{problem.line}" if problem.line else path


def definition_problem_lines(problems: list[ConfigProblem], *, kind: str | None = None) -> None:
    """One line per broken file, on a page that carries on with the files that loaded.

    With *kind*, a definition left out because of another file is named too.
    """
    for problem in problems:
        file = Path(problem.file)
        other = kind is not None and (
            file.stem != problem.id or detect_file_type(file) not in (kind, None)
        )
        left_out = f"{kind} {problem.id} is left out: " if other else ""
        with ui.row().classes("items-center gap-2 no-wrap"):
            ui.icon("warning").classes("text-fail")
            ui.label(
                f"Error: {left_out}{_problem_location(problem)}: {problem_one_line(problem)}"
            ).classes("text-sm text-fail")


def with_row_keys(rows: list[dict], id_field: str) -> list[dict]:
    """Give every row a unique ``row_key``: a problem row's is its file path, others' their id."""
    return [{**row, "row_key": row.get("row_key", row[id_field])} for row in rows]


def status_cell_slot(table: ui.table, field: str) -> None:
    """Render the status column: icon + word for Error / OK, chips for provenance values."""
    table.add_slot(f"body-cell-{field}", _STATUS_SLOT_TEMPLATE)


def problems_chip(count: int, *, active: bool, on_click: Callable[[], Any]) -> ui.button | None:
    """Header chip "⚠ N with problems"; clicking toggles the ``?status=problems`` filter.

    Renders nothing (returns ``None``) when no file has problems.
    """
    if count == 0:
        return None
    chip = (
        ui.button(f"⚠ {count} with problems", on_click=lambda _e: on_click())
        .classes("testerkit-button")
        .props(
            "dense no-caps " + ("unelevated color=negative" if active else "outline color=negative")
        )
    )
    chip.props('data-testid="problems-chip"')
    return chip


# The list page that shows each kind of definition file; assets list on the Instruments page.
_LIST_PAGE_BY_KIND = {
    "station": "/stations",
    "part": "/parts",
    "fixture": "/fixtures",
    "sequence": "/sequences",
    "profile": "/profiles",
    "instrument": "/instruments",
    "asset": "/instruments",
}


def problems_list_link(file: str) -> str | None:
    """The list page's ``?status=problems`` URL for the kind of *file*, if it has one."""
    page = _LIST_PAGE_BY_KIND.get(detect_file_type(Path(file)) or "")
    return f"{page}?status={_PROBLEMS_FILTER_VALUE}" if page else None


def render_match_findings(
    notes: Sequence[str], problems: Sequence[str], unchecked: Sequence[str]
) -> None:
    """A station's match notes, band gaps and unchecked points (Y218 (31), Y313)."""
    for label, texts, color in (
        ("Notes", notes, "text-text"),
        ("Gaps", problems, "text-fail"),
        ("Can't check", unchecked, "text-warn"),
    ):
        if texts:
            ui.label(f"{label}:").classes("text-xs text-muted mt-1")
            for text in texts:
                ui.label(text).classes(f"text-xs {color}")


def render_definition_error(exc: ConfigError) -> None:
    """A page that needs a definition which did not load: the error card instead of the page."""
    with _framed():
        config_error_card_for(exc, "definition")


def _framed():
    """The page's frame, or a column inside the frame the caller is already in."""
    slot = ui.context.slot
    element: ui.element | None = slot.parent
    while element is not None:
        if "testerkit-page" in element.classes:
            return ui.column().classes("w-full gap-3")
        element = element.parent_slot.parent if element.parent_slot else None
    return page_layout()


def config_error_card_for(exc: ConfigError, name: str) -> None:
    """:func:`config_error_card` for the ``ConfigError`` a detail page caught loading *name*."""
    config_error_card([ConfigProblem.from_error(exc, exc.file or Path(name))])


def config_error_card(problems: list[ConfigProblem]) -> None:
    """Error card for a definition file that did not load: file, field, problem, fix."""

    def _field(label: str, value: str) -> None:
        with ui.column().classes("gap-0"):
            ui.label(label).classes("text-xs text-muted")
            ui.label(value).classes("font-semibold whitespace-pre-wrap")

    with ui.card().classes("w-full p-6").props('data-testid="config-error-card"'):
        with ui.row().classes("items-center gap-2"):
            ui.icon("warning").classes("text-fail")
            ui.label("This definition file did not load").classes("text-lg font-semibold")
        for problem in problems:
            with ui.column().classes("gap-2 mt-2"):
                _field("File", f"{problem.file}:{problem.line}" if problem.line else problem.file)
                if problem.field:
                    _field("Field", problem.field)
                _field("Problem", problem.problem)
                if problem.fix:
                    _field("Fix", problem.fix)
        links = {link for p in problems if (link := problems_list_link(p.file))}
        for link in sorted(links):
            ui.link("Show the files with problems", link).classes("text-accent hover:underline")


# ---------------------------------------------------------------------------
# InstrumentToggle — connect/disconnect button for an instrument role
# ---------------------------------------------------------------------------


# What connecting an instrument from a page can say no with: shown to the operator.
_CONNECT_ERRORS = (ResourceInUse, ReservationError, OSError, RuntimeError, ValueError, KeyError)


_GONE_CHECK_SECONDS = 2.0


def _gone_sessions(event_store: Any, session_ids: set[str]) -> set[str]:
    """Those of *session_ids* that hold nothing any more: every process that ran it is dead,
    or, with no process on record here, its end is in the events."""
    gone: set[str] = set()
    for session_id in session_ids:
        try:
            running = session_running(event_store.events_dir, session_id)
            if running is False or (
                running is None
                and event_store.events(session_id=uuid.UUID(session_id), event_type="session.ended")
            ):
                gone.add(session_id)
        except (FlightQueryError, OSError, ValueError) as exc:
            logger.debug("Cannot tell whether session %s is over: %s", session_id, exc)
    return gone


class InstrumentToggle:
    """Connect/disconnect button for an instrument role.

    Subscribes to cross-process EventStore events to show when another
    session has the instrument in use (disables the connect button).

    Usage::

        toggle = InstrumentToggle(station, "psu")
        # In a click handler:
        if not toggle.ensure():
            return
        psu = toggle.driver
    """

    def __init__(self, station: StationConnection, role: str) -> None:
        from testerkit.ui.shared.event_binding import ui_subscribe

        self.role = role
        self._station = station
        self._my_session = str(station.session_id)
        # Sessions (other than ours) that have this role connected
        self._other_sessions: set[str] = set()
        self._btn = ui.button("Connect", on_click=self._toggle).classes("testerkit-button")
        self._btn.props("color=primary dense")
        self._sync()

        # Subscribe to cross-process instrument events
        self._unsub = None
        if station.event_store is not None:
            # This role's events (filtered), plus session ends (future only —
            # a replay of every past session.ended is unbounded).
            try:
                unsub_role = ui_subscribe(
                    station.event_store, self._on_instrument_event, instrument_role=role
                )
                try:
                    unsub_ended = ui_subscribe(
                        station.event_store,
                        self._on_instrument_event,
                        event_type="session.ended",
                        replay="none",
                    )
                except BaseException:  # the second failed: do not leak the first
                    with contextlib.suppress(Exception):  # a cleanup failure must not mask it
                        unsub_role()
                    raise
            except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
                # No cross-process status; the button still works for this session.
                logger.warning("Instrument status from other sessions unavailable: %s", exc)
            else:

                def _unsub_both() -> None:
                    unsub_role()
                    unsub_ended()

                self._unsub = _unsub_both
                # A process that was killed sends no end for its session.
                ui.timer(_GONE_CHECK_SECONDS, self._forget_gone_sessions)

    async def _forget_gone_sessions(self) -> None:
        """Free the button of the sessions that are over without having said so."""
        if not self._other_sessions:
            return
        gone = await run.io_bound(
            _gone_sessions, self._station.event_store, set(self._other_sessions)
        )
        if gone and self._other_sessions & gone:
            self._other_sessions -= gone
            self._sync()

    def _on_instrument_event(self, evt: dict) -> None:
        et = evt.get("event_type", "")
        sid = str(evt.get("session_id", ""))
        if sid == self._my_session:
            return  # Our own events — _sync handles local state

        if et == "session.ended":
            # Other session ended — clear any in-use state for it
            if sid in self._other_sessions:
                self._other_sessions.discard(sid)
                self._sync()
            return

        if evt.get("instrument_role") != self.role:
            return

        # Runs of 0.7 saved an entry with `connected: false` for every instrument of the station.
        if et == "instrument.connected" and evt.get("connected") is not False:
            self._other_sessions.add(sid)
            self._sync()
        elif et == "instrument.disconnected":
            self._other_sessions.discard(sid)
            self._sync()

    @property
    def in_use(self) -> bool:
        """True if another session has this instrument connected."""
        return len(self._other_sessions) > 0

    @property
    def connected(self) -> bool:
        return self.role in self._station.instruments

    @property
    def driver(self) -> Any:
        return self._station.instruments[self.role]

    def ensure(self) -> bool:
        """Connect if needed. Returns True if connected."""
        if self.connected:
            return True
        try:
            self._station.instrument(self.role)
            self._sync()
            return True
        except _CONNECT_ERRORS as e:
            ui.notify(f"Connection failed ({type(e).__name__}): {e}", type="negative")
            return False

    def _toggle(self) -> None:
        if self.connected:
            self._station.disconnect(self.role)
        else:
            try:
                self._station.instrument(self.role)
            except (
                ResourceInUse,
                ReservationError,
                OSError,
                RuntimeError,
                ValueError,
                KeyError,
            ) as e:
                ui.notify(f"Connection failed ({type(e).__name__}): {e}", type="negative")
        self._sync()

    def _sync(self) -> None:
        on = self.connected
        in_use = self.in_use
        if in_use and not on:
            self._btn.text = "In Use"
            self._btn.props(
                remove="color=primary color=negative",
                add="color=warning",
            )
            self._btn.disable()
        else:
            self._btn.enable()
            self._btn.text = "Disconnect" if on else "Connect"
            self._btn.props(
                remove="color=primary color=negative color=warning",
                add="color=negative" if on else "color=primary",
            )


def setup_hash_sync_for_tabs(tabs: ui.tabs, tab_names: list[str]) -> None:
    """Add hash sync behavior to existing tabs.

    Args:
        tabs: The ui.tabs() element
        tab_names: List of tab names in order

    Usage:
        with ui.tabs() as tabs:
            pins_tab = ui.tab("Pins", icon="memory")
            char_tab = ui.tab("Characteristics", icon="tune")

        setup_hash_sync_for_tabs(tabs, ["Pins", "Characteristics"])
    """
    tab_names_js = ", ".join(f'"{n}"' for n in tab_names)

    # On tab change, update URL hash
    def on_tab_change(e: Any) -> None:
        if e.value:
            tab_name = e.value.replace(" ", "-").lower()
            ui.run_javascript(f'window.location.hash = "{tab_name}";')

    tabs.on_value_change(on_tab_change)

    # Read initial hash and set tab on page load
    ui.run_javascript(f"""
        (function() {{
            const hash = window.location.hash.slice(1);
            if (hash) {{
                const tabNames = [{tab_names_js}];
                const normalizedHash = hash.toLowerCase().replace(/-/g, " ");
                const matchedTab = tabNames.find(t => t.toLowerCase() === normalizedHash);
                if (matchedTab) {{
                    setTimeout(() => {{
                        const tabElements = document.querySelectorAll('.q-tab');
                        tabElements.forEach(el => {{
                            const label = el.querySelector('.q-tab__label');
                            if (label && label.textContent.trim()
                                .toLowerCase() === matchedTab.toLowerCase()) {{
                                el.click();
                            }}
                        }});
                    }}, 100);
                }}
            }}
        }})();
    """)
