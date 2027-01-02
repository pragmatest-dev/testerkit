"""Data saved by 0.7.0 or newer is read under the current names (Y272).

The event files here are written in the form 0.7.x wrote them: its column names, event types,
keys and values.
"""

from __future__ import annotations

import json
import shutil
import uuid
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.ipc as ipc
import pyarrow.parquet as pq
import pytest
import yaml
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

from testerkit.api.app import create_api_router
from testerkit.api.models import LaunchRequest, PromptAnswerRequest
from testerkit.cli import main
from testerkit.config_errors import ConfigError
from testerkit.data import runs_duckdb_manager
from testerkit.data._event_reader import EventReader
from testerkit.data._flight_query import FlightQueryClient
from testerkit.data.backends._row_helpers import encode_io_structs
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.event_log import _IPC_SCHEMA, read_event_file
from testerkit.data.event_store import EventStore
from testerkit.data.events import EVENT_CATALOG_VERSION_KEY, PromptAnswer
from testerkit.data.read_models import run_detail
from testerkit.data.retention import KEPT_EVENTS_WAITING, _why_events_kept
from testerkit.data.run_store import RunStore
from testerkit.data.schemas import RUN_ROW_SCHEMA
from testerkit.mcp.tools import events_tool
from testerkit.models.project import ProfileConfig
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import ask
from testerkit.prompts.relay import open_prompts
from testerkit.replication import read_segments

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
        "inputs": encode_io_structs(
            {"vin": 5.0, "cable": "14"}, source_methods={"vin": "operator", "cable": "stand_in"}
        ),
        "outputs": encode_io_structs({"led": "green"}, source_methods={"led": "stand_in"}),
        "measurements": [],
    }
    runs_dir = resolve_data_dir() / "runs"
    (runs_dir / "test-old-names").mkdir(parents=True, exist_ok=True)
    path = runs_dir / "test-old-names" / f"{run_id}.parquet"
    pq.write_table(pa.Table.from_pylist([row], schema=RUN_ROW_SCHEMA), path)
    # The read model a server builds from the uploaded file, which is the same bytes.
    detail = run_detail(path)
    assert [(o.name, o.source_method) for o in detail.outputs] == [("led", "auto_answer")]
    read = sorted((i.name, i.source_method) for i in detail.inputs)
    assert read == [("cable", "auto_answer"), ("vin", "operator")]
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()
    client = FlightQueryClient(runs_duckdb_manager.acquire(runs_dir), "runs")
    try:
        sql = "SELECT source_method FROM {} WHERE run_id = '{}'"
        assert client.query(sql.format("outputs", run_id)) == [{"source_method": "auto_answer"}]
        found = client.query(sql.format("inputs", run_id))
        assert sorted(r["source_method"] for r in found) == ["auto_answer", "operator"]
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


def test_a_saved_event_file_is_read_forwarded_and_pruned_under_the_new_names(
    tmp_path: Path,
) -> None:
    golden = Path(__file__).parent / "test_data" / "golden" / "schema_v0_2" / "events.arrow"
    date_dir = tmp_path / "2026-01-01"
    date_dir.mkdir()
    path = Path(shutil.copy(golden, date_dir))

    table, complete = read_event_file(path)
    assert complete and table is not None and table.num_rows
    assert "prompt_id" in table.column_names and "dialog_id" not in table.column_names

    # What is forwarded.
    sent = read_segments(tmp_path, cursor={})
    assert sent is not None and sent.num_rows == table.num_rows
    assert "prompt_type" in sent.column_names and "dialog_type" not in sent.column_names
    # Stamped with the version of these names, so an older server refuses the rows.
    for key in (b"schema_version", EVENT_CATALOG_VERSION_KEY):
        assert sent.schema.metadata[key] == _IPC_SCHEMA.metadata[key]

    # Retention: the folder waits for the upload, and is free once everything was sent.
    assert _why_events_kept(date_dir, {}, set()) == (KEPT_EVENTS_WAITING, path)
    cursor: dict[str, int] = {}
    for key, offset in zip(
        sent.column("writer_key").to_pylist(),
        sent.column("event_offset").to_pylist(),
        strict=True,
    ):
        cursor[key] = max(offset, cursor.get(key, -1))
    assert _why_events_kept(date_dir, cursor, set()) is None


