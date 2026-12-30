"""Prompts asked at session start emit the same prompt events as any prompt (Y183).

Before a run exists the events go to the session's event log with the session id and, for a
launched run, its run id; with no launcher there is no run id. The terminal and auto-answer
paths record the same events as the prompt path.
"""

from __future__ import annotations

import shutil
import textwrap
import time
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from testerkit.data.event_store import EventStore
from testerkit.data.events import PromptAnswered, PromptOpened
from testerkit.execution import prompt_events
from testerkit.execution._state import set_session_scope
from testerkit.models.test_config import PromptConfig
from testerkit.prompts import ask
from tests.test_execution.test_sequence_run import INI, read_back

ANSWERER = Path(__file__).parent.parent / "prompt_answerer.py"

pytest_plugins = ["pytester"]


@pytest.fixture
def session_log(monkeypatch: pytest.MonkeyPatch) -> Any:
    """An open session whose event log records what is emitted (no run is open)."""
    monkeypatch.setattr("testerkit.prompts.core.get_current_run_scope", lambda: None)
    # The log is a mock: there is no event store to relay a question through.
    monkeypatch.setattr("testerkit.prompts.core.relay_target", lambda _scope: None)
    scope = SimpleNamespace(session_id=uuid.uuid4(), event_log=MagicMock())
    set_session_scope(scope)
    yield scope
    set_session_scope(None)


def _emitted(scope: Any) -> list[Any]:
    return [call.args[0] for call in scope.event_log.emit.call_args_list]


