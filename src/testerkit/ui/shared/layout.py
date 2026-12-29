"""Shared layout components - sidebar and page layout."""

import logging

from nicegui import run, ui

from testerkit.api.runner import get_runner
from testerkit.config_errors import ConfigError
from testerkit.data._flight_errors import FlightQueryError
from testerkit.data.run_ids import short_run_id
from testerkit.ui.shared.dialogs import PromptsUnavailableError, get_open_prompts, prompts_ready
from testerkit.ui.shared.services import get_running_runs

logger = logging.getLogger(__name__)


def _get_pending_prompts() -> list[dict]:
    """Get all open prompts across all test runs."""
    return [
        {
            "id": str(d.id),
            "run_id": d.run_id,
            "title": d.title,
            "message": d.message,
            "type": d.type,
            "step_name": d.step_name,
        }
        for d in get_open_prompts()
    ]


def get_prompt_counts_by_run() -> dict[str, int]:
    """Map ``run_id`` → number of pending prompts.

    Shared by the sidebar's Active Tests indicator, the header bell,
    and per-row badges on ``/results`` + ``/dashboard``. Single source
    of truth so the counts can't drift between surfaces. Cheap — reads
    the open-prompt state this process keeps from the event log.
    """
    counts: dict[str, int] = {}
    try:
        pending = _get_pending_prompts()
    except PromptsUnavailableError:
        return counts  # no counts: the bell says why the prompts cannot be read
    for d in pending:
        rid = d.get("run_id")
        if rid:
            counts[rid] = counts.get(rid, 0) + 1
    return counts


def _read_running_runs() -> list[tuple[str, str]]:
    """:func:`get_running_runs`, none when the store can't answer."""
    try:
        return get_running_runs()
    except (ConfigError, FlightQueryError, OSError, ValueError, RuntimeError) as exc:
        logger.debug("Running runs unavailable: %s", exc)
        return []


def _get_active_runs(running: list[tuple[str, str]]) -> list[dict]:
    """Get active test runs: this server's launches, runs with pending prompts, and every
    other run of the store that is ``running`` (``(run id, session id)``)."""
    runner = get_runner()
    active = []
    seen_run_ids = set()

    prompt_count_by_run = get_prompt_counts_by_run()

    for run_id, run_info in list(runner.runs.items()):
        if run_info.status in ("pending", "running"):
            prompt_count = prompt_count_by_run.get(run_id, 0)
            active.append(
                {
                    "run_id": run_id,
                    "status": "prompt" if prompt_count > 0 else "running",
                    "prompt_count": prompt_count,
                }
            )
            seen_run_ids.add(run_id)

    for run_id, prompt_count in prompt_count_by_run.items():
        if run_id not in seen_run_ids:
            active.append(
                {
                    "run_id": run_id,
                    "status": "prompt",
                    "prompt_count": prompt_count,
                }
            )
            seen_run_ids.add(run_id)

    for run_id, session_id in running:
        # A launch of this server is its runs' session, and is listed already.
        if run_id not in seen_run_ids and session_id not in seen_run_ids:
            active.append({"run_id": run_id, "status": "running", "prompt_count": 0})
            seen_run_ids.add(run_id)

    return active


class _Timer(ui.timer):
    """A page timer that stays quiet when its page was dropped before it connected.

    NiceGUI releases the wait for the connection then, and looks for the parent
    of the deleted timer.
    """

    async def _can_start(self) -> bool:
        return await super()._can_start() and not self.is_deleted


# A window this wide (px) or narrower folds the sidebar away; global.css says the same.
_SIDEBAR_FOLDS_AT = 1180


