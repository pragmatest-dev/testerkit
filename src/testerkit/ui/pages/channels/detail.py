"""Channel detail page — descriptor + filtered chart / data tabs."""

from __future__ import annotations

import bisect
import json
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any, Protocol

from nicegui import run, ui

from testerkit.config_errors import ConfigError
from testerkit.data.channels.models import (
    ChannelDescriptor,
    ChannelKind,
    ChannelQueryResult,
    ChannelSample,
    WiringFilter,
    parse_channel_kind,
    stream_key,
)
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.store import load_project_config
from testerkit.ui.shared.components import (
    LiveBadge,
    UtcDateHandle,
    channel_href,
    channel_stream_label,
    data_table,
    filter_row,
    format_datetime,
    info_field,
    look_up,
    lookup_session_label,
    page_layout,
    push_url_state,
    render_definition_error,
    render_index_building,
    render_no_data_card,
    session_filter_banner,
    time_axis_unit,
    utc_date_input,
)
from testerkit.ui.shared.event_binding import (
    ui_channel_data,
    ui_subscribe,
    unsubscribe_when_page_closes,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    list_channels,
    list_stream_kinds,
    list_stream_writers,
    query_channel,
)
from testerkit.ui.shared.theme import colour, line_type
from testerkit.ui.shared.timestamps import local_time_text

logger = logging.getLogger(__name__)


