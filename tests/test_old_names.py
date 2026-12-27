"""Data saved by 0.7.0 or newer is read under the current names (Y272).

The event files here are written in the form 0.7.x wrote them: its column names, event types,
keys and values.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pyarrow as pa
import pyarrow.ipc as ipc
import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.cli import main
from testerkit.config_errors import ConfigError
from testerkit.data._event_reader import EventReader
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_log import _IPC_SCHEMA
from testerkit.data.event_store import EventStore
from testerkit.data.events import EVENT_CATALOG_VERSION_KEY
from testerkit.prompts.relay import open_prompts

_OLD_COLUMNS = {"prompt_id": "dialog_id", "prompt_type": "dialog_type"}


def _write_old_file(session: str, events: list[dict[str, Any]]):
    """One event file as 0.7.x wrote it."""
    schema = pa.schema(
        [pa.field(_OLD_COLUMNS.get(f.name, f.name), f.type) for f in _IPC_SCHEMA],
        metadata={b"schema_version": b"0.2", EVENT_CATALOG_VERSION_KEY: b"0.2"},
    )
    now = datetime.now(UTC)
    rows = []
    for offset, event in enumerate(events):
        event = {"id": str(uuid.uuid4()), "session_id": session, "run_id": None, **event}
        event["occurred_at"] = event["received_at"] = now.isoformat()
        row = {name: event.get(name) for name in schema.names}
        row |= {"occurred_at": now, "received_at": now, "json": json.dumps(event)}
        row |= {"writer_key": session, "event_offset": offset}
        rows.append(row)
    folder = resolve_data_dir() / "events" / now.date().isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{session}-1.arrow"
    with pa.OSFile(str(path), "wb") as sink, ipc.new_stream(sink, schema) as writer:
        writer.write_table(pa.Table.from_pylist(rows, schema=schema))
    return path


def _old_prompt(
    kind: str, *, input_type: str | None = None, answered: bool = True, **answer: Any
) -> list[dict[str, Any]]:
    dialog_id = str(uuid.uuid4())
    opened = {
        "event_type": "dialog.opened",
        "dialog_id": dialog_id,
        "dialog_type": kind,
        "title": "Input",
        "message": "Lux?",
        "input_type": input_type,
    }
    if not answered:
        return [opened]
    return [
        opened,
        {
            "event_type": "dialog.answer_offered",
            "dialog_id": dialog_id,
            "answer": {"confirmed": False, "choice": None, "value": "4", "cancelled": False},
            "answered_by": "operator",
        },
        {
            "event_type": "dialog.responded",
            "dialog_id": dialog_id,
            "dialog_type": kind,
            "response_type": "answered",
            "duration_seconds": 1.0,
            "value": "4",
            **answer,
        },
    ]


@pytest.fixture
def old_session():
    """A session saved by 0.7.x: a number prompt, a text prompt, one that does not say which,
    and one still open."""
    session = str(uuid.uuid4())
    path = _write_old_file(
        session,
        [
            *_old_prompt("input", input_type="number"),
            *_old_prompt("input", input_type="text"),
            *_old_prompt("input", answered=False),
            *_old_prompt("confirm"),
        ],
    )
    store = EventStore.get_shared()
    assert store.ingest_files([path])
    return store, uuid.UUID(session), path


def test_saved_dialog_events_are_read_as_prompt_events(old_session) -> None:
    store, session, path = old_session
    events = store.events(session_id=session)
    assert {e["event_type"] for e in events} == {
        "prompt.opened",
        "prompt.answer_offered",
        "prompt.answered",
    }
    assert all(e["prompt_id"] for e in events)
    assert not any("dialog_id" in e or "dialog_type" in e for e in events)
    opened = [e["prompt_type"] for e in events if e["event_type"] == "prompt.opened"]
    assert opened == ["number", "text", None, "confirm"]
    # The answer of an old prompt has no input_type, so its type stays unknown.
    answered = [e["prompt_type"] for e in events if e["event_type"] == "prompt.answered"]
    assert answered == [None, None, "confirm"]
    assert len(store.events(session_id=session, event_type="prompt.answered")) == 3
    # Read straight from the file, as the live view does.
    assert [e["event_type"] for e in EventReader(path).read_all()][:3] == [
        "prompt.opened",
        "prompt.answer_offered",
        "prompt.answered",
    ]
    # The answered ones are closed, and the unanswered one, of unknown type, cannot be asked.
    assert open_prompts(store, session_id=str(session)) == []


def test_the_command_line_and_http_show_saved_events_under_the_new_names(old_session) -> None:
    _, session, _ = old_session
    shown = CliRunner().invoke(main, ["events", "--session-id", str(session), "--json"])
    assert shown.exit_code == 0, shown.output
    assert "prompt.answered" in shown.output and "dialog" not in shown.output
    app = FastAPI()
    app.include_router(create_api_router())
    listed = TestClient(app).get("/api/events", params={"session_id": str(session)})
    assert "prompt.answered" in listed.text and "dialog" not in listed.text


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("dialog.opened", "prompt.opened"),
        ("dialog.answer_offered", "prompt.answer_offered"),
        ("dialog.responded", "prompt.answered"),
    ],
)
def test_a_filter_with_an_old_event_name_gives_the_new_one(old: str, new: str) -> None:
    with pytest.raises(ConfigError, match=new):
        EventStore.get_shared().events(event_type=old)
    with pytest.raises(ConfigError, match=new):
        EventStore.get_shared().on_event(print, event_type=old)
    shown = CliRunner().invoke(main, ["events", "--event-type", old])
    assert shown.exit_code != 0 and new in shown.output