def create_sidebar() -> ui.left_drawer:
    """Create the left-hand navigation sidebar.

    On a narrow window it folds away, and :func:`sidebar_button` opens it over the page.
    """
    # The browser decides (show-if-above); with value=None the server would ask it on every load.
    with ui.left_drawer(value=False).classes("bg-slate-900 text-white") as drawer:
        drawer.props(f"width=240 breakpoint={_SIDEBAR_FOLDS_AT} show-if-above bordered")

        # Logo — the primary wordmark (cream text + green accent, transparent)
        # is the variant meant for a dark ground, which the drawer already is.
        with ui.column().classes("p-4"):
            ui.image("/static/branding/testerkit-wordmark.svg").classes("w-40").props(
                'fit=contain no-spinner alt="TesterKit"'
            )
            ui.label("Hardware Test Platform").classes("text-xs text-slate-400")

        ui.separator().classes("bg-slate-700")

        # Active Tests section (dynamic)
        active_tests_container = ui.column().classes("p-2 gap-1 hidden")

        shown: list[dict] = []

        async def update_active_tests():
            nonlocal shown
            running = await run.io_bound(_read_running_runs)  # None while shutting down
            active_runs = _get_active_runs(running or [])
            if active_runs == shown:  # NiceGUI searches every open page to clear a list
                return
            shown = active_runs
            if active_runs:
                active_tests_container.classes(remove="hidden")
                active_tests_container.clear()
                with active_tests_container:
                    ui.label("ACTIVE TESTS").classes("text-xs text-slate-500 px-3 pt-2")
                    for entry in active_runs:
                        run_id_short = short_run_id(entry["run_id"]) or "unknown"
                        with ui.link(target=f"/live/{entry['run_id']}").classes("no-underline"):
                            row_classes = (
                                "w-full px-3 py-2 rounded hover:bg-slate-800 "
                                "items-center gap-3 cursor-pointer"
                            )
                            if entry["status"] == "prompt":
                                row_classes += " bg-amber-900/30 border border-amber-600/50"
                            with ui.row().classes(row_classes):
                                if entry["status"] == "prompt":
                                    ui.icon("notification_important").classes("text-amber-400")
                                else:
                                    ui.icon("autorenew").classes("text-blue-400 animate-spin")
                                with ui.column().classes("gap-0 flex-1"):
                                    label = f"Run {run_id_short}"
                                    ui.label(label).classes("text-sm text-slate-200")
                                    if entry["status"] == "prompt":
                                        count = entry["prompt_count"]
                                        ui.label(f"{count} prompt(s) waiting").classes(
                                            "text-xs text-amber-400"
                                        )
                                    else:
                                        ui.label("Running...").classes("text-xs text-blue-400")
                    ui.separator().classes("bg-slate-700 mt-2")
            else:
                active_tests_container.classes(add="hidden")

        _Timer(1.0, update_active_tests)

        # Navigation
        with ui.column().classes("p-2 gap-1"):
            ui.label("NAVIGATION").classes("text-xs text-slate-500 px-3 pt-2")

            _nav_item("/", "dashboard", "Dashboard")
            _nav_item("/launch", "play_arrow", "Launch Test")
            _nav_item("/results", "history", "Results")
            _nav_item("/metrics", "analytics", "Metrics")
            _nav_item("/explore", "scatter_plot", "Measurements")

            ui.separator().classes("bg-slate-700 my-2")
            ui.label("DATA STORES").classes("text-xs text-slate-500 px-3 pt-2")

            _nav_item("/events", "notifications", "Events")
            _nav_item("/channels", "signal_cellular_alt", "Channels")
            _nav_item("/files", "folder", "Files")

            ui.separator().classes("bg-slate-700 my-2")
            ui.label("CONFIGURATION").classes("text-xs text-slate-500 px-3 pt-2")

            _nav_item("/designer", "design_services", "System Designer", experimental=True)
            _nav_item("/stations", "settings_input_hdmi", "Stations")
            _nav_item("/parts", "inventory_2", "Parts")
            _nav_item("/fixtures", "hub", "Fixtures")
            _nav_item("/instruments", "precision_manufacturing", "Instruments")
            _nav_item("/uuts", "memory", "UUTs")
            _nav_item("/tests", "science", "Tests")
            _nav_item("/sequences", "account_tree", "Sequences")
            _nav_item("/profiles", "layers", "Profiles")
            _nav_item("/project/edit", "tune", "Project")

            ui.separator().classes("bg-slate-700 my-2")
            ui.label("DOCUMENTATION").classes("text-xs text-slate-500 px-3 pt-2")

            _nav_item("/docs", "menu_book", "Documentation")

    return drawer


def sidebar_button(drawer: ui.left_drawer) -> None:
    """The header's button that opens the sidebar. Shown only while the sidebar is folded away."""
    ui.button(icon="menu", on_click=drawer.toggle).props(
        'flat dense round color=grey-8 aria-label="Menu"'
    ).classes("testerkit-menu-button")


def _nav_item(target: str, icon: str, label: str, *, experimental: bool = False):
    """Create a navigation item, marked when the page shown is it or below it.

    ``experimental=True`` appends a small beaker marker so operators know the
    area is less mature than the rest of the platform.
    """
    path = ui.context.client.page.path
    current = path == target or (target != "/" and path.startswith(f"{target}/"))
    with ui.link(target=target).classes("no-underline") as link:
        if current:
            link.props["aria-current"] = "page"
        with ui.row().classes(
            "w-full px-3 py-2 rounded hover:bg-slate-800 items-center gap-3 cursor-pointer"
        ) as row:
            if current:
                row.classes("bg-slate-800").style("box-shadow: inset 3px 0 0 #22a34a")
            ui.icon(icon).classes("text-white" if current else "text-slate-400")
            ui.label(label).classes("text-white" if current else "text-slate-200")
            if experimental:
                ui.icon("science").classes("text-amber-400 text-sm").tooltip("Experimental")