@ui.page("/channels/{channel_id}")
def channel_detail_page(
    channel_id: str,
    session_id: str = "",
    since: str = "",
    until: str = "",
    x_mode: str = "time",
    instrument_role: str | None = None,
    instrument_channel: str | None = None,
    uut_pin: str | None = None,
    site_index: str | None = None,
    site: str | None = None,
    kind: str = "",
) -> None:
    """Single-channel browser with a chart and a raw-data tab.

    A name read through several wirings (or by several sites of a launch) is several
    streams. The filters (``instrument_role``, ``instrument_channel``, ``uut_pin``,
    ``site_index``; ``site`` in a link saved by 0.7) narrow the page to one; with more than one
    stream left, the chart draws one series per stream.

    A name holding several kinds of value is read one ``kind`` at a time: a switch beside
    the name picks it, starting on the kind written last.

    Filter state is mirrored into the URL via ``history.replaceState``
    so a deep link reopens the same view. Same pattern as
    ``/metrics`` and ``/explore``.
    """
    if site_index and not site_index.isdecimal():
        create_layout(f"Channel {channel_id}")
        reason = f"site_index is the number of a site (the first is 0), not {site_index!r}."
        _render_bad_link_card(channel_id, "Unknown site.", reason)
        return
    try:
        wiring = WiringFilter.model_validate(
            {
                "instrument_role": instrument_role,
                "instrument_channel": instrument_channel,
                "uut_pin": uut_pin,
                "site_index": site_index,
                "site": site,
            }
        )
        chosen = parse_channel_kind(kind or None)
    except ValueError as exc:
        create_layout(f"Channel {channel_id}")
        _render_bad_link_card(channel_id, "Unknown kind.", str(exc))
        return
    try:
        named, building = look_up(
            "channels",
            lambda: [d for d in list_channels() if d.channel_id == channel_id],
            lambda found: any(wiring.matches(d) for d in found),
        )
    except ConfigError as exc:
        create_layout(f"Channel {channel_id}")
        render_definition_error(exc)  # testerkit.yaml does not load: the card names why
        return
    streams = [d for d in named if wiring.matches(d)]
    keys = {d.stream_key for d in streams}
    page_label = (
        channel_stream_label(*keys.pop()) if len(keys) == 1 else channel_id
    )  # a narrowed page reads as its stream
    kinds = _kinds_held(channel_id, streams, wiring, session_id)
    # The one kind the page reads and draws, moved by the switch (None: the name holds none).
    page_kind = chosen or max(kinds, key=lambda k: kinds[k], default=None)
    streams = _one_per_stream(streams, page_kind)
    create_layout(f"Channel {page_label}")

    with page_layout():
        with ui.row().classes("items-center justify-between w-full"):
            with ui.row().classes("items-center gap-3"):
                ui.label(page_label).classes("testerkit-title")
                # Page-scoped so it survives chart rebuilds on every filter
                # change. Driven by lifecycle events + sample activity below.
                live_badge = LiveBadge()
                kind_slot = ui.row()
            ui.button(
                "Back",
                icon="arrow_back",
                on_click=lambda: ui.navigate.to("/channels"),
            ).classes("testerkit-button").props("flat")

        if not streams and building is not None:
            render_index_building("channels", building)
            return
        if not streams:
            _render_no_stream_card(channel_id, wiring, chosen)
            return

        # One card per stream; rebuilt by refresh() when the stream list changes.
        descriptors_holder = ui.column().classes("testerkit-holder w-full gap-4")
        _render_descriptor_cards(descriptors_holder, streams)

        # Session scoping is URL-only — no widget. The param is set
        # by deep-links from pages that already know the session
        # (e.g. /results/{run_id} → /channels/{id}?session_id=...).
        # The banner is the only affordance to clear; there is no
        # add/change picker. UUIDs never appear in the UI.
        session_filter_banner(session_id, clear_path=channel_href(channel_id, wiring, kind=kind))

        filters = _Filters()

        # Forward-declared so refresh() can guard against early fires.
        # bind_value on date pickers propagates the initial input value
        # synchronously during construction, which triggers on_change
        # before chart_card / data_card are built below.
        chart_card: ui.card | None = None
        data_card: ui.card | None = None
        axis_switch: ui.toggle | None = None
        # X-axis mode for scalar plots: "time" (received timestamp) or
        # "offset" (per-session sample offset, so multiple sessions overlay
        # for shape comparison). Mutable cell — the toggle updates it.
        x_mode_state = ["offset" if x_mode == "offset" else "time"]
        # ── Live infrastructure: one holder, one renderer ───────────────
        # The live-UI rule (docs/_internal/explorations/live-ui-pattern.md):
        # the subscription callbacks below write only plain Python (the
        # holder) and the thread-safe badge setters; the ui.timers are the
        # sole code that mutates the chart and table, on the UI loop. refresh()
        # rebuilds both on every filter change, so the timers target the
        # current ones (the chart via chart_ref), and ``drawn_through``
        # (set to query time by refresh) keeps the live tail from repeating
        # samples already in the history slice.
        live_samples: deque[ChannelSample] = deque(maxlen=2000)
        chart_ref: list[ui.echart | None] = [None]
        table = _DataTable()
        # Live routing state, reset by every refresh(): the tag of each stream the
        # page shows -> its label, the tag of each series on the chart -> its index
        # (multi-stream charts only grow it), whether the chart is one series per
        # stream, and the tags a wiring filter excludes.
        labels: dict[str, str] = {
            d.stream_key.tag: channel_stream_label(*d.stream_key) for d in streams
        }
        series_by_tag: dict[str, int] = {}
        multi_chart = [False]
        # (wiring tag, session) -> the writers known there: from every stored row (never the
        # reduced history, where a writer with few samples can be missing) and from the
        # live samples. A session with several has one line per writer.
        writers: _Writers = {}
        rejected_tags: set[str] = set()
        drawn_through: list[datetime | None] = [None]
        # (session, wiring tag) -> the kind that session wrote on that stream
        sample_kinds: dict[tuple[str, str], ChannelKind | None] = {}

        def _streams_shown() -> list[ChannelDescriptor]:
            named_now = [d for d in list_channels() if d.channel_id == channel_id]
            return _one_per_stream(named_now, page_kind)

        async def _of_page_kind(samples: list[ChannelSample]) -> list[ChannelSample]:
            """The samples of the page's kind; the registry says what each session wrote."""
            if page_kind is None:
                return samples
            if {(s.session_id or "", s.wiring) for s in samples} - sample_kinds.keys():
                rows = await run.io_bound(list_stream_kinds, channel_id)
                sample_kinds.update({(sid, key.tag): found for sid, key, found, _last in rows})
            return [
                s for s in samples if sample_kinds.get((s.session_id or "", s.wiring)) is page_kind
            ]

        def _on_live(sample: ChannelSample) -> None:
            live_samples.append(sample)
            live_badge.ping()

        # Every live point is routed to its own stream's series by the wiring tag
        # the live batch carries (Y218 (98)); the tail stays on for any number of
        # streams. ``labels`` holds the streams this page shows (tag -> label); a
        # tag not in it is either another wiring the page is narrowed away from
        # (``rejected_tags``) or a stream that started after the page opened.
        ui_channel_data(channel_id).subscribe(_on_live)

        # Lifecycle → badge, on a separate path from samples (so a started
        # channel reads live even if the sample relay is quiet). Best-effort:
        # if the events daemon is down the badge falls back to activity alone.
        try:
            event_store = EventStore.get_shared(resolve_data_dir())

            # Live = from page-open onward (the same trap as the Files page: without ``since``
            # the subscription replays every channel.started / channel.ended of the project on
            # each open). A channel already streaming when the page opens reads live from its
            # sample activity; a start or end after the open moves the badge. Compare the
            # latest start vs latest end timestamp (ISO strings sort chronologically) so an
            # older session's end cannot close a channel a newer session reopened. An end after
            # the open closes the badge even for a stream that was already live at the open.
            opened_at = datetime.now(UTC)
            lifecycle = _BadgeLifecycle(channel_id, live_badge)

            unsubscribe_when_page_closes(
                ui_subscribe(
                    event_store,
                    lifecycle.on_started,
                    event_type="channel.started",
                    since=opened_at,
                ),
                ui_subscribe(
                    event_store, lifecycle.on_closed, event_type="channel.ended", since=opened_at
                ),
            )
        except (ConfigError, OSError, RuntimeError) as exc:
            logger.debug("Channel lifecycle badge updates unavailable: %s", exc)

        async def _admit_new_streams(tags: set[str]) -> bool:
            """Take in the streams of ``tags`` the page has not seen: a stream that
            started after the page opened and passes the wiring filter joins the page;
            one the filter excludes is remembered and never tailed. True when one
            joined."""
            current = await run.io_bound(_streams_shown)
            by_tag = {d.stream_key.tag: d for d in current}
            joined = False
            for tag in tags:
                desc = by_tag.get(tag)
                if desc is None:
                    continue  # not registered yet: look again on its next sample
                if wiring.matches(desc):
                    streams.append(desc)
                    labels[tag] = channel_stream_label(*desc.stream_key)
                    joined = True
                else:
                    rejected_tags.add(tag)
            if joined:
                _render_descriptor_cards(descriptors_holder, streams)
            return joined

        async def _redraw_live() -> None:
            if drawn_through[0] is None or not live_samples:
                return  # before the first read, or during a switch: they wait
            # Each sample is taken once: a group shares one ``received_at``, and may
            # arrive over two ticks.
            fresh = [live_samples.popleft() for _ in range(len(live_samples))]
            fresh = await _of_page_kind(fresh)
            cutoff = drawn_through[0]  # a refresh may have run during the registry read
            if cutoff is None:
                return
            fresh = [s for s in fresh if s.received_at > cutoff]
            if not fresh:
                return
            unseen = {s.wiring for s in fresh} - labels.keys() - rejected_tags
            if unseen:
                await _admit_new_streams(unseen)
            if not multi_chart[0] and any(
                s.wiring in labels and s.wiring not in series_by_tag for s in fresh
            ):
                # A second stream joined a single-stream page: rebuild it as one
                # series per stream (the history read includes the new stream).
                await refresh()
                return
            shown = _in_filters(fresh, session_id=session_id, until=filters.until())
            joined = [
                _note_writer(writers, s.wiring, s.session_id, s.writer_key)
                for s in shown
                if s.wiring in labels
            ]
            if any(joined):
                await refresh()  # a second writer: one line per (session, writer)
                return
            table.add(_live_rows(shown, labels))
            chart = chart_ref[0]
            if chart is not None:
                _append_live_samples(
                    chart,
                    shown,
                    series_by_tag,
                    labels,
                    multi=multi_chart[0],
                    x_mode=x_mode_state[0],
                    writers=writers,
                )

        ui.timer(0.25, _redraw_live)
        ui.timer(1.0, table.flush)  # rows in batches, so a fast channel stays light

        def _load() -> tuple[
            ChannelQueryResult, list[ChannelDescriptor], list[tuple[str, str, str]]
        ]:
            """One unfiltered-by-stream query (a name with several streams comes back
            as ``streams``), the current stream list and who wrote the name, off the
            event loop."""
            result = query_channel(
                channel_id,
                session_id=session_id or None,
                since=filters.since() or None,
                until=filters.until() or None,
                max_points=load_project_config().channels.display_max_points,
                wiring=wiring,
                kind=page_kind,
            )
            current = [d for d in _streams_shown() if wiring.matches(d)]
            return result, current, list_stream_writers(channel_id, session_id or None)

        def _wants_chart(rows: list[dict[str, Any]]) -> bool:
            """Whether to draw the chart; without one its card and axis switch go too,
            and the page is the table (text has nothing to draw). No rows at all keeps
            the card, which says why it is empty."""
            wanted = not rows or any(_is_plottable(r) for r in rows)
            for part in (chart_card, axis_switch):
                if part is not None:
                    part.set_visibility(wanted)
            if not wanted and chart_card is not None:
                chart_card.clear()
            return wanted

        async def refresh() -> None:
            if chart_card is None or data_card is None:
                return
            asked = page_kind
            given = wiring.to_query_params()
            if asked is not None and (chosen is not None or len(kinds) > 1):
                given["kind"] = asked.value
            push_url_state(
                channel_href(channel_id),
                {
                    # session_id is URL-only — preserved across refresh
                    # via the page-level param, not the filter widgets.
                    "session_id": session_id,
                    "since": filters.since(),
                    "until": filters.until(),
                    "x_mode": x_mode_state[0],
                    **given,
                },
                keep=given,
            )
            # io_bound: the channel query is a blocking gRPC call — run it
            # off the event loop so filter changes never freeze the page.
            result, current, wrote = await run.io_bound(_load)
            if page_kind is not asked:
                return  # the switch moved during the read: its own refresh draws
            if current != streams:  # another kind, or a stream appeared (or went)
                streams[:] = current
                _render_descriptor_cards(descriptors_holder, streams)
            labels.clear()
            labels.update({d.stream_key.tag: channel_stream_label(*d.stream_key) for d in streams})
            unit = next((d.unit for d in streams if d.unit), "")
            for sid, tag, writer in wrote:
                _note_writer(writers, tag, sid, writer)
            if result.streams is not None:
                per_stream = [
                    (
                        channel_stream_label(
                            channel_id,
                            st.instrument_role,
                            st.instrument_channel,
                            st.uut_pin,
                            st.site_index,
                            st.site,
                        ),
                        st.data,
                    )
                    for st in result.streams
                ]
                tags = [
                    stream_key(
                        channel_id,
                        st.instrument_role,
                        st.instrument_channel,
                        st.uut_pin,
                        st.site_index,
                        st.site,
                    ).tag
                    for st in result.streams
                ]
                for tag, st in zip(tags, result.streams, strict=True):
                    for r in st.data:
                        _note_writer(writers, tag, r.get("session_id"), r.get("writer_key"))
                chart_ref[0] = (
                    _render_streams_chart(
                        chart_card,
                        channel_id,
                        per_stream,
                        unit,
                        x_mode=x_mode_state[0],
                        several=[_several(writers, tag) for tag in tags],
                    )
                    if _wants_chart([r for _, stream_rows in per_stream for r in stream_rows])
                    else None
                )
                multi_chart[0] = True
                series_by_tag.clear()
                if (drawn := chart_ref[0]) is not None:
                    names = [s.get("name") for s in drawn.options["series"]]
                    series_by_tag.update(
                        {
                            tag: names.index(label)
                            for tag, (label, _) in zip(tags, per_stream, strict=True)
                            if label in names
                        }
                    )
                drawn_through[0] = datetime.now(UTC)
                table.render(
                    data_card,
                    sorted(
                        (
                            {**r, "stream": label}
                            for label, stream_rows in per_stream
                            for r in stream_rows
                        ),
                        key=lambda r: str(r.get("received_at") or ""),
                    ),
                    show_stream=True,
                )
                return
            data = result.data or []
            multi_chart[0] = False
            series_by_tag.clear()
            several: set[str] = set()
            if len(streams) == 1:
                tag = streams[0].stream_key.tag
                series_by_tag[tag] = 0
                for r in data:
                    _note_writer(writers, tag, r.get("session_id"), r.get("writer_key"))
                several = _several(writers, tag)
            chart_ref[0] = (
                _render_chart(
                    chart_card, channel_id, data, unit, x_mode=x_mode_state[0], several=several
                )
                if _wants_chart(data)
                else None
            )
            # History now covers up to ~now; the live tail draws only newer.
            drawn_through[0] = datetime.now(UTC)
            table.render(data_card, data)

        async def _on_kind(e: Any) -> None:
            nonlocal page_kind
            page_kind = ChannelKind(e.value)
            chart_ref[0] = drawn_through[0] = None  # the live tail waits for the new read
            rejected_tags.clear()
            await refresh()

        if page_kind is not None and page_kind in kinds and len(kinds) > 1:
            names = [k.value for k in kinds]
            with kind_slot:
                ui.toggle(names, value=page_kind.value, on_change=_on_kind).classes(
                    "testerkit-button"
                ).props('dense no-caps data-testid="channel-kind"').tooltip(
                    "This name holds several kinds of value; the page shows one at a time"
                )

        # Filters first (above chart + data) so the page reads top-down.
        with ui.card().classes("w-full"):
            with filter_row("w-full p-2"):
                filters.since_handle = utc_date_input(
                    "Since",
                    value=since or None,
                    on_change=lambda _: refresh(),
                    classes="w-44",
                )
                filters.until_handle = utc_date_input(
                    "Until",
                    value=until or None,
                    on_change=lambda _: refresh(),
                    classes="w-44",
                )

                ui.button(
                    "Clear", icon="clear", on_click=lambda: _clear_filters(filters, refresh)
                ).classes("testerkit-button").props("flat dense")

                # X-axis mode: Time, or per-session Offset (sessions overlay
                # for shape comparison). Applies to scalar and array channels
                # alike — an array session's captures are appended in offset
                # order, so it overlays just like a scalar.
                async def _on_x_mode(e: Any) -> None:
                    x_mode_state[0] = "offset" if e.value == "offset" else "time"
                    await refresh()

                axis_switch = (
                    ui.toggle(
                        {"time": "Time", "offset": "Offset"},
                        value=x_mode_state[0],
                        on_change=_on_x_mode,
                    )
                    .classes("testerkit-button")
                    .props("dense")
                    .classes("ml-auto")
                    .tooltip(
                        "X-axis: received time, or per-session sample offset "
                        "(multiple sessions overlay for shape comparison)"
                    )
                )

        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        chart_card = ui.card().classes("w-full").props('data-testid="channel-chart"')
        data_card = ui.card().classes("w-full").props('data-testid="channel-data"')

        # Schedule the first (async) render on the loop — the page function
        # itself is sync, so it can't await refresh() directly.
        ui.timer(0, refresh, once=True)


