"""The problem-object handlers on the NiceGUI app the server uses (Y218 (58)(3)).

API routes answer with problem objects, including 404 and 405 (which NiceGUI would
otherwise answer with its HTML page); UI pages keep NiceGUI's error pages.
"""

from __future__ import annotations

from pathlib import Path

import httpx
from nicegui import core
from nicegui.testing.user_simulation import user_simulation

_MAIN = Path(__file__).parent / "problem_handlers_main.py"
_PROBLEM = "application/problem+json"


def _client() -> httpx.AsyncClient:
    transport = httpx.ASGITransport(core.app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


async def test_an_unknown_api_route_is_a_problem_object() -> None:
    async with user_simulation(main_file=_MAIN), _client() as client:
        response = await client.get("/api/nothing-here")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith(_PROBLEM)
    assert response.json()["status"] == 404


async def test_a_wrong_method_on_an_api_route_is_a_problem_object() -> None:
    async with user_simulation(main_file=_MAIN), _client() as client:
        response = await client.post("/api/boom")
    assert response.status_code == 405
    assert response.headers["content-type"].startswith(_PROBLEM)


async def test_an_unhandled_error_on_an_api_route_is_a_problem_object() -> None:
    async with user_simulation(main_file=_MAIN), _client() as client:
        response = await client.get("/api/boom")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith(_PROBLEM)
    assert "secret detail" not in response.text


async def test_an_unknown_ui_page_keeps_nicegui_error_page() -> None:
    async with user_simulation(main_file=_MAIN), _client() as client:
        response = await client.get("/no-such-page")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")


async def test_a_failing_ui_page_keeps_nicegui_error_page() -> None:
    async with user_simulation(main_file=_MAIN), _client() as client:
        response = await client.get("/boom-page")
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("text/html")
