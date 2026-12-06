"""``/stations`` responses show a role's definition, resource_name, serial_number and base."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit import store
from testerkit.api.app import create_api_router

_BASE = """\
name: Base bench
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
    resource_name: "TCPIP::10.0.0.7::INSTR"
    serial_number: SN-0042
"""
_VARIANT = """\
name: Variant bench
base: base_bench
"""
_RETIRED_KEYS = {"catalog_ref", "resource", "channels", "supported_phases", "station_type"}


def _client(root: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.chdir(root)
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "stations").mkdir()
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "generic_dmm.yaml").write_text(
        "manufacturer: A\nmodel: B\ntype: dmm\n"
    )
    (tmp_path / "stations" / "base_bench.yaml").write_text(_BASE)
    (tmp_path / "stations" / "variant_bench.yaml").write_text(_VARIANT)
    return _client(tmp_path, monkeypatch)


def test_list_rows_are_the_single_fetch_bodies(client: TestClient) -> None:
    body = client.get("/api/stations").json()

    by_id = {s["id"]: s for s in body["stations"]}
    assert body["problems"] == []
    role = by_id["base_bench"]["instruments"]["dmm"]
    assert role["definition"] == "generic_dmm"
    assert role["resource_name"] == "TCPIP::10.0.0.7::INSTR"
    assert role["serial_number"] == "SN-0042"
    assert "base" not in by_id["variant_bench"]
    assert [f["id"] for f in by_id["variant_bench"]["files"]["chain"]] == [
        "variant_bench",
        "base_bench",
    ]
    assert by_id["variant_bench"] == client.get("/api/stations/variant_bench").json()
    assert not _RETIRED_KEYS & set(role)
    assert not _RETIRED_KEYS & set(by_id["base_bench"])


def test_get_shows_role_keys(client: TestClient) -> None:
    body = client.get("/api/stations/variant_bench").json()

    role = body["instruments"]["dmm"]
    assert role["definition"] == "generic_dmm"
    assert role["resource_name"] == "TCPIP::10.0.0.7::INSTR"
    assert role["serial_number"] == "SN-0042"
    assert not _RETIRED_KEYS & set(role)
    assert not _RETIRED_KEYS & set(body)


def test_a_station_body_has_no_base_and_names_its_files(client: TestClient, tmp_path: Path) -> None:
    body = client.get("/api/stations/variant_bench").json()

    assert "base" not in body
    assert body["files"] == {
        "relative_to": str(tmp_path.resolve()),
        "chain": [
            {"id": "variant_bench", "path": "stations/variant_bench.yaml"},
            {"id": "base_bench", "path": "stations/base_bench.yaml"},
        ],
    }
    solo = client.get("/api/stations/base_bench").json()
    assert solo["files"]["chain"] == [{"id": "base_bench", "path": "stations/base_bench.yaml"}]


def test_a_loaded_definition_whose_file_is_not_found_by_id_still_has_files(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The file lookup and the loaded definition diverge: `files` is still a validated value."""
    monkeypatch.setattr(store, "_definition_chain_files", lambda *_args: [])

    response = client.get("/api/stations/base_bench")

    assert response.status_code == 200
    assert response.json()["files"] == {"relative_to": tmp_path.resolve().as_posix(), "chain": []}
    assert store.merged_definition_files("station", "no-such-id").chain == []


def test_unknown_station_is_404(client: TestClient) -> None:
    assert client.get("/api/stations/nope").status_code == 404


def test_no_stations_lists_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    body = _client(tmp_path, monkeypatch).get("/api/stations").json()

    assert body == {"stations": [], "problems": []}
