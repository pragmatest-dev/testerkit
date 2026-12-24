"""Results detail page — skeleton-first, reactive bindings for in-flight runs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any, NamedTuple
from uuid import UUID

from nicegui import run, ui

from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import RunSummary
from testerkit.data.run_ids import AmbiguousRunIdError, short_run_id
from testerkit.execution.run_config import read_rehearsal
from testerkit.ui.components.artifact_grid import (
    SavedBy,
    captures_by_step,
    files_by_step,
    render_artifact_grid,
    step_labels,
)
from testerkit.ui.pages.channels.list import build_channels_table, channel_row
from testerkit.ui.pages.events.list import MAX_EVENTS, event_rows, render_events_table
from testerkit.ui.shared.components import (
    attach_status_chip,
    data_table,
    display_status,
    format_datetime,
    format_number,
    format_values,
    info_field,
    page_layout,
    push_url_state,
    render_no_data_card,
    render_skeleton,
    stat_card,
    status_chip_classes,
    status_row_fields,
    subscribe_with_refresh,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    aggregate_run_stats,
    get_run_channels,
    get_run_detail,
    get_run_events,
    get_run_vectors,
    get_session_steps,
    list_all_runs,
)

logger = logging.getLogger(__name__)

_LIVE_EVENT_TYPES = [
    "run.ended",
    "test.step_started",
    "test.step_ended",
    "test.measurement",
]


@ui.page("/results/{run_id}")
async def result_detail_page(run_id: str, tab: str = "", show: str = "", step: str = ""):
    """Single result detail page.

    Skeleton-first: chrome appears immediately while data loads off the
    event loop. For in-flight runs three reactive strategies are used:

    * ``@ui.refreshable`` — status chip (CSS class + conditional "Live"
      indicator) and overview stats (conditional counts). Rebuilds the
      widget subtree when called; correct for sections with structural
      changes.
    * ``bind_text_from`` — "Ended" timestamp label.  NiceGUI polls the
      state dict and patches the DOM text node — no widget rebuild.
    * ``table.rows = …; table.update()`` — steps and measurements.
      Vue diffs the new row list against the rendered rows; only changed
      cells are patched.  The ``no-data`` Quasar slot handles the
      empty-state message without a separate visibility toggle.
    """
    create_layout(f"Run {short_run_id(run_id)}")

    with page_layout(gap="gap-3"):
        loading = ui.column().classes("w-full gap-3")
        with loading:
            ui.card().classes("w-full h-20 animate-pulse bg-slate-200 rounded")
            ui.card().classes("w-full h-48 animate-pulse bg-slate-200 rounded")

        drawn_at = datetime.now(UTC)  # before the snapshot read, for the live subscribe below
        try:
            run_obj, steps, measurements, is_multi_site = await run.io_bound(get_run_detail, run_id)
        except AmbiguousRunIdError as exc:
            loading.delete()
            _render_not_found(str(exc))
            return
        vectors = await run.io_bound(get_run_vectors, run_id) if run_obj else []
        # The rehearsal line is looked up by the whole id; the page's may be a start of it.
        rehearsal = (
            await run.io_bound(read_rehearsal, str(run_obj.test_run_id)) if run_obj else None
        )

        loading.delete()

        if not run_obj:
            _render_not_found("Run not found.")
            return
        run_id = str(run_obj.test_run_id)

        is_live = run_obj.ended_at is None

        # Per-connection state.  All reactive bindings and closures below
        # read from this dict; there is one instance per page load.
        state: dict[str, Any] = {
            "run": run_obj,
            "steps": steps,
            "measurements": measurements,
            # Plain string for bind_text_from on the "Ended" label.
            "ended_text": format_datetime(run_obj.ended_at) if run_obj.ended_at else "—",
            # Steps tab "Show" filter (mirrored in the URL) and the expanded summary rows.
            "show": _normalize_show(show),
            "expanded": frozenset(),
            # The step whose files and captures are shown; "" shows every step's.
            "step": step,
            "saved": _saved(steps, vectors),
        }

        def steps_rows() -> list[dict]:
            return _build_step_rows(
                state["steps"],
                parent_ended_at=state["run"].ended_at,
                show=state["show"],
                expanded=state["expanded"],
            )

        def push_page_state(active_tab: str) -> None:
            push_url_state(
                f"/results/{run_id}",
                {
                    "tab": active_tab if active_tab != "Overview" else "",
                    "show": "" if state["show"] == "all" else state["show"],
                    "step": state["step"],
                },
            )

        def render_saved() -> None:
            _render_saved(files_slot, run_id, state["saved"].files, state["step"], on_step, _FILES)
            _render_saved(
                captures_slot, run_id, state["saved"].captures, state["step"], on_step, _CAPTURES
            )

        def on_step(selected: str) -> None:
            state["step"] = selected
            render_saved()
            push_page_state(str(tabs.value or ""))

        def show_saved(event: Any) -> None:
            """Open the files (or captures) of the step and conditions a measurement is from."""
            state["step"] = event.args["step"]
            render_saved()
            tab_panels.set_value(event.args["tab"])

        def refresh_steps_table() -> None:
            steps_table.columns = _step_columns(state["steps"])
            steps_table.rows = steps_rows()
            _set_no_data(steps_table, state["show"])
            steps_table.update()

        def on_steps_row_click(row: dict) -> None:
            group = row.get("group_key")
            if group is None:
                return
            expanded = set(state["expanded"])
            expanded ^= {group}
            state["expanded"] = frozenset(expanded)
            refresh_steps_table()

        def on_show_change(event: Any) -> None:
            state["show"] = _normalize_show(
                next((k for k, label in _SHOW_LABELS.items() if label == event.value), "all")
            )
            state["expanded"] = frozenset()
            refresh_steps_table()
            push_page_state(str(tabs.value or ""))

        # ── @ui.refreshable (structural changes or CSS class swaps) ──────

        @ui.refreshable
        def render_status_chip() -> None:
            """Outcome chip + animated "Live" dot.

            @ui.refreshable because the chip's Tailwind colour class changes
            on finalisation, and the "Live" row is conditionally present.
            """
            r: RunSummary = state["run"]
            status = display_status(
                started_at=r.started_at,
                ended_at=r.ended_at,
                outcome=r.outcome or None,
            )
            chip_cls = status_chip_classes(status)
            ui.label(status.upper()).classes(f"px-2 py-0.5 rounded text-xs font-medium {chip_cls}")
            if r.ended_at is None:
                with ui.row().classes("items-center gap-1"):
                    ui.element("span").classes("w-2 h-2 rounded-full bg-blue-500 animate-pulse")
                    ui.label("Live").classes("text-xs text-blue-600 font-medium")

        @ui.refreshable
        def render_overview() -> None:
            """Stats cards.

            @ui.refreshable because counts and pass-rate percentages change
            with every step/measurement event.  tab_panels / steps_tab /
            measurements_tab are captured by closure (late-binding; they
            exist by the time this is first called).
            """
            stats = aggregate_run_stats(state["steps"], state["measurements"])
            _render_overview_tab(
                stats["total_steps"],
                stats["failed_steps"],
                stats["total_measurements"],
                stats["passed_measurements"],
                stats["failed_measurements"],
                on_show_steps=lambda: tab_panels.set_value("Steps"),
                on_show_measurements=lambda: tab_panels.set_value("Measurements"),
            )

        # ── Static header card ────────────────────────────────────────────
        # data-testid attributes are stable selectors for the
        # screenshot-regeneration script (scripts/regenerate-ui-
        # screenshots.py). Don't drop them without updating that
        # script's MANIFEST.
        with ui.card().classes("w-full sticky top-0 z-10").props('data-testid="result-header"'):
            with ui.card_section().classes("py-2 px-3"):
                with ui.row().classes("items-center justify-between w-full"):
                    with ui.row().classes("items-center gap-3"):
                        ui.label("Test Run Summary").classes("text-base font-semibold")
                        render_status_chip()
                    ui.button(
                        "Back",
                        icon="arrow_back",
                        on_click=lambda: ui.navigate.to("/results"),
                    ).props("flat dense")

            with ui.card_section().classes("py-2 px-3"):
                if rehearsal:
                    ui.label(rehearsal).classes("text-sm text-amber-700")
                with ui.row().classes("flex-wrap gap-x-10 gap-y-2 w-full"):
                    info_field("Part Number", run_obj.uut_part_number or "")
                    info_field("Serial", run_obj.uut_serial_number or "")
                    info_field("Hostname", run_obj.station_hostname or "")
                    info_field("Project", run_obj.project_name or "")
                    info_field("Started", format_datetime(run_obj.started_at))
                    # bind_content_from: NiceGUI patches only the HTML content
                    # when state["ended_text"] changes — no widget rebuild.
                    # ui.html (not ui.label) because format_datetime returns
                    # a <span class="testerkit-time"> wrapper for browser-local
                    # time formatting; bind_text_from would escape it as text.
                    with ui.column().classes("gap-1"):
                        ui.label("Ended").classes("text-xs text-slate-500 uppercase")
                        ui.html(content=state["ended_text"], sanitize=False).bind_content_from(
                            state, "ended_text"
                        ).classes("font-semibold")

        # Parallel-gantt gate: session→runs fan-out, not site_index
        # null-ness (site_index is always present now — 0-based,
        # default 0 — so it can no longer distinguish a single-UUT run
        # from a multi-site sibling).
        has_sites = is_multi_site
        session_id = run_obj.session_id

        timeline_tab: Any = None
        with ui.tabs().props("inline-label no-caps dense").classes("w-full") as tabs:
            overview_tab = ui.tab("Overview", icon="dashboard")
            steps_tab = ui.tab("Steps", icon="list_alt")
            measurements_tab = ui.tab("Measurements", icon="science")
            files_tab = ui.tab("Files", icon="folder")
            channels_tab = ui.tab("Channels", icon="signal_cellular_alt")
            events_tab = ui.tab("Events", icon="notifications")
            if has_sites and session_id:
                timeline_tab = ui.tab("Execution Timeline", icon="timeline")
            history_tab = ui.tab("UUT History", icon="history")
        ui.add_css(
            ".q-tab__icon { font-size: 1rem !important; }"
            ".q-tab { min-height: 32px !important; padding: 0 12px !important; }"
        )

        timeline_container: Any = None
        history_container: Any = None

        # Initial tab from URL ?tab= param.
        _tab_lookup: dict[str, Any] = {
            "Steps": steps_tab,
            "Measurements": measurements_tab,
            "Files": files_tab,
            "Channels": channels_tab,
            "Events": events_tab,
            "UUT History": history_tab,
        }
        if timeline_tab is not None:
            _tab_lookup["Execution Timeline"] = timeline_tab
        initial_tab = _tab_lookup.get(tab, overview_tab)

        # tab_panels / steps_tab / measurements_tab are now in scope for the
        # render_overview closure (late-binding).
        with ui.tab_panels(tabs, value=initial_tab).classes("w-full flex-1 min-h-0") as tab_panels:
            with ui.tab_panel(overview_tab).props('data-testid="result-overview"'):
                render_overview()

            with ui.tab_panel(steps_tab).props('data-testid="result-steps"'):
                # table.rows + table.update() path: create the table once,
                # store the ref, update rows on live refresh.  The Quasar
                # no-data slot shows the empty-state message without a
                # separate visibility binding.
                # Filters render above the data they filter.
                with ui.row().classes("items-center gap-2 pb-2"):
                    ui.select(
                        list(_SHOW_LABELS.values()),
                        value=_SHOW_LABELS[state["show"]],
                        label="Show",
                        on_change=on_show_change,
                    ).props("dense outlined").classes("w-40").props('data-testid="steps-show"')
                steps_table = _create_steps_table(
                    steps_rows(),
                    columns=_step_columns(state["steps"]),
                    show=state["show"],
                    on_row_click=on_steps_row_click,
                )

            with ui.tab_panel(measurements_tab).props('data-testid="result-measurements"'):
                meas_table = _create_meas_table(state["measurements"], state["saved"], show_saved)

            with ui.tab_panel(files_tab).props('data-testid="result-files"'):
                files_slot = ui.column().classes("w-full")

            with ui.tab_panel(channels_tab).props('data-testid="result-channels"'):
                channels_slot = ui.column().classes("w-full")
                render_skeleton(channels_slot, "h-32")
                captures_slot = ui.column().classes("w-full pt-3")

            with ui.tab_panel(events_tab).props('data-testid="result-events"'):
                events_slot = ui.column().classes("w-full h-full gap-0")
                render_skeleton(events_slot, "h-64")

            if has_sites and timeline_tab is not None and session_id:
                with ui.tab_panel(timeline_tab):
                    timeline_container = ui.column().classes("w-full")
                    render_skeleton(timeline_container, "h-64")

            with ui.tab_panel(history_tab):
                history_container = ui.column().classes("w-full")
                render_skeleton(history_container, "h-32")

        render_saved()

        # ── Lazy secondary tabs (static; no live refresh needed) ──────────
        timeline_loaded = {"done": False}
        history_loaded = {"done": False}

        async def _load_timeline() -> None:
            if timeline_loaded["done"] or timeline_container is None or not session_id:
                return
            timeline_loaded["done"] = True
            session_steps = await run.io_bound(get_session_steps, session_id)
            _render_timeline_tab(
                timeline_container, session_steps, current_site_index=run_obj.site_index
            )

        async def _load_history() -> None:
            if history_loaded["done"] or history_container is None:
                return
            history_loaded["done"] = True
            all_runs = await run.io_bound(list_all_runs, 100)
            _render_history_tab(history_container, run_id, run_obj, all_runs)

        # Read when first opened, then again as a live run goes on.
        opened: dict[str, ui.table | None] = {}
        events: list[dict[str, Any]] = []

        async def _load_channels() -> None:
            streams = await run.io_bound(get_run_channels, state["run"], multi_site=is_multi_site)
            rows = sorted((channel_row(s) for s in streams), key=lambda r: r["key"])
            table = opened.get("Channels")
            if table is not None:
                table.rows = rows
                table.update()
                return
            channels_slot.clear()
            opened["Channels"] = None
            with channels_slot:
                if rows:
                    opened["Channels"] = build_channels_table(rows, session_id=str(session_id))
                else:
                    render_no_data_card(
                        channels_slot,
                        title="This run recorded no channels.",
                        reason=(
                            "Instrument readings, and values a test writes with stream() or "
                            "captures with observe(), appear here."
                        ),
                        icon="signal_cellular_off",
                    )

        async def _load_events() -> None:
            events[:] = await run.io_bound(get_run_events, run_id, str(session_id), MAX_EVENTS)
            table = opened.get("Events")
            if table is not None:
                table.rows = event_rows(events)
                table.update()
                return
            opened["Events"] = render_events_table(
                events_slot,
                events,
                none_title="This run has no events.",
                none_reason="Its event log is no longer kept, or it was imported without one.",
            )

        async def _load_tab(active: str) -> None:
            if active == "Channels":
                await _load_channels()
            elif active == "Events":
                await _load_events()

        async def _on_tab_change(_: Any) -> None:
            active = str(tabs.value or "")
            # Mirror tab into URL so bookmarks / back-nav land on the same view.
            push_page_state(active)
            if active == "Execution Timeline":
                await _load_timeline()
            elif active == "UUT History":
                await _load_history()
            elif active not in opened:
                await _load_tab(active)

        tabs.on_value_change(_on_tab_change)

        if not is_live:
            ui.timer(0.1, _load_history, once=True)
        if tab in ("Channels", "Events"):
            ui.timer(0.1, lambda: _load_tab(tab), once=True)

        # ── Live refresh (in-flight runs only) ────────────────────────────
        if is_live:
            unsubscribe_ref: list[Any] = []

            async def _live_refresh() -> None:
                new_run, new_steps, new_meas, _new_is_multi_site = await run.io_bound(
                    get_run_detail, run_id
                )
                if new_run is None:
                    return

                state.update({"run": new_run, "steps": new_steps, "measurements": new_meas})

                # @ui.refreshable: structural/CSS sections.
                render_status_chip.refresh()
                render_overview.refresh()

                # table.rows + update(): Vue diffs rows — no widget teardown.
                refresh_steps_table()

                new_vectors = await run.io_bound(get_run_vectors, run_id)
                saved, before = _saved(new_steps, new_vectors), state["saved"]
                state["saved"] = saved
                meas_table.rows = _build_meas_rows(new_meas, saved)
                meas_table.update()
                # Redrawn only for a new file: a card reads its file.
                if (saved.files, saved.captures) != (before.files, before.captures):
                    render_saved()
                if (active := str(tabs.value or "")) in opened:
                    await _load_tab(active)

                # bind_text_from polling picks this up automatically.
                if new_run.ended_at is not None:
                    state["ended_text"] = format_datetime(new_run.ended_at)
                    if unsubscribe_ref:
                        unsubscribe_ref[0]()  # stop receiving events

            try:
                es = EventStore.get_shared(resolve_data_dir())
                unsub = subscribe_with_refresh(
                    es,
                    _LIVE_EVENT_TYPES,
                    _live_refresh,
                    debounce_seconds=0.5,
                    run_id=UUID(run_obj.test_run_id),
                    drawn_at=drawn_at,
                )
                unsubscribe_ref.append(unsub)
            except (ConfigError, FlightQueryError, OSError, RuntimeError) as exc:
                # Events daemon not running / Flight server unreachable —
                # page stays static (no live refresh) but otherwise renders
                # normally. Same narrow scope as channels/list.py:131-144.
                logger.debug("Live updates unavailable: %s", exc)

            # One immediate refresh catches anything emitted between page
            # load and subscription attachment.
            ui.timer(0, _live_refresh, once=True)

        ui.link("← Back to Results", "/results").classes("text-blue-600 hover:underline")


# ── Table row builders (pure — no NiceGUI calls) ──────────────────────────────


_SHOW_LABELS = {"all": "All", "ran": "Ran", "not_run": "Didn't run"}


def _normalize_show(value: str) -> str:
    """The ``?show=`` URL value, or ``all`` for a missing or unknown one."""
    return value if value in _SHOW_LABELS else "all"


def _no_steps_message(show: str) -> str:
    """The empty state of the steps table: the cause and the next step."""
    if show == "all":
        return "No steps recorded yet."
    return (
        f"No steps match Show: {_SHOW_LABELS[show]}. Set Show to All to see every step and vector."
    )


def _did_not_run(step: Any) -> bool:
    """A record that never started (a not-started or skipped placeholder)."""
    return step.started_at is None


def _unrun_summary(points: list) -> str:
    """``997 points not started: vin 3.3…12.0`` for a run of unrun vector rows."""
    names = sorted({name for p in points for name in (p.inputs or {})})
    parts = []
    for name in names:
        values = [p.inputs[name] for p in points if name in (p.inputs or {})]
        numeric = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if numeric and len(numeric) == len(values):
            parts.append(f"{name} {format_number(min(numeric))}…{format_number(max(numeric))}")
        else:
            parts.append(f"{name} {', '.join(sorted({str(v) for v in values}))}")
    suffix = f": {'; '.join(parts)}" if parts else ""
    return f"{len(points)} points not started{suffix}"


def _collapse_unrun(steps: list, expanded: frozenset[str]) -> list[Any]:
    """Steps with each run of consecutive unrun vector rows of one step as a group entry.

    A group is ``(group_key, points)``; a lone unrun vector row stays a plain row. An
    expanded group is followed by its points.
    """
    out: list[Any] = []
    i = 0
    while i < len(steps):
        s = steps[i]
        if s.vector_index is None or not _did_not_run(s):
            out.append(s)
            i += 1
            continue
        j = i
        while (
            j < len(steps)
            and steps[j].vector_index is not None
            and _did_not_run(steps[j])
            and steps[j].step_path == s.step_path
        ):
            j += 1
        points = steps[i:j]
        if len(points) == 1:
            out.append(s)
        else:
            key = f"{s.step_path}#{s.vector_index}"
            out.append((key, points))
            if key in expanded:
                out.extend(points)
        i = j
    return out


def _build_step_rows(
    steps: list,
    *,
    parent_ended_at: Any = None,
    show: str = "all",
    expanded: frozenset[str] = frozenset(),
) -> list[dict]:
    if show == "ran":
        steps = [s for s in steps if not _did_not_run(s)]
    elif show == "not_run":
        steps = [s for s in steps if _did_not_run(s)]
    rows: list[dict] = []
    for ordinal, s in enumerate(_collapse_unrun(steps, expanded)):
        if isinstance(s, tuple):
            key, points = s
            first = points[0]
            display = first.step_path or first.step_name or ""
            rows.append(
                {
                    "row_key": f"group:{key}",
                    "group_key": key,
                    "step_index": first.step_index if first.step_index is not None else ordinal,
                    "step_name": display,
                    "step_section": first.step_section or "",
                    "vector_index": f"{points[0].vector_index}–{points[-1].vector_index}",
                    **status_row_fields(
                        started_at=None,
                        ended_at=None,
                        outcome=first.outcome,
                        parent_ended_at=parent_ended_at,
                        column="outcome",
                    ),
                    "duration_s": "—",
                    "measurement_count": 0,
                    "message": _unrun_summary(points),
                    "inputs": "",
                    "outputs": "",
                }
            )
            continue
        rows.append(_step_row(s, ordinal, parent_ended_at))
    return rows


def _step_row(s: Any, ordinal: int, parent_ended_at: Any) -> dict:
    """One steps-table row for a step or vector record."""
    # Display step identity: prefer step_path (sequence-qualified, e.g.
    # ``TestPowerSequence/test_efficiency``); fall back to step_name for
    # rows where the path isn't populated.
    display = s.step_path or s.step_name or ""
    if s.step_index is None:
        # Surfaced as a warning so broken data is visible — historically
        # this fallback masked an indexing bug silently.
        logger.warning(
            "Step row missing step_index (step_path=%r); using ordinal %d",
            display,
            ordinal,
        )
        step_idx = ordinal
    else:
        step_idx = s.step_index
    return {
        # Stable per-row key (fix for class-level sweeps where multiple
        # rows share the same step_index): combine step_path with
        # vector_index so duplicates don't collapse.
        "row_key": f"{display}#{s.vector_index or 0}#{ordinal}",
        # # column = sequence-relative position (same for all sweep
        # variants of a function); Vector column distinguishes them.
        "step_index": step_idx,
        "step_name": display,
        "step_section": s.step_section or "",
        "vector_index": s.vector_index if s.vector_index is not None else 0,
        **status_row_fields(
            started_at=s.started_at,
            ended_at=s.ended_at,
            outcome=s.outcome,
            parent_ended_at=parent_ended_at,
            column="outcome",
        ),
        "duration_s": f"{s.duration_s:.3f}" if s.duration_s is not None else "—",
        "measurement_count": s.measurement_count if s.measurement_count is not None else 0,
        "message": getattr(s, "message", None) or "",
        # Per-vector inputs / outputs — surfaced as compact "k=v"
        # strings so the table cell stays one line. Empty dict
        # renders as empty string.
        "inputs": format_values(getattr(s, "inputs", None)),
        "outputs": format_values(getattr(s, "outputs", None)),
    }


class _Saved(NamedTuple):
    """What the run's steps saved, by the name the page gives each step execution."""

    files: dict[str, list[tuple[str, str]]]
    captures: dict[str, list[tuple[str, str]]]
    labels: dict[SavedBy, str]


