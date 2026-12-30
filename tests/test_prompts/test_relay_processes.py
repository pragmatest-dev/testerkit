"""The prompt relay across real processes (Y218 (107)): a run in a pytest subprocess asks;
this process (a CLI command, the MCP tool, the UI's offer function) answers through the event
log; the run records what it took.

A pytest subprocess costs seconds, so one run asks several questions in turn and this process
answers them in order. Judging (first valid offer wins, an agent's own answer refused, answers
refused up front) is covered in-process in ``test_relay.py``; here is what only a second
process can show: visibility through the event log, the run's own output, and closing.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from click.testing import CliRunner

from testerkit.api.models import PromptAnswerRequest
from testerkit.cli import main
from testerkit.data.event_store import EventStore
from testerkit.data.events import PromptAnswer
from testerkit.mcp.tools import prompts_tool
from testerkit.prompts.relay import OpenPrompt, offer_answer, open_prompts
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

pytest_plugins = ["pytester"]

_CONFTEST = "import testerkit.execution._git as git\ngit.commit_problems = lambda *a, **k: []\n"
_HEADER = textwrap.dedent(
    """
    import time
    from pathlib import Path

    from testerkit.models.test_config import PromptConfig
    from testerkit.prompts import ask, record_answer

    def number(message, **kwargs):
        config = PromptConfig(message=message, prompt_type="number", **kwargs)
        return ask(config), config

    def wait_for_release():
        deadline = time.monotonic() + 30
        while not Path("release").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
    """
)


def _text(output: Any) -> str:
    """``pytester.popen`` is typed as text but pipes bytes."""
    return output.decode(errors="replace") if isinstance(output, bytes) else output


class _Run:
    """A pytest subprocess this process answers while it runs."""

    def __init__(self, pytester: pytest.Pytester, *args: str, stdin: Any = None) -> None:
        self.started = time.monotonic()
        self.proc = pytester.popen(
            (sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args),
            stdin=stdin if stdin is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )

    def finish(self, timeout: float = 60) -> pytest.RunResult:
        try:
            output, _ = self.proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            output, _ = self.proc.communicate()
            raise AssertionError(f"the run did not finish:\n{_text(output)}")
        return pytest.RunResult(self.proc.returncode, _text(output).splitlines(), [], 0.0)

    def kill(self) -> None:
        if self.proc.poll() is None:
            self.proc.kill()
            self.proc.communicate()


@pytest.fixture()
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
    monkeypatch.delenv("_TESTERKIT_RUN_ID", raising=False)
    monkeypatch.delenv("_TESTERKIT_SESSION_ID", raising=False)
    pytester.makeini(INI)
    (pytester.path / "testerkit.yaml").write_text("name: demo\nphases:\n  production:\n")
    (pytester.path / "conftest.py").write_text(_CONFTEST)
    return pytester


def _launched(monkeypatch: pytest.MonkeyPatch) -> str:
    """The session id a launcher gives the run."""
    session_id = str(uuid.uuid4())
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session_id)
    return session_id


def _args(phase: str = "production", *extra: str) -> tuple[str, ...]:
    return (f"--test-phase={phase}", f"--uut-serial-number=SN-{uuid.uuid4().hex[:12]}", *extra)


def _open_question(session_id: str, message: str, timeout: float = 60) -> OpenPrompt:
    store = EventStore.get_shared()
    return wait_until(
        lambda: next(
            (d for d in open_prompts(store, session_id=session_id) if d.message == message), None
        ),
        timeout=timeout,
        interval=0.05,
        what=f"the question {message!r} to be open",
    )


def _events(session_id: str, event_type: str, want: int = 1, timeout: float = 30) -> list[Any]:
    """The session's events of *event_type*, once *want* of them are there."""
    store = EventStore.get_shared()
    return wait_until(
        lambda: rows
        if len(rows := store.events(session_id=uuid.UUID(session_id), event_type=event_type))
        >= want
        else None,
        timeout=timeout,
        interval=0.05,
        what=f"{want} {event_type} event(s)",
    )


def _events_now(session_id: str, event_type: str) -> list[Any]:
    """What the session's log holds of *event_type* right now (one read, no waiting)."""
    return EventStore.get_shared().events(session_id=uuid.UUID(session_id), event_type=event_type)


