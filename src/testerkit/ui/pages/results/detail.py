"""Results detail page — skeleton-first, reactive bindings for in-flight runs."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from nicegui import run, ui

from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.data.models import RunSummary
from testerkit.data.run_ids import AmbiguousRunIdError, short_run_id
from testerkit.execution.run_config import read_rehearsal
from testerkit.ui.components.artifact_viewer import list_artifacts, render_artifact_buttons
from testerkit.ui.shared.components import (
    attach_status_chip,
    data_table,
    display_status,
    format_datetime,
    format_number,
    info_field,
    page_layout,
    push_url_state,
    render_skeleton,
    stat_card,
    status_chip_classes,
    status_row_fields,
    subscribe_with_refresh,
)
from testerkit.ui.shared.layout import create_layout
from testerkit.ui.shared.services import (
    aggregate_run_stats,
    get_run_detail,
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
async def result_detail_page(run_id: str, tab: str = "", show: str = ""):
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
                },
            )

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
                on_show_steps=lambda: tab_panels.set_value(steps_tab),
                on_show_measurements=lambda: tab_panels.set_value(measurements_tab),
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

            # Cross-store navigation — link out to the EventStore and
            # ChannelStore views scoped to this run's session. Operators
            # never type a UUID; the deep-link sets the URL param, the
            # target page shows its session-filter banner. Renders only
            # when this run has a session_id (every real run does).
            if run_obj.session_id:
                _sid = str(run_obj.session_id)
                with ui.card_section().classes("py-2 px-3 border-t border-slate-100"):
                    with ui.row().classes("items-center gap-2"):
                        ui.label("View this run's").classes("text-xs text-slate-500 uppercase")
                        ui.button(
                            "Events",
                            icon="notifications",
                            on_click=lambda sid=_sid: ui.navigate.to(f"/events?session_id={sid}"),
                        ).props('flat dense color=primary data-testid="run-detail-view-events"')
                        ui.button(
                            "Channels",
                            icon="signal_cellular_alt",
                            on_click=lambda sid=_sid: ui.navigate.to(f"/channels?session_id={sid}"),
                        ).props('flat dense color=primary data-testid="run-detail-view-channels"')
                        ui.button(
                            "Files",
                            icon="folder",
                            on_click=lambda sid=_sid: ui.navigate.to(f"/files?session_id={sid}"),
                        ).props('flat dense color=primary data-testid="run-detail-view-files"')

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
                meas_table = _create_meas_table(run_id, state["measurements"])

            if has_sites and timeline_tab is not None and session_id:
                with ui.tab_panel(timeline_tab):
                    timeline_container = ui.column().classes("w-full")
                    render_skeleton(timeline_container, "h-64")

            with ui.tab_panel(history_tab):
                history_container = ui.column().classes("w-full")
                render_skeleton(history_container, "h-32")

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

        async def _on_tab_change(_: Any) -> None:
            active = str(tabs.value or "")
            # Mirror tab into URL so bookmarks / back-nav land on the same view.
            push_page_state(active)
            if active == "Execution Timeline":
                await _load_timeline()
            elif active == "UUT History":
                await _load_history()

        tabs.on_value_change(_on_tab_change)

        if not is_live:
            ui.timer(0.1, _load_history, once=True)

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

                meas_table.rows = _build_meas_rows(new_meas)
                meas_table.update()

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
        "inputs": _format_kv(getattr(s, "inputs", None)),
        "outputs": _format_kv(getattr(s, "outputs", None)),
    }


def _format_kv(d: dict | None) -> str:
    """Render an ``inputs``/``outputs`` dict as compact ``k=v`` pairs."""
    if not d:
        return ""
    return ", ".join(f"{k}={_format_val(v)}" for k, v in sorted(d.items()))


def _format_val(v: Any) -> str:
    return format_number(v)


def _build_meas_rows(measurements: list) -> list[dict]:
    return [
        {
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
        for m in measurements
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
]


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


def _create_meas_table(run_id: str, measurements: list) -> ui.table:
    """Create the measurements table widget.  Returns the table so callers
    can update ``table.rows`` directly without rebuilding the widget tree."""
    rows = _build_meas_rows(measurements)
    with ui.card().classes("w-full h-full flex flex-col"):
        table = data_table(columns=_MEAS_COLUMNS, rows=rows, row_key="name")
    table.add_slot(
        "no-data",
        '<div class="text-slate-500 italic p-4 text-sm">No measurements recorded yet.</div>',
    )

    artifact_rows = [m for m in measurements if list_artifacts(m)]
    if artifact_rows:
        with ui.card().classes("w-full"):
            with ui.card_section():
                ui.label("Artifacts").classes("font-semibold")
                ui.label(
                    "Waveforms, screenshots, logs, and other large observations "
                    "captured during this run."
                ).classes("text-sm text-slate-500")
            with ui.card_section().classes("flex flex-col gap-3"):
                for m in artifact_rows:
                    render_artifact_buttons(run_id, m)
    return table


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
