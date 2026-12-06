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
_BANDED_INSTRUMENT = """\
manufacturer: Acme
model: B1
name: Banded DMM
type: dmm
capabilities:
  - function: dc_voltage
    direction: input
    signals:
      voltage:
        bands:
          - when:
              frequency: {low: 50, high: 60, unit: Hz}
            range: {low: 0, high: 10, unit: V}
    conditions:
      frequency: {range: {low: 0, high: 1000, unit: Hz}}
  - function: ac_voltage
    direction: input
    signals:
      voltage:
        bands:
          - when:
              frequency: {low: 50, high: 60, unit: Hz}
            range: {low: 0, high: 10, unit: V}
    conditions:
      frequency: {range: {low: 0, high: 1000, unit: Hz}}
"""
# One characteristic falls in a gap of the bands (75 Hz), one gives `freq` where the bands use
# `frequency`.
_BANDED_PART = """\
name: Banded Board
pins:
  VOUT: {designator: J1.1, net: VOUT_3V3}
  VAC: {designator: J1.2, net: VAC}
characteristics:
  vout:
    function: dc_voltage
    direction: output
    unit: V
    pin: VOUT
    signals:
      voltage: {value: 3.3, unit: V}
    conditions:
      frequency: {range: {low: 75, high: 75, unit: Hz}}
  vac:
    function: ac_voltage
    direction: output
    unit: V
    pin: VAC
    signals:
      voltage: {value: 3.3, unit: V}
    conditions:
      freq: {range: {low: 55, high: 55, unit: Hz}}
"""
_BANDED_STATION = "instruments:\n  dmm:\n    definition: banded_dmm\n    mock: true\n"
_GAP = (
    "dmm dc_voltage_input voltage: unspecified at voltage=3.3, frequency=75; "
    "no band covers this point"
)
_UNCHECKED = (
    "dmm ac_voltage_input voltage: can't check: the instrument's bands use `frequency`; "
    "the part gives `freq`, `voltage`"
)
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


@pytest.fixture
def banded_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "parts").mkdir()
    (tmp_path / "parts" / "banded.yaml").write_text(_BANDED_PART)
    (tmp_path / "instruments").mkdir()
    (tmp_path / "instruments" / "banded_dmm.yaml").write_text(_BANDED_INSTRUMENT)
    (tmp_path / "stations").mkdir()
    (tmp_path / "stations" / "banded.yaml").write_text(_BANDED_STATION)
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
    matched_by = report.matches[0].matched_by
    assert matched_by is not None
    assert matched_by.role == "dmm"
    assert "instrument" not in matched_by.model_dump()


def test_one_station_lists_its_gaps_and_unchecked_points(banded_client: TestClient) -> None:
    response = banded_client.get(
        "/api/match", params={"part_definition": "banded", "station_definition": "banded"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["problems"] == [_GAP]
    assert body["unchecked"] == [_UNCHECKED]


def test_all_stations_rows_carry_problems_and_unchecked(banded_client: TestClient) -> None:
    response = banded_client.get("/api/match", params={"part_definition": "banded"})

    assert response.status_code == 200
    stations = response.json()["stations"]
    (row,) = [r for bucket in stations.values() for r in bucket if r["id"] == "banded"]
    assert row["problems"] == [_GAP]
    assert row["unchecked"] == [_UNCHECKED]
