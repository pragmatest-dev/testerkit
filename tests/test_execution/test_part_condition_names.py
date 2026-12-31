"""A ``when:`` name in a part's band needs a value source, like one in a limit's (Y22, Y34)."""

from __future__ import annotations

import textwrap
import time
import uuid
from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.config_errors import ConfigError
from testerkit.data.run_store import RunStore
from testerkit.parts.context import PartContext
from testerkit.store import load_part
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import CONFTEST, outcomes, run_all_steps
from tests.test_execution.test_sequence_run import INI, write_project

pytest_plugins = ["pytester"]

_TESTS = textwrap.dedent(
    """
    def test_high(context, verify, temperature=25):
        verify("rail", 3.6)
    """
)


def _part(name: str, hot_name: str) -> str:
    """A part whose narrow band is keyed by *hot_name*, over a wider fallback band."""
    return textwrap.dedent(
        f"""
        part_number: {name}
        pins:
          VOUT: {{designator: TP1}}
        characteristics:
          rail:
            function: dc_voltage
            direction: output
            unit: V
            pin: VOUT
            bands:
              - {{nominal: 3.3, accuracy: {{pct_reading: 20}}}}
              - {{when: {{{hot_name}: 85}}, nominal: 3.3, accuracy: {{pct_reading: 1}}}}
        """
    )


def _project(root: Path, **parts: str) -> None:
    """A sequence whose limit reads the part's ``rail``, and one part file per keyword."""
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "test_rail.py").write_text(_TESTS)
    (root / "sequences").mkdir(exist_ok=True)
    (root / "sequences" / "buck.yaml").write_text(
        "steps:\n  - name: hot\n    test: tests/test_rail.py::test_high\n"
        "    sweeps: [{temperature: [85]}]\n    limits: {v_out: {characteristic: rail}}\n"
    )
    (root / "parts").mkdir(exist_ok=True)
    for name, hot_name in parts.items():
        (root / "parts" / f"{name}.yaml").write_text(_part(name, hot_name))


def test_validate_finds_a_misspelled_condition_name_in_a_part(tmp_path: Path) -> None:
    _project(tmp_path, buck="temprature")
    report = validate_project(tmp_path)
    errors = "\n".join(error for result in report.files for error in result.errors)
    assert "`when:` name `temprature` of characteristic `rail` in part `buck`" in errors

    _project(tmp_path, buck="temperature")
    assert validate_project(tmp_path).failed == 0


def test_a_part_that_fits_is_not_refused_for_one_that_does_not(tmp_path: Path) -> None:
    """Which part a run is of is not in the files: with one that fits, the other is noted."""
    _project(tmp_path, buck="temperature", boost="load")
    report = validate_project(tmp_path)
    assert report.failed == 0
    notes = [line for result in report.files for line in result.previews]
    assert any(line.startswith("not judged:") and "`boost`" in line for line in notes)


def test_a_name_only_the_run_can_judge_errors_before_the_value_is_judged(
    pytester: pytest.Pytester,
) -> None:
    """The step states no limit: only the test's code names the characteristic. 3.6 V is
    inside the fallback band, so without the check it passed."""
    write_project(
        pytester,
        "steps:\n  - name: hot\n    test: tests/test_rail.py::test_high\n"
        "    sweeps: [{temperature: [85]}]\n",
        test_src=_TESTS,
    )
    (pytester.path / "conftest.py").write_text(CONFTEST)
    (pytester.path / "parts").mkdir()
    name = f"PN-{uuid.uuid4().hex[:8]}"
    (pytester.path / "parts" / "buck.yaml").write_text(_part(name, "temprature"))

    result, _, rows = run_all_steps(pytester, "--sequence", "buck", want=1)

    assert outcomes(rows) == {"hot": "errored"}
    result.stdout.fnmatch_lines(["*`temprature` of characteristic `rail`*no value source*"])


_PLAIN = textwrap.dedent(
    """
    import pytest

    def test_verify(verify):
        verify("rail", 3.6)

    def test_measure(measure):
        measure("rail", 3.6)

    @pytest.mark.testerkit_limits(
        v_name={"low": 0, "high": 5, "bands": [{"when": {"temprature": 85}, "low": 3, "high": 4}]},
        v_gap={"bands": [{"when": {"temperature": 85}, "low": 3, "high": 4}]},
    )
    class TestClassLimits:
        def test_name(self, verify, temperature=25):
            verify("v_name", 3.6)

        @pytest.mark.parametrize("temperature", [25])
        def test_gap(self, verify, temperature):
            verify("v_gap", 3.6)
    """
)


