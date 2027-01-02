"""Every HTTP answer has a described shape, and step and measurement answers carry no
storage path."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.api.app import create_api_router
from testerkit.api.responses import DiscoveredResource
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import UUT, Measurement, Outcome, TestRun, TestStep, TestVector
from testerkit.data.run_store import RunStore
from testerkit.mcp.tools import steps_tool

# Routes whose 200 answer is not one JSON shape.
_UNDESCRIBED = {
    "/api/files/content": "the artifact's own bytes",
    "/api/runs/{run_id}/ref": "the referenced value: raw bytes or whatever JSON it holds",
}


@pytest.fixture(scope="module")
def app() -> FastAPI:
    app = FastAPI()
    app.include_router(create_api_router())
    return app


@pytest.fixture(scope="module")
def run_id() -> str:
    """One run with a nested step, saved to the canonical data dir."""
    at = datetime(2026, 5, 2, 12, 0, 0, tzinfo=UTC)
    run = TestRun(
        run_id=uuid4(),
        started_at=at,
        ended_at=at,
        uut=UUT(uut_serial_number="SN-001"),
        outcome=Outcome.PASSED,
        steps=[
            TestStep(
                name=name,
                step_path=path,
                outcome=Outcome.PASSED,
                vectors=[
                    TestVector(
                        outcome=Outcome.PASSED,
                        measurements=[Measurement(name="m", value=1.0, outcome=Outcome.PASSED)],
                    )
                ],
            )
            for name, path in [("power", "power"), ("voltage", "power/voltage")]
        ],
    )
    path = ParquetBackend(data_dir=resolve_data_dir()).save_test_run(run)
    store = RunStore()
    try:
        store.notify_new_run(path)
    finally:
        store.close()
    return str(run.run_id)


def _reachable(schema: Any, components: dict[str, Any], found: set[str]) -> set[str]:
    """The names of every model *schema* reaches, at any depth."""
    if isinstance(schema, list):
        for item in schema:
            _reachable(item, components, found)
    elif isinstance(schema, dict):
        name = str(schema.get("$ref", "")).rpartition("/")[2]
        if name and name not in found:
            found.add(name)
            _reachable(components[name], components, found)
        for item in schema.values():
            _reachable(item, components, found)
    return found


def test_every_answer_is_described(app: FastAPI) -> None:
    api = app.openapi()
    undescribed = set()
    for path, operations in api["paths"].items():
        for operation in operations.values():
            content = operation["responses"].get("200", {}).get("content", {})
            schema = content.get("application/json", {}).get("schema", {})
            names = _reachable(schema, api["components"]["schemas"], set())
            if not names or "GenericObjectResponse" in names:
                undescribed.add(path)
    assert undescribed == set(_UNDESCRIBED)


def test_a_plugin_that_reports_a_number_does_not_lose_the_scan() -> None:
    row = {
        "resource_name": 7,
        "protocol": "x",
        "manufacturer": None,
        "model": "M",
        "serial_number": 42,
    }
    found = DiscoveredResource.model_validate({**row, "type": None, "definition": None})
    assert (found.resource_name, found.manufacturer, found.serial_number) == ("7", None, "42")


def test_described_step_answers_have_no_file_path(app: FastAPI) -> None:
    api = app.openapi()
    components = api["components"]["schemas"]
    for suffix in ("steps", "steps/tree", "measurements"):
        responses = api["paths"][f"/api/runs/{{run_id}}/{suffix}"]["get"]["responses"]
        for name in _reachable(responses["200"], components, set()):
            assert "file_path" not in components[name].get("properties", {}), name


def test_step_and_measurement_answers_have_no_file_path(app: FastAPI, run_id: str) -> None:
    client = TestClient(app)
    for suffix, key in (("steps", "steps"), ("steps/tree", "tree"), ("measurements",) * 2):
        response = client.get(f"/api/runs/{run_id}/{suffix}")
        assert response.status_code == 200
        assert response.json()[key]
        assert "file_path" not in response.text
    assert steps_tool(run_id, "list") == client.get(f"/api/runs/{run_id}/steps").json()
    assert steps_tool(run_id, "tree") == client.get(f"/api/runs/{run_id}/steps/tree").json()
