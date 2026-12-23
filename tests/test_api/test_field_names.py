"""API names are the stored names (Y208): a reading is spelled one way on every route."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from testerkit.api.app import create_api_router


def _models(schema: Any, components: dict[str, Any], found: dict[str, Any]) -> None:
    """Every named model *schema* reaches, at any depth."""
    if isinstance(schema, list):
        for item in schema:
            _models(item, components, found)
    elif isinstance(schema, dict):
        name = str(schema.get("$ref", "")).rpartition("/")[2]
        if name and name not in found:
            found[name] = components[name]
            _models(components[name], components, found)
        for item in schema.values():
            _models(item, components, found)


def test_a_reading_has_its_stored_names_on_every_route() -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    api = app.openapi()
    answered: dict[str, Any] = {}
    for operations in api["paths"].values():
        for operation in operations.values():
            _models(operation["responses"], api["components"]["schemas"], answered)

    readings = {
        name: set(model["properties"])
        for name, model in answered.items()
        if {"measurement_name", "limit_low"} & set(model.get("properties", {}))
    }
    assert {"MeasurementView", "ReadingDiagnosis", "SameRunReading"} <= set(readings)
    short = {
        name: found for name, p in readings.items() if (found := p & {"value", "unit", "outcome"})
    }
    assert short == {}


def test_events_are_filtered_by_the_name_of_the_field() -> None:
    app = FastAPI()
    app.include_router(create_api_router())
    parameters = app.openapi()["paths"]["/api/events"]["get"]["parameters"]
    assert "event_type" in {p["name"] for p in parameters}
    assert "type" not in {p["name"] for p in parameters}
