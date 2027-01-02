"""What a caller of the API sets out to do, done start to finish over HTTP and MCP only.

Two real launches of one small bench project: a debug run (an operator prompt, a retried step, a
sweep that fails, a waveform, a stop) and a two-site run. Each test is one caller's question
about them. A question the API cannot answer, or answers wrongly, fails here.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import Client

from testerkit.api.app import create_api_router
from testerkit.mcp.server import create_mcp_server
from testerkit.mcp.tools import runs_tool
from testerkit.reports.core import load_run_data
from tests.polling import wait_until
from tests.test_execution.test_sequence_run import INI

pytestmark = pytest.mark.xdist_group("api_use_cases")

_BENCH = Path(__file__).parents[2] / "examples" / "12-parallel-sites"
_PROJECT = "name: use-cases\ndefault_station: bench_dual\nmock_instruments: true\n"
_TESTS = """
from testerkit import Waveform

_attempts = [0]


def test_glitch(verify, dmm):
    _attempts[0] += 1
    if _attempts[0] == 1:
        raise OSError("simulated VISA timeout")
    verify("vout", dmm.measure_dc_voltage())


def test_line(verify, observe, psu, dmm, vin):
    psu.set_voltage(vin)
    observe("ripple", Waveform(Y=[0.0, 0.1, 0.0], dt=1e-3))
    verify("vout", dmm.measure_dc_voltage())


def test_after(verify, dmm):
    verify("vout", dmm.measure_dc_voltage())
"""
_SEQUENCE = """
limits:
  vout: {low: 3.2, high: 3.4, unit: V}
steps:
  - name: connect_uut
    prompt: {message: "Connect the UUT.", timeout_seconds: 60}
  - name: glitch
    test: tests/test_debug.py::test_glitch
    retry: {max_retries: 2}
  - name: line
    test: tests/test_debug.py::test_line
    sweeps:
      - {vin: [4.5, 5.5]}
    limits:
      vout: {low: 3.5, high: 3.6, unit: V}
    on_fail: stop
  - name: after
    test: tests/test_debug.py::test_after