def _plain_project(pytester: pytest.Pytester, tests: str) -> None:
    pytester.makeini(INI)
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_rail.py").write_text(tests)
    (pytester.path / "conftest.py").write_text(CONFTEST)
    (pytester.path / "parts").mkdir()
    name = f"PN-{uuid.uuid4().hex[:8]}"
    (pytester.path / "parts" / "buck.yaml").write_text(_part(name, "temprature"))


def test_a_reading_that_cannot_be_judged_is_recorded_errored(pytester: pytest.Pytester) -> None:
    """A misspelled name in a part's band or in a marker's, and a value no band holds: each
    reading was already taken, so it is in the run, ERRORED."""
    _plain_project(pytester, _PLAIN)

    result, run, _ = run_all_steps(pytester, want=4)

    assert run.run_id is not None
    store = RunStore()
    try:
        deadline = time.monotonic() + 15.0
        rows: list = []
        while len(rows) < 4 and time.monotonic() < deadline:
            rows = store.get_measurements(run.run_id)
            time.sleep(0.05)
    finally:
        store.close()
    read = sorted(
        (r["measurement_name"], r["measurement_value"], r["measurement_outcome"]) for r in rows
    )
    assert read == [
        ("rail", 3.6, "errored"),
        ("rail", 3.6, "errored"),
        ("v_gap", 3.6, "errored"),
        ("v_name", 3.6, "errored"),
    ]
    out = result.stdout.str()
    assert "`when:` name `temprature` of characteristic `rail`" in out
    assert "`when:` name `temprature` of the limit of `v_name`" in out
    assert "no limit band holds" in out


@pytest.mark.parametrize(
    "limit",
    [
        '{"low": 0, "high": 5, "bands": [{"when": {"temprature": 85}, "low": 3, "high": 4}]}',
        '{"characteristic": "rail"}',
    ],
    ids=["limit-bands", "part-bands"],
)
def test_a_tests_own_limit_is_refused_before_anything_runs(
    pytester: pytest.Pytester, limit: str
) -> None:
    _plain_project(
        pytester,
        "import pytest\n\n"
        f"@pytest.mark.testerkit_limits(v_out={limit})\n"
        '@pytest.mark.parametrize("temperature", [85])\n'
        "def test_high(verify, temperature):\n"
        '    verify("v_out", 3.6)\n',
    )

    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines(["*test_high*`temprature`*no value source*"])
    assert not (pytester.path / "power.log").exists()


@pytest.mark.parametrize(
    "skip",
    [
        '@pytest.mark.skip(reason="later")\ndef test_high',
        '@pytest.mark.skipif(True, reason="later")\ndef test_high',
        '@pytest.mark.skip(reason="later")\nclass TestRail:\n    @staticmethod\n    def test_high',
    ],
    ids=["skip", "skipif", "class"],
)
def test_a_skipped_tests_limit_does_not_stop_the_run(pytester: pytest.Pytester, skip: str) -> None:
    indent = "    " if skip.startswith('@pytest.mark.skip(reason="later")\nclass') else ""
    test = (
        "import pytest\n\n"
        "def test_other():\n    pass\n\n"
        + skip.replace(
            "def test_high",
            "@pytest.mark.testerkit_limits(v_out={'low': 0, 'high': 5, 'bands': "
            f"[{{'when': {{'temprature': 85}}, 'low': 3, 'high': 4}}]}})\n{indent}def test_high",
        )
        + f"(verify):\n{indent}    verify('v_out', 3.6)\n"
    )
    _plain_project(pytester, test)

    result = run_pytest(pytester, f"--uut-serial-number={uuid.uuid4().hex}")

    result.assert_outcomes(passed=1, skipped=1)


def test_get_limit_refuses_a_condition_the_bands_do_not_get(tmp_path: Path) -> None:
    path = tmp_path / "buck.yaml"
    path.write_text(_part("buck", "temprature"))
    part = PartContext(load_part(path))

    with pytest.raises(ConfigError, match="`temprature` of characteristic `rail`"):
        part.get_limit("rail", temperature=85)
