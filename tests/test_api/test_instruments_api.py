"""``GET /instruments`` lists the project's instrument definitions and the files that failed."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router

_ACME = "manufacturer: Acme\nmodel: M1\nname: Acme M1\ntype: oscilloscope\n"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "acme_m1.yaml").write_text(_ACME)
    (tmp_path / "instruments" / "broken.yaml").write_text("manufacturer: Acme\n")
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_list_has_instruments_and_problems(client: TestClient) -> None:
    body = client.get("/api/instruments").json()

    by_id = {i["id"]: i for i in body["instruments"]}
    assert by_id["acme_m1"]["type"] == "oscilloscope"
    assert [p["id"] for p in body["problems"]] == ["broken"]


def test_get_one_definition(client: TestClient) -> None:
    body = client.get("/api/instruments/acme_m1").json()

    assert body["id"] == "acme_m1"
    assert body["model"] == "M1"


def test_a_list_row_is_the_single_fetch_body(client: TestClient) -> None:
    body = client.get("/api/instruments").json()

    assert body["instruments"] == [client.get("/api/instruments/acme_m1").json()]
    assert body["instruments"][0]["files"]["chain"] == [
        {"id": "acme_m1", "path": "instruments/acme_m1.yaml"}
    ]
