"""The default profile in the sequence editor: its limits are the ones shown, and a sweep it
changes is said.

The projects here are temporary and hold no run history, so no daemon starts.
"""

from __future__ import annotations

from pathlib import Path

from nicegui import ui
from nicegui.testing import user_simulation

from testerkit.editing import Workspace
from testerkit.execution.profile_steps import apply_profile_steps
from testerkit.models.sequence import SequenceStep
from testerkit.store import load_profile, load_sequence
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor, history_ui
from tests.test_ui.test_editor_sequences import _editor, _file, _project, _sequence

_TEST = """\
def test_rail(verify, vin=5.0):
    verify("v_rail", 3.3, unit="V")
    verify("v_off", 0.1, unit="V")
"""
T = "tests/test_rail.py::test_rail"
_SEQ = f"""\
steps:
  - name: rail
    test: {T}
    limits:
      v_rail: {{low: 1, high: 5, unit: V}}
  - name: swept
    test: {T}
    sweeps: [{{vin: [1, 2, 3]}}]
  - name: still
    test: {T}
    sweeps: [{{vin: [1, 2]}}]
"""
_PROFILE = """\
sequence: seq
steps:
  rail:
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
      v_off: null
  swept:
    params: {vin: 9}
"""


def _made(root: Path, profile: str = _PROFILE) -> Workspace:
    return _project(
        root,
        {
            "testerkit.yaml": "name: example\ndefault_profile: dev\n",
            "tests/test_rail.py": _TEST,
            "sequences/seq.yaml": _SEQ,
            "profiles/dev.yaml": profile,
        },
    )


def test_the_limit_of_the_default_profile_is_the_one_shown(tmp_path: Path) -> None:
    ws = _made(tmp_path)
    rail, off = _sequence(ws).rows["rail"].measures
    said = "3.2 to 3.4 V, set by profile dev"
    assert (rail.in_force.text, rail.in_force.typed) == (said, False)
    assert (rail.low, rail.high, rail.own) == ("1", "5", True)  # the step's own, to edit
    run = apply_profile_steps(
        load_sequence(tmp_path / "sequences/seq.yaml"),
        load_profile(tmp_path / "profiles/dev.yaml"),
    )
    step = run.all_steps[0]
    assert isinstance(step, SequenceStep)
    limit, bound = step.limits["v_rail"], rail.in_force.bound
    assert limit is not None and bound is not None
    assert (bound.low, bound.high) == (limit.low, limit.high)
    assert off.in_force.text == "recorded, not judged, set by profile dev"
    assert off.in_force.bound is None and not off.notes

    _editor(ws).limit_value("rail", "v_rail", "high", "4")
    assert ws.content("sequence", "seq")["steps"][0]["limits"]["v_rail"]["high"] == 4
    assert _sequence(ws).rows["rail"].measures[0].in_force.text == said
    assert "high: 5" in _file(ws)  # nothing is saved yet


def test_a_profile_of_another_sequence_changes_nothing(tmp_path: Path) -> None:
    ws = _made(tmp_path, _PROFILE.replace("sequence: seq", "sequence: other"))
    rows = _sequence(ws).rows
    assert all(m.profiled is None for m in rows["rail"].measures)
    assert not rows["swept"].profile_sweep


def test_a_sweep_the_default_profile_changes_is_said(tmp_path: Path) -> None:
    rows = _sequence(_made(tmp_path)).rows
    assert {name: row.profile_sweep for name, row in rows.items()} == {
        "rail": "",
        "swept": "dev",
        "still": "",
    }


async def test_the_list_shows_the_profiles_numbers(tmp_path: Path, monkeypatch) -> None:
    ws = _made(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    drawn: list[tuple[float | None, float | None]] = []
    strip = history_ui.limit_strip

    def record(low, high, *args, **kwargs):
        drawn.append((low, high))
        return strip(low, high, *args, **kwargs)

    monkeypatch.setattr(history_ui, "limit_strip", record)

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit")
        await user.should_see("3.2", retries=50)
        said = "v_rail: 3.2 to 3.4 V, set by profile dev"
        cells = {}
        for column, text in (("low", "3.2"), ("high", "3.4"), ("unit", "V")):
            (cell,) = user.find(marker=f"rail v_rail {column}").elements
            (label,) = cell.default_slot.children
            assert isinstance(label, ui.label) and label.text == text
            assert cell.props["title"] == said
            assert "tk-from-profile" in cell.classes
            cells[column] = cell
        (words,) = user.find(marker="rail v_off text").elements
        assert [c.text for c in words.default_slot.children] == ["recorded, not judged"]  # type: ignore[attr-defined]

        user.find(marker="rail v_rail high").click()
        (limits_tab,) = user.find(marker="tab lim").elements
        assert limits_tab.props["aria-selected"] == "true"
        await user.should_see("set by profile dev")
    assert (3.2, 3.4) in drawn and (1.0, 5.0) not in drawn


async def test_the_page_says_who_sets_the_limit(tmp_path: Path, monkeypatch) -> None:
    ws = _made(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)

    def root() -> None:
        ui.sub_pages({})

    async with user_simulation(root=root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("set by profile dev", retries=50)
        await user.should_see("3.2 to 3.4 V, set by profile dev")
        await user.should_see("profile dev changes this", retries=50)
        low = {e.props["aria-label"]: e.value for e in user.find(ui.input).elements}
        assert low["v_rail: Low"] == "1"