# The browser warns before a tab with unsaved editor changes is closed. Moving between the
# app's own pages keeps them, so a link or a navigation of the app does not warn.
# The server throws away what a page sends before the new handshake after a disconnect, and
# NiceGUI leaves did_handshake true. False makes the page hold what follows. What socket.io
# holds already (the message that found the connection dead) is taken from it and sent once
# the server has accepted the handshake: not for a page the server no longer knows, which
# NiceGUI reloads.
_HOLD_UNTIL_HANDSHAKE = """<script>
(function hold() {
  const socket = window.socket;
  if (!socket) return void setTimeout(hold, 50);
  const held = [];
  const emit = socket.emit.bind(socket);
  socket.on("disconnect", () => {
    window.did_handshake = false;
    const waiting = socket.sendBuffer.splice(0);
    held.push(...waiting.filter((packet) => !["handshake", "ack"].includes(packet.data[0])));
  });
  socket.emit = (name, ...args) => {
    if (name === "handshake") {
      const accept = args.pop();
      args.push((ok) => {
        accept(ok);
        if (ok) held.splice(0).forEach((packet) => emit(...packet.data));
        else window.did_handshake = false;  // NiceGUI reloads the page: send nothing more
      });
    }
    return emit(name, ...args);
  };
})();
</script>"""

_UNSAVED_WARNING = """<script>
(() => {
  let leaving = false;
  const open = window.open;
  window.open = function (url, target, ...rest) {
    if (target === "_self") leaving = true;
    return open.call(this, url, target, ...rest);
  };
  document.addEventListener("click", (event) => {
    const link = event.target.closest?.("a[href]");
    if (!link || link.origin !== location.origin || link.target === "_blank") return;
    leaving = true;
    setTimeout(() => (leaving = false), 2000);
  }, true);
  window.addEventListener("beforeunload", (event) => {
    if (leaving || !sessionStorage.getItem("tkUnsaved")) return;
    event.preventDefault();
    event.returnValue = "";
  });
})();
</script>"""


def create_layout(title: str = "TesterKit") -> None:
    """Create the standard page layout: the sidebar and the header bar."""
    # Cache-bust the design-system stylesheet against the file's
    # mtime so edits land in the browser without a hard reload.
    # Cheap (one stat per page render) and only relevant in
    # development; production deploys hash-stable mtimes.
    from pathlib import Path

    from testerkit.ui.shared.components import local_date_input_init_script, local_time_init_script

    css_path = Path(__file__).parent.parent / "static" / "global.css"
    try:
        version = int(css_path.stat().st_mtime)
    except OSError:
        version = 0
    ui.add_head_html(f'<link rel="stylesheet" href="/static/global.css?v={version}">')
    # Browser-local-time formatter: every ``.testerkit-time`` span on the
    # page (rendered via :func:`format_datetime`) gets rewritten from
    # UTC ISO to the browser's locale on load. UTC stored, local
    # displayed — the design-system convention.
    ui.add_head_html(
        "<script>document.addEventListener('DOMContentLoaded', () => {"
        f" {local_time_init_script()} "
        "});</script>"
    )
    # Date/datetime conversion helpers for the INPUT edge.  All four
    # functions (testerkitLocalToUtcDate, testerkitUtcToLocalDate,
    # testerkitLocalToUtcDateTime, testerkitUtcToLocalDateTime) live entirely in
    # the browser JS layer — called directly from the js_handler of
    # utc_date_input widgets.  Python performs no timezone math.
    # Also installs the MutationObserver that localizes the initial
    # displayed value of .testerkit-date-utc inputs on page load.
    ui.add_head_html(f"<script>{local_date_input_init_script()}</script>")
    ui.add_body_html(_UNSAVED_WARNING)
    ui.add_body_html(_HOLD_UNTIL_HANDSHAKE)
    ui.query("body").classes("bg-slate-50")

    drawer = create_sidebar()

    # Top header — stable branding on the left, prompts bell on the
    # right. Each page renders its own ``page_header(title, icon=...,
    # actions=...)`` inside the content area; the chrome bar stays
    # universal.
    _ = title  # used by ``ui.run`` / page metadata; not rendered here
    with ui.header().classes("bg-white border-b border-slate-200 shadow-sm"):
        with ui.row().classes("items-center gap-2 w-full flex-nowrap"):
            sidebar_button(drawer)
            # Bare mark (green on transparent) — the header ground is light.
            ui.image("/static/branding/testerkit-mark.svg").classes("w-6 h-6").props(
                'fit=contain no-spinner alt="TesterKit"'
            )
            ui.label("TesterKit").classes("text-lg font-semibold text-slate-800")
            ui.element("div").classes("flex-1")  # spacer pushes the bell right
            _create_prompts_bell()


