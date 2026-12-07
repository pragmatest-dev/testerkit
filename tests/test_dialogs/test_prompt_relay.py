"""An MCP agent relays a run's operator prompts (Y218 (82)-(86)): each launcher hosts the
queue of its own runs; ``testerkit_dialogs`` and the HTTP routes share their functions; an
agent's own answer is marked and allowed only when the run allows it."""

from __future__ import annotations

import asyncio
import socket
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import register_problem_handlers
from testerkit.api.dialogs import manager as manager_module
from testerkit.api.dialogs.manager import DialogManager, _dispatch_prompt, get_dialog_manager
from testerkit.api.dialogs.models import ConfirmDialog, DialogResponse
from testerkit.api.dialogs.routes import dialog_router
from testerkit.api.models import DialogCreate, LaunchRequest
from testerkit.api.runner import RunInfo, TestRunner, get_runner
from testerkit.config_errors import ConfigError
from testerkit.mcp import dialog_host
from testerkit.mcp.tools import dialogs_tool
from testerkit.models.test_config import PromptConfig
from testerkit.prompts.core import PromptUnavailableError, _answered_by_var, answered_by


def _app() -> TestClient:
    app = FastAPI()
    app.include_router(dialog_router(), prefix="/api")
    register_problem_handlers(app)
    return TestClient(app)


def _launch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[str, str]:
    """A run this launcher started: (run id, launch session)."""
    run_id, session = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setitem(
        get_runner().runs,
        run_id,
        RunInfo(
            run_id=run_id,
            request=LaunchRequest(),
            project_root=tmp_path,
            data_dir=tmp_path,
            launch_session=session,
        ),
    )
    return run_id, session


def _post(client: TestClient, session: str | None, **fields: Any) -> Any:
    body: dict[str, Any] = {"title": "t", "message": "Ready?", "launch_session": session, **fields}
    return client.post("/api/dialogs", json=body)


@pytest.fixture(autouse=True)
def _clean_queue() -> Any:
    manager = get_dialog_manager()
    before = set(manager._pending)
    yield
    for dialog_id in set(manager._pending) - before:
        manager._pending.pop(dialog_id)


# -- (84) a queue accepts only its own launches, matched by launch session ----------------