def _saved(steps: list, vectors: list) -> _Saved:
    rows = [*steps, *vectors]
    return _Saved(files_by_step(rows), captures_by_step(rows), step_labels(rows))


def _build_meas_rows(measurements: list, saved: _Saved) -> list[dict]:
    def beside(m: dict) -> dict:
        label = saved.labels.get(SavedBy.of(m), "")
        return {
            "saved_by": label,
            "files": len(saved.files.get(label, ())),
            "captures": len(saved.captures.get(label, ())),
        }

    return [
        {
            "row_key": str(i),
            **beside(m),
            "step_name": m.get("step_name", ""),
            "name": m.get("measurement_name", ""),
            "value": _format_measurement_value(m),
            "limits": (
                f"{format_number(m.get('limit_low'))} – {format_number(m.get('limit_high'))}"
                if m.get("limit_low") is not None or m.get("limit_high") is not None
                else "—"
            ),
            "outcome": m.get("measurement_outcome", ""),
        }
        for i, m in enumerate(measurements)
    ]


def _format_measurement_value(m: dict) -> str:
    """Prefer fixed-schema fields; fall back to legacy dynamic-attr expansion."""
    val = m.get("measurement_value") if m.get("measurement_value") is not None else m.get("value")
    unit = m.get("measurement_unit") or m.get("unit") or ""
    if val is None:
        return "—"
    formatted = format_number(val)
    return f"{formatted} {unit}".strip() if unit else formatted