def _create_prompts_bell() -> None:
    """Render the global "pending operator prompts" indicator in the header.

    Two states for the icon:

    * No pending prompts → ``notifications`` icon, slate-400, no badge.
    * 1+ pending → ``notifications_active``, amber-600, count badge.

    Clicking opens a NiceGUI ``ui.menu()`` listing each pending prompt
    with the prompt title, the operator-readable run identifier
    (``<uut_serial_number> · <YYYY-MM-DD HH:MM:SS>`` via
    :func:`lookup_run_label`), and a ``Go →`` link straight to
    ``/live/{run_id}`` — bypasses the run detail page so the operator
    can answer in one click. Refreshed by a 1 s timer matching the
    sidebar's Active Tests indicator.
    """
    from testerkit.ui.shared.components import lookup_run_label

    bell_button = (
        ui.button(icon="notifications").props("flat round dense").classes("text-slate-400")
    )

    with bell_button:
        with ui.menu().props("anchor='bottom right' self='top right'"):
            panel = ui.column().classes(
                "p-2 min-w-[320px] max-w-[400px] max-h-[400px] overflow-y-auto"
            )

    def set_bell(icon: str, colour: str) -> None:
        bell_button.props(remove="icon")
        bell_button.props(f"icon={icon}")
        bell_button.classes(replace=colour)

    shown: object = None

    def is_shown(now: object) -> bool:
        """NiceGUI searches every open page to clear a list, so only a change is drawn."""
        nonlocal shown
        same, shown = now == shown, now
        return same

    def update_bell() -> None:
        try:
            prompts = _get_pending_prompts()
        except PromptsUnavailableError as exc:
            if is_shown(str(exc)):
                return
            set_bell("notifications_off", "text-red-600")
            panel.clear()
            with panel:
                ui.label(f"Prompts unavailable: {exc}").classes("text-red-600 text-sm px-2 py-3")
            return
        rows = [
            (d.get("run_id"), d.get("step_name"), d.get("title"))
            + (lookup_run_label(d["run_id"]) if d.get("run_id") else ())
            for d in prompts
        ]
        if is_shown((rows, bool(prompts) or prompts_ready())):
            return
        count = len(prompts)
        if count > 0:
            set_bell("notifications_active", "text-amber-600")
        else:
            set_bell("notifications", "text-slate-400")

        panel.clear()
        with panel:
            if not prompts:
                if not prompts_ready():
                    ui.label("Connecting to prompts...").classes(
                        "text-slate-500 italic text-sm px-2 py-3"
                    )
                    return
                ui.label("No prompts waiting").classes("text-slate-500 italic text-sm px-2 py-3")
                return
            ui.label("Pending operator prompts").classes(
                "text-xs text-slate-500 uppercase font-medium px-2 pb-1"
            )
            for d in prompts:
                _render_bell_row(d, lookup_run_label)

    _Timer(1.0, update_bell)
    update_bell()


def _render_bell_row(prompt: dict, lookup_run_label) -> None:
    """Render one entry in the header bell's pending-prompt list.

    Layout: amber bell glyph, title (top), step + UUT (mid),
    operator-readable run label (bottom), right-aligned ``Go →`` link
    that navigates straight to ``/live/{run_id}``.
    """
    run_id = prompt.get("run_id") or ""
    run_label, _found = lookup_run_label(run_id) if run_id else ("(no run)", False)
    step_name = prompt.get("step_name") or ""
    title = prompt.get("title") or "Prompt"

    with ui.row().classes("w-full items-start gap-2 px-2 py-2 rounded hover:bg-slate-100"):
        ui.icon("notification_important").classes("text-amber-600 mt-1")
        with ui.column().classes("flex-1 gap-0"):
            ui.label(title).classes("text-sm font-medium text-slate-800")
            if step_name:
                ui.label(f"Step: {step_name}").classes("text-xs text-slate-500")
            ui.label(run_label).classes("text-xs text-slate-400")
        if run_id:
            ui.button("Go →", on_click=lambda rid=run_id: ui.navigate.to(f"/live/{rid}")).props(
                "flat dense color=primary"
            ).classes("text-xs")
