"""The prompt relay across real processes (Y218 (107)): a run in a pytest subprocess asks;
this process (a CLI command, the MCP tool, the UI's offer function) answers through the event
log; the run records what it took."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import pytest
import yaml
from click.testing import CliRunner

from testerkit.api.models import DialogRespondRequest
from testerkit.cli import main
from testerkit.data.event_store import EventStore
from testerkit.data.events import DialogAnswer
from testerkit.mcp.tools import dialogs_tool
from testerkit.prompts.relay import OpenDialog, offer_answer, open_dialogs
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_TEST = textwrap.dedent(
    """
    from testerkit.models.test_config import PromptConfig
    from testerkit.prompts import ask, record_answer

    def test_asks(context):
        config = PromptConfig(message="Read lux", prompt_type="number")
        answer = ask(config)
        record_answer("lux", config, answer, output=True)
    """
)
_CONFTEST = "import testerkit.execution._git as git\ngit.is_git_clean = lambda: True\n"


class _Run:
    """A pytest subprocess, run on a thread so this process can answer it."""

    def __init__(self, pytester: pytest.Pytester, *args: str) -> None:
        self.result: pytest.RunResult | None = None
        self._thread = threading.Thread(
            target=lambda: setattr(self, "result", pytester.runpytest_subprocess(*args)),
            daemon=True,
        )
        self._thread.start()

    def finish(self, timeout: float = 90) -> pytest.RunResult:
        self._thread.join(timeout)
        assert self.result is not None, "the run did not finish"
        return self.result


@pytest.fixture()
def session(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> str:
    """A project whose test asks one number question, and the session id its run will use."""
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    monkeypatch.delenv("_TESTERKIT_RUN_ID", raising=False)
    session_id = str(uuid.uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)  # the session the run will use
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "conftest.py").write_text(_CONFTEST)
    (pytester.path / "test_x.py").write_text(_TEST)
    return session_id


def _wait_open(session_id: str, want: int = 1, timeout: float = 60) -> list[OpenDialog]:
    store = EventStore.get_shared()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        dialogs = open_dialogs(store, session_id=session_id)
        if len(dialogs) >= want:
            return dialogs
        time.sleep(0.2)
    raise AssertionError(f"no {want} open question in session {session_id}")


def _events(session_id: str, event_type: str, want: int = 1, timeout: float = 30) -> list[Any]:
    store = EventStore.get_shared()
    deadline = time.monotonic() + timeout
    rows: list[Any] = []
    while time.monotonic() < deadline:
        rows = store.events(session_id=uuid.UUID(session_id), event_type=event_type)
        if len(rows) >= want:
            break
        time.sleep(0.2)
    return rows


def _run_args() -> tuple[str, ...]:
    return ("--test-phase=production", f"--uut-serial=SN-{uuid.uuid4().hex[:12]}")


def test_the_cli_answers_a_run_that_asks_and_the_run_records_the_operator(
    pytester: pytest.Pytester, session: str
) -> None:
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)
    assert (dialog.type, dialog.input_type, dialog.message) == ("input", "number", "Read lux")
    listed = CliRunner().invoke(main, ["dialogs", "list"])
    assert str(dialog.id) in listed.output
    answered = CliRunner().invoke(
        main, ["dialogs", "answer", str(dialog.id)[:8], "--value", "42.5"]
    )
    assert answered.exit_code == 0, answered.output
    run.finish().assert_outcomes(passed=1)
    (responded,) = _events(session, "dialog.responded")
    assert (responded["response_type"], responded["value"]) == ("answered", "42.5")
    observations = [
        e for e in _events(session, "test.observation") if e.get("key", e.get("name")) == "lux"
    ]
    assert len(observations) == 1, "the answer was recorded as an observation"
    assert observations[0]["source_method"] == "operator"
    assert open_dialogs(EventStore.get_shared(), session_id=session) == []


def test_the_mcp_tool_answers_as_an_agent_where_the_run_allows_it(
    pytester: pytest.Pytester, session: str
) -> None:
    run = _Run(pytester, "--test-phase=development", f"--uut-serial=SN-{uuid.uuid4().hex[:12]}")
    (dialog,) = _wait_open(session)
    assert dialog.agent_answers_allowed is True
    listed = dialogs_tool("list", session_id=session)
    assert [d["id"] for d in listed["dialogs"]] == [str(dialog.id)]
    ack = dialogs_tool(
        "respond",
        str(dialog.id),
        answer=DialogRespondRequest(value="7", answered_by="agent"),
    )
    assert ack == {"status": "offered"}
    run.finish().assert_outcomes(passed=1)
    (responded,) = _events(session, "dialog.responded")
    assert (responded["response_type"], responded["value"]) == ("agent_answered", "7.0")
    observations = [e for e in _events(session, "test.observation") if e.get("value") == 7.0]
    assert observations and observations[0]["source_method"] == "agent"


def test_an_agents_own_answer_is_refused_in_production_and_the_question_stays_open(
    pytester: pytest.Pytester, session: str
) -> None:
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)
    assert dialog.agent_answers_allowed is False
    ack = dialogs_tool(
        "respond", str(dialog.id), answer=DialogRespondRequest(value="7", answered_by="agent")
    )
    assert ack == {"status": "offered"}  # an offer was made; the run decides
    offered = _events(session, "dialog.answer_offered")
    assert [o["answered_by"] for o in offered] == ["agent"]
    assert [d.id for d in open_dialogs(EventStore.get_shared(), session_id=session)] == [dialog.id]
    # The operator UI answers it (its offer function), and the run takes that, not the first
    # (refused) offer: the response carries the operator's 9, never the agent's 7.
    offer_answer(EventStore.get_shared(), dialog, DialogAnswer(value="9"))
    run.finish().assert_outcomes(passed=1)
    (responded,) = _events(session, "dialog.responded")
    assert (responded["response_type"], responded["value"]) == ("answered", "9.0")


def test_when_two_offers_arrive_the_first_one_wins(pytester: pytest.Pytester, session: str) -> None:
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)
    store = EventStore.get_shared()
    offer_answer(store, dialog, DialogAnswer(value="1"))
    offer_answer(store, dialog, DialogAnswer(value="2"))
    run.finish().assert_outcomes(passed=1)
    (responded,) = _events(session, "dialog.responded")
    assert responded["value"] == "1.0"
    assert len(_events(session, "dialog.answer_offered", want=2)) == 2


def test_a_single_site_run_with_no_terminal_started_by_hand_is_answered_by_the_cli(
    pytester: pytest.Pytester, session: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No launcher, no terminal (CI, a pipe, an agent's shell): the run still publishes its
    question, prints how to answer, and waits for the CLI (Y218 (112))."""
    monkeypatch.delenv("_TESTERKIT_SESSION_ID")
    message = f"Read lux {uuid.uuid4().hex[:8]}"
    (pytester.path / "test_x.py").write_text(_TEST.replace("Read lux", message))
    run = _Run(pytester, "-s", *_run_args())
    store = EventStore.get_shared()
    (dialog,) = wait_until(
        lambda: [d for d in open_dialogs(store) if d.message == message] or None,
        timeout=60,
        what="the hand-run question",
    )
    answered = CliRunner().invoke(main, ["dialogs", "answer", str(dialog.id), "--value", "8"])
    assert answered.exit_code == 0, answered.output
    result = run.finish()
    result.assert_outcomes(passed=1)
    assert f"testerkit dialogs answer {dialog.id}" in result.stdout.str()