async def _clear_filters(filters: _Filters, refresh: Callable[[], Awaitable[None]]) -> None:
    """Reset the date-window filters to defaults and re-render.

    The ``?session_id=`` URL param is intentionally NOT cleared here —
    its only affordance is the session banner's Clear button (which
    navigates to a URL without the param).
    """
    filters.since_handle.clear()
    filters.until_handle.clear()
    await refresh()


class _LiveBadge(Protocol):
    """The two moves a channel's live badge makes (``LiveBadge`` and test doubles)."""

    def mark_started(self) -> None: ...

    def mark_closed(self) -> None: ...


class _BadgeLifecycle:
    """Moves a channel's live badge from its ``channel.started`` / ``channel.ended`` events.

    Compares the latest start with the latest end (ISO timestamps sort chronologically) so an
    older session's end cannot close a channel a newer session reopened. An end with no start
    seen is a stream that was already live when the page opened: it closes the badge.
    """

    def __init__(self, channel_id: str, badge: _LiveBadge) -> None:
        self._channel_id = channel_id
        self._badge = badge
        self._last_started = ""
        self._last_closed = ""

    @staticmethod
    def _when(evt: dict) -> str:
        return str(evt.get("received_at") or evt.get("occurred_at") or "")

    def on_started(self, evt: dict) -> None:
        if evt.get("channel_id") != self._channel_id:
            return
        self._last_started = max(self._last_started, self._when(evt))
        self._apply()

    def on_closed(self, evt: dict) -> None:
        if evt.get("channel_id") != self._channel_id:
            return
        self._last_closed = max(self._last_closed, self._when(evt))
        self._apply()

    def _apply(self) -> None:
        if not self._last_started and not self._last_closed:
            return
        if self._last_closed >= self._last_started:
            self._badge.mark_closed()
        else:
            self._badge.mark_started()


def _one_per_stream(
    descriptors: list[ChannelDescriptor], kind: ChannelKind | None
) -> list[ChannelDescriptor]:
    """The listed descriptors of *kind*; with none, one per stream."""
    if kind is not None:
        return [d for d in descriptors if d.kind is kind]
    return list({d.stream_key: d for d in descriptors}.values())