def test_saved_cancelled_prompt_events_are_read_as_stopped() -> None:
    session = str(uuid.uuid4())
    path = _write_old_file(
        session,
        _old_prompt("confirm", response_type="cancelled")
        + [
            {
                "event_type": "dialog.answer_offered",
                "dialog_id": str(uuid.uuid4()),
                "answer": {"confirmed": False, "choice": None, "value": None, "cancelled": True},
                "answered_by": "operator",
            }
        ],
    )
    store = EventStore.get_shared()
    assert store.ingest_files([path])
    events = store.events(session_id=uuid.UUID(session))
    (answered,) = [e for e in events if e["event_type"] == "prompt.answered"]
    assert answered["response_type"] == "stopped"
    offered = [e["answer"] for e in events if e["event_type"] == "prompt.answer_offered"]
    assert [a["stopped"] for a in offered] == [False, True]
    assert not any("cancelled" in a for a in offered)


@pytest.mark.parametrize("model", [PromptAnswer, PromptAnswerRequest])
def test_the_old_answer_field_gives_the_new_one(model: type[BaseModel]) -> None:
    with pytest.raises(ValidationError, match="is now .stopped"):
        model.model_validate({"cancelled": True})


def test_the_old_answer_option_gives_the_new_one() -> None:
    shown = CliRunner().invoke(main, ["prompts", "answer", "abc", "--cancel"])
    assert shown.exit_code != 0 and "--cancel is now --stop" in shown.output


@pytest.mark.parametrize(
    ("unknown", "near"),
    [
        ("diagnostic.warning", "use 'warning.raised'"),
        ("fixture.calibration_warning", "use 'warning.raised'"),
        ("diagnostic.error", "nothing wrote it"),
        ("fixture.uut_scanned", "nothing wrote it"),
    ],
)
def test_a_filter_with_no_event_type_is_refused(unknown: str, near: str | None) -> None:
    expected = f"no event type '{unknown}'" + (f".*{near}" if near else "")
    with pytest.raises(ConfigError, match=f"(?s){expected}"):
        EventStore.get_shared().events(event_type=unknown)
    with pytest.raises(ConfigError, match="no event type"):
        EventStore.get_shared().on_event(print, event_type=unknown)
    shown = CliRunner().invoke(main, ["events", "--event-type", unknown])
    assert shown.exit_code != 0 and "no event type" in shown.output
    app = FastAPI()
    app.include_router(create_api_router())
    listed = TestClient(app).get("/api/events", params={"event_type": unknown})
    assert listed.status_code >= 400 and "no event type" in listed.text
    with pytest.raises(ConfigError, match="no event type"):
        events_tool(event_type=unknown)


def test_a_query_for_an_unknown_event_type_is_empty_and_warns_once() -> None:
    name = f"run.startd_{uuid.uuid4().hex[:8]}"
    store = EventStore.get_shared()
    with warnings.catch_warnings(record=True) as given:
        warnings.simplefilter("always")
        assert store.events(event_type=name) == []
        assert store.events(event_type=name) == []
    assert [str(w.message) for w in given] == [f'No event type named "{name}".']
    assert given[0].filename == __file__


@pytest.mark.filterwarnings("error")
def test_the_warning_of_an_unknown_event_type_never_stops_a_run() -> None:
    assert EventStore.get_shared().events(event_type=f"a.b_{uuid.uuid4().hex[:8]}") == []


def test_a_filter_of_a_command_or_a_server_with_no_event_type_is_refused() -> None:
    shown = CliRunner().invoke(main, ["events", "--event-type", "run.startd"])
    assert shown.exit_code != 0 and "did you mean 'run.started'" in shown.output