def _closed(session_id: str) -> bool | None:
    return not open_prompts(EventStore.get_shared(), session_id=session_id) or None


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_run_asks_and_cli_mcp_and_ui_answer_it_from_other_processes(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One production run, four questions: the CLI answers the first; an agent's own answer to
    the second is refused by the run and the operator's is taken; the third closes while the
    run is still going."""
    session = _launched(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    (project.path / "test_x.py").write_text(
        _HEADER
        + textwrap.dedent(
            f"""
            def test_cli(context):
                answer, config = number("Read lux {tag}")
                record_answer("lux", config, answer, output=True)

            def test_agent_refused(context):
                answer, _ = number("Read temperature {tag}")
                assert answer == 9

            def test_closes_while_running(context):
                number("Read current {tag}")
                wait_for_release()
            """
        )
    )
    run = _Run(project, *_args())
    try:
        prompt = _open_question(session, f"Read lux {tag}")
        assert (prompt.type, prompt.input_type) == ("number", "number")
        assert str(prompt.id) in CliRunner().invoke(main, ["prompts", "list"]).output
        answered = CliRunner().invoke(
            main, ["prompts", "answer", str(prompt.id)[:8], "--value", "42.5"]
        )
        assert answered.exit_code == 0, answered.output
        responded = _events(session, "prompt.answered")
        assert (responded[0]["response_type"], responded[0]["value"]) == ("answered", "42.5")
        observation = wait_until(
            lambda: next(
                (
                    e
                    for e in _events_now(session, "test.observation")
                    if e.get("key", e.get("name")) == "lux"
                ),
                None,
            ),
            what="the answer recorded as an observation",
        )
        assert observation["source_method"] == "operator"

        prompt = _open_question(session, f"Read temperature {tag}")
        assert prompt.agent_answers_allowed is False
        ack = prompts_tool(
            "answer", str(prompt.id), answer=PromptAnswerRequest(value="7", answered_by="agent")
        )
        assert ack == {"status": "offered"}
        offered = _events(session, "prompt.answer_offered", want=2)
        assert [o["answered_by"] for o in offered] == ["operator", "agent"]  # the CLI's, then this
        offer_answer(EventStore.get_shared(), prompt, PromptAnswer(value="9"))

        prompt = _open_question(session, f"Read current {tag}")
        offer_answer(EventStore.get_shared(), prompt, PromptAnswer(value="3"))
        wait_until(lambda: _closed(session), interval=0.05, what="the answered question to close")
        assert not (project.path / "release").exists()
        assert _events_now(session, "run.ended") == [], "the run is still running"
        (project.path / "release").write_text("go")
        run.finish().assert_outcomes(passed=3)
    finally:
        (project.path / "release").write_text("go")
        run.kill()
    values = {r["value"] for r in _events(session, "prompt.answered", want=3)}
    assert values == {"42.5", "9.0", "3.0"}, "the agent's refused 7 was never taken"


@pytest.mark.usefixtures("prompts_may_wait")
def test_the_mcp_tool_answers_as_an_agent_where_the_run_allows_it(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _launched(monkeypatch)
    (project.path / "test_x.py").write_text(
        _HEADER
        + "\ndef test_asks(context):\n"
        + "    answer, config = number('Read lux')\n"
        + "    record_answer('lux', config, answer, output=True)\n"
    )
    run = _Run(project, *_args("development", "--mock-instruments"))
    try:
        prompt = _open_question(session, "Read lux")
        assert prompt.agent_answers_allowed is True
        listed = prompts_tool("list", session_id=session)
        assert [d["id"] for d in listed["prompts"]] == [str(prompt.id)]
        ack = prompts_tool(
            "answer",
            str(prompt.id),
            answer=PromptAnswerRequest(value="7", answered_by="agent"),
        )
        assert ack == {"status": "offered"}
        run.finish().assert_outcomes(passed=1)
    finally:
        run.kill()
    (responded,) = _events(session, "prompt.answered")
    assert (responded["response_type"], responded["value"]) == ("agent_answered", "7.0")
    observations = [e for e in _events_now(session, "test.observation") if e.get("value") == 7.0]
    assert observations and observations[0]["source_method"] == "agent"


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_hand_started_run_with_no_terminal_prints_its_question_and_is_answered_by_the_cli(
    project: pytest.Pytester,
) -> None:
    """No launcher, no terminal, pytest's default output capture (no ``-s``): the run still
    publishes its question, shows how to answer it, and waits. A question left open closes with its
    run and session, and a question with a timeout ends by itself (and ends the run)."""
    tag = uuid.uuid4().hex[:8]
    asked_from = datetime.now(UTC)
    (project.path / "test_x.py").write_text(
        _HEADER
        + textwrap.dedent(
            f"""
            from uuid import uuid4

            from testerkit.execution._state import get_current_run_scope
            from testerkit.execution.prompt_events import emit_prompt_opened

            def test_hand_run(context):
                number("Read lux {tag}")

            def test_leaves_a_question_open(context):
                emit_prompt_opened(
                    get_current_run_scope(),
                    prompt_id=uuid4(),
                    prompt_type="confirm",
                    title="Confirm",
                    message="Never answered {tag}",
                    flush=True,
                )

            def test_times_out(context):
                number("Read gain {tag}", timeout_seconds=2)
            """
        )
    )
    run = _Run(project, *_args())
    store = EventStore.get_shared()
    try:

        def asked(message: str) -> dict[str, Any] | None:
            rows = store.events(event_type="prompt.opened", since=asked_from)
            return next((e for e in rows if e["message"] == message), None)

        first = wait_until(
            lambda: asked(f"Read lux {tag}"), timeout=60, interval=0.05, what="the question"
        )
        session = first["session_id"]
        prompt = _open_question(session, f"Read lux {tag}")
        answered = CliRunner().invoke(main, ["prompts", "answer", str(prompt.id), "--value", "8"])
        assert answered.exit_code == 0, answered.output
        result = run.finish()
    finally:
        run.kill()
    result.assert_outcomes(passed=2, failed=1)
    printed = result.stdout.str()
    assert f"testerkit prompts answer {prompt.id}" in printed, "the line shows without -s"
    responses = {r["response_type"] for r in _events(session, "prompt.answered", want=2)}
    assert responses == {"answered", "timed_out"}
    left_open = wait_until(
        lambda: asked(f"Never answered {tag}"), interval=0.05, what="the left-open question"
    )
    assert left_open["session_id"] == session
    assert _events(session, "run.ended") and _events(session, "session.ended")
    assert _closed(session)


@pytest.mark.usefixtures("prompts_may_wait")
@pytest.mark.skipif(os.name == "nt", reason="needs a pseudo-terminal")
def test_a_run_at_a_real_terminal_shows_its_question_and_takes_typed_answers_without_dash_s(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Plain ``pytest`` at a terminal, default output capture: the question shows and the
    typed lines are read; a confirm takes a line typed after it appeared but not one typed
    before (Y218 (119))."""
    session = _launched(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    (project.path / "test_x.py").write_text(
        _HEADER
        + textwrap.dedent(
            f"""
            from testerkit.models.test_config import PromptConfig

            def test_typed(context):
                answer, _ = number("Read lux {tag}")
                assert answer == 12.5

            def test_confirm(context):
                assert ask(PromptConfig(message="Cover closed? {tag}", timeout_seconds=20))

            def test_a_stray_enter_does_not_confirm(context):
                wait_for_release()  # the stray Enter is typed while nothing is asked
                ask(PromptConfig(message="Is it safe? {tag}", timeout_seconds=3))
            """
        )
    )
    master, slave = os.openpty()
    run = _Run(project, *_args(), stdin=slave)
    try:
        # A question is published only once its terminal prompt is open, so typing after it is
        # visible in the event log is typing after it appeared.
        _open_question(session, f"Read lux {tag}")
        os.write(master, b"12.5\n")
        _open_question(session, f"Cover closed? {tag}")
        os.write(master, b"\n")  # typed after the confirm appeared
        wait_until(
            lambda: len(_events_now(session, "prompt.answered")) >= 2 or None,
            timeout=60,
            what="both",
        )
        os.write(master, b"\n")  # a stray Enter, while nothing is asked
        # A reader left running polls every 0.1 s: hold the release long enough that it would
        # have taken the Enter (the test below then confirms the unseen prompt and fails).
        time.sleep(0.6)
        (project.path / "release").write_text("go")
        result = run.finish()
    finally:
        run.kill()
        os.close(master)
        os.close(slave)
    printed = result.stdout.str()
    assert "Read lux" in printed, "the question shows without -s"
    result.assert_outcomes(passed=2, failed=1)
    assert "timed out" in printed, "the stray Enter did not confirm the third question"


_SITE_TEST = textwrap.dedent(
    """
    from testerkit.models.test_config import PromptConfig
    from testerkit.prompts import ask

    def test_each_site_asks():
        assert ask(PromptConfig(message="Close the lid", prompt_type="confirm")) is True
    """
)


@pytest.mark.usefixtures("prompts_may_wait")
def test_every_site_of_a_multi_site_launch_has_its_question_answered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)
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
            f"--fixture-definition={tmp_path / 'fixture.yaml'}",
            f"--station-definition={tmp_path / 'station.yaml'}",
            "--mock-instruments",
            "-p",
            "no:cacheprovider",
            "-v",
        ],
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        store = EventStore.get_shared()
        prompts = wait_until(
            lambda: len(found := open_prompts(store, session_id=session_id)) >= 2 and found or None,
            timeout=60,
            interval=0.05,
            what="both sites' questions",
        )
        assert {d.title for d in prompts} == {"Site left", "Site right"}
        for prompt in prompts:
            offer_answer(store, prompt, PromptAnswer(confirmed=True))
        output, _ = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 0, output
    assert len(_events(session_id, "prompt.answered", want=2)) == 2