def _kinds_held(
    channel_id: str,
    streams: list[ChannelDescriptor],
    wiring: WiringFilter,
    session_id: str,
) -> dict[ChannelKind, datetime]:
    """The kinds the page's streams hold and when each was last written, in the order the
    five are listed. With a session filter, the kinds that session wrote."""
    found: dict[ChannelKind, datetime] = {}
    for desc in streams:
        if desc.kind:
            found[desc.kind] = max(desc.first_seen_at, found.get(desc.kind, desc.first_seen_at))
    if len(found) > 1 or (streams and session_id):
        found = {}
        for sid, key, kind, last in list_stream_kinds(channel_id):
            if kind and wiring.matches(key) and sid[:8] == (session_id or sid)[:8]:
                found[kind] = max(last, found.get(kind, last))
    return {kind: found[kind] for kind in ChannelKind if kind in found}


def _render_bad_link_card(channel_id: str, title: str, reason: str) -> None:
    """The card of a URL naming a kind or a site that cannot exist."""
    holder = page_layout()
    render_no_data_card(holder, title=title, reason=reason, icon="signal_cellular_off")
    with holder:
        ui.link(f"Open {channel_id}", channel_href(channel_id)).classes(
            "text-accent hover:underline"
        )


def _render_no_stream_card(
    channel_id: str, wiring: WiringFilter, kind: ChannelKind | None = None
) -> None:
    """The empty state of a page whose name, wiring or kind filter matches no stream."""
    holder = ui.column().classes("testerkit-holder w-full")
    if wiring.is_any and kind is None:
        render_no_data_card(
            holder,
            title=f"Channel {channel_id!r} is not registered.",
            reason=(
                "A channel appears once a test or instrument observer writes to it. "
                "Check the name on the Channels page."
            ),
            icon="signal_cellular_off",
        )
        with holder:
            ui.link("← Back to Channels", "/channels").classes("text-accent hover:underline")
        return
    params = wiring.to_query_params()
    if kind is not None:
        params["kind"] = kind.value
    given = ", ".join(f"{name}={value!r}" for name, value in params.items())
    render_no_data_card(
        holder,
        title=f"No stream of {channel_id!r} matches {given}.",
        reason=(
            "A name read through several wirings is several streams, each with its own "
            "instrument role, instrument channel and UUT pin, and each holds the kinds of "
            "value written to it. Open the name without the filter to see every stream."
        ),
        icon="signal_cellular_off",
    )
    with holder:
        ui.link(f"Show every stream of {channel_id}", channel_href(channel_id)).classes(
            "text-accent hover:underline"
        )


def _render_descriptor_cards(holder: ui.column, streams: list[ChannelDescriptor]) -> None:
    """One descriptor card per stream (labelled when there is more than one)."""
    holder.clear()
    with holder:
        for stream in streams:
            if len(streams) > 1:
                ui.label(channel_stream_label(*stream.stream_key)).classes("text-sm font-semibold")
            _render_descriptor_card(stream)


# (wiring tag, session) -> the writers (first 8 characters of ``writer_key``) seen there.
_Writers = dict[tuple[str, str], list[str]]


def _note_writer(writers: _Writers, tag: str, session_id: Any, writer_key: Any) -> bool:
    """Record a sample's writer. True when it is one more writer of a session already seen."""
    known = writers.setdefault((tag, str(session_id or "")), [])
    writer = str(writer_key or "")[:8]
    if writer in known:
        return False
    known.append(writer)
    return len(known) > 1


def _several(writers: _Writers, tag: str) -> set[str]:
    """The sessions that more than one writer wrote on the stream of ``tag``."""
    return {sid for (found, sid), seen in writers.items() if found == tag and len(seen) > 1}


