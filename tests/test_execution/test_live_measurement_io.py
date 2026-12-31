"""A measurement has the same inputs and outputs while its run is going and after it."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

import pytest

from testerkit.data.backends.parquet import ParquetBackend
from tests.test_execution.inner_run import run_file
from tests.test_execution.test_sequence_run import wait_for_file_path

_TESTS = """\
import json
import time
from pathlib import Path

import pytest

from testerkit.data.backends.parquet import ParquetBackend
from testerkit.execution._state import get_current_run_scope


def keep(name):
    "Save the reading's row once a query of the running run shows its last output."
    run_id = str(get_current_run_scope().test_run.run_id)
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        rows = ParquetBackend().get_measurements(run_id)
        for row in rows:
            if row["measurement_name"] == name and row["outputs"].get("after") == 2.0:
                Path(name + ".json").write_text(
                    json.dumps([run_id, row["inputs"], row["outputs"]])
                )
                return
        time.sleep(0.05)


def record(name, context, observe, measure):
    context.configure("vin", 5.0, unit="V")
    observe("note", "warm")
    measure(name, 1.0, unit="V")
    observe("after", 1.0)
    observe("after", 2.0)
    keep(name)


def test_plain(context, observe, measure):
    record("plain", context, observe, measure)


@pytest.mark.parametrize("load", [0.5])
def test_swept(load, context, observe, measure):
    record("swept", context, observe, measure)
"""


def test_a_running_run_shows_inputs_and_outputs(pytester: pytest.Pytester) -> None:
    test_file = pytester.path / "test_io.py"
    test_file.write_text(_TESTS)
    run_file(pytester, test_file, session_id=str(uuid4())).assert_outcomes(passed=2)

    running: dict[str, list[Any]] = {
        name: json.loads((pytester.path / f"{name}.json").read_text())
        for name in ("plain", "swept")
    }
    run_id = running["plain"][0]
    wait_for_file_path(run_id)
    ended = {
        row["measurement_name"]: [run_id, row["inputs"], row["outputs"]]
        for row in ParquetBackend().get_measurements(run_id)
    }
    assert running == ended
    assert running["swept"][1:] == [{"vin": 5.0, "load": 0.5}, {"note": "warm", "after": 2.0}]