def test_an_answer_that_cannot_answer_the_question_is_refused_up_front(
    pytester: pytest.Pytester, session: str
) -> None:
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)  # a number question
    for answer in (DialogRespondRequest(), DialogRespondRequest(value="abc")):
        refused = dialogs_tool("respond", str(dialog.id), answer=answer)
        assert refused["status"] == 422 and "number" in refused["detail"]
    no_flags = CliRunner().invoke(main, ["dialogs", "answer", str(dialog.id)])
    assert no_flags.exit_code != 0 and "input question" in no_flags.output
    assert _events(session, "dialog.answer_offered", want=0, timeout=0) == []
    assert dialogs_tool("respond", str(dialog.id), answer=DialogRespondRequest(value="2")) == {
        "status": "offered"
    }
    run.finish().assert_outcomes(passed=1)


def test_a_question_closes_when_its_timeout_runs_out(
    pytester: pytest.Pytester, session: str
) -> None:
    (pytester.path / "test_x.py").write_text(
        _TEST.replace('"number")', '"number", timeout_seconds=2)')
    )
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)
    assert dialog.message == "Read lux"
    run.finish().assert_outcomes(failed=1)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and open_dialogs(EventStore.get_shared(), session_id=session):
        time.sleep(0.2)
    assert open_dialogs(EventStore.get_shared(), session_id=session) == []
    (responded,) = _events(session, "dialog.responded")
    assert responded["response_type"] == "timed_out"


