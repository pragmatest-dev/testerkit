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
import pyarrow.parquet as pq
import pytest
import yaml
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest
from testerkit.cli import main
from testerkit.config_errors import ConfigError
from testerkit.data import runs_duckdb_manager
from testerkit.data._event_reader import EventReader
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data.backends._row_helpers import encode_io_structs
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_log import _IPC_SCHEMA
from testerkit.data.event_store import EventStore
from testerkit.data.events import EVENT_CATALOG_VERSION_KEY
from testerkit.data.run_store import RunStore
from testerkit.data.schemas import RUN_ROW_SCHEMA
from testerkit.models.project import ProfileConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import ask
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


def test_a_saved_stand_in_source_is_read_as_auto_answer_in_events() -> None:
    session = str(uuid.uuid4())
    path = _write_old_file(
        session,
        [
            {"event_type": "test.observation", "name": "colour", "source_method": "stand_in"},
            {
                "event_type": "test.step_ended",
                "outputs": {"colour": "green", "stand_in": 1},
                "output_source_methods": {"colour": "stand_in", "stand_in": "code"},
            },
        ],
    )
    store = EventStore.get_shared()
    assert store.ingest_files([path])
    observed, ended = store.events(session_id=uuid.UUID(session))
    assert observed["source_method"] == "auto_answer"
    assert ended["output_source_methods"] == {"colour": "auto_answer", "stand_in": "code"}
    # A name the user gave is not renamed.
    assert ended["outputs"] == {"colour": "green", "stand_in": 1}


def test_a_saved_stand_in_source_is_read_as_auto_answer_in_runs() -> None:
    run_id = str(uuid.uuid4())
    row: dict[str, Any] = {f.name: None for f in RUN_ROW_SCHEMA}
    row |= {
        "record_type": "vector",
        "run_id": run_id,
        "session_id": str(uuid.uuid4()),
        "run_started_at": datetime.now(UTC),
        "run_outcome": "passed",
        "uut_serial_number": f"SN-{run_id[:8]}",
        "step_name": "led",
        "step_path": "led",
        "step_index": 0,
        "step_retry": 0,
        "vector_index": 0,
        "vector_retry": 0,
        "inputs": encode_io_structs({"vin": 5.0}, source_methods={"vin": "operator"}),
        "outputs": encode_io_structs({"led": "green"}, source_methods={"led": "stand_in"}),
        "measurements": [],
    }
    runs_dir = resolve_data_dir() / "runs"
    (runs_dir / "test-old-names").mkdir(parents=True, exist_ok=True)
    path = runs_dir / "test-old-names" / f"{run_id}.parquet"
    pq.write_table(pa.Table.from_pylist([row], schema=RUN_ROW_SCHEMA), path)
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()
    client = FlightQueryClient(runs_duckdb_manager.acquire(runs_dir), "runs")
    try:
        sql = "SELECT source_method FROM {} WHERE run_id = '{}'"
        assert client.query(sql.format("outputs", run_id)) == [{"source_method": "auto_answer"}]
        assert client.query(sql.format("inputs", run_id)) == [{"source_method": "operator"}]
    finally:
        client.close()
        runs_duckdb_manager.release(runs_dir)


@pytest.mark.parametrize("given", ["auto_confirm: true\n", "auto_confirm: false\n"])
def test_the_old_profile_key_gives_the_new_one(given: str) -> None:
    with pytest.raises((ConfigError, ValidationError), match="use_auto_answers"):
        ProfileConfig.model_validate(yaml.safe_load(given))


def test_the_old_launch_field_gives_the_new_one() -> None:
    with pytest.raises(ValidationError, match="use_auto_answers"):
        LaunchRequest.model_validate({"auto_confirm": True})


def test_the_old_argument_of_ask_gives_the_new_one() -> None:
    with pytest.raises(TypeError, match="use 'auto_answer'"):
        ask(PromptConfig(message="m", prompt_type="text"), stand_in="x")  # type: ignore[call-arg]
