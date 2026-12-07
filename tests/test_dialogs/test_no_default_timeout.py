"""A prompt waits for the operator as long as it takes; only ``timeout_seconds`` ends it (Y159)."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.dialogs.manager import DialogManager, get_dialog_manager
from testerkit.api.dialogs.models import (
    ChoiceDialog,
    ConfirmDialog,
    Dialog,
    DialogResponse,
    InputDialog,
)
from testerkit.api.models import LaunchRequest
from testerkit.api.runner import RunInfo, get_runner

_real_sleep = asyncio.sleep


class _FakeClock:
    """A stand-in for ``asyncio.sleep`` that counts simulated seconds and acts at a chosen time."""

    def __init__(self, act_at: float, act: Any) -> None:
        self.now = 0.0
        self.act_at = act_at
        self.act = act

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        if self.now >= self.act_at:
            self.act()
        await _real_sleep(0)


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def _pending_dialog() -> tuple[DialogManager, ConfirmDialog]:
    manager = get_dialog_manager()
    dialog = ConfirmDialog(title="Ready", message="Ready?")
    manager.register_dialog(dialog)
    return manager, dialog


def test_the_wait_endpoint_is_still_waiting_after_the_old_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager, dialog = _pending_dialog()
    clock = _FakeClock(
        600.0,
        lambda: manager.respond(dialog.id, DialogResponse(dialog_id=dialog.id, confirmed=True)),
    )
    monkeypatch.setattr("testerkit.api.dialogs.routes.asyncio", SimpleNamespace(sleep=clock.sleep))
    body = _client().get(f"/api/dialogs/{dialog.id}/wait").json()
    assert clock.now >= 600.0
    assert body["confirmed"] is True
    assert body["timed_out"] is False


def test_the_wait_endpoint_times_out_when_the_caller_names_a_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manager, dialog = _pending_dialog()
    clock = _FakeClock(10_000.0, lambda: None)
    monkeypatch.setattr("testerkit.api.dialogs.routes.asyncio", SimpleNamespace(sleep=clock.sleep))
    body = _client().get(f"/api/dialogs/{dialog.id}/wait", params={"timeout": 30}).json()
    assert body["timed_out"] is True
    assert 30.0 <= clock.now < 31.0
    manager.respond(dialog.id, DialogResponse(dialog_id=dialog.id, cancelled=True))


class _RecordingClient:
    """An ``httpx.AsyncClient`` stand-in that records how it was called and answers at once."""

    calls: list[dict[str, Any]] = []

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    async def __aenter__(self) -> _RecordingClient:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def post(self, url: str, json: dict[str, Any]) -> Any:
        return SimpleNamespace(status_code=200, json=lambda: {"dialog_id": str(uuid.uuid4())})

    async def get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        type(self).calls.append({"client": self.kwargs, "params": params})
        return SimpleNamespace(status_code=200, json=lambda: {"confirmed": True})


@pytest.mark.asyncio()
@pytest.mark.parametrize(
    ("timeout_seconds", "client_timeout", "params"),
    [(None, None, None), (30.0, 40.0, {"timeout": 30.0})],
)
async def test_the_http_path_sets_a_timeout_only_when_the_prompt_does(
    monkeypatch: pytest.MonkeyPatch,
    timeout_seconds: float | None,
    client_timeout: float | None,
    params: dict[str, Any] | None,
) -> None:
    _RecordingClient.calls = []
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)  # the suite answers confirms
    monkeypatch.setattr(httpx, "AsyncClient", _RecordingClient)
    manager = DialogManager(server_url="http://operator-ui.invalid")
    dialog = ConfirmDialog(title="Ready", message="Ready?", timeout_seconds=timeout_seconds)
    response = await manager.show(dialog)
    assert response.confirmed
    (call,) = _RecordingClient.calls
    assert call["client"]["timeout"] == client_timeout
    assert call["params"] == params


class _ForwardingClient(_RecordingClient):
    """Sends the create post to the real API app; answers the wait at once."""

    responses: list[Any] = []

    async def post(self, url: str, json: dict[str, Any]) -> Any:
        response = _client().post("/api/dialogs", json=json)
        type(self).responses.append(response)
        return SimpleNamespace(status_code=response.status_code, json=response.json)


@pytest.mark.asyncio()
@pytest.mark.parametrize(
    "dialog",
    [
        ConfirmDialog(title="Ready", message="Ready?"),
        ChoiceDialog(title="Pick", message="Which?", choices=["a", "b"]),
        InputDialog(title="Serial", message="Serial?", input_type="number"),
    ],
)
async def test_a_test_run_prompt_still_posts_successfully(
    monkeypatch: pytest.MonkeyPatch, dialog: Dialog
) -> None:
    """The create endpoint refuses unknown fields (Y218 (40)); the client sends only its own."""
    _RecordingClient.calls = []
    _ForwardingClient.responses = []
    monkeypatch.delenv("TESTERKIT_AUTO_CONFIRM", raising=False)  # the suite answers confirms
    monkeypatch.setattr(httpx, "AsyncClient", _ForwardingClient)
    session = str(uuid.uuid4())  # the launch session the queue's launcher gave this run
    monkeypatch.setenv("_TESTERKIT_SESSION_ID", session)
    monkeypatch.setitem(
        get_runner().runs,
        session,
        RunInfo(
            run_id=session,
            request=LaunchRequest(),
            project_root=Path("."),
            data_dir=Path("."),
            launch_session=session,
        ),
    )
    manager = DialogManager(server_url="http://operator-ui.invalid")
    response = await manager.show(dialog)
    assert response.confirmed
    (created,) = _ForwardingClient.responses
    assert created.status_code == 200
    assert created.json()["status"] == "pending"