def _lines(
    rows: list[dict[str, Any]], several: set[str] | None = None
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """The rows of each line, one per (session, writer), in the order first seen.

    The key is the session and the writer part of the line's name: its first 8
    characters for a session with more than one writer (``several``, or seen in the
    rows), else ``""``."""
    seen: dict[str, set[str]] = {}
    for r in rows:
        seen.setdefault(str(r.get("session_id") or ""), set()).add(
            str(r.get("writer_key") or "")[:8]
        )
    named = {sid for sid, found in seen.items() if len(found) > 1} | (several or set())
    lines: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        sid = str(r.get("session_id") or "")
        writer = str(r.get("writer_key") or "")[:8] if sid in named else ""
        lines.setdefault((sid, writer), []).append(r)
    return lines


def _line_name(session_id: str, writer: str) -> str:
    """The legend name of one (session, writer) line."""
    label = lookup_session_label(session_id)[0] if session_id else "(no session)"
    return f"{label} {writer}" if writer else label


def _stream_line(name: str, data: list[Any], index: int) -> dict[str, Any]:
    return {
        "type": "line",
        "name": name,
        "data": data,
        "showSymbol": False,
        "smooth": False,
        "lineStyle": {"type": line_type(index)},
    }


def _chart_options(
    channel_id: str,
    *,
    x_axis: dict[str, Any],
    y_axis: dict[str, Any],
    series: list[dict[str, Any]],
    show_legend: bool,
) -> dict[str, Any]:
    """The ECharts option shared by the single- and multi-stream charts."""
    # Legend lives UNDER the plot (below the zoom slider) so it never
    # collides with the top-right toolbox; the grid bottom grows for it.
    grid_bottom = 112 if show_legend else 70
    slider_bottom = 52 if show_legend else 18
    return {
        "tooltip": {"trigger": "axis"},
        "legend": (
            {"show": True, "type": "scroll", "bottom": 8} if show_legend else {"show": False}
        ),
        "title": {
            "text": channel_id,
            "textStyle": {"fontSize": 14, "fontWeight": "normal"},
            "left": "center",
            "top": 8,
        },
        # Built-in toolbox: drag-to-zoom into any region, one-
        # click restore (fit to full data range), save image.
        "toolbox": {
            "right": 16,
            "top": 8,
            "itemSize": 14,
            "feature": {
                "dataZoom": {
                    "title": {"zoom": "Zoom", "back": "Restore zoom"},
                    "yAxisIndex": "all",
                },
                "restore": {"title": "Fit to data"},
                "saveAsImage": {"title": "Save", "name": channel_id},
            },
        },
        # Bottom slider too — useful for long scalar series.
        # ``filterMode: 'none'`` keeps Y autoscale tied to the
        # full range, not the visible window, so zooming in
        # doesn't squash the line into a flat band.
        "dataZoom": [
            {"type": "inside", "filterMode": "none"},
            {"type": "slider", "filterMode": "none", "height": 16, "bottom": slider_bottom},
        ],
        "xAxis": x_axis,
        "yAxis": y_axis,
        "series": series,
        "grid": {"left": 60, "right": 30, "top": 40, "bottom": grid_bottom},
    }


def _render_streams_chart(
    card: ui.card,
    channel_id: str,
    per_stream: list[tuple[str, list[dict[str, Any]]]],
    unit: str,
    *,
    x_mode: str = "time",
    several: list[set[str]] | None = None,
) -> ui.echart | None:
    """One line series per stream of a name read through several wirings.

    Each series is named by the stream's label. Scalar values only; time mode
    places each point at its received time on a time axis, offset mode at its
    per-session sample offset. Returns the chart so the page's live timer can
    route each live point to its stream's series (``None`` with no samples).
    """
    limit = load_project_config().channels.display_max_points
    card.clear()
    with card:
        with ui.card_section():
            ui.label("Chart").classes("font-semibold")
            ui.label(
                f"One series per stream. Every sample up to {limit:,} rows per stream; "
                "above that, M4-reduced (first/last/min/max per pixel column)."
            ).classes("text-xs text-muted")
        if not any(rows for _, rows in per_stream):
            render_no_data_card(
                ui.column().classes("w-full"),
                title="No samples in any stream for the current filters.",
                reason=(
                    "Clear the Since / Until range above, or open the channel without a "
                    "session filter, to see every stream's samples."
                ),
                icon="show_chart",
            )
            return None
        # A stream's line holds the sessions one writer wrote; each writer of a session
        # with several has its own line, after the streams' lines.
        main: list[tuple[str, list[dict[str, Any]]]] = []
        further: list[tuple[str, list[dict[str, Any]]]] = []
        for (label, rows), named in zip(
            per_stream, several or [set()] * len(per_stream), strict=True
        ):
            lines = _lines(rows, named)
            others = {key: found for key, found in lines.items() if key[1]}
            own = {id(r) for found in others.values() for r in found}
            rest = [r for r in rows if id(r) not in own]
            if rest or not others:
                main.append((label, rest))
            further += [(f"{label} {writer}", found) for (_, writer), found in others.items()]
        series = []
        for name, rows in main + further:
            points = []
            for r in rows:
                value = _extract_scalar(r)
                if not isinstance(value, (int, float)):
                    continue
                x = (
                    r.get("sample_offset")
                    if x_mode == "offset"
                    else _axis_tick(r.get("received_at"))
                )
                points.append([x, value])
            series.append(_stream_line(name, points, len(series)))
        return ui.echart(
            _chart_options(
                channel_id,
                x_axis=(
                    {"type": "value", "name": "offset", "minInterval": 1}
                    if x_mode == "offset"
                    else {"type": "category", "name": "received"}
                ),
                y_axis={"type": "value", "name": f"value ({unit})" if unit else "value"},
                series=series,
                show_legend=True,
            )
        ).classes("w-full h-96 px-4 pb-4")


def _render_descriptor_card(descriptor: ChannelDescriptor) -> None:
    with ui.card().classes("w-full"):
        with ui.card_section():
            with ui.grid(columns=4).classes("gap-4"):
                info_field("Data type", descriptor.value_type)
                info_field("Instrument role", descriptor.instrument_role)
                info_field("Resource", descriptor.instrument_resource_name or "")
                if descriptor.instrument_channel:
                    info_field("Instrument channel", descriptor.instrument_channel)
                if descriptor.uut_pin:
                    info_field("UUT pin", descriptor.uut_pin)
                if descriptor.stream_key.site_label:
                    info_field("Site", descriptor.stream_key.site_label)
                info_field("Units", descriptor.unit or "")
                info_field("First seen", format_datetime(descriptor.first_seen_at))
                attrs = descriptor.attributes
                if attrs:
                    info_field("Attributes", ", ".join(f"{k}={v}" for k, v in attrs.items()))


def _render_chart(
    card: ui.card,
    channel_id: str,
    rows: list[dict[str, Any]],
    unit: str,
    *,
    x_mode: str = "time",
    several: set[str] | None = None,
) -> ui.echart | None:
    """ECharts line plot of scalar values; first-sample plot for arrays.

    Rebuilds the chart card from the (already filtered + M4-reduced above the display limit)
    ``rows``. Returns the chart object so the page's live timer can append
    the live tail to it (``None`` when there's no history yet — the timer
    skips drawing until a refresh builds a chart). The live tail itself is
    wired once at the page level, not here.

    Scalar channels plot one (received_at, value) point per row; array
    channels (Waveform-shaped writes) plot the most recent capture as a
    single trace.
    """
    limit = load_project_config().channels.display_max_points
    card.clear()
    with card:
        with ui.card_section():
            ui.label("Chart").classes("font-semibold")
            ui.label(
                f"Every sample up to {limit:,} rows; above that, M4-reduced "
                "(first/last/min/max per pixel column), so spikes are kept."
            ).classes("text-xs text-muted")

        if not rows:
            render_no_data_card(
                ui.column().classes("w-full"),
                title="No samples for the current filters.",
                reason=(
                    "Clear the Since / Until range above, or open the channel without a "
                    "session filter, to see its samples."
                ),
                icon="show_chart",
            )
            return None

        x_values = [_axis_tick(r.get("received_at")) for r in rows]
        y_label = f"value ({unit})" if unit else "value"

        # Array-of-items capture: rows carry a ``value`` list (e.g.
        # scope.waveform's per-trigger waveform). Plot the most recent
        # capture as a single series. We detect array rows from the
        # row shape rather than the registry's declared ``value_type``,
        # since channels written by older sessions can come back
        # classified as ``"struct"`` while still being array-shaped.
        # Note: scalar rows also have a ``value`` column post-C3a-pre,
        # but it's a scalar — the ``isinstance(..., list)`` check
        # disambiguates.
        last_row = rows[-1]
        last_values = last_row.get("value")
        y_axis_scale = False
        if isinstance(last_values, list) and last_values:
            interval = last_row.get("sample_interval_seconds") or 0.0
            if interval:
                # Sample interval recorded → label X as time using the
                # most readable unit for the capture window.
                x_values, x_axis_label = _format_time_axis(interval, len(last_values))
            else:
                x_values = [str(i) for i in range(len(last_values))]
                x_axis_label = "sample"
            y_data: list[Any] = list(last_values)
            # Waveform values can occupy a tiny fraction of their
            # absolute range (a 24mV ripple on a 3.3V rail). Force
            # ECharts to ignore the 0 baseline so the variation is
            # actually visible.
            y_axis_scale = True
        else:
            y_data = [_extract_scalar(r) for r in rows]
            x_axis_label = "received"

        # Offset mode overlays one trace per session on a value axis, for
        # scalar and array channels alike (an array session's captures are
        # appended). Show the legend whenever >1 session is present so each
        # colored trace is identifiable. Time mode keeps the scalar-only
        # multi-session legend; array time mode (eye-diagram) stays legend-off.
        if x_mode == "offset":
            show_legend = _named(_lines(rows, several))
            x_axis: dict[str, Any] = {
                "type": "value",
                "name": "offset",
                "nameLocation": "middle",
                "nameGap": 30,
                "minInterval": 1,  # offsets are integers — no fractional ticks
            }
        else:
            scalar_rows = [r for r in rows if not isinstance(r.get("value"), list)]
            show_legend = (not isinstance(last_values, list) or not last_values) and _named(
                _lines(scalar_rows, several)
            )
            x_axis = {
                "type": "category",
                "data": x_values,
                "name": x_axis_label,
                "nameLocation": "middle",
                "nameGap": 30,
            }

        chart = ui.echart(
            _chart_options(
                channel_id,
                x_axis=x_axis,
                y_axis={"type": "value", "name": y_label, "scale": y_axis_scale},
                series=_build_chart_series(rows, last_values, y_data, x_mode, several),
                show_legend=show_legend,
            )
        ).classes("w-full h-96 px-4 pb-4")
        # ECharts inside a Quasar card_section sometimes initializes with
        # width=0 because the parent's flex layout hasn't sized yet. Force
        # a resize after the page is interactive.
        chart_id = chart.id
        ui.timer(
            0.1,
            lambda: ui.run_javascript(
                f"const el = getElement({chart_id}); if (el && el.chart) el.chart.resize();"
            ),
            once=True,
        )

    return chart


def _append_live_samples(
    chart: ui.echart,
    samples: list[ChannelSample],
    series_by_tag: dict[str, int],
    labels: dict[str, str],
    *,
    multi: bool,
    x_mode: str = "time",
    writers: _Writers | None = None,
) -> None:
    """Route live ``samples`` to the series of their own stream on ``chart``.

    The sole chart-mutating path for live data — called only from the
    page's ``ui.timer`` (on the UI loop), never from a delivery thread.

    Each sample goes to the series ``series_by_tag`` names for its ``wiring`` tag.
    A sample of a stream the page shows (``labels``) but the chart has no series
    for gets a new series on a multi-stream chart; a sample of any other stream is
    dropped, so a page narrowed to one wiring tails only that wiring.

    On a multi-stream chart, a writer of a session with several (``writers``) has its
    own series, named the stream's label and the writer.

    A single-stream chart with named lines appends each sample to the line of its
    (session, writer), adding the line if the history held none of its samples. With
    one unnamed line it appends to that. Array channels (Waveform-shaped writes)
    append to their line on the Offset axis, and replace the trace with the most
    recent capture on the time axis.
    """
    opts = chart.options
    series = opts.get("series") or []
    seen: _Writers = {} if writers is None else writers
    touched = False
    for sample in samples:
        value = sample.value
        session = sample.session_id or ""
        _note_writer(seen, sample.wiring, session, sample.writer_key)
        writer = (sample.writer_key or "")[:8] if len(seen[sample.wiring, session]) > 1 else ""
        x = (
            sample.sample_offset
            if x_mode == "offset"
            else _axis_tick(sample.received_at.isoformat())
        )
        if multi:
            if isinstance(value, list) or not isinstance(value, (int, float)):
                continue  # the one-series-per-stream chart is scalar only
            label = labels.get(sample.wiring)
            if writer:
                if label is None:
                    continue
                name = f"{label} {writer}"
                idx = _series_named(series, name)
            else:
                name, idx = label, series_by_tag.get(sample.wiring)
            if idx is None:
                if name is None:
                    continue
                series.append(_stream_line(name, [], len(series)))
                opts["series"] = series
                idx = len(series) - 1
                if name == label:
                    series_by_tag[sample.wiring] = idx
            series[idx]["data"] = [*(series[idx].get("data") or []), [x, value]]
            touched = True
            continue
        if sample.wiring not in series_by_tag:
            continue  # another stream's sample
        if isinstance(value, list) and value:
            if x_mode == "offset":
                line = _line_of(opts, _line_name(session, writer))
                data = list(line.get("data") or [])
                line["data"] = data + [[len(data) + i, v] for i, v in enumerate(value)]
            else:
                interval = sample.sample_interval_seconds or 0.0
                if interval:
                    x_axis_data, _ = _format_time_axis(interval, len(value))
                else:
                    x_axis_data = [str(i) for i in range(len(value))]
                opts["xAxis"]["data"] = x_axis_data
                opts["series"] = [
                    {
                        "name": "live",
                        "type": "line",
                        "data": list(value),
                        "showSymbol": False,
                        "smooth": False,
                        "lineStyle": {"width": 1.5, "color": colour("chart-1")},
                    }
                ]
            series = opts["series"]
            touched = True
            continue
        # A chart with no points yet has no series: its first line is named.
        named = not series or any(s.get("name") for s in series)
        if named:
            line = _line_of(opts, _line_name(session, writer))
            series = opts["series"]
            points = line.get("data") or []
            if x_mode != "offset" and points and x < points[-1][0]:
                continue  # older than the line's last point: drawn by the next read
            point = [x, value]
        else:
            line = series[0]
            point = [x, value] if x_mode == "offset" else value
        line["data"] = [*(line.get("data") or []), point]
        if x_mode != "offset":
            x_list = list((opts.get("xAxis") or {}).get("data") or [])
            if not named:
                opts["xAxis"]["data"] = [*x_list, x]
            elif x not in x_list:
                # Named lines place a point by its tick: listed once, in time order.
                bisect.insort(x_list, x)
                opts["xAxis"]["data"] = x_list
        touched = True
    if touched:
        chart.update()


def _series_named(series: list[dict[str, Any]], name: str) -> int | None:
    return next((i for i, s in enumerate(series) if s.get("name") == name), None)


def _line_of(opts: dict[str, Any], name: str) -> dict[str, Any]:
    """The series of ``opts`` called ``name``, added (with the legend shown) if absent."""
    series = opts.get("series") or []
    idx = _series_named(series, name)
    if idx is None:
        series.append(_stream_line(name, [], len(series)))
        idx = len(series) - 1
        opts["series"] = series
        if len(series) > 1 and "legend" in opts:
            opts["legend"] = {"show": True, "type": "scroll", "bottom": 8}
    return series[idx]


def _in_filters(
    samples: list[ChannelSample], *, session_id: str, until: str
) -> list[ChannelSample]:
    """The live ``samples`` inside the page's session and Until filters."""
    end = datetime.fromisoformat(until) if until else None
    if end is not None and end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    return [
        s
        for s in samples
        if (not session_id or (s.session_id or "")[:8] == session_id[:8])
        and (end is None or s.received_at <= end)
    ]


def _live_rows(samples: list[ChannelSample], labels: dict[str, str]) -> list[dict[str, Any]]:
    """The live ``samples`` the page's table takes, as history rows: those of a stream
    the page shows."""
    return [
        {
            "received_at": s.received_at.isoformat(),
            "value": s.value,
            "driver_method": s.driver_method,
            "session_id": s.session_id,
            "stream": labels[s.wiring],
        }
        for s in samples
        if s.wiring in labels
    ]


def _prepend_rows_js(table_id: int, rows: list[dict[str, Any]], limit: int) -> str:
    """JavaScript that puts ``rows`` on top of a table in the browser and keeps ``limit``.

    A row already there (an element update reached the browser first) is not added again."""
    return (
        "(() => {"
        f"const rows = mounted_app.elements[{table_id}]?.props.rows; if (!rows) return;"
        f"const added = {json.dumps(rows)};"
        "const have = new Set(rows.slice(0, added.length).map(r => r.id));"
        "rows.splice(0, 0, ...added.filter(r => !have.has(r.id)));"
        f"if (rows.length > {limit}) rows.length = {limit};"
        "})()"
    )


class _DataTable:
    """Raw rows table — received / value / source / session (and, for a name read
    through several wirings, the stream each row came from), most recent first.

    :meth:`render` draws the history rows; :meth:`add` holds live rows until
    :meth:`flush` puts them on top. The table keeps as many rows as a chart draws
    samples (``channels.display_max_points``), or as many as the history had.
    """

    def __init__(self) -> None:
        self._card: ui.card | None = None
        self._table: ui.table | None = None
        self._count: ui.label | None = None
        self._rows: list[dict[str, Any]] = []
        self._pending: list[dict[str, Any]] = []
        self._show_stream = False
        self._limit = 0
        self._next_id = 0

    def render(
        self, card: ui.card, rows: list[dict[str, Any]], *, show_stream: bool = False
    ) -> None:
        """Draw ``rows`` (oldest first) into ``card``."""
        self._card, self._show_stream = card, show_stream
        self._limit = max(load_project_config().channels.display_max_points, len(rows))
        self._pending = []
        self._rows = [self._row(r) for r in reversed(rows)]
        self._draw()

    def add(self, rows: list[dict[str, Any]]) -> None:
        """Hold live ``rows`` (oldest first) for the next :meth:`flush`."""
        self._pending = [*self._pending, *rows][-self._limit :] if self._card else []

    def flush(self) -> None:
        """Put the held rows on top. The page and sort order chosen stay.

        Only the new rows are sent. The browser and this copy each add them and
        drop the oldest past the limit; an element update would send every row."""
        if not self._pending:
            return
        newest = [self._row(r) for r in reversed(self._pending)]
        self._pending = []
        if self._table is None or self._count is None:
            self._rows = [*newest, *self._rows][: self._limit]
            self._draw()
            return
        with self._table._props.suspend_updates():
            self._table.rows[0:0] = newest
            del self._table.rows[self._limit :]
        self._rows = self._table.rows
        self._table.client.run_javascript(_prepend_rows_js(self._table.id, newest, self._limit))
        self._count.set_text(self._count_text())

    def _row(self, r: dict[str, Any]) -> dict[str, Any]:
        # Session column shows the operator-readable label (UUT serial
        # + start time) rather than the raw UUID prefix. Matches the
        # no-synthetic-IDs-in-operator-UI rule and the chart legend
        # rendered by item 18b.
        sid = str(r.get("session_id") or "")
        self._next_id += 1
        return {
            "id": str(self._next_id),
            "stream": r.get("stream", ""),
            "received_at": format_datetime(r.get("received_at")),
            "value": _value_summary(r),
            "source": r.get("driver_method") or "",
            "session": lookup_session_label(sid)[0] if sid else "",
        }

    def _count_text(self) -> str:
        return f"{len(self._rows)} sample(s) — most recent first."

    def _draw(self) -> None:
        if self._card is None:
            return
        # A rebuild keeps the page, rows per page and sort order the user chose.
        chosen = dict(self._table.pagination) if self._table is not None else None
        self._table = None
        self._card.clear()
        with self._card:
            with ui.card_section():
                ui.label("Data").classes("font-semibold")
                self._count = ui.label(self._count_text()).classes("text-xs text-muted")

            if not self._rows:
                return

            columns = [
                {"name": name, "label": label, "field": name, "align": align}
                for name, label, align in (
                    ("received_at", "Received", "left"),
                    ("value", "Value", "right"),
                    ("source", "Source", "left"),
                    ("session", "Session", "left"),
                )
            ]
            if self._show_stream:
                columns.insert(
                    1, {"name": "stream", "label": "Stream", "field": "stream", "align": "left"}
                )
            self._table = data_table(
                columns=columns,
                rows=self._rows,
                row_key="id",
                time_columns=["received_at"],
            )
            if chosen is not None:
                self._table.pagination = chosen


class _Filters:
    """Lazy-read filter values from the UTC date handles.

    ``session_id`` is intentionally NOT here — it's URL-only and
    flows through the page-level ``session`` parameter, never via
    a filter widget (see :func:`session_filter_banner`).

    ``.since_handle`` / ``.until_handle`` are :class:`UtcDateHandle` instances
    whose ``.value`` is always UTC or ``None`` — the JS layer converts before
    Python sees any value.
    """

    since_handle: UtcDateHandle
    until_handle: UtcDateHandle

    def since(self) -> str:
        return (self.since_handle.value or "").strip()

    def until(self) -> str:
        return (self.until_handle.value or "").strip()


def _extract_scalar(row: dict[str, Any]) -> Any:
    """Pick the numeric value from a scalar-channel row."""
    for key in ("value", "y", "reading"):
        if key in row and row[key] is not None:
            return row[key]
    # Fallback: first non-metadata field
    for k, v in row.items():
        if k not in ("received_at", "sampled_at", "driver_method", "session_id") and v is not None:
            return v
    return None


def _is_plottable(row: dict[str, Any]) -> bool:
    """True when the chart can draw the row: a number, a bool, or a list holding one."""
    value = _extract_scalar(row)
    return any(isinstance(v, (int, float)) for v in (value if isinstance(value, list) else [value]))


def _value_summary(row: dict[str, Any]) -> str:
    """Render the row's value compactly (full numbers; truncate arrays).

    Post-C3a-pre: both scalar and array rows have a ``value`` column;
    array rows' ``value`` is a list. Disambiguate by type.
    """
    payload = row.get("value")
    if isinstance(payload, list):
        head = ", ".join(f"{v:.4g}" if isinstance(v, (int, float)) else str(v) for v in payload[:4])
        more = "" if len(payload) <= 4 else f" … +{len(payload) - 4} more"
        return f"[{head}{more}]"
    val = _extract_scalar(row)
    if isinstance(val, (int, float)):
        return f"{val:.6g}"
    return "" if val is None else str(val)


def _format_time_axis(interval: float, n: int) -> tuple[list[str], str]:
    """Build X-axis tick labels + axis title for a sample-interval capture.

    In the unit :func:`time_axis_unit` picks for the capture window.
    """
    unit, scale = time_axis_unit(interval * max(n - 1, 1))
    return (
        [f"{i * interval * scale:.4g}" for i in range(n)],
        f"time ({unit})",
    )


def _build_chart_series(
    rows: list[dict[str, Any]],
    last_values: list[Any] | None,
    y_data: list[Any],
    x_mode: str = "time",
    several: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Build the ECharts ``series`` array.

    For waveform channels with multiple captures, every capture gets
    its own translucent line so the operator sees an eye-diagram-
    style overlay (newer captures land on top of older). The latest
    capture stays opaque so it's identifiable. Capped at 50 captures
    to keep the render cheap.

    For scalar channels with more than one (session, writer) in the
    rows, build one series for each so its points get a distinct
    color and a legend entry (the session's operator-readable label,
    plus the writer for a session's further writers). A scalar channel
    with only one keeps the single-line shape.
    """
    # Offset overlay treats array channels like scalars: append each
    # session's captures into one trace (see _build_offset_array_series).
    if x_mode == "offset" and isinstance(last_values, list) and last_values:
        return _build_offset_array_series(rows, several)

    # Scalar channel (or empty array): plot the scalar series from y_data.
    # ``last_values`` for scalar channels is a single float — guard with
    # isinstance before treating it as iterable.
    if not isinstance(last_values, list) or not last_values:
        return _build_scalar_series(rows, y_data, x_mode, several)

    waveform_rows = [r for r in rows if isinstance(r.get("value"), list) and r.get("value")]
    if len(waveform_rows) <= 1:
        return [
            {
                "type": "line",
                "data": list(last_values),
                "showSymbol": False,
                "smooth": False,
            }
        ]

    return _build_waveform_series(waveform_rows)


def _build_scalar_series(
    rows: list[dict[str, Any]],
    y_data: list[Any],
    x_mode: str = "time",
    several: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Build the scalar-channel series array.

    Groups by (session, writer) so each run's and each process's points
    get their own line. When only one is present (the common case with a
    session-scoped deep-link, or a channel that has only ever been
    written from one session), returns a single unnamed series. Otherwise
    one named series each, so the legend identifies which is which.

    ``x_mode`` controls the X placement. ``"time"`` plots each point at
    its ``received_at`` against a shared time axis (sessions sit
    side-by-side along the timeline). ``"offset"`` plots each session's
    values against their per-session ``offset`` as ``[offset, value]``
    pairs on a value axis, so sessions overlay aligned at offset 0.
    """
    lines = _lines(rows, several)
    if not _named(lines):
        data = (
            [[r.get("sample_offset"), _extract_scalar(r)] for r in rows]
            if x_mode == "offset"
            else y_data
        )
        return [
            {
                "type": "line",
                "data": data,
                "showSymbol": False,
                "smooth": False,
            }
        ]

    # Several lines: one series per (session, writer), rows in received order.
    series: list[dict[str, Any]] = []
    for (sid, writer), found in lines.items():
        points = []
        for r in found:
            value = _extract_scalar(r)
            if value is None:
                continue
            # time: [tick, value] pairs on the shared category axis (a tick
            # missing from a line renders as a gap, not a zero). offset:
            # [offset, value] pairs on the value axis, lines aligned at 0.
            x = r.get("sample_offset") if x_mode == "offset" else _axis_tick(r.get("received_at"))
            points.append([x, value])
        if points:
            series.append(_stream_line(_line_name(sid, writer), points, len(series)))
    return series


def _named(lines: dict[tuple[str, str], list[dict[str, Any]]]) -> bool:
    """Whether the chart's lines carry names: several, or one writer of several."""
    return len(lines) > 1 or any(writer for _, writer in lines)


def _build_offset_array_series(
    rows: list[dict[str, Any]], several: set[str] | None = None
) -> list[dict[str, Any]]:
    """Offset overlay for array channels: append each (session, writer)'s captures.

    A writer's captures (each an array value at a successive offset) are
    concatenated in offset order into one trace, plotted as ``[position,
    value]`` pairs against a running sample position. One series per (session, writer),
    overlaid and aligned at 0 — the array analog of the scalar offset overlay.
    """
    captures = [r for r in rows if isinstance(r.get("value"), list) and r.get("value")]
    series: list[dict[str, Any]] = []
    for (sid, writer), srows in _lines(captures, several).items():
        srows.sort(key=lambda r: r.get("sample_offset") or 0)
        points: list[list[Any]] = []
        pos = 0
        for r in srows:
            for v in r["value"]:
                points.append([pos, v])
                pos += 1
        series.append(_stream_line(_line_name(sid, writer), points, len(series)))
    return series


# Captures shown as full per-trace lines fading from bold blue (newest)
# to faint gray (Nth oldest). Older captures collapse into a single
# min/max envelope so 100s of historic captures don't make the chart
# unreadable.
_RECENT_WINDOW = 10


def _build_waveform_series(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-capture lines (recent) + min/max envelope (older)."""
    # ``r.get("value")`` may be a scalar (for scalar channels) or a list
    # (for array channels) — guard with isinstance to skip non-list rows.
    captures = [list(r.get("value") or []) for r in rows if isinstance(r.get("value"), list)]
    captures = [c for c in captures if c]
    if not captures:
        return []
    if len(captures) == 1:
        return [
            {
                "type": "line",
                "name": "Latest",
                "data": captures[0],
                "showSymbol": False,
                "smooth": False,
                "lineStyle": {"width": 1.5, "opacity": 1.0, "color": colour("chart-1")},
                "tooltip": {"show": True},
            }
        ]

    recent = captures[-_RECENT_WINDOW:]
    old = captures[:-_RECENT_WINDOW]

    series: list[dict[str, Any]] = []
    if old:
        series.extend(_envelope_series(old))
    series.extend(_recent_gradient_series(recent))
    return series


def _envelope_series(old: list[list[float]]) -> list[dict[str, Any]]:
    """Min/max band across all ``old`` captures, rendered as one filled area.

    ECharts trick: stack two series, the lower being the floor and
    the second being the *delta* (max − min) with ``areaStyle``. The
    visible area is exactly the band between min and max. Both
    series have invisible lines so only the fill shows.
    """
    width = min(len(c) for c in old)
    if width == 0:
        return []
    lo: list[float] = []
    hi: list[float] = []
    for i in range(width):
        col = [c[i] for c in old]
        lo.append(min(col))
        hi.append(max(col))
    delta = [h - lo_i for h, lo_i in zip(hi, lo, strict=True)]
    invisible = {"width": 0, "opacity": 0}
    return [
        {
            "type": "line",
            "name": "history floor",
            "data": lo,
            "stack": "envelope",
            "showSymbol": False,
            "lineStyle": invisible,
            "tooltip": {"show": False},
            "silent": True,
            "z": 0,
        },
        {
            "type": "line",
            "name": "history range",
            "data": delta,
            "stack": "envelope",
            "showSymbol": False,
            "lineStyle": invisible,
            "areaStyle": {"color": colour("dot"), "opacity": 0.18},
            "tooltip": {"show": False},
            "silent": True,
            "z": 0,
        },
    ]


def _recent_gradient_series(recent: list[list[float]]) -> list[dict[str, Any]]:
    """Per-capture lines for the last K captures, fading by age: one series, one colour, older
    captures fainter. Gray is reserved for the historical-range band underneath. Only the
    latest contributes to the tooltip.
    """
    color = colour("chart-1")
    n = len(recent)
    series: list[dict[str, Any]] = []
    for idx, samples in enumerate(recent):
        is_latest = idx == n - 1
        # idx counts up with newer traces; reverse so 0 → latest.
        steps_back = n - 1 - idx
        if is_latest:
            line_style = {"width": 1.5, "opacity": 1.0, "color": color}
        else:
            # Slight fade so even the slow desaturation doesn't make
            # back-to-back captures stamp on top of each other.
            opacity = max(0.3, 0.8 - 0.08 * steps_back)
            line_style = {"width": 1.0, "opacity": opacity, "color": color}
        series.append(
            {
                "type": "line",
                "name": "Latest" if is_latest else f"-{steps_back}",
                "data": samples,
                "showSymbol": False,
                "smooth": False,
                "lineStyle": line_style,
                "z": 10 if is_latest else 5,
                "tooltip": {"show": is_latest},
                "silent": not is_latest,
            }
        )
    return series


def _axis_tick(ts: Any) -> str:
    """Compact ``YYYY-MM-DD HH:MM:SS`` for ECharts categorical axis labels, in the browser's
    time zone.

    ECharts renders axis ticks as plain text, so the HTML-wrapped
    output of :func:`format_datetime` doesn't apply here.
    """
    return local_time_text(ts)
