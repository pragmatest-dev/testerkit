"""HTTP routes follow the kind folders (N-5): ``/instruments/{id}`` and ``/assets``."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router

_DEFINITION = "manufacturer: Acme\nmodel: M1\nname: d1\ntype: dmm\n"
_ASSET = "instrument: d1\nserial_number: S1\n"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def client(tmp_path, monkeypatch):
    _write(tmp_path, "instruments/d1.yaml", _DEFINITION)
    _write(tmp_path, "assets/a1.yaml", _ASSET)
    monkeypatch.chdir(tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_definition_is_served_at_instruments_id(client):
    response = client.get("/api/instruments/d1")

    assert response.status_code == 200
    assert response.json()["model"] == "M1"


def test_instruments_types_is_not_taken_by_the_id_route(client):
    response = client.get("/api/instruments/types")

    assert response.status_code == 200
    assert "dmm" in response.json()["instrument_types"]


def test_assets_list_and_get(client):
    listing = client.get("/api/assets")
    one = client.get("/api/assets/a1")

    assert listing.status_code == 200
    assert [a["id"] for a in listing.json()["assets"]] == ["a1"]
    assert one.status_code == 200
    assert one.json()["id"] == "a1"


@pytest.mark.parametrize("url", ["/api/instruments/catalog/d1", "/api/instruments/assets/a1"])
def test_old_routes_are_404(client, url):
    assert client.get(url).status_code == 404


def test_old_assets_list_route_is_404(client):
    response = client.get("/api/instruments/assets")

    assert response.status_code == 404
    assert response.json()["detail"] == "Instrument definition 'assets' not found"
