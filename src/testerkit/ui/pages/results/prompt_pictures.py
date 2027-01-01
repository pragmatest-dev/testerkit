"""The pictures that a run's prompts showed, listed on its Files tab.

They are kept once per project and are no output of a step: the prompt's event names them.
"""

from __future__ import annotations

from nicegui import run, ui

from testerkit.ui.shared.dialogs import prompt_picture
from testerkit.ui.shared.services import query_events


def _pictures(session_id: str, run_ids: set[str]) -> dict[str, str]:
    """The address of each picture shown in the run, or asked for the session before it, with
    the first question that showed it."""
    found = query_events(session_id=session_id, event_type="prompt.opened", limit=1000)
    pictures: dict[str, str] = {}
    for event in sorted(found["events"], key=lambda e: str(e.get("occurred_at"))):
        if event.get("image") and (not event.get("run_id") or str(event["run_id"]) in run_ids):
            pictures.setdefault(event["image"], str(event.get("message") or ""))
    return pictures


async def render_prompt_pictures(slot: ui.column, session_id: str, run_ids: set[str]) -> bool:
    """Fill *slot* with the run's prompt pictures; ``False`` when it showed none."""
    pictures = await run.io_bound(_pictures, session_id, run_ids)
    slot.clear()
    if not pictures:
        return False
    with slot, ui.card().classes("w-full"), ui.card_section().classes("flex flex-col gap-3"):
        ui.label("Prompt pictures").classes("font-semibold")
        with ui.row().classes("gap-4 items-start"):
            for uri, message in pictures.items():
                with ui.column().classes("w-72 gap-1"):
                    prompt_picture(uri)
                    ui.link(message, f"/files/{uri.removeprefix('file://')}").classes(
                        "text-sm text-accent hover:underline"
                    )
    return True
