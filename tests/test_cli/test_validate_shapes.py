"""``testerkit validate``: files of a wrong shape, and what it warns of in a file or a test."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli.validate import validate, validate_project


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _run(root: Path, monkeypatch, *args: str) -> tuple[int, str]:
    monkeypatch.chdir(root)
    result = CliRunner().invoke(validate, list(args))
    assert result.exception is None or isinstance(result.exception, SystemExit), repr(
        result.exception
    )
    return result.exit_code, result.output


_KINDS = ["instruments", "stations", "parts", "fixtures", "sequences", "profiles", "assets"]

_SHAPES = [
    "- a\n",
    "hello\n",
    "5\n",
    "",
    "capabilities: hello\n",
    "capabilities: [a]\n",
    "capabilities: [{channels: 5}]\n",
    "characteristics: [a]\n",
    "characteristics: {a: b}\n",
    "characteristics: {a: {pins: {b: c}}}\n",
    "instruments: [a]\n",
    "instruments: {a: [b]}\n",
    "steps: {a: b}\n",
    "steps: [a, [b]]\n",
    "steps: [{name: [a], limits: {v: {bands: [{when: [a]}]}}}]\n",
    "type: [a]\n",
]


@pytest.mark.parametrize("text", _SHAPES)
def test_a_file_of_a_wrong_shape_does_not_stop_the_others(tmp_path, monkeypatch, text: str):
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    for kind in _KINDS:
        _write(tmp_path, f"{kind}/x.yaml", text)

    _, output = _run(tmp_path, monkeypatch, "--json")

    files = {f["file"]: f for f in json.loads(output)["files"]}
    assert set(files) == {"testerkit.yaml", *(f"{kind}/x.yaml" for kind in _KINDS)}
    assert files["testerkit.yaml"]["status"] == "passed"


@pytest.mark.parametrize("text", ["- a\n", "hello\n"])
def test_a_file_that_is_no_mapping_fails_with_a_fix(tmp_path, monkeypatch, text: str):
    _write(tmp_path, "instruments/x.yaml", text)
    _write(tmp_path, "stations/x.yaml", text)

    code, output = _run(tmp_path, monkeypatch)

    assert code == 1
    assert "instruments/x.yaml failed" in output and "stations/x.yaml failed" in output
    assert output.count("Fix:") == 2, output


# -- a `when:` name in a test's marker ---------------------------------------------------------

_TEST = """import pytest


@pytest.mark.testerkit_limits(
    rail={"bands": [{"when": {"temperatur": 25}, "low": 1, "high": 2}]}
)
@pytest.mark.testerkit_sweeps([{"temperatur": [25]}])
def test_rail(temperatur):
    pass
"""


@pytest.mark.parametrize("profile", [None, "sequence: s\n", "steps:\n  test_rail: {}\n"])
def test_a_near_miss_in_a_marker_is_warned_of_once_with_the_test(tmp_path, monkeypatch, profile):
    _write(tmp_path, "testerkit.yaml", "name: w\ncondition_names:\n  temperature: {}\n")
    _write(tmp_path, "tests/test_w.py", _TEST)
    step = "    test: tests/test_w.py::test_rail\n"
    _write(tmp_path, "sequences/s.yaml", f"steps:\n  - name: a\n{step}  - name: b\n{step}")
    if profile:
        _write(tmp_path, "profiles/p.yaml", profile)

    code, output = _run(tmp_path, monkeypatch)
    report = validate_project(tmp_path)

    assert code == 0, output
    warnings = [w for f in report.files for w in f.warnings if "temperatur" in w.problem]
    fields = [w.field for w in warnings]
    assert fields == ["tests/test_w.py::test_rail: limits.rail.bands.0.when"]
    assert output.count("`when:` name 'temperatur'") == 1, output
    assert f"warning: {fields[0]}: `when:` name" in output


# -- where a warning is --------------------------------------------------------------------------


def test_a_when_warning_of_a_sequence_names_the_step(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: w\ncondition_names:\n  temperature: {}\n")
    _write(tmp_path, "t.py", "def test_rail():\n    pass\n")
    _write(
        tmp_path,
        "sequences/s.yaml",
        "sweeps: [{temperatur: [25]}]\nsteps:\n  - name: rail\n    test: t.py::test_rail\n"
        "    limits:\n      v: {bands: [{when: {temperatur: 25}, low: 1, high: 2}]}\n",
    )
    monkeypatch.chdir(tmp_path)

    report = validate_project(tmp_path)

    fields = [w.field for f in report.files for w in f.warnings]
    assert fields == ["steps.rail.limits.v.bands.0.when"]


def test_a_failed_part_says_its_range_and_its_when_name(tmp_path, monkeypatch):
    _write(tmp_path, "testerkit.yaml", "name: w\ncondition_names:\n  temperature: {}\n")
    _write(
        tmp_path,
        "parts/p.yaml",
        "name: P\nbogus: 1\ncharacteristics:\n  rail:\n    function: dc_voltage\n"
        "    direction: output\n    unit: V\n    pins: CH1-CH2\n    bands:\n"
        "      - when: {temperatur: 25}\n        nominal: 3.3\n",
    )

    code, output = _run(tmp_path, monkeypatch)

    assert code == 1, output
    assert "warning: characteristics.rail.pins: 'CH1-CH2' is read as one name" in output
    assert "warning: characteristics.rail.bands.0.when: `when:` name" in output


# -- names that are not one simple range ---------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["(@101:103,105)", "A1:2-A1:4", "10.0.0.1:5025", "CH1-CH1", "CH5:5", "CH1:4 CH6"]
)
def test_no_list_is_suggested_for_what_is_not_one_range(tmp_path, monkeypatch, name: str):
    _write(
        tmp_path,
        "instruments/i.yaml",
        "manufacturer: A\nmodel: B\ntype: dmm\ncapabilities:\n  - function: dc_voltage\n"
        f"    direction: input\n    channels: [{json.dumps(name)}]\n",
    )

    _, output = _run(tmp_path, monkeypatch)

    assert "is read as one name" not in output
