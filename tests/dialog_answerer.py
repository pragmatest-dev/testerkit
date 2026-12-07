"""Answers a run's open questions through the event log, as an operator UI or an agent would.

Used two ways: imported by a test, and copied next to a pytester project's conftest so the
run under test is answered by a second thread that reads and offers only through the event
log (the run itself never sees it).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Literal

from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.prompts.relay import offer_answer, open_dialogs


def answer_in_background(
    session_id: str,
    answers: list[dict[str, Any]],
    *,
    answered_by: Literal["operator", "agent"] = "operator",
) -> threading.Thread:
    """Offer each of *answers* (``DialogAnswer`` fields) to the session's questions, oldest
    question first, one answer per question."""
    pending = [DialogAnswer(**fields) for fields in answers]

    def loop() -> None:
        store = EventStore.get_shared()
        offered: set[str] = set()
        while pending:
            for dialog in open_dialogs(store, session_id=session_id):
                if str(dialog.id) in offered or not pending:
                    continue
                offered.add(str(dialog.id))
                offer_answer(store, dialog, pending.pop(0), answered_by=answered_by)
            time.sleep(0.1)

    thread = threading.Thread(target=loop, daemon=True, name="dialog-answerer")
    thread.start()
    return thread