"""


@dataclass
class _Bench:
    http: TestClient
    project: Path
    debug: str
    sites: str
    serial: str
    question: dict[str, Any]

    def get(self, path: str, **params: Any) -> Any:
        answer = self.http.get(f"/api{path}", params=params)
        assert answer.status_code == 200, answer.text
        return answer.json()

    def mcp(self, tool: str, **arguments: Any) -> Any:
        async def call() -> Any:
            async with Client(create_mcp_server()) as client:
                return (await client.call_tool(tool, arguments)).structured_content

        return asyncio.run(call())


def _launch(http: TestClient, **body: Any) -> str:
    answer = http.post("/api/runs", json={"mock_instruments": True, **body})
    assert answer.status_code == 200, answer.text
    return answer.json()["run_id"]


def _ended(http: TestClient, run_id: str) -> None:
    def ended() -> bool:
        answer = http.get(f"/api/runs/{run_id}/status")
        return answer.status_code == 200 and answer.json()["status"] == "ended"

    wait_until(ended, timeout=90, interval=0.1, what=f"run {run_id} to end")


def _stored(http: TestClient, run_id: str) -> None:
    """Wait until the whole run can be read. For a moment after ``ended`` the run is not found, or
    has no inputs and instruments yet (ROADMAP, 0.8.0 API cleanup); drop this wait when it is fixed.
    """

    def stored() -> bool:
        answer = http.get(f"/api/runs/{run_id}")
        return answer.status_code == 200 and any(s["instruments"] for s in answer.json()["steps"])

    wait_until(stored, timeout=30, interval=0.1, what=f"run {run_id} to be stored")


@pytest.fixture(scope="module")
def bench(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Bench]:
    project = tmp_path_factory.mktemp("use_cases") / "bench"
    shutil.copytree(_BENCH, project, ignore=shutil.ignore_patterns("data", "__pycache__", "*.md"))
    (project / "pytest.ini").write_text(INI)
    (project / "testerkit.yaml").write_text(_PROJECT)
    (project / "tests" / "test_debug.py").write_text(_TESTS)
    (project / "sequences" / "debug.yaml").write_text(_SEQUENCE)
    serial = f"0{uuid.uuid4().int % 10**9:09d}"  # a leading zero must survive every answer
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(project)
        paths = [str(project), os.environ.get("PYTHONPATH", "")]
        patch.setenv("PYTHONPATH", os.pathsep.join(p for p in paths if p))
        patch.delenv("TESTERKIT_USE_AUTO_ANSWERS", raising=False)  # this run's question is answered
        app = FastAPI()
        app.include_router(create_api_router())
        with TestClient(app) as http:
            debug = _launch(
                http,
                sequence="debug",
                uut_serial_number=serial,
                uut_part_number="UC-PART",
                uut_lot_number="UC-LOT",
            )
            sites = _launch(
                http,
                sequence="dual_rail",
                fixture_definition="dual_site_bench",
                uut_serial_numbers={"left": f"{serial}L", "right": f"{serial}R"},
            )

            def asked() -> dict[str, Any] | None:
                prompts = http.get("/api/prompts", params={"run_id": debug}).json()["prompts"]
                return prompts[0] if prompts else None

            question = wait_until(asked, timeout=60, interval=0.1, what="the operator question")
            offered = http.post(f"/api/prompts/{question['id']}/answer", json={"confirmed": True})
            assert offered.status_code == 200, offered.text
            _ended(http, debug)
            _ended(http, sites)
            of_launch = http.get("/api/runs", params={"limit": 200}).json()["runs"]
            for run_id in [debug, *(r["run_id"] for r in of_launch if r["session_id"] == sites)]:
                _stored(http, run_id)
            yield _Bench(http, project, debug, sites, serial, question)


def test_an_operator_station_sees_the_question_and_its_answer_moves_the_run(bench: _Bench) -> None:
    assert (bench.question["type"], bench.question["step_name"]) == ("confirm", "connect_uut")
    assert bench.question["message"] == "Connect the UUT."
    assert bench.get("/prompts", run_id=bench.debug)["prompts"] == []


def test_a_ci_script_learns_the_outcome_and_why_the_run_stopped(bench: _Bench) -> None:
    status = bench.get(f"/runs/{bench.debug}/status")
    assert status["outcome"] == "failed" and "`line`" in status["message"]
    run = bench.get(f"/runs/{bench.debug}")
    assert (run["outcome"], run["message"]) == (status["outcome"], status["message"])
    assert (run["sequence_id"], run["station_definition"]) == ("debug", "bench_dual")
    assert run["uut_serial_number"] == bench.serial


def test_a_debugger_reads_each_attempt_with_only_its_own_readings(bench: _Bench) -> None:
    run = bench.get(f"/runs/{bench.debug}")
    first, second = [s for s in run["steps"] if s["step_name"] == "glitch"]
    assert (first["step_retry"], first["outcome"], first["measurements"]) == (0, "errored", [])
    assert "simulated VISA timeout" in first["message"]
    assert (second["step_retry"], second["outcome"], second["message"]) == (1, "passed", None)
    (reading,) = second["measurements"]
    assert (reading["measurement_name"], reading["measurement_value"]) == ("vout", 3.3)
    assert (reading["measurement_outcome"], reading["measurement_unit"]) == ("passed", "V")
    assert (
        bench.mcp(
            "testerkit_project",
            action="get",
            type="run",
            id=bench.debug,
            project=str(bench.project),
        )["steps"][1]["message"]
        == first["message"]
    )


def test_a_sweep_reading_carries_its_inputs_limits_and_the_flat_list_agrees(bench: _Bench) -> None:
    run = bench.get(f"/runs/{bench.debug}")
    (line,) = [s for s in run["steps"] if s["step_name"] == "line"]
    nested = [(m["inputs"]["vin"], m["measurement_outcome"]) for m in line["measurements"]]
    assert [m["vector_index"] for m in line["measurements"]] == list(range(len(nested)))
    assert line["duration_seconds"] > 0
    assert nested and nested[0] == (4.5, "failed")
    reading = line["measurements"][0]
    assert (reading["limit_low"], reading["limit_high"]) == (3.5, 3.6)
    flat = bench.get(f"/runs/{bench.debug}/measurements")["measurements"]
    assert len(flat) == sum(len(s["measurements"]) for s in run["steps"])
    assert nested == [
        (m["inputs"]["vin"], m["measurement_outcome"]) for m in flat if m["step_name"] == "line"
    ]


def test_a_report_can_name_the_instruments_and_say_they_were_mocked(bench: _Bench) -> None:
    steps = bench.get(f"/runs/{bench.debug}")["steps"]
    used = {s["step_name"]: s["instruments"] for s in steps if s["instruments"]}
    assert {i["role"] for i in used["line"]} == {"dmm", "psu"}
    assert all(i["mocked"] for instruments in used.values() for i in instruments)
    report = load_run_data(bench.debug)
    assert {i["role"] for i in report.instruments} == {"dmm", "psu"}
    glitch = [
        (m["step_retry"], m["value"]) for m in report.measurements if m["step_name"] == "glitch"
    ]
    assert glitch == [(1, 3.3)]  # one reading, not one per attempt


def test_a_failed_reading_can_be_explained(bench: _Bench) -> None:
    diagnosis = bench.get(f"/runs/{bench.debug}/history")
    assert [r["step_path"] for r in diagnosis["readings"]] == ["line"]
    assert bench.serial in diagnosis["text"] and "3.5 to 3.6 V" in diagnosis["text"]


def test_a_waveform_is_reached_from_its_reading(bench: _Bench) -> None:
    run = bench.get(f"/runs/{bench.debug}")
    (line,) = [s for s in run["steps"] if s["step_name"] == "line"]
    uri = line["measurements"][0]["outputs"]["ripple"]
    assert uri.startswith("channel://")
    assert "ripple" in str(bench.get("/channels"))
    answer = bench.http.get(f"/api/runs/{bench.debug}/ref", params={"uri": uri})
    assert answer.status_code == 200, answer.text


def test_each_site_of_a_launch_is_its_own_run(bench: _Bench) -> None:
    for site, serial in (("left", f"{bench.serial}L"), ("right", f"{bench.serial}R")):
        (row,) = bench.get("/runs", uut_serial_number=serial)["runs"]
        assert (row["site_name"], row["outcome"]) == (site, "passed")
        assert row["fixture_definition"] == "dual_site_bench"
        run = bench.get(f"/runs/{row['run_id']}")
        assert run["uut_serial_number"] == serial
        assert [len(s["measurements"]) for s in run["steps"]] == [1]


def test_runs_are_found_by_what_the_caller_knows(bench: _Bench) -> None:
    (row,) = bench.get("/runs", uut_serial_number=bench.serial)["runs"]
    assert row["run_id"] == bench.debug
    wanted = {"uut_serial_number": bench.serial, "outcome": "failed"}
    assert bench.get("/runs", **wanted)["runs"] == [row]
    assert bench.get("/runs", **{**wanted, "outcome": "passed"})["runs"] == []
    assert bench.get("/runs", **wanted, station_definition="other")["runs"] == []
    listed = bench.mcp("testerkit_runs", **wanted, project=str(bench.project))["runs"]
    assert [r["run_id"] for r in listed] == [bench.debug]
    assert "file_path" not in listed[0] and "file_path" not in row


@pytest.mark.parametrize(
    "column",
    ["uut_part_number", "uut_lot_number", "station_definition", "station_hostname", "test_phase"],
)
def test_each_filter_is_its_own_run_column(bench: _Bench, column: str) -> None:
    (run,) = bench.get("/runs", uut_serial_number=bench.serial)["runs"]
    assert run[column], f"the launch gives no {column} to look for"
    for value, found in ((run[column], [bench.debug]), (f"not-{run[column]}", [])):
        wanted = {"uut_serial_number": bench.serial, column: value}
        assert [r["run_id"] for r in bench.get("/runs", **wanted)["runs"]] == found
        listed = bench.mcp("testerkit_runs", **wanted, project=str(bench.project))["runs"]
        assert [r["run_id"] for r in listed] == found


def test_a_filter_that_cannot_work_is_refused(bench: _Bench) -> None:
    assert bench.http.get("/api/runs", params={"outcome": "broken"}).status_code == 422
    assert bench.http.get("/api/runs", params={"serial": "x"}).status_code == 400
    assert runs_tool("get", run_id=bench.debug, uut_serial_number="x")["status"] == 422