def test_without_a_run_the_events_go_to_the_session_log(
    session_log: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("_TESTERKIT_RUN_ID", raising=False)
    prompt_id = uuid.uuid4()
    prompt_events.emit_prompt_opened(
        None, prompt_id=prompt_id, prompt_type="text", title="Input", message="Lot?"
    )
    prompt_events.emit_prompt_answered(
        None,
        prompt_id=prompt_id,
        prompt_type="text",
        response_type="answered",
        duration_seconds=0.5,
        value="L1",
    )
    opened, responded = _emitted(session_log)
    assert isinstance(opened, PromptOpened) and isinstance(responded, PromptAnswered)
    assert opened.session_id == responded.session_id == session_log.session_id
    assert opened.run_id is None and responded.run_id is None
    assert responded.value == "L1"


def test_a_launched_run_id_is_carried(session_log: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    planned = uuid.uuid4()
    monkeypatch.setenv("_TESTERKIT_RUN_ID", str(planned))
    prompt_events.emit_prompt_opened(
        None, prompt_id=uuid.uuid4(), prompt_type="confirm", title="Confirm", message="Go?"
    )
    assert _emitted(session_log)[0].run_id == planned


def test_nothing_is_emitted_without_a_session(monkeypatch: pytest.MonkeyPatch) -> None:
    set_session_scope(None)
    prompt_events.emit_prompt_opened(
        None, prompt_id=uuid.uuid4(), prompt_type="confirm", title="t", message="m"
    )  # no error, no event


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_terminal_path_records_both_events(
    session_log: Any, monkeypatch: pytest.MonkeyPatch, terminal: Any
) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    terminal.type("LOT-3\n")
    assert ask(PromptConfig(message="Lot?", prompt_type="text")) == "LOT-3"
    opened, responded = _emitted(session_log)
    assert opened.prompt_type == "text" and opened.message == "Lot?"
    assert responded.response_type == "answered" and responded.value == "LOT-3"
    assert opened.prompt_id == responded.prompt_id


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_terminal_choice_records_the_index(
    session_log: Any, monkeypatch: pytest.MonkeyPatch, terminal: Any
) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    terminal.type("2\n")
    config = PromptConfig(message="Which?", prompt_type="choice", choices=["a", "b"])
    assert ask(config) == "b"
    assert _emitted(session_log)[1].choice == 1


def test_the_auto_answer_path_records_both_events(
    session_log: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TESTERKIT_USE_AUTO_ANSWERS", "1")
    assert ask(PromptConfig(message="Ready?", prompt_type="confirm")) is True
    opened, responded = _emitted(session_log)
    assert opened.prompt_type == "confirm"
    assert responded.response_type == "auto_answered"


_CONFTEST = textwrap.dedent(
    """
    import testerkit.execution._git as git
    import os

    from prompt_answerer import answer_in_background

    git.commit_problems = lambda *a, **k: []
    answer_in_background(os.environ["_TESTERKIT_SESSION_ID"], [{"value": "LOT-77"}])
    """
)

_YAML = (
    "name: demo\nrequired_inputs:\n  lot_number:\n    message: Which lot?\n    prompt_type: text\n"
)


def _events(session_id: str, event_type: str, want: int) -> list[dict[str, Any]]:
    store = EventStore.get_shared()
    deadline = time.monotonic() + 30
    rows: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        rows = store.events(session_id=UUID(session_id), event_type=event_type)
        if len(rows) >= want:
            break
        time.sleep(0.1)
    return rows


@pytest.mark.usefixtures("prompts_may_wait")
@pytest.mark.parametrize("launched", [True, False])
def test_a_session_start_prompt_is_in_the_event_store_with_its_ids(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, launched: bool
) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    if launched:
        monkeypatch.setenv("_TESTERKIT_RUN_ID", run_id)
    else:
        monkeypatch.delenv("_TESTERKIT_RUN_ID", raising=False)
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text(_YAML + "phases:\n  production:\n")
    (pytester.path / "conftest.py").write_text(_CONFTEST)
    shutil.copy(ANSWERER, pytester.path / "prompt_answerer.py")
    (pytester.path / "test_x.py").write_text('def test_x(measure):\n    measure("v", 1.0)\n')
    serial = f"SN-{uuid.uuid4().hex[:12]}"
    result = pytester.runpytest_subprocess(
        "--test-phase=production", f"--uut-serial-number={serial}"
    )
    result.assert_outcomes(passed=1)

    opened = _events(session_id, "prompt.opened", 1)
    responded = _events(session_id, "prompt.answered", 1)
    assert len(opened) == 1 and len(responded) == 1
    assert str(opened[0]["session_id"]) == session_id
    assert (str(opened[0]["run_id"]) == run_id) if launched else (opened[0]["run_id"] is None)
    assert (str(responded[0]["run_id"]) == run_id) if launched else (responded[0]["run_id"] is None)

    # The stored run is untouched: still one row, carrying the answered value.
    run, _ = read_back(serial, want=1)
    assert run.uut_serial_number == serial
    if launched:
        assert str(run.run_id) == run_id


_ORDER_CONFTEST = textwrap.dedent(
    """
    import os
    import testerkit.execution._git as git
    from prompt_answerer import answer_in_background

    git.commit_problems = lambda *a, **k: []
    # Answers are consumed in the order the prompts are asked: operator, part number
    # (choices OTHER-2, WIDGET-1), revision (choices A, B), lot, serial.
    answer_in_background(
        os.environ["_TESTERKIT_SESSION_ID"],
        [
            {"value": "op-1"},
            {"choice": 1},
            {"choice": 0},
            {"value": "LOT-1"},
            {"value": os.environ["ORDER_SN"]},
        ],
    )
    """
)


@pytest.mark.usefixtures("prompts_may_wait")
def test_session_start_prompts_are_asked_in_order_and_each_is_a_dialog_event(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Y32 order: operator, part number, revision, lot, serial last; each with the session id."""
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    session_id = str(uuid.uuid4())
    serial = f"SN-{uuid.uuid4().hex[:12]}"
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    monkeypatch.setenv("ORDER_SN", serial)
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text(
        "name: demo\nrequired_inputs:\n  uut_lot_number:\n    message: Which lot?\n"
        "    prompt_type: text\n  operator_id:\n    message: Who is testing?\n"
        "    prompt_type: text\nphases:\n  production:\n"
    )
    (pytester.path / "conftest.py").write_text(_ORDER_CONFTEST)
    shutil.copy(ANSWERER, pytester.path / "prompt_answerer.py")
    (pytester.path / "parts").mkdir()
    for name, number, revision in (
        ("widget_a", "WIDGET-1", "A"),
        ("widget_b", "WIDGET-1", "B"),
        ("other", "OTHER-2", "A"),
    ):
        (pytester.path / "parts" / f"{name}.yaml").write_text(
            f"name: {name}\npart_number: {number}\nrevision: {revision}\n"
        )
    (pytester.path / "test_x.py").write_text('def test_x(measure):\n    measure("v", 1.0)\n')
    result = pytester.runpytest_subprocess("--test-phase=production")
    result.assert_outcomes(passed=1)

    opened = _events(session_id, "prompt.opened", 5)
    messages = [row["message"] for row in sorted(opened, key=lambda r: r["occurred_at"])]
    assert [
        next(k for k in ("Who", "Part number", "Revision", "lot", "Serial") if k in m)
        for m in messages
    ] == ["Who", "Part number", "Revision", "lot", "Serial"]
    assert all(str(row["session_id"]) == session_id for row in opened)
    run, _ = read_back(serial, want=1)
    assert (run.operator_id, run.uut_part_number, run.uut_revision) == ("op-1", "WIDGET-1", "A")
