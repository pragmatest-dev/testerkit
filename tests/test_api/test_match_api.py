"""``GET /api/match`` answers for one station and for all stations (L5-4)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.matching.service import check_station_compatibility
from testerkit.store import copy_instrument_template

_PART = """\
name: Board
pins:
  VOUT:
    designator: J1.1
    net: VOUT_3V3
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    signals:
      voltage:
        value: 3.3
        unit: V
"""
_STATION = "instruments:\n  dmm:\n    definition: generic_dmm\n    mock: true\n"
_EMPTY_STATION = "name: Empty\n"


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "board.yaml").write_text(_PART)
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "full.yaml").write_text(_STATION)
    (tmp_path / "stations" / "empty.yaml").write_text(_EMPTY_STATION)
    copy_instrument_template("generic_dmm", project_root=tmp_path)
    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app)


def test_all_stations_come_back_in_three_buckets(client: TestClient) -> None:
    response = client.get("/api/match", params={"part_definition": "board"})

    assert response.status_code == 200
    stations = response.json()["stations"]
    assert [row["id"] for row in stations["compatible"]] == ["full"]
    assert [row["id"] for row in stations["incompatible"]] == ["empty"]
    assert stations["partial"] == []
    assert stations["compatible"][0]["coverage"] == 100


def test_one_station_reports_compatibility_and_problems(client: TestClient) -> None:
    response = client.get(
        "/api/match", params={"part_definition": "board", "station_definition": "full"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["compatible"] is True
    assert body["problems"] == []


def test_station_compatibility_names_the_matching_role(client: TestClient) -> None:
    """Y60: references say role — the match report names the station role, not 'instrument'."""
    report = check_station_compatibility("board", "full")
    assert report is not None
    matched_by = report["matches"][0]["matched_by"]
    assert matched_by["role"] == "dmm"
    assert "instrument" not in matched_by