_LEFT_OPEN_TEST = textwrap.dedent(
    """
    from uuid import uuid4

    from testerkit.execution._state import get_current_run_scope
    from testerkit.execution.dialog_events import emit_dialog_opened

    def test_leaves_a_question_open():
        emit_dialog_opened(
            get_current_run_scope(),
            dialog_id=uuid4(),
            dialog_type="confirm",
            title="Confirm",
            message="Never answered",
            flush=True,
        )
    """
)


def test_a_question_nobody_answered_closes_when_its_run_and_session_end(
    pytester: pytest.Pytester, session: str
) -> None:
    (pytester.path / "test_x.py").write_text(_LEFT_OPEN_TEST)
    result = pytester.runpytest_subprocess(*_run_args())
    result.assert_outcomes(passed=1)
    asked = _events(session, "dialog.opened")
    assert [e["message"] for e in asked] == ["Never answered"]
    assert _events(session, "dialog.responded", want=0, timeout=0) == []
    assert _events(session, "run.ended") and _events(session, "session.ended")
    assert open_dialogs(EventStore.get_shared(), session_id=session) == []


_ANSWER_THEN_WAIT_TEST = _TEST + (
    "    import time\n"
    "    from pathlib import Path\n"
    "    deadline = time.monotonic() + 60\n"
    "    while not Path('release').exists() and time.monotonic() < deadline:\n"
    "        time.sleep(0.05)\n"
)


def test_an_answered_question_closes_while_its_run_is_still_running(
    pytester: pytest.Pytester, session: str
) -> None:
    (pytester.path / "test_x.py").write_text(_ANSWER_THEN_WAIT_TEST)
    run = _Run(pytester, *_run_args())
    (dialog,) = _wait_open(session)
    offer_answer(EventStore.get_shared(), dialog, DialogAnswer(value="3"))
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and open_dialogs(
            EventStore.get_shared(), session_id=session
        ):
            time.sleep(0.05)
        assert open_dialogs(EventStore.get_shared(), session_id=session) == []
        assert not (pytester.path / "release").exists()
        assert _events(session, "run.ended", want=0, timeout=0) == [], "the run is still running"
    finally:
        (pytester.path / "release").write_text("go")
    run.finish().assert_outcomes(passed=1)


_SITE_TEST = textwrap.dedent(
    """
    from testerkit.models.test_config import PromptConfig
    from testerkit.prompts import ask

    def test_each_site_asks():
        assert ask(PromptConfig(message="Close the lid", prompt_type="confirm")) is True
    """
)


def test_every_site_of_a_multi_site_launch_has_its_question_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    session_id = str(uuid.uuid4())
    env = {**os.environ, "_TESTERKIT_SESSION_ID": session_id}
    (tmp_path / "fixture.yaml").write_text(
        yaml.safe_dump(
            {
                "sites": [
                    {"name": "left", "connections": {}},
                    {"name": "right", "connections": {}},
                ]
            }
        )
    )
    (tmp_path / "station.yaml").write_text(yaml.safe_dump({"name": "S", "instruments": {}}))
    (tmp_path / "test_site.py").write_text(_SITE_TEST)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "pytest",
            str(tmp_path / "test_site.py"),
            f"--fixture={tmp_path / 'fixture.yaml'}",
            f"--station={tmp_path / 'station.yaml'}",
            "--mock-instruments",
            "-v",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        dialogs = _wait_open(session_id, want=2)
        assert {d.title for d in dialogs} == {"Site left", "Site right"}
        store = EventStore.get_shared()
        for dialog in dialogs:
            offer_answer(store, dialog, DialogAnswer(confirmed=True))
        output, _ = proc.communicate(timeout=90)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, output
    assert len(_events(session_id, "dialog.responded", want=2)) == 2
