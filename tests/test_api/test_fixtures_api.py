"""``GET /fixtures`` and ``GET /fixtures/{name}`` answer from the same service as the CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router

_BENCH = """\
name: Bench
parts: [buck]
connections:
  vout:
    uut_pin: TP_VOUT
    instrument_role: dmm
"""


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "fixtures" / "bench.yaml").write_text(_BENCH)
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_a_list_row_is_the_single_fetch_body(client: TestClient) -> None:
    body = client.get("/api/fixtures").json()

    assert body["fixtures"] == [client.get("/api/fixtures/bench").json()]
    assert body["fixtures"][0]["files"]["chain"] == [{"id": "bench", "path": "fixtures/bench.yaml"}]
    assert body["fixtures"][0]["parts"] == ["buck"]
    assert body["problems"] == []


def test_get_returns_the_definition_with_its_id(client: TestClient) -> None:
    body = client.get("/api/fixtures/bench").json()

    assert body["id"] == "bench"
    assert body["parts"] == ["buck"]
    assert body["connections"]["vout"]["instrument_role"] == "dmm"
    assert "name" not in body["connections"]["vout"]


def test_unknown_fixture_is_404(client: TestClient) -> None:
    assert client.get("/api/fixtures/nope").status_code == 404
