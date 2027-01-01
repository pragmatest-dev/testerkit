"""Tests with one name in different files stay two tests, in a run and across runs.

The runs write to the project data dir; each is found again by its own serial, and history by
a part number of its own.
"""

from __future__ import annotations

import csv
import json
import textwrap
import uuid
from datetime import date
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.analysis.history import load_history
from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.api.schemas import load_run_view
from testerkit.cli.root import main
from testerkit.data.read_models import (
    InputSetCellsRequest,
    InputSetValuesRequest,
    MeasurementIdentity,
)
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

# One class, method and reading name in two files. The first file fails.
TEST_FILE = textwrap.dedent(
    """
    import pytest

    class TestRail:
        @pytest.mark.parametrize("vin", [1.0, 2.0])
        @pytest.mark.testerkit_retry(max_retries=RETRIES)
        def test_voltage(self, context, verify, vin):
            context.observe("seen", VALUE)
            verify("v_out", VALUE, limit={"low": 3.0, "high": 3.6, "unit": "V"})
    """
)


def _project(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    tests = pytester.path / "tests"
    tests.mkdir()
    for name, value, retries in (("test_a", 9.0, 1), ("test_b", 3.3, 0)):
        source = TEST_FILE.replace("VALUE", str(value)).replace("RETRIES", str(retries))
        (tests / f"{name}.py").write_text(source)


def _run(pytester: pytest.Pytester, part: str) -> str:
    serial = uuid.uuid4().hex
    run_pytest(
        pytester, "tests", f"--uut-serial-number={serial}", f"--uut-part-number={part}"
    ).assert_outcomes(passed=2, failed=2)
    run, _ = read_back(serial, want=4)
    assert run.run_id
    return run.run_id


def test_two_files_give_two_steps_and_two_histories(pytester: pytest.Pytester) -> None:
    _project(pytester)
    part = f"PN-{uuid.uuid4().hex[:12]}"
    run_id = [_run(pytester, part) for _ in range(2)][-1]

    view = load_run_view(run_id)
    assert view is not None
    tests = {s.step_target: s for s in view.steps if s.step_path.endswith("test_voltage")}
    a = tests["tests/test_a.py::TestRail::test_voltage"]
    b = tests["tests/test_b.py::TestRail::test_voltage"]
    # A retried attempt is another record of the same test, never of the other one.
    assert (a.outcome, b.outcome) == ("failed", "passed")
    assert {m.measurement_value for m in a.measurements} == {9.0}
    assert {m.measurement_value for m in b.measurements} == {3.3}
    assert {s.step_retry for s in view.steps if s.step_target == b.step_target} == {0}
    assert all(m.outputs.get("seen") == 3.3 for m in b.measurements)

    with StepsQuery() as query:
        vectors = query.list_vectors_for_run(run_id)
        failing = query.pareto(uut_part_number=part)
    assert {(v.step_target, v.outputs.get("seen")) for v in vectors if v.outputs} == {
        (a.step_target, 9.0),
        (b.step_target, 3.3),
    }
    # Only the first file's test is in the failures, and the second's passes are not its.
    targets = {row["step_target"] for row in failing}
    assert a.step_target in targets and b.step_target not in targets

    history = load_history(run_id, "v_out")
    assert history is not None
    for reading in history.readings:
        # Each test's history holds its own readings alone.
        other = "3.3" if reading.measurement_value == 9.0 else ",9,"
        assert other not in reading.table
    assert {r.step_target for r in history.readings} == {a.step_target, b.step_target}

    _the_input_set_reads_take_a_row_of_one_test(part, a.step_target, b.step_target)

    with MeasurementsQuery() as query:
        rows = query.ppk("v_out", uut_part_number=part, min_samples=1)
    assert {(r.step_target, r.mean) for r in rows} == {(a.step_target, 9.0), (b.step_target, 3.3)}
    ppk = CliRunner().invoke(
        main, ["metrics", "ppk", "--uut-part-number", part, "--min-samples", "1"]
    )
    assert ppk.exit_code == 0, ppk.output
    for file in ("tests/test_a.py", "tests/test_b.py"):
        assert f"test_voltage ({file})" in ppk.output

    shown = CliRunner().invoke(main, ["show", run_id])
    assert shown.exit_code == 0, shown.output
    for file in ("tests/test_a.py", "tests/test_b.py"):
        assert f"test_voltage ({file})" in shown.output


def _the_input_set_reads_take_a_row_of_one_test(part: str, *targets: str | None) -> None:
    """A catalog row, copied whole into a request, reads that file's test alone."""
    with MeasurementsQuery() as query:
        rows = query.measurement_identities(uut_part_number=part)
        assert {r.step_target for r in rows} == set(targets)
        for row, value in zip(sorted(rows, key=lambda r: r.step_target or ""), (9.0, 3.3)):
            identity = row.model_dump(
                exclude={"uut_part_number", "station_hostname", "station_definition"}
            )
            window = {**identity, "since": date(2000, 1, 1), "uut_part_number": part}
            request = InputSetCellsRequest(**window)
            cells = query.input_set_cells(request)
            assert {(c.step_target, c.vmax) for c in cells} == {(row.step_target, value)}
            assert {d.step_target for d in query.input_set_days(request)} == {row.step_target}
            sets = query.input_sets(MeasurementIdentity(**identity))
            assert {s.step_target for s in sets} == {row.step_target}
            values = query.input_set_values(
                InputSetValuesRequest(**window, input_set_code=cells[0].input_set_code)
            )
            assert {(v.step_target, v.measurement_value) for v in values} == {
                (row.step_target, value)
            }

    target = str(targets[1])
    shown = CliRunner().invoke(
        main,
        ["input-set-cells", "--step-path", "TestRail/test_voltage", "--measurement-name", "v_out"]
        + ["--since", "2000-01-01", "--uut-part-number", part, "--step-target", target, "--json"],
    )
    assert shown.exit_code == 0, shown.output
    assert {c["step_target"] for c in json.loads(shown.output)["data"]} == {target}


def test_the_csv_and_json_exports_say_which_file_a_reading_is_from(
    pytester: pytest.Pytester, tmp_path: Path
) -> None:
    _project(pytester)
    run_id = _run(pytester, f"PN-{uuid.uuid4().hex[:12]}")
    for fmt in ("csv", "json"):
        exported = CliRunner().invoke(main, ["export", run_id, "-f", fmt, "-o", str(tmp_path)])
        assert exported.exit_code == 0, exported.output
    a = "tests/test_a.py::TestRail::test_voltage"
    b = "tests/test_b.py::TestRail::test_voltage"

    (csv_file,) = tmp_path.glob("*.csv")
    with csv_file.open(newline="") as f:
        reader = csv.DictReader(f)
        columns = list(reader.fieldnames or [])
        rows = list(reader)
    # Last of the fixed columns, so the others keep their names and places.
    assert columns[columns.index("run_rehearsal") + 1] == "step_target"
    assert columns.index("step_target") == 23
    assert {(row["step_target"], float(row["value"])) for row in rows} == {(a, 9.0), (b, 3.3)}

    (json_file,) = tmp_path.glob("*.json")
    steps = json.loads(json_file.read_text())["steps"]
    read = {
        (step["step_target"], step["step_path"], measurement["value"])
        for step in steps
        for vector in step["vectors"]
        for measurement in vector["measurements"]
    }
    assert read == {(a, "TestRail/test_voltage", 9.0), (b, "TestRail/test_voltage", 3.3)}