# CI: a prompt nobody can answer stops the whole run (Y218 (120), (121)).


def test_in_ci_an_identity_prompt_ends_the_run_before_any_test_naming_use_auto_answers(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CI", "true")
    (project.path / "test_x.py").write_text("def test_never_runs(context):\n    pass\n")
    run = _Run(project, "--test-phase=production")  # no serial given: it would be asked
    try:
        result = run.finish()
    finally:
        run.kill()
    printed = result.stdout.str()
    assert result.ret == pytest.ExitCode.USAGE_ERROR, printed
    assert "TESTERKIT_USE_AUTO_ANSWERS" in printed
    assert "test_never_runs" not in printed.replace("test_x.py", "")


def test_in_ci_a_prompt_inside_a_test_stops_the_whole_run(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The step is terminated, no later test runs, nothing is retried, and the run's message
    names TESTERKIT_USE_AUTO_ANSWERS."""
    monkeypatch.setenv("CI", "true")
    session = _launched(monkeypatch)
    (project.path / "test_x.py").write_text(
        _HEADER
        + textwrap.dedent(
            """
            import pytest

            from testerkit.models.test_config import RetryConfig
            from testerkit.pytest_plugin.retry import retry_config_to_flaky_kwargs

            @pytest.mark.flaky(**retry_config_to_flaky_kwargs(RetryConfig(max_retries=2)))
            def test_asks(context):
                with open("asked", "a") as log:
                    log.write("x")
                number("Read lux")

            def test_after(context):
                Path("after").write_text("ran")
            """
        )
    )
    run = _Run(project, *_args())
    try:
        result = run.finish()
    finally:
        run.kill()
    printed = result.stdout.str()
    assert not (project.path / "after").exists(), printed
    assert (project.path / "asked").read_text() == "x", "the prompt was asked once, not retried"
    (ended,) = _events(session, "run.ended")
    assert ended["outcome"] == "terminated"
    assert "TESTERKIT_USE_AUTO_ANSWERS" in ended["message"]
    assert _events_now(session, "prompt.opened") == [], "nothing was published, nothing waited"


@pytest.mark.parametrize("phase", ["setup", "teardown"])
def test_in_ci_a_prompt_in_a_fixture_stops_the_whole_run(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    """Y218 (121) wherever it is asked: a prompt in a fixture's setup or teardown stops the run
    as one in the test body does: no later test runs, the run is terminated, and its message
    names TESTERKIT_USE_AUTO_ANSWERS."""
    monkeypatch.setenv("CI", "true")
    session = _launched(monkeypatch)
    asks = "number('Insert the unit')"
    (project.path / "test_x.py").write_text(
        _HEADER
        + textwrap.dedent(
            f"""
            import pytest

            @pytest.fixture
            def unit():
                {asks if phase == "setup" else "pass"}
                yield
                {asks if phase == "teardown" else "pass"}

            def test_uses_the_unit(context, unit):
                pass

            def test_after(context):
                Path("after").write_text("ran")
            """
        )
    )
    run = _Run(project, *_args())
    try:
        result = run.finish()
    finally:
        run.kill()
    printed = result.stdout.str()
    assert not (project.path / "after").exists(), printed
    (ended,) = _events(session, "run.ended")
    assert ended["outcome"] == "terminated", printed
    assert "TESTERKIT_USE_AUTO_ANSWERS" in ended["message"]
    # pytest's own "Interrupted:" line says why, as the run's message does (not "the operator
    # stopped": nobody did).
    interrupted = next(line for line in printed.splitlines() if "Interrupted" in line)
    assert (
        "the run was stopped at a prompt" in interrupted and "has no timeout_seconds" in interrupted
    ), interrupted


@pytest.mark.usefixtures("prompts_may_wait")
def test_a_phase_that_requires_the_operator_does_not_take_an_agents_answer(
    project: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    session = _launched(monkeypatch)
    (project.path / "test_x.py").write_text(
        _HEADER
        + "\ndef test_asks(context):\n"
        + "    answer, _ = number('Read lux')\n"
        + "    assert answer == 9\n"
    )
    with (project.path / "testerkit.yaml").open("a") as settings:
        settings.write("  development:\n    require_operator_answers: true\n")
    run = _Run(project, *_args("development", "--no-mock-instruments"))
    try:
        prompt = _open_question(session, "Read lux")
        assert prompt.agent_answers_allowed is False
        ack = prompts_tool(
            "answer", str(prompt.id), answer=PromptAnswerRequest(value="7", answered_by="agent")
        )
        assert ack == {"status": "offered"}
        _events(session, "prompt.answer_offered", want=1)
        offer_answer(EventStore.get_shared(), prompt, PromptAnswer(value="9"))
        run.finish().assert_outcomes(passed=1)
    finally:
        run.kill()
    (responded,) = _events(session, "prompt.answered")
    assert responded["value"] == "9.0", "the agent's refused 7 was never taken"