# ── Table factory functions (create once; updated via table.rows + update()) ──


_STEP_COLUMNS = [
    # # = sequence position within the parent (TestPowerSequence/test_efficiency
    # is index 1 within TestPowerSequence regardless of how many sweep variants
    # ran before it).
    {"name": "step_index", "label": "#", "field": "step_index", "align": "right"},
    # Step = sequence-qualified path (TestPowerSequence/test_efficiency).
    {"name": "step_name", "label": "Step", "field": "step_name", "align": "left"},
    # Vector = which sweep condition. 0 for non-swept; ranges over 0..N-1 when
    # a step has N sweep variants (the variants share step_index, distinguished
    # by vector_index).
    {
        "name": "vector_index",
        "label": "Vector",
        "field": "vector_index",
        "align": "right",
    },
    {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
    # Message = the stated reason the record ended as it did (skip reason, error
    # text, why a record never started).
    {"name": "message", "label": "Message", "field": "message", "align": "left"},
    {"name": "duration_s", "label": "Duration (s)", "field": "duration_s", "align": "right"},
    {
        "name": "measurement_count",
        "label": "Measurements",
        "field": "measurement_count",
        "align": "right",
    },
    # Inputs = commanded sweep params for this (step, vector) — populated
    # by StepsQuery from in_* dynamic columns; empty for non-swept rows.
    {"name": "inputs", "label": "Inputs", "field": "inputs", "align": "left"},
    # Outputs = recorded vector-level observations from out_* columns.
    {"name": "outputs", "label": "Outputs", "field": "outputs", "align": "left"},
]

# Section = which list of its sequence the step sat in (setup, steps or cleanup). Shown only when
# the run has setup or cleanup steps; a run of `steps:` alone has nothing to tell apart.
_SECTION_COLUMN = {
    "name": "step_section",
    "label": "Section",
    "field": "step_section",
    "align": "left",
}


def _step_columns(steps: list) -> list[dict]:
    """The steps table's columns: ``_STEP_COLUMNS``, with Section after Step when the run has a
    setup or cleanup step."""
    if not any(getattr(s, "step_section", None) in ("setup", "cleanup") for s in steps):
        return _STEP_COLUMNS
    at = next(i for i, c in enumerate(_STEP_COLUMNS) if c["name"] == "step_name") + 1
    return [*_STEP_COLUMNS[:at], _SECTION_COLUMN, *_STEP_COLUMNS[at:]]


_MEAS_COLUMNS = [
    {"name": "step", "label": "Step", "field": "step_name", "align": "left"},
    {"name": "name", "label": "Measurement", "field": "name", "align": "left"},
    {"name": "value", "label": "Value", "field": "value", "align": "right"},
    {"name": "limits", "label": "Limits", "field": "limits", "align": "center"},
    {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
    # What the same step saved under the same conditions; a click opens it.
    {"name": "saved", "label": "Saved", "field": "saved_by", "align": "left"},
]

_SAVED_CELL = """<q-td :props="props">
  <q-btn v-if="props.row.files" flat dense no-caps size="sm" color="primary" icon="folder"
    :label="props.row.files + (props.row.files === 1 ? ' file' : ' files')"
    @click.stop="$parent.$emit('saved', {tab: 'Files', step: props.row.saved_by})" />
  <q-btn v-if="props.row.captures" flat dense no-caps size="sm" color="primary" icon="show_chart"
    :label="props.row.captures + (props.row.captures === 1 ? ' capture' : ' captures')"
    @click.stop="$parent.$emit('saved', {tab: 'Channels', step: props.row.saved_by})" />
</q-td>"""


def _set_no_data(table: ui.table, show: str) -> None:
    """Put the empty-state text for the current Show value in the table's no-data slot."""
    table.add_slot(
        "no-data",
        f'<div class="text-slate-500 italic p-4 text-sm">{_no_steps_message(show)}</div>',
    )


def _create_steps_table(
    rows: list[dict],
    *,
    columns: list[dict] = _STEP_COLUMNS,
    show: str = "all",
    on_row_click: Any = None,
) -> ui.table:
    """Create the steps table widget from built rows.  Returns the table so callers can
    update ``table.rows`` directly without rebuilding the widget tree."""
    with ui.card().classes("w-full h-full flex flex-col"):
        with ui.card_section().classes("py-2"):
            ui.label(
                "Steps in execution order — including skipped, planned, and setup-only steps."
            ).classes("text-sm text-slate-500")
        # row_key = step_path + vector_index + ordinal so sweep variants
        # sharing the same step_index don't collapse to one row.
        table = data_table(columns=columns, rows=rows, row_key="row_key", on_row_click=on_row_click)
    _set_no_data(table, show)
    attach_status_chip(table, column="outcome")
    return table


def _create_meas_table(
    measurements: list, saved: _Saved, on_saved: Callable[[Any], None]
) -> ui.table:
    """Create the measurements table widget.  Returns the table so callers
    can update ``table.rows`` directly without rebuilding the widget tree."""
    rows = _build_meas_rows(measurements, saved)
    with ui.card().classes("w-full h-full flex flex-col"):
        table = data_table(columns=_MEAS_COLUMNS, rows=rows, row_key="row_key")
    table.add_slot("body-cell-saved", _SAVED_CELL)
    table.on("saved", on_saved)
    table.add_slot(
        "no-data",
        '<div class="text-slate-500 italic p-4 text-sm">No measurements recorded yet.</div>',
    )
    return table


class _Kind(NamedTuple):
    """The words of a grid: what it holds, and why a run may have none ("" shows nothing)."""

    noun: str
    none: str


_FILES = _Kind(
    "files",
    "A picture, log, data file or x/y capture that a test saves with observe() appears here "
    "when its step ends. Waveforms are under Channels.",
)
_CAPTURES = _Kind("captures", "")


def _render_saved(
    slot: ui.column,
    run_id: str,
    groups: dict[str, list[tuple[str, str]]],
    step: str,
    on_step: Callable[[str], None],
    kind: _Kind,
) -> None:
    """A grid of what the run's steps saved, under the step that saved it, with a filter to
    one step; or why there is nothing."""
    slot.clear()
    with slot:
        if not groups:
            if kind.none:
                render_no_data_card(
                    slot, title=f"This run saved no {kind.noun}.", reason=kind.none, icon="folder"
                )
            return
        with ui.card().classes("w-full"), ui.card_section().classes("flex flex-col gap-3"):
            ui.select(
                {"": "All steps", **{name: name for name in [*groups, step] if name}},
                value=step,
                label=f"{kind.noun.capitalize()} from",
                with_input=True,
                on_change=lambda e: on_step(e.value or ""),
            ).props(f'dense outlined data-testid="{kind.noun}-step"').classes("w-96")
            shown = {step: groups.get(step, [])} if step else groups
            if step and not shown[step]:
                ui.label(f"This step saved no {kind.noun}.").classes("text-sm text-slate-500")
                return
            render_artifact_grid(run_id, shown)


# ── Overview tab ──────────────────────────────────────────────────────────────


def _render_overview_tab(
    total_steps: int,
    failed_steps: int,
    total_meas: int,
    passed_meas: int,
    failed_meas: int,
    *,
    on_show_steps: Any,
    on_show_measurements: Any,
) -> None:
    clickable = "cursor-pointer hover:shadow-md transition-shadow"
    with ui.row().classes("w-full gap-4 items-stretch"):
        with ui.card().classes(f"flex-1 {clickable}").on("click", lambda _: on_show_steps()):
            with ui.card_section():
                with ui.row().classes("items-center justify-between"):
                    ui.label("Test Statistics").classes("font-semibold")
                    ui.icon("arrow_forward").classes("text-slate-400 text-sm")
            with ui.card_section():
                with ui.row().classes("gap-8"):
                    stat_card(str(total_steps), "Steps", "text-slate-700")
                    stat_card(str(total_steps - failed_steps), "Passed", "text-emerald-600")
                    stat_card(str(failed_steps), "Failed", "text-red-600")
                    if total_steps > 0:
                        pct = int(((total_steps - failed_steps) / total_steps) * 100)
                        stat_card(f"{pct}%", "Pass Rate", "text-blue-600")

        with ui.card().classes(f"flex-1 {clickable}").on("click", lambda _: on_show_measurements()):
            with ui.card_section():
                with ui.row().classes("items-center justify-between"):
                    ui.label("Measurement Statistics").classes("font-semibold")
                    ui.icon("arrow_forward").classes("text-slate-400 text-sm")
            with ui.card_section():
                with ui.row().classes("gap-8"):
                    stat_card(str(total_meas), "Measurements", "text-slate-700")
                    stat_card(str(passed_meas), "Passed", "text-emerald-600")
                    stat_card(str(failed_meas), "Failed", "text-red-600")
                    if total_meas > 0:
                        pct = int((passed_meas / total_meas) * 100)
                        stat_card(f"{pct}%", "Pass Rate", "text-blue-600")


# ── Secondary tabs ────────────────────────────────────────────────────────────


def _render_history_tab(
    container: Any,
    run_id: str,
    run_obj: RunSummary,
    all_runs: list,
) -> None:
    container.clear()
    uut_serial = run_obj.uut_serial_number or ""
    uut_runs = [
        r
        for r in all_runs
        # Runs with no serial are not known to be the same unit.
        if uut_serial and r.uut_serial_number == uut_serial and r.test_run_id != run_id
    ]

    with container:
        if uut_runs:
            ui.label(f"Other runs for UUT: {uut_serial}").classes("text-sm text-slate-500 mb-2")
            columns = [
                {"name": "project", "label": "Project", "field": "project", "align": "left"},
                {"name": "started", "label": "Started", "field": "started", "align": "left"},
                {"name": "outcome", "label": "Outcome", "field": "outcome", "align": "center"},
            ]
            rows = [
                {
                    "full_run_id": r.test_run_id or "",
                    "project": r.project_name or "",
                    "started": format_datetime(r.started_at),
                    "outcome": r.outcome or "",
                }
                for r in uut_runs[:10]
            ]
            data_table(
                columns=columns,
                rows=rows,
                row_key="full_run_id",
                on_row_click=lambda r: ui.navigate.to(f"/results/{r['full_run_id']}"),
                time_columns=["started"],
            )
        else:
            nothing = (
                f"No other runs found for UUT: {uut_serial}"
                if uut_serial
                else "This run has no serial, so no other run is known to be the same unit."
            )
            ui.label(nothing).classes("text-slate-500 italic")


def _render_timeline_tab(
    container: Any,
    steps: list,
    *,
    current_site_index: int | None = None,
) -> None:
    from testerkit.ui.components.execution_gantt import render_execution_gantt

    container.clear()
    with container, ui.card().classes("w-full"):
        with ui.card_section():
            ui.label("Execution Timeline").classes("font-semibold")
            ui.label(
                "Combined view of all sites in this parallel session. "
                "This run's site is highlighted."
            ).classes("text-sm text-slate-500")
        with ui.card_section().classes("w-full"):
            render_execution_gantt(steps, current_site_index=current_site_index)


def _render_not_found(message: str) -> None:
    with ui.card().classes("w-full p-6 text-center"):
        ui.label(message).classes("text-xl text-slate-600")
        ui.link("← Back to Results", "/results").classes("text-blue-600 hover:underline")