class TestQueueAcceptsOnlyItsOwnLaunches:
    def test_a_dialog_of_a_launched_run_is_accepted(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, session = _launch(monkeypatch, tmp_path)
        assert _post(_app(), session).status_code == 200

    def test_every_site_of_a_launch_shares_its_session(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, session = _launch(monkeypatch, tmp_path)
        client = _app()
        for site in ("left", "right"):
            assert _post(client, session, title=f"Site {site}", run_id=str(uuid.uuid4())).is_success

    def test_an_unknown_session_is_refused_with_a_problem(self) -> None:
        response = _post(_app(), str(uuid.uuid4()))
        assert response.status_code == 404
        assert "did not launch the run asking" in response.json()["detail"]

    def test_a_dialog_with_no_session_is_refused(self) -> None:
        assert _post(_app(), None).status_code == 404

    def test_the_run_id_does_not_match_only_the_session_does(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        run_id, _ = _launch(monkeypatch, tmp_path)
        # A launched run's id with a session this launcher never gave out.
        assert _post(_app(), str(uuid.uuid4()), run_id=run_id).status_code == 404

    def test_the_runner_names_the_sessions_it_launched(self, tmp_path: Path) -> None:
        runner = TestRunner()
        assert not runner.owns_launch_session("x")
        assert not runner.owns_launch_session(None)

    def test_the_run_sends_the_launch_session_it_was_given(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sent: list[dict[str, Any]] = []

        class Client:
            def __init__(self, **_: Any) -> None: ...
            async def __aenter__(self) -> Client:
                return self

            async def __aexit__(self, *_: object) -> None: ...

            async def post(self, url: str, json: dict[str, Any]) -> Any:
                sent.append(json)
                return SimpleNamespace(
                    status_code=200, json=lambda: {"dialog_id": str(uuid.uuid4())}
                )

            async def get(self, url: str, params: Any = None) -> Any:
                return SimpleNamespace(status_code=200, json=lambda: {"confirmed": True})

        monkeypatch.setattr(httpx, "AsyncClient", Client)
        monkeypatch.setenv("_TESTERKIT_SESSION_ID", "launch-1")
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        asyncio.run(
            DialogManager(server_url="http://q.invalid").show(ConfirmDialog(title="t", message="m"))
        )
        assert sent[0]["launch_session"] == "launch-1"


# -- (82) repairs: the run sees a failure, never a wrong answer --------------------------


class _Reply:
    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self) -> dict[str, Any]:
        return self._body


def _client_replying(post: Any, get: Any) -> type:
    class Client:
        def __init__(self, **_: Any) -> None: ...
        async def __aenter__(self) -> Client:
            return self

        async def __aexit__(self, *_: object) -> None: ...

        async def post(self, url: str, json: dict[str, Any]) -> Any:
            return post()

        async def get(self, url: str, params: Any = None) -> Any:
            return get()

    return Client


class TestRunSeesFailuresNotAnswers:
    def _show(self, monkeypatch: pytest.MonkeyPatch, client: type) -> DialogResponse:
        monkeypatch.setattr(httpx, "AsyncClient", client)
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        manager = DialogManager(server_url="http://queue.invalid:1")
        return asyncio.run(manager.show(ConfirmDialog(title="t", message="Ready?")))

    def test_an_unreachable_queue_is_the_prompt_unavailable_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse() -> Any:
            raise httpx.ConnectError("no route")

        with pytest.raises(PromptUnavailableError, match="queue.invalid:1.*did not answer"):
            self._show(monkeypatch, _client_replying(refuse, refuse))

    def test_a_queue_that_goes_away_mid_wait_is_the_same_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def drop() -> Any:
            raise httpx.RemoteProtocolError("closed")

        with pytest.raises(PromptUnavailableError, match="did not answer"):
            self._show(
                monkeypatch,
                _client_replying(lambda: _Reply(200, {"dialog_id": str(uuid.uuid4())}), drop),
            )

    def test_a_refused_dialog_never_reads_as_an_answer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        refused = lambda: _Reply(404, {"detail": "This prompt queue did not launch the run"})  # noqa: E731
        with pytest.raises(PromptUnavailableError, match="HTTP 404.*did not launch the run"):
            self._show(monkeypatch, _client_replying(refused, refused))

    def test_a_missing_wait_target_is_an_error_not_a_false_confirm(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        with pytest.raises(PromptUnavailableError, match="HTTP 404"):
            self._show(
                monkeypatch,
                _client_replying(
                    lambda: _Reply(200, {"dialog_id": str(uuid.uuid4())}),
                    lambda: _Reply(404, {"detail": "Dialog not found"}),
                ),
            )


def _launch_capture(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: LaunchRequest
) -> tuple[list[str], dict[str, Any]]:
    """Launch with a fake subprocess; return its command and keyword arguments."""
    captured: dict[str, Any] = {}
    cmd: list[str] = []

    class Process:
        stdout = None
        returncode = 0

        async def wait(self) -> int:
            return 0

    async def fake_exec(*args: str, **kwargs: Any) -> Process:
        cmd.extend(args)
        captured.update(kwargs)
        return Process()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)

    async def launch() -> None:
        runner = TestRunner(data_dir=tmp_path)
        launched = await runner.start(request, tmp_path)
        async for _ in runner.stream(launched.run_id):
            pass

    asyncio.run(launch())
    return cmd, captured


class TestRunnerLaunch:
    def test_there_is_no_localhost_8000_default(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.delenv("TESTERKIT_API_URL", raising=False)
        _, kwargs = _launch_capture(monkeypatch, tmp_path, LaunchRequest())
        assert "TESTERKIT_API_URL" not in kwargs["env"]

    def test_the_launchers_own_queue_address_is_passed(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("TESTERKIT_API_URL", "http://127.0.0.1:5555")
        _, kwargs = _launch_capture(monkeypatch, tmp_path, LaunchRequest())
        assert kwargs["env"]["TESTERKIT_API_URL"] == "http://127.0.0.1:5555"

    def test_the_run_never_reads_the_launchers_stdin(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, kwargs = _launch_capture(monkeypatch, tmp_path, LaunchRequest())
        assert kwargs["stdin"] == asyncio.subprocess.DEVNULL

    def test_the_launch_session_is_the_one_the_queue_matches(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, kwargs = _launch_capture(monkeypatch, tmp_path, LaunchRequest())
        assert kwargs["env"]["_TESTERKIT_SESSION_ID"] == kwargs["env"]["_TESTERKIT_RUN_ID"]


# -- (82) dialogs carry the step name and the input type ----------------------------------


class _Stub:
    """A manager stand-in recording how the bridge asked, answering with *response*."""

    def __init__(self, response: DialogResponse) -> None:
        self.response, self.calls = response, []

    async def _answer(self, kind: str, **kw: Any) -> DialogResponse:
        self.calls.append((kind, kw))
        return self.response

    async def confirm(self, *a: Any, **kw: Any) -> DialogResponse:
        return await self._answer("confirm", **kw)

    async def choose(self, *a: Any, **kw: Any) -> DialogResponse:
        return await self._answer("choose", **kw)

    async def input(self, *a: Any, **kw: Any) -> DialogResponse:
        return await self._answer("input", **kw)


def _bridge(
    monkeypatch: pytest.MonkeyPatch, response: DialogResponse, **kw: Any
) -> tuple[_Stub, Any]:
    stub = _Stub(response)
    monkeypatch.setattr(manager_module, "get_dialog_manager", lambda *a, **k: stub)
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
    return stub, kw


class TestBridge:
    def test_a_number_prompt_carries_its_input_type(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stub, _ = _bridge(monkeypatch, DialogResponse(dialog_id=uuid.uuid4(), value="4.5"))
        config = PromptConfig(message="Read lux", prompt_type="number")
        assert _dispatch_prompt(config, None) == 4.5
        assert stub.calls[0][1]["input_type"] == "number"

    def test_a_text_prompt_is_a_text_input(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stub, _ = _bridge(monkeypatch, DialogResponse(dialog_id=uuid.uuid4(), value="x"))
        _dispatch_prompt(PromptConfig(message="Name?", prompt_type="text"), None)
        assert stub.calls[0][1]["input_type"] == "text"

    def test_the_dialog_carries_the_step_name(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stub, _ = _bridge(monkeypatch, DialogResponse(dialog_id=uuid.uuid4(), confirmed=True))
        monkeypatch.setattr(
            manager_module, "get_current_step", lambda: SimpleNamespace(name="test_probe")
        )
        _dispatch_prompt(PromptConfig(message="Connect the probe"), None)
        assert stub.calls[0][1]["step_name"] == "test_probe"

    def test_the_dialog_carries_whether_the_run_allows_agent_answers(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        stub, _ = _bridge(monkeypatch, DialogResponse(dialog_id=uuid.uuid4(), confirmed=True))
        _dispatch_prompt(PromptConfig(message="m"), None, lambda: True)
        _dispatch_prompt(PromptConfig(message="m"), None, lambda: False)
        _dispatch_prompt(PromptConfig(message="m"), None)
        assert [c[1]["agent_answers_allowed"] for c in stub.calls] == [True, False, False]

    def test_the_dialog_create_model_takes_the_new_fields(self) -> None:
        body = DialogCreate(
            title="t",
            message="m",
            type="input",
            input_type="number",
            launch_session="s",
            agent_answers_allowed=True,
        )
        assert (body.input_type, body.launch_session, body.agent_answers_allowed) == (
            "number",
            "s",
            True,
        )


# -- (83) an agent's own answer is marked; a relayed answer is the operator's -------------


def _ask_through_the_bridge() -> str:
    """Ask one prompt through the bridge; who the run recorded as answering."""
    from testerkit.prompts import ask, set_prompt_handler

    set_prompt_handler(lambda cfg: _dispatch_prompt(cfg, None))
    try:
        ask(PromptConfig(message="Ready?"))
        return answered_by()
    finally:
        set_prompt_handler(None)
        _answered_by_var.set("operator")


class TestWhoAnswered:
    def test_an_agents_own_answer_is_recorded_as_the_agent(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _bridge(
            monkeypatch,
            DialogResponse(dialog_id=uuid.uuid4(), confirmed=True, answered_by="agent"),
        )
        assert _ask_through_the_bridge() == "agent"

    def test_a_relayed_answer_is_recorded_as_the_operators(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _bridge(monkeypatch, DialogResponse(dialog_id=uuid.uuid4(), confirmed=True))
        assert _ask_through_the_bridge() == "operator"

    def test_the_response_type_of_an_agents_own_answer(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        events: list[dict[str, Any]] = []
        monkeypatch.setattr(
            manager_module, "emit_dialog_responded", lambda scope, **kw: events.append(kw)
        )
        monkeypatch.setattr(manager_module, "emit_dialog_opened", lambda *a, **kw: None)
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        manager = DialogManager()

        async def run(answered: str) -> None:
            dialog = ConfirmDialog(title="t", message="m")
            task = asyncio.create_task(manager.show(dialog))
            await asyncio.sleep(0)
            manager.respond(
                dialog.id,
                DialogResponse(dialog_id=dialog.id, confirmed=True, answered_by=answered),  # type: ignore[arg-type]
            )
            await task

        asyncio.run(run("agent"))
        asyncio.run(run("operator"))
        assert [e["response_type"] for e in events] == ["agent_answered", "answered"]

    def test_the_answer_comes_back_to_the_run_with_who_gave_it(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)
        monkeypatch.setattr(
            httpx,
            "AsyncClient",
            _client_replying(
                lambda: _Reply(200, {"dialog_id": str(uuid.uuid4())}),
                lambda: _Reply(200, {"confirmed": True, "answered_by": "agent"}),
            ),
        )
        manager = DialogManager(server_url="http://q.invalid")
        response = asyncio.run(manager.show(ConfirmDialog(title="t", message="m")))
        assert response.answered_by == "agent"


# -- (86) an agent's own answer needs a run that allows it --------------------------------


def _pending(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **fields: Any) -> tuple[Any, Any]:
    _, session = _launch(monkeypatch, tmp_path)
    client = _app()
    created = _post(client, session, **fields).json()
    return client, created["dialog_id"]


class TestAgentAnswerEnforcement:
    def test_an_agent_answer_is_refused_and_the_question_stays_pending(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        client, dialog_id = _pending(monkeypatch, tmp_path)
        response = client.post(
            f"/api/dialogs/{dialog_id}/respond", json={"confirmed": True, "answered_by": "agent"}
        )
        assert response.status_code == 403
        assert "does not let an agent answer" in response.json()["detail"]
        assert client.get(f"/api/dialogs/{dialog_id}").status_code == 200  # still pending
        assert get_dialog_manager().get_response(uuid.UUID(dialog_id)) is None

    def test_an_agent_answer_is_taken_when_the_run_allows_it(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        client, dialog_id = _pending(monkeypatch, tmp_path, agent_answers_allowed=True)
        response = client.post(
            f"/api/dialogs/{dialog_id}/respond", json={"confirmed": True, "answered_by": "agent"}
        )
        assert response.status_code == 200
        recorded = get_dialog_manager().get_response(uuid.UUID(dialog_id))
        assert recorded is not None and recorded.answered_by == "agent"

    def test_a_relayed_answer_is_taken_whatever_the_run_allows(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        client, dialog_id = _pending(monkeypatch, tmp_path)
        assert client.post(f"/api/dialogs/{dialog_id}/respond", json={"confirmed": True}).is_success
        recorded = get_dialog_manager().get_response(uuid.UUID(dialog_id))
        assert recorded is not None and recorded.answered_by == "operator"

    def test_the_default_for_who_answered_is_the_operator(self) -> None:
        from testerkit.api.models import DialogRespondRequest

        assert DialogRespondRequest().answered_by == "operator"

    @pytest.mark.parametrize(
        ("phase", "mocks", "allowed"),
        [("development", False, True), ("production", True, True), ("production", False, False)],
    )
    def test_the_run_allows_it_in_development_or_with_mocks(
        self, monkeypatch: pytest.MonkeyPatch, phase: str, mocks: bool, allowed: bool
    ) -> None:
        from testerkit.pytest_plugin import hooks

        monkeypatch.setattr(hooks, "current_test_phase", lambda config: phase)
        monkeypatch.setattr(hooks, "mocks_active", lambda config: mocks)
        assert hooks._agent_answers_allowed(object()) is allowed  # type: ignore[arg-type]

    def test_a_phase_that_cannot_be_resolved_allows_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from testerkit.pytest_plugin import hooks

        def broken(config: Any) -> str:
            raise ConfigError(problem="bad profile")

        monkeypatch.setattr(hooks, "current_test_phase", broken)
        assert hooks._agent_answers_allowed(object()) is False  # type: ignore[arg-type]


# -- (82)(3) one tool, the same functions and models as the routes ------------------------


class TestDialogsTool:
    def test_list_get_and_respond_match_the_http_routes(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        run_id, session = _launch(monkeypatch, tmp_path)
        client = _app()
        created = _post(client, session, run_id=run_id, step_name="test_a").json()
        dialog_id = created["dialog_id"]

        assert (
            dialogs_tool("list", run_id=run_id)
            == client.get("/api/dialogs", params={"run_id": run_id}).json()
        )
        assert dialogs_tool("get", dialog_id) == client.get(f"/api/dialogs/{dialog_id}").json()
        assert dialogs_tool("get", dialog_id)["step_name"] == "test_a"
        assert dialogs_tool("respond", dialog_id, answer={"confirmed": True}) == {"status": "ok"}
        assert dialogs_tool("get", dialog_id)["status"] == 404

    def test_respond_carries_who_answered(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, session = _launch(monkeypatch, tmp_path)
        created = _post(_app(), session, agent_answers_allowed=True).json()
        dialog_id = created["dialog_id"]
        assert (
            dialogs_tool("respond", dialog_id, answer={"confirmed": True, "answered_by": "agent"})[
                "status"
            ]
            == "ok"
        )
        recorded = get_dialog_manager().get_response(uuid.UUID(dialog_id))
        assert recorded is not None and recorded.answered_by == "agent"

    def test_an_agent_answer_is_refused_with_a_problem(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _, session = _launch(monkeypatch, tmp_path)
        dialog_id = _post(_app(), session).json()["dialog_id"]
        refused = dialogs_tool(
            "respond", dialog_id, answer={"confirmed": True, "answered_by": "agent"}
        )
        assert refused["status"] == 403
        assert dialogs_tool("get", dialog_id)["id"] == dialog_id  # still pending

    def test_a_bad_action_and_a_missing_dialog_are_problems(self) -> None:
        assert dialogs_tool("wait")["status"] == 400
        assert dialogs_tool("get")["status"] == 400
        assert dialogs_tool("get", str(uuid.uuid4()))["status"] == 404
        assert dialogs_tool("get", "not-a-uuid")["status"] == 400

    def test_an_unknown_answer_field_is_not_valid(self) -> None:
        assert dialogs_tool("respond", str(uuid.uuid4()), answer={"bogus": 1})["status"] == 422

    def test_the_tool_is_registered_without_a_long_poll(self) -> None:
        from fastmcp import Client

        from testerkit.mcp.server import create_mcp_server

        async def names() -> dict[str, Any]:
            async with Client(create_mcp_server()) as client:
                return {t.name: t for t in await client.list_tools()}

        tools = asyncio.run(names())
        assert "testerkit_dialogs" in tools
        properties = tools["testerkit_dialogs"].inputSchema["properties"]
        assert set(properties["action"]["enum"]) == {"list", "get", "respond"}
        assert properties["answered_by"]["enum"] == ["operator", "agent"]
        assert "timeout" not in properties
        assert "inputs" in tools["testerkit_run"].inputSchema["properties"]


# -- (82)(1) an MCP server hosts the queue of its own runs --------------------------------


class TestMcpHostsItsQueue:
    def test_the_queue_serves_the_dialog_routes_on_loopback(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.setenv("TESTERKIT_API_URL", "http://stale.invalid:8000")
        url = dialog_host.ensure_dialog_host()
        assert url.startswith("http://127.0.0.1:")
        assert dialog_host.ensure_dialog_host() == url  # one queue per process
        import os

        assert os.environ["TESTERKIT_API_URL"] == url  # replaces the stale shell value
        assert isinstance(httpx.get(f"{url}/api/dialogs").json()["dialogs"], list)
        # A run this server did not launch is refused over the wire.
        refused = httpx.post(
            f"{url}/api/dialogs",
            json={"title": "t", "message": "m", "launch_session": str(uuid.uuid4())},
        )
        assert refused.status_code == 404
        assert refused.headers["content-type"].startswith("application/problem+json")
        _, session = _launch(monkeypatch, tmp_path)
        accepted = httpx.post(
            f"{url}/api/dialogs",
            json={"title": "t", "message": "m", "launch_session": session},
        )
        assert accepted.status_code == 200
        dialog_id = accepted.json()["dialog_id"]
        assert dialogs_tool("get", dialog_id)["id"] == dialog_id  # the tool sees the same queue
        get_dialog_manager()._pending.pop(uuid.UUID(dialog_id))

    def test_the_queue_is_not_a_public_listener(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("TESTERKIT_API_URL", "restored-after-the-test")
        url = dialog_host.ensure_dialog_host()
        port = int(url.rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            pass

    def test_the_first_run_starts_the_queue(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from testerkit.mcp import tools

        started: list[int] = []
        monkeypatch.setattr(tools, "ensure_dialog_host", lambda: started.append(1) or "u")

        async def fake_start(self: Any, request: Any, root: Any) -> Any:
            return SimpleNamespace(model_dump=lambda mode: {"run_id": "r", "status": "running"})

        monkeypatch.setattr(TestRunner, "start", fake_start)
        asyncio.run(tools.run_tool(str(tmp_path), {}))
        assert started == [1]


# -- (85) required run inputs on the launch request ---------------------------------------


def _project(tmp_path: Path) -> Path:
    (tmp_path / "testerkit.yaml").write_text(
        "name: demo\nrequired_inputs:\n  board_serial:\n    message: Board serial?\n"
        "    prompt_type: text\n  uut_lot_number:\n    message: Lot?\n    prompt_type: text\n"
    )
    return tmp_path


class TestLaunchInputs:
    def test_each_input_becomes_its_flag_and_is_not_asked(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        cmd, _ = _launch_capture(
            monkeypatch,
            _project(tmp_path),
            LaunchRequest(inputs={"board_serial": "B-7", "uut_lot_number": "L1"}),
        )
        assert "--board-serial=B-7" in cmd
        assert "--uut-lot-number=L1" in cmd

    def test_a_name_the_project_does_not_declare_is_refused_before_launch(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        with pytest.raises(ConfigError) as excinfo:
            _launch_capture(monkeypatch, _project(tmp_path), LaunchRequest(inputs={"nope": "x"}))
        assert "inputs.nope" in str(excinfo.value)
        assert "board_serial" in str(excinfo.value)

    def test_no_inputs_adds_no_flags(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        cmd, _ = _launch_capture(monkeypatch, _project(tmp_path), LaunchRequest())
        assert not any(arg.startswith("--board-serial") for arg in cmd)

    def test_the_http_route_takes_inputs_and_an_unknown_one_is_a_problem(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from testerkit.api.app import create_api_router

        monkeypatch.chdir(_project(tmp_path))
        app = FastAPI()
        app.include_router(create_api_router())
        register_problem_handlers(app)

        async def fake_start(self: Any, request: LaunchRequest, root: Path) -> Any:
            assert request.inputs == {"board_serial": "B-7"}
            return {"run_id": "r", "status": "running"}

        monkeypatch.setattr(TestRunner, "start", fake_start)
        response = TestClient(app).post("/api/runs", json={"inputs": {"board_serial": "B-7"}})
        assert response.status_code == 200

    def test_the_mcp_run_tool_passes_inputs_to_the_launch(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        from testerkit.mcp import tools

        seen: list[LaunchRequest] = []
        monkeypatch.setattr(tools, "ensure_dialog_host", lambda: "u")

        async def fake_start(self: Any, request: LaunchRequest, root: Path) -> Any:
            seen.append(request)
            return SimpleNamespace(model_dump=lambda mode: {"run_id": "r", "status": "running"})

        monkeypatch.setattr(TestRunner, "start", fake_start)
        asyncio.run(tools.run_tool(str(tmp_path), {"inputs": {"board_serial": "B-7"}}))
        assert seen[0].inputs == {"board_serial": "B-7"}


# -- (82)(1)(2) testerkit serve hosts its own runs' queue at its own address --------------


@pytest.mark.parametrize(
    ("host", "port", "url"),
    [
        ("127.0.0.1", 8000, "http://127.0.0.1:8000"),
        ("0.0.0.0", 9001, "http://127.0.0.1:9001"),
        ("::", 9001, "http://127.0.0.1:9001"),
        ("::1", 8000, "http://[::1]:8000"),
        ("bench-pc", 8123, "http://bench-pc:8123"),
    ],
)
def test_serve_tells_its_runs_where_it_listens(host: str, port: int, url: str) -> None:
    from testerkit.cli.serve_cmd import _queue_url

    assert _queue_url(host, port) == url
