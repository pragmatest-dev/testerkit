"""Live channel values table — Position 2 reshape.

Subscribes to :class:`~testerkit.data.events.ChannelStarted` for discovery
(one row per channel that ever wrote in this run) and to the per-channel
ChannelStore Flight signal for live sample values.

Follows the live-UI rule (``docs/_internal/explorations/live-ui-pattern.md``):
the sample callback writes only a plain per-row holder; a single
``ui.timer`` is the sole renderer. Discovery (adding a row) and close
(marking a row) are structural and run on the UI loop via
:func:`ui_subscribe`. So nothing off the UI loop touches an element, and
the per-sample path never mutates UI directly.

This is the canonical operator view: a stable list of channels with their
latest reading, no per-sample event flood.

Push-based: no polling for data — the timer only paints what already arrived.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from nicegui import ui

from testerkit.data.channels.models import ChannelSample, site_label_of, stream_key
from testerkit.data.event_store import EventStore
from testerkit.ui.components.site_scope import SiteScope
from testerkit.ui.shared.event_binding import ui_channel_data, ui_subscribe
from testerkit.ui.shared.theme import load_theme
from testerkit.ui.shared.timestamps import format_time_short


def _site_of_event(evt: dict[str, Any]) -> str:
    """The site a channel event names, as its stream is labelled (``""`` = none)."""
    return site_label_of(evt.get("site_index"), evt.get("site") or "")


@dataclass
class _ChannelRow:
    """Per-channel row: label handles + the latest reading the timer paints."""

    val_lbl: ui.label
    unit_lbl: ui.label
    ts_lbl: ui.label
    line: ui.row
    site_lbl: ui.label | None
    evt: dict[str, Any]
    value: object = None
    unit: str = ""
    ts: str = ""
    closed: bool = False
    dirty: bool = True


def create_channel_values_panel(
    store: EventStore,
    *,
    run_id: UUID | None = None,
    session_id: UUID | None = None,
    scope: SiteScope | None = None,
) -> tuple[ui.column, Callable[[], None]]:
    """Auto-discover channels and show a live-values table.

    ``run_id`` filters the ``ChannelStarted`` discovery subscription to the
    matching run — operators on ``/live/{run_id}`` only see channels from
    the run they're looking at. ``None`` shows everything. ``session_id`` covers every site
    of a launch instead: each row names the site whose run opened the channel, and *scope*
    filters by it.

    Live sample values come from :func:`ui_channel_data` (wired by the
    application's :func:`bind_channel_store` at startup). The sample
    callback only records the reading; a ``ui.timer`` paints it.

    Returns ``(container, unsubscribe)`` so the caller can stop discovery
    updates on page teardown.
    """
    # One row per stream: the channel name plus its wiring tag, which names the stream's
    # wiring and, in a multi-site launch, its site (Y218 (104)). The Site label is resolved
    # when painted, so a site learned after the row opened relabels it.
    rows: dict[tuple[str, str], _ChannelRow] = {}

    load_theme()
    container = ui.column().classes("w-full gap-2")

    with container:
        placeholder = ui.label("No channels yet").classes("text-sm text-muted italic")
        # Table header (hidden until first data)
        header = ui.row().classes("w-full px-3 py-1 border-b border-line hidden")
        with header:
            if scope is not None:
                ui.label("Site").classes("w-16 text-xs font-semibold text-muted")
            ui.label("Channel").classes("w-1/3 text-xs font-semibold text-muted")
            ui.label("Value").classes("w-1/4 text-xs font-semibold text-muted")
            ui.label("Units").classes("w-1/6 text-xs font-semibold text-muted")
            ui.label("Last Update").classes("w-1/4 text-xs font-semibold text-muted")
        rows_container = ui.column().classes("w-full gap-0")

    placeholder_removed = False

    def _format_value(value: object) -> str:
        if isinstance(value, (int, float)):
            return f"{value:.4g}"
        if isinstance(value, list) and value and isinstance(value[0], (int, float)):
            # Array sample — show length, not the whole array
            return f"[{len(value)} samples]"
        return "—" if value is None else str(value)

    def _on_channel_started(evt: dict[str, Any]) -> None:
        """Discovery: add a row + a sample subscription that fills its holder."""
        nonlocal placeholder_removed

        ch_id = evt.get("channel_id")
        tag = (
            stream_key(
                ch_id or "",
                evt.get("instrument_role"),
                evt.get("instrument_channel"),
                evt.get("uut_pin"),
                evt.get("site_index"),
                evt.get("site"),
            ).tag
            or ""
        )
        if not ch_id or (ch_id, tag) in rows:
            return

        if not placeholder_removed:
            placeholder_removed = True
            placeholder.delete()
            header.classes(remove="hidden")

        with rows_container:
            with ui.row().classes("w-full px-3 py-1.5 border-b border-line items-center") as line:
                site_lbl = (
                    ui.label((scope.site_of(evt) if scope is not None else "") or "—").classes(
                        "w-16 text-sm font-semibold text-muted"
                    )
                    if scope is not None
                    else None
                )
                ui.label(ch_id).classes("w-1/3 text-sm font-mono text-text")
                val_lbl = ui.label("—").classes("w-1/4 text-sm font-mono font-semibold")
                unit_lbl = ui.label(evt.get("unit") or "").classes("w-1/6 text-xs text-muted")
                ts_lbl = ui.label("").classes("w-1/4 text-xs text-muted")

        row = _ChannelRow(
            val_lbl, unit_lbl, ts_lbl, line, site_lbl, evt, unit=evt.get("unit") or ""
        )
        rows[(ch_id, tag)] = row
        line.set_visibility(scope is None or scope.shows(evt))

        # Sample callback: record the reading only — no UI mutation here.
        def _on_sample(sample: ChannelSample, _row: _ChannelRow = row, _tag: str = tag) -> None:
            if sample.wiring != _tag:
                return  # another stream of the same name (another wiring or site)
            _row.value = sample.value
            if sample.unit:
                _row.unit = sample.unit
            _row.ts = format_time_short(sample.received_at.isoformat())
            _row.dirty = True

        ui_channel_data(ch_id).subscribe(_on_sample)

    def _on_channel_closed(evt: dict[str, Any]) -> None:
        """Lifecycle close — mark the site's rows of the name so the timer italicizes them."""
        ch_id = evt.get("channel_id")
        for (row_id, _tag), row in rows.items():
            if row_id == ch_id and _site_of_event(row.evt) == _site_of_event(evt):
                row.closed = True
                row.dirty = True

    def _render() -> None:
        """Sole renderer: paint the rows whose holders changed."""
        for row in rows.values():
            if not row.dirty:
                continue
            row.dirty = False
            row.val_lbl.set_text(_format_value(row.value))
            row.unit_lbl.set_text(row.unit)
            if row.closed:
                row.ts_lbl.classes(add="italic")
                row.ts_lbl.set_text(f"closed · {row.ts}" if row.ts else "closed")
            else:
                row.ts_lbl.set_text(row.ts)

    ui.timer(0.25, _render)

    def _apply_site_filter() -> None:
        for row in rows.values():
            row.line.set_visibility(scope is None or scope.shows(row.evt))
            if scope is not None and row.site_lbl is not None:
                row.site_lbl.set_text(scope.site_of(row.evt) or "—")

    if scope is not None:
        scope.on_change(_apply_site_filter)
    unsub_started = ui_subscribe(
        store,
        _on_channel_started,
        event_type="channel.started",
        run_id=run_id,
        session_id=session_id,
        replay="matching",
    )
    unsub_closed = ui_subscribe(
        store,
        _on_channel_closed,
        event_type="channel.ended",
        run_id=run_id,
        session_id=session_id,
        replay="matching",
    )

    def unsubscribe() -> None:
        unsub_started()
        unsub_closed()

    return container, unsubscribe
