"""What the sequence editor does once, and what it reads again. Temporary projects."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit import store
from testerkit.config_errors import ImpossibleValue
from testerkit.editing import SetValue, Workspace
from testerkit.execution import test_source
from testerkit.ui.editor import changes
from testerkit.ui.editor.values import Refused
from testerkit.ui.pages.sequences import editor_data as data
from testerkit.ui.pages.sequences import library
from testerkit.ui.pages.sequences.kept import Kept
from tests.test_ui.test_editor_sequences import _PART, _project

_TESTS = """\
def test_rail(verify, load: float = 1.0):
    verify("v_rail", 3.3)
"""
_STATION = "instruments:\n  dmm:\n    type: dmm\n    mock: true\n"
_SEQ = """\
steps:
  - name: a
    test: tests/test_a.py::test_rail
    limits: {v_rail: {low: 1, high: 2}}
  - name: b
    test: tests/test_a.py::test_rail
"""


def _files(root: Path) -> Workspace:
    return _project(
        root,
        {
            "tests/test_a.py": _TESTS,
            "sequences/seq.yaml": _SEQ,
            "parts/buck.yaml": _PART.format(name="Buck", pct=2),
            "stations/st.yaml": _STATION,
        },
    )


def _draw(ws: Workspace, kept: Kept) -> tuple[data.Sequence, list[library.Offer]]:
    sequence = data.Sequence(ws, "seq", kept.project(ws, "seq"))
    return sequence, library.offers(sequence)


def test_a_change_is_patched_once_and_a_refused_one_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _files(tmp_path)
    sequence, _ = _draw(ws, Kept())
    patches: list[None] = []
    real = store.patched_definition_text
    monkeypatch.setattr(
        store, "patched_definition_text", lambda *a: patches.append(None) or real(*a)
    )
    data.Editor(sequence).limit_value("a", "v_rail", "high", "3")
    assert len(patches) == 1
    assert "high: 3" in ws.text("sequence", "seq")
    assert ws.undo() and not ws.can_undo

    before = ws.text("sequence", "seq")
    never = ImpossibleValue(problem="this can never be right", fix="write another")
    monkeypatch.setattr(changes, "impossible", lambda trial, *_: [never] if trial is not ws else [])
    with pytest.raises(Refused):
        data.Editor(_draw(ws, Kept())[0]).limit_value("a", "v_rail", "high", "4")
    assert ws.text("sequence", "seq") == before and not ws.can_undo


def test_the_next_draw_parses_no_test_file_and_loads_no_part_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws, kept = _files(tmp_path), Kept()
    parsed: list[Path] = []
    real = test_source.parse_file
    monkeypatch.setattr(test_source, "parse_file", lambda p: parsed.append(p) or real(p))
    first, _ = _draw(ws, kept)
    once = len(parsed)
    assert len(parsed) == len(set(parsed))  # two steps and the add list, each file once
    data.Editor(first).limit_value("a", "v_rail", "high", "3")
    second, _ = _draw(ws, kept)
    assert len(parsed) == once
    assert second.project is first.project
    assert [m.high for m in second.rows["a"].measures] == ["3"]


def test_the_next_draw_shows_what_another_file_states_now(tmp_path: Path) -> None:
    ws, kept = _files(tmp_path), Kept()
    _draw(ws, kept)

    part = tmp_path / "parts/buck.yaml"
    part.write_text(part.read_text().replace("  rail:", "  rail_5v:"))
    assert list(_draw(ws, kept)[0].project.specs) == ["rail_5v"]

    station = tmp_path / "stations/st.yaml"
    station.write_text(station.read_text().replace("  dmm:", "  meter:"))
    assert _draw(ws, kept)[0].project.roles == ["meter"]

    (tmp_path / "tests/test_a.py").write_text(_TESTS.replace('"v_rail"', '"v_other"'))
    sequence, offers = _draw(ws, kept)
    assert "v_other" in [m.name for m in sequence.rows["b"].measures]

    ws.open("part", "buck")
    unsaved = SetValue(kind="part", id="buck", path=("name",), value="Boost")
    ws.change("elsewhere", [unsaved])
    assert [p.name for p in _draw(ws, kept)[0].project.parts] == ["Boost"]
    ws.undo()
    assert [p.name for p in _draw(ws, kept)[0].project.parts] == ["Buck"]


def test_another_sequence_is_offered_once_it_is_there(tmp_path: Path) -> None:
    ws, kept = _files(tmp_path), Kept()
    assert "another" not in [o.name for o in _draw(ws, kept)[1]]
    (tmp_path / "sequences/another.yaml").write_text("steps: []\n")
    assert "another" in [o.name for o in _draw(ws, kept)[1]]
