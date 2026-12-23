"""Tests for the ``/api/runs/{run_id}/steps[/tree]`` endpoints.

Storage: canonical singleton (project-local via repo's
``testerkit.yaml``). Per-test isolation is by uuid4 ``run_id``;
the API routes through ``RunsQuery.get(run_id)`` / typed step
queries which find the test's run by id without scanning
other tests' data.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from testerkit.analysis.runs_query import RunRow
from testerkit.analysis.steps_query import StepRow
from testerkit.api.app import create_api_router
from testerkit.api.schemas import build_run_view
from testerkit.data.backends.parquet import ParquetBackend
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.models import (
    UUT,
    Measurement,
    Outcome,
    TestRun,
    TestStep,
    TestVector,
)
from testerkit.data.run_store import RunStore
from testerkit.mcp.tools import steps_tool
from tests.test_runs_query.test_runs_query import _wait_for_ingest, _write_in_flight_run


def _make_run(*, run_id, step_specs):
    """Build a TestRun with one TestStep per ``step_specs`` entry."""
    return TestRun(
        id=run_id,
        started_at=datetime(2026, 5, 2, 12, 0, 0, tzinfo=UTC),
        ended_at=datetime(2026, 5, 2, 12, 1, 0, tzinfo=UTC),
        uut=UUT(serial="SN-001"),
        outcome=Outcome.PASSED,
        steps=[
            TestStep(
                name=name,
                step_path=path,
                outcome=Outcome.PASSED,
                vectors=[
                    TestVector(
                        outcome=Outcome.PASSED,
                        measurements=[
                            Measurement(name="m", value=1.0, outcome=Outcome.PASSED),
                        ],
                    ),
                ],
            )
            for name, path in step_specs
        ],
    )


@pytest.fixture
def client_with_nested_run():
    """Save a run with a nested step_path tree to the canonical store."""
    run_id = uuid4()
    run = _make_run(
        run_id=run_id,
        step_specs=[
            ("power", "power"),
            ("voltage", "power/voltage"),
            ("current", "power/current"),
        ],
    )
    results_root = resolve_data_dir()
    backend = ParquetBackend(data_dir=results_root)
    parquet_path = backend.save_test_run(run)

    # Notify the canonical daemon directly so the typed queries
    # the API uses (RunsQuery / StepsQuery) can find this run.
    # ``TESTERKIT_SKIP_DAEMON_NOTIFY`` is set in conftest for tests
    # that don't need the daemon — these do.
    notifier = RunStore()
    try:
        notifier.notify_new_run(parquet_path)
    finally:
        notifier.close()

    app = FastAPI()
    app.include_router(create_api_router())
    return TestClient(app), str(run_id)


def test_a_run_with_no_finished_step_has_an_empty_list() -> None:
    """The run is there: "not found" is for a run that is not (Y235)."""
    run_id, session = str(uuid4()), str(uuid4())
    runs_dir = resolve_data_dir() / "runs"
    _write_in_flight_run(runs_dir, run_id=run_id, session_id=session, started=datetime.now(UTC))
    path = runs_dir / f"{run_id}.parquet"
    try:
        with RunStore() as store:
            store.notify_new_run(path)
        assert _wait_for_ingest(session, 1)
        app = FastAPI()
        app.include_router(create_api_router())
        client = TestClient(app)
        for route, key in (("steps", "steps"), ("steps/tree", "tree")):
            answer = client.get(f"/api/runs/{run_id}/{route}")
            assert (answer.status_code, answer.json()) == (200, {key: []})
            assert steps_tool(run_id, "tree" if key == "tree" else "list") == {key: []}
            asked = client.get(f"/api/runs/{run_id}/{route}?include_incomplete=true").json()
            assert len(asked[key]) == 1
    finally:
        path.unlink(missing_ok=True)


def test_a_running_attempts_reading_never_shows_on_the_finished_one() -> None:
    """A retry shares its step's index: while it runs its reading is left out with it."""
    began = datetime.now(UTC)

    def attempt(retry: int, ended_at: datetime | None) -> StepRow:
        return StepRow(
            step_index=0, step_path="v", step_retry=retry, started_at=began, ended_at=ended_at
        )

    def reading(retry: int, value: float) -> dict[str, Any]:
        row = {"step_index": 0, "step_path": "v", "step_retry": retry, "vector_outer_index": None}
        return {**row, "measurement_name": "vout", "measurement_value": value}

    def values(include_incomplete: bool) -> list[list[Any]]:
        view = build_run_view(
            RunRow(run_id="r"),
            [attempt(0, began), attempt(1, None)],
            [reading(0, 1.0), reading(1, 2.0)],
            include_incomplete=include_incomplete,
        )
        return [[m.measurement_value for m in s.measurements] for s in view.steps]

    assert values(False) == [[1.0]]
    assert values(True) == [[1.0], [2.0]]


class TestGetSteps:
    def test_returns_typed_step_rows(self, client_with_nested_run):
        client, run_id = client_with_nested_run
        resp = client.get(f"/api/runs/{run_id}/steps")
        assert resp.status_code == 200
        steps = resp.json()["steps"]
        assert len(steps) == 3
        names = [s["step_name"] for s in steps]
        assert names == ["power", "voltage", "current"]
        # Pydantic-shaped fields, not raw dict from DuckDB
        assert all("step_index" in s and "file_path" not in s for s in steps)

    def test_unknown_run_404(self, client_with_nested_run):
        client, _ = client_with_nested_run
        resp = client.get("/api/runs/does-not-exist/steps")
        assert resp.status_code == 404


class TestGetStepsTree:
    def test_builds_hierarchy(self, client_with_nested_run):
        client, run_id = client_with_nested_run
        resp = client.get(f"/api/runs/{run_id}/steps/tree")
        assert resp.status_code == 200
        tree = resp.json()["tree"]
        assert len(tree) == 1
        root = tree[0]
        assert root["step"]["step_path"] == "power"
        child_paths = {c["step"]["step_path"] for c in root["children"]}
        assert child_paths == {"power/voltage", "power/current"}

    def test_unknown_run_404(self, client_with_nested_run):
        client, _ = client_with_nested_run
        resp = client.get("/api/runs/does-not-exist/steps/tree")
        assert resp.status_code == 404
