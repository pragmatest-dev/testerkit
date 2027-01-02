"""What the run page shows only while its launch runs: how far each site is, the questions
waiting for the operator, and what pytest printed."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from nicegui import run, ui

from testerkit.api.runner import get_runner
from testerkit.config_errors import ConfigError
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_store import EventStore
from testerkit.ui.shared.components import render_no_data_card
from testerkit.ui.shared.dialogs import (
    PromptsUnavailableError,
    create_prompt_container,
    get_open_prompts,
)
from testerkit.ui.shared.services import LaunchSite, get_launch_sites

RUNNING = "running…"
WAITING = "waiting"

_ELSEWHERE = "This run was started outside this server. Its output is where it was started."
_GONE = (
    "No output is kept for this run: it is kept only for runs this server launched, until the "
    "server restarts. The output of a run started elsewhere is where it was started."
)


def pending_by_run(launch_id: str) -> dict[str | None, Any]:
    """The launch's pending prompts keyed by the run asking (the first of each run); a prompt
    asked before its run exists is under ``None``."""
    by_run: dict[str | None, Any] = {}
    try:
        prompts = get_open_prompts(session_id=launch_id)
    except PromptsUnavailableError:
        return by_run  # the header bell says why
    for prompt in prompts:
        by_run.setdefault(prompt.run_id, prompt)
    return by_run


def step_of(site: LaunchSite) -> tuple[str, str]:
    """The step a running site is at, and which of how many it is."""
    name = site.running_step or site.current_step
    if not site.steps_total:
        return name, ""
    return name, f"step {min(site.steps_done + 1, site.steps_total)} of {site.steps_total}"


def reached(sites: list[LaunchSite]) -> float:
    """How much of the planned steps of *sites* is done, 0 to 1."""
    planned = sum(s.steps_total for s in sites)
    return sum(s.steps_done for s in sites) / planned if planned else 0.0


def step_rows(
    sites: list[LaunchSite], names: Mapping[str, str], waiting: Mapping[str | None, Any]
) -> list[dict[str, Any]]:
    """A measurements-table row for the step in progress of each site. *names* gives the
    site each row names, by run id; empty when the page shows one run."""
    rows = []
    for s in sites:
        if s.ended_at or not s.running_step:
            continue
        outcome = WAITING if s.run_id in waiting else RUNNING
        rows.append(
            {
                "row_key": f"live#{s.run_id}",
                "live": True,
                "site": names.get(s.run_id, ""),
                "step": s.running_step,
                "step_name": s.running_step,
                "name": "",
                "value": "",
                "limits": "",
                "outcome": outcome,
                "outcome_color": "text-warn" if outcome == WAITING else "text-run",
                "saved_by": "",
                "files": 0,
                "captures": 0,
            }
        )
    return rows


def render_waiting(
    waiting: Mapping[str | None, Any],
    units: Mapping[str, str],
    answer: Callable[[str], None],
) -> None:
    """One amber line per question waiting, with a button that opens it. *units* names the
    unit of each run."""
    for run_id, prompt in waiting.items():
        with (
            ui.row()
            .classes(
                "w-full items-center no-wrap gap-2 px-3 py-1 rounded "
                "border border-warn bg-warn-soft"
            )
            .props('data-testid="result-waiting"')
        ):
            ui.icon("notification_important").classes("text-warn")
            with ui.row().classes("flex-1 min-w-0 items-center no-wrap gap-2"):
                if unit := units.get(run_id or "", ""):
                    ui.label(unit).classes("text-sm font-semibold whitespace-nowrap")
                ui.label(prompt.message).classes("text-sm truncate min-w-0")
            ui.button(
                "Answer", on_click=lambda _, prompt_id=str(prompt.id): answer(prompt_id)
            ).classes("testerkit-button").props("color=primary dense")


def create_output_panel(session_id: str, *, live: bool) -> None:
    """What pytest printed, for a launch of this server; else where to find it."""
    info = get_runner().runs.get(session_id)
    if info is None:
        ui.label(_ELSEWHERE if live else _GONE).classes("text-sm text-muted")
        return
    log = ui.log(max_lines=1000).classes("w-full h-64 bg-menu text-menu-text font-mono text-sm")
    sent = 0

    def push() -> None:
        nonlocal sent
        for line in info.output_lines[sent:]:
            log.push(line)
        sent = len(info.output_lines)
        if info.status == "ended":
            timer.deactivate()

    timer = ui.timer(0.5, push)
    push()


def is_launch(launch_id: str) -> bool:
    """Whether *launch_id* is a launch with no run yet: this server started it, or the event
    log has its session."""
    if launch_id in get_runner().runs:
        return True
    try:
        session_id = UUID(launch_id)
        return bool(
            EventStore.get_shared(resolve_data_dir()).events(session_id=session_id, limit=1)
        )
    except (ValueError, OSError, RuntimeError, ConfigError):
        return False


def render_launching(launch_id: str) -> None:
    """A launch before its first run: why there is none, its questions and its output. The
    run's page takes over when the first run starts."""
    reopen = create_prompt_container(launch_id)
    shown: dict[str, Any] = {"state": None}

    @ui.refreshable
    def why(ended: bool, message: str, waiting: Mapping[str | None, Any]) -> None:
        if ended:
            render_no_data_card(
                ui.column().classes("w-full"),
                title="The launch ended before any site's run started.",
                reason=message or "The output below says why. Fix it and launch again.",
                icon="error_outline",
            )
        else:
            render_no_data_card(
                ui.column().classes("w-full"),
                title="No site has started its run yet.",
                reason="The run's page opens here when the first run starts. If nothing "
                "happens, the output below shows what the launch is doing.",
                icon="hourglass_empty",
            )
        render_waiting(waiting, {}, reopen)

    def state() -> tuple[bool, str, dict[str | None, Any]]:
        info = get_runner().runs.get(launch_id)
        ended = info is not None and info.status == "ended"
        message = ""
        if info is not None and ended:
            message = get_runner().refusal(launch_id) or info.message or ""
        return ended, message, pending_by_run(launch_id)

    async def watch() -> None:
        if sites := await run.io_bound(get_launch_sites, launch_id):
            timer.deactivate()
            ui.navigate.to(f"/results/{sites[0].run_id}?site=all")
            return
        now = state()
        key = (now[0], now[1], [p.id for p in now[2].values()])
        if key != shown["state"]:
            shown["state"] = key
            why.refresh(*now)

    first = state()
    shown["state"] = (first[0], first[1], [p.id for p in first[2].values()])
    why(*first)
    create_output_panel(launch_id, live=True)
    ui.link("← Back to Results", "/results").classes("text-accent hover:underline")
    timer = ui.timer(1.0, watch)
