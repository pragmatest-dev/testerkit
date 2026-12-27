"""A test whose limit markers cannot all be read: the page does not say a measurement has no
limit.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

from tests.test_ui.test_editor_sequences import _editor, _project, _sequence

_TEST = """\
import pytest

LIMS = {"v_rail": {"low": 1, "high": 2}}


@pytest.mark.testerkit_limits(**LIMS)
def test_rail(verify, measure):
    verify("v_rail", 3.3, unit="V")
    verify("v_set", 3.3, unit="V")
    measure("temp", 20)
"""
_SEQ = """\
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    limits:
      v_set: {low: 3, high: 4, unit: V}
"""


def test_limits_that_cannot_be_read_are_not_called_none(tmp_path: Path) -> None:
    ws = _project(tmp_path, {"tests/test_rail.py": _TEST, "sequences/seq.yaml": _SEQ})
    rows = {m.name: m for m in _sequence(ws).rows["rail"].measures}
    unread = rows["v_rail"]
    assert (unread.text, unread.line, unread.typed) == ("in the test", "v_rail: in the test", False)
    note = "The test sets limits which cannot be read without running it, at tests/test_rail.py:6."
    assert unread.notes == [note]
    assert unread.bound is None and unread.unread
    assert (rows["v_set"].low, rows["v_set"].typed) == ("3", True)
    assert rows["temp"].text == "recorded, not judged"  # `measure` never judges

    _editor(ws).limit_form("rail", "v_rail", "range")  # a limit of the step can still be set
    _editor(ws).limit_value("rail", "v_rail", "low", "1")
    assert _sequence(ws).rows["rail"].measures[0].low == "1"
