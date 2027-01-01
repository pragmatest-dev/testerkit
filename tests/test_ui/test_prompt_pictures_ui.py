"""A prompt's picture on the operator screens, and how its saved file is served."""

from __future__ import annotations

import asyncio
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from testerkit.analysis.runs_query import RunsQuery
from testerkit.api.app import create_api_router
from testerkit.data.files import FileStore
from testerkit.prompts.relay import OpenPrompt
from testerkit.ui.pages.files.list import serve_content_file
from testerkit.ui.pages.launch import serve_input_picture
from testerkit.ui.shared import dialogs
from testerkit.ui.shared.services import get_run_detail
from tests.test_measurements_query.test_development_rule import _ingest_failing

_MAIN = Path(__file__).parent / "prompt_pictures_main.py"


@pytest.fixture
def saved() -> Iterator[str]:
    """A picture in the project's store: its name."""
    uri = FileStore()._keep_content(b"\x89PNG\r\n\x1a\n" + uuid.uuid4().bytes, ".png")
    yield uri.rsplit("/", 1)[1]
    FileStore().delete(uri)


@pytest.fixture
def unknown() -> Iterator[str]:
    """A file in the content folder of a kind this version does not know."""
    store = FileStore()
    key = f"_content/{uuid.uuid4().hex}.html"
    store._backend.write_bytes(key, b"<html><script></script></html>")
    yield key.split("/")[1]
    store._backend.delete(key)


def _api() -> TestClient:
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_a_saved_picture_is_served_as_its_type_and_not_sniffed(saved: str) -> None:
    page = serve_content_file(saved)
    api = _api().get("/api/files/content", params={"uri": f"file://_content/{saved}"})
    for headers in (page.headers, api.headers):
        assert headers["content-type"] == "image/png"
        assert headers["x-content-type-options"] == "nosniff"
        assert "content-disposition" not in headers


def test_another_kind_of_file_there_is_only_downloaded(unknown: str) -> None:
    page = serve_content_file(unknown)
    api = _api().get("/api/files/content", params={"uri": f"file://_content/{unknown}"})
    for headers in (page.headers, api.headers):
        assert headers["content-type"] == "application/octet-stream"
        assert headers["content-disposition"] == "attachment"


async def test_the_file_page_of_a_saved_picture_names_no_session(saved: str) -> None:
    async with user_simulation(main_file=_MAIN) as user:
        await user.open(f"/files/_content/{saved}")
        await user.should_see("image/png", retries=50)
        await user.should_not_see("session not found")


async def test_the_operator_dialog_shows_the_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    question = OpenPrompt(
        id=uuid.uuid4(),
        type="confirm",
        title="Confirm",
        message="Connect J3",
        session_id="s",
        image="file://_content/abc.png",
    )
    monkeypatch.setattr(dialogs, "get_open_prompts", lambda **_: [question])
    async with user_simulation(root=dialogs.create_prompt_container) as user:
        await user.open("/")
        await user.should_see(kind=ui.image, retries=50)
        (image,) = user.find(kind=ui.image).elements
        assert image.source == "/files-static/_content/abc.png"
        await user.should_not_see("The picture can't be shown.")
        user.find(kind=ui.image).trigger("error")  # the browser could not load it
        await user.should_see("The picture can't be shown.")


def test_a_required_inputs_picture_has_an_address_of_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    picture = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\1IDATx\0\0\0\0\0\0\0\0IEND\xaeB`\x82"
    (tmp_path / "a.png").write_bytes(picture)
    (tmp_path / "testerkit.yaml").write_text(
        'name: demo\nrequired_inputs:\n  lot: {message: "Lot?", image: a.png}\n'
        '  cut: {message: "Cut?", image: cut.png}\n  plain: {message: "Plain?"}\n'
    )
    (tmp_path / "cut.png").write_bytes(picture[:-4])

    served = serve_input_picture("lot")
    assert served.body == picture
    assert served.headers["content-type"] == "image/png"
    assert served.headers["x-content-type-options"] == "nosniff"
    for name in ("cut", "plain", "none", "a.png", "../a.png"):
        with pytest.raises(HTTPException) as refused:
            serve_input_picture(name)
        assert refused.value.status_code == 404


async def test_the_launch_page_links_to_the_picture_and_does_not_hold_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.png").write_bytes(b"\x89PNG\r\n\x1a\n\0\0\0\0IEND\xaeB`\x82")
    (tmp_path / "testerkit.yaml").write_text(
        'name: demo\nrequired_inputs:\n  lot: {message: "Lot?", image: a.png}\n'
    )
    async with user_simulation(main_file=_MAIN) as user:
        await user.open("/launch")
        await user.should_see(kind=ui.image, retries=50)
        sources = [image.source for image in user.find(kind=ui.image).elements]
        assert "/launch-pictures/lot" in sources
        assert not [s for s in sources if str(s).startswith("data:")]


async def test_the_files_tab_of_a_live_run_shows_the_picture_of_a_new_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    part = _ingest_failing(f"TEST-LIVE-PICTURES-{uuid.uuid4().hex[:8]}", ["production"])
    async with user_simulation(main_file=_MAIN) as user:
        page = sys.modules["testerkit.ui.pages.results.detail"]
        with RunsQuery() as query:
            (row,) = query.list_recent(uut_part_number=part)
        assert row.run_id
        saved = get_run_detail(row.run_id)[0]
        assert saved is not None
        live = saved.model_copy(update={"ended_at": None})
        waiting: dict[str | None, OpenPrompt] = {}
        loads: list[int] = []

        async def render(*_: object) -> bool:
            loads.append(len(waiting))
            return False

        monkeypatch.setattr(page, "get_launch_runs", lambda _: [live])
        monkeypatch.setattr(page, "pending_by_run", lambda _: dict(waiting))
        monkeypatch.setattr(page, "render_prompt_pictures", render)
        monkeypatch.setattr(dialogs, "get_open_prompts", lambda **_: [])
        await user.open(f"/results/{row.run_id}?tab=Files")
        for _ in range(100):
            if loads:
                break
            await asyncio.sleep(0.05)
        waiting[None] = OpenPrompt(
            id=uuid.uuid4(), type="confirm", title="t", message="Next", session_id="s"
        )
        for _ in range(100):
            if 1 in loads:
                break
            await asyncio.sleep(0.05)
        assert loads[:1] == [0] and 1 in loads
