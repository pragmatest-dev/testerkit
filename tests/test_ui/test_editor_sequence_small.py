"""Small things of the sequence editor: whose measurements a module's limits are.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

from tests.test_ui.test_editor_sequences import _project, _sequence

_TEST = """\
import pytest

pytestmark = pytest.mark.testerkit_limits(v_rail={"low": 1}, i_supply={"high": 2})


def test_rail(verify):
    verify("v_rail", 3.3, unit="V")


@pytest.mark.testerkit_limits(v_other={"high": 9})
def test_marked(verify):
    verify("v_rail", 3.3, unit="V")
"""
_SEQ = """\
steps:
  - name: rail
    test: tests/test_m.py::test_rail
  - name: marked
    test: tests/test_m.py::test_marked
  - name: stated
    test: tests/test_m.py::test_rail
    limits: {i_supply: {high: 1}}
"""


def test_a_name_of_a_module_marker_is_not_a_measurement_of_every_test(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"tests/test_m.py": _TEST, "sequences/seq.yaml": _SEQ})
    rows = _sequence(ws).rows
    names = {step: [m.name for m in row.measures] for step, row in rows.items()}
    assert names == {
        "rail": ["v_rail"],
        "marked": ["v_rail", "v_other"],  # the test's own marker names it
        "stated": ["v_rail", "i_supply"],  # the step states it
    }
