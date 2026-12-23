"""A run is found by its whole id, or by a start of it that only one run has (Y234): the same
answer from the Python queries, HTTP, MCP and the CLI."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import click
import pytest
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.app import create_api_router, register_problem_handlers
from testerkit.cli.runs import _read_events_by_id, export, sbom, show
from testerkit.data.data_dir import resolve_data_dir
from testerkit.data.run_ids import AmbiguousRunIdError, resolve_run_id, short_run_id
from testerkit.data.run_store import RunStore
from testerkit.mcp.server import create_mcp_server
from tests.test_runs_query.test_runs_query import _wait_for_ingest, _write_run


@pytest.fixture(scope="module")
def alike() -> Iterator[tuple[str, str]]:
    """Two stored runs whose ids share their first 13 characters."""
    first = str(uuid4())
    last = "0" if first[-1] != "0" else "1"
    second = f"{first[:14]}{'8' if first[14] != '8' else '9'}{first[15:-1]}{last}"
    session = str(uuid4())
    runs_dir = resolve_data_dir() / "runs"
    with RunStore() as store:
        for run_id in (first, second):
            _write_run(
                runs_dir,
                store,
                run_id=run_id,
                session_id=session,
                started=datetime.now(UTC),
                outcome="passed",
                n_steps=1,
                measurements_per_step=1,
            )
    assert len(_wait_for_ingest(session, 2)) == 2
    yield first, second
    for run_id in (first, second):
        (runs_dir / f"{run_id}.parquet").unlink(missing_ok=True)


def _lookups(runs: RunsQuery, steps: StepsQuery, store: RunStore) -> list[Callable[[str], Any]]:
    return [
        runs.get,
        steps.list_for_run,
        steps.list_vectors_for_run,
        steps.tree_for_run,
        store.get_run,
        store.find_run_file,
        store.get_measurements,
        store.get_steps,
    ]


def test_the_python_queries_find_one_run_or_none(alike: tuple[str, str]) -> None:
    first, second = alike
    with RunsQuery() as runs, StepsQuery() as steps, RunStore() as store:
        for run_id in alike:
            for given in (run_id, run_id[:15], run_id.replace("-", ""), run_id.upper()):
                row = runs.get(given)
                assert row is not None and row.run_id == run_id, given
        for lookup in _lookups(runs, steps, store):
            if lookup != steps.list_vectors_for_run:  # these runs have no sweep
                assert lookup(first), lookup
                assert lookup(second[:15]), lookup
            for nothing in ("", "%", "_", f"{first[:-1]}g", f"{first}0"):
                assert not lookup(nothing), (lookup, nothing)
            with pytest.raises(AmbiguousRunIdError):
                lookup(short_run_id(first))
        assert len(store.get_measurements(first)) == 1
        with pytest.raises(AmbiguousRunIdError) as error:
            store.get_measurements(first[:8])
        assert first in str(error.value) and second in str(error.value)


def test_a_short_id_waits_for_every_run_file(monkeypatch: pytest.MonkeyPatch) -> None:
    """While the index is being built, one match may be the first of several."""
    monkeypatch.setattr("testerkit.data.run_ids.time.sleep", lambda s: None)
    built = iter([[], [{"1": 1}]])
    asked: list[str] = []

    def query(sql: str) -> list[dict[str, Any]]:
        asked.append(sql)
        return next(built) if "_index_meta" in sql else [{"run_id": "abc1"}, {"run_id": "abc2"}]

    with pytest.raises(AmbiguousRunIdError):
        resolve_run_id("abc", query)
    assert ["_index_meta" in sql for sql in asked] == [True, True, False]
    whole = str(uuid4())
    assert resolve_run_id(whole, query) == whole and len(asked) == 3


def test_a_run_stored_under_an_id_without_dashes_is_found_by_it() -> None:
    stored = uuid4().hex
    assert resolve_run_id(stored, lambda sql: [{"1": 1}]) == stored
    assert resolve_run_id(stored, lambda sql: []) == str(UUID(stored))


def _mcp(tool: str, **arguments: Any) -> Any:
    async def call() -> Any:
        async with Client(create_mcp_server()) as mcp:
            return await mcp.call_tool(tool, arguments, raise_on_error=False)

    return asyncio.run(call())


def test_http_and_mcp_refuse_a_short_id_of_several_runs(alike: tuple[str, str]) -> None:
    first, _ = alike
    app = FastAPI()
    app.include_router(create_api_router())
    register_problem_handlers(app)
    client = TestClient(app, raise_server_exceptions=False)
    short = short_run_id(first)
    for route in ("", "/status", "/steps", "/steps/tree", "/measurements", "/diagnosis"):
        answer = client.get(f"/api/runs/{short}{route}")
        assert answer.status_code == 422, (route, answer.text)
        assert answer.json()["type"] == "request-not-valid"
        assert [e["parameter"] for e in answer.json()["errors"]] == ["run_id"]
        if route != "/status":  # a stored run without events has no status
            assert client.get(f"/api/runs/{first[:15]}{route}").status_code == 200, route
    assert client.get("/api/runs/%25").status_code == 404
    for tool, arguments in (
        ("testerkit_runs", {"action": "get"}),
        ("testerkit_run_status", {}),
        ("testerkit_steps", {}),
        ("testerkit_diagnose", {}),
    ):
        result = _mcp(tool, run_id=short, **arguments)
        assert result.is_error, tool
        assert result.structured_content == client.get(f"/api/runs/{short}").json(), tool


def test_the_cli_refuses_a_short_id_of_several_runs(
    alike: tuple[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = alike
    for command, options in ((show, []), (sbom, []), (export, ["-f", "json"])):
        result = CliRunner().invoke(command, [short_run_id(first), *options])
        assert result.exit_code == 1, result.output
        assert "is ambiguous" in result.output and second in result.output
    found = CliRunner().invoke(show, [first[:15]])
    assert found.exit_code == 0 and first in found.output
    empty = CliRunner().invoke(show, [""])
    assert empty.exit_code == 1 and "not found" in empty.output

    monkeypatch.setattr(
        "testerkit.data.event_store.EventStore.events",
        lambda self, **kw: [{"run_id": first}, {"run_id": second}],
    )
    with pytest.raises(click.ClickException, match="is ambiguous"):
        _read_events_by_id(first[:8], str(resolve_data_dir()))
    assert _read_events_by_id("", str(resolve_data_dir())) == ([], "")
