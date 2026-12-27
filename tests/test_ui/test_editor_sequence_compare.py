"""The tab Compare of the sequence editor: every profile side by side."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor_data as data
from tests.test_ui.test_editor_profile_page import _open, _press, _type
from tests.test_ui.test_editor_sequence_profile_layer import _click_tab, _project, _root, _texts

TESTS = """\
def test_rail(verify, vin=12, load=1):
    verify("v", 3.3)
    verify("i", 0.1)


def test_ref(verify):
    verify("ref", 1.2, limit={"low": 1.1, "high": 1.3})
"""
_RAIL = "tests/test_board.py::test_rail"
SEQUENCE = f"""\
params: {{load: 1}}
steps:
  - name: rail
    test: {_RAIL}
    params: {{load: 1}}
    limits:
      v: {{low: 3, high: 4, unit: V}}
      i: {{high: 0.2, unit: A}}
  - name: ref
    test: tests/test_board.py::test_ref
  - name: banded
    test: {_RAIL}
    sweeps: [{{vin: [9, 24]}}]
    limits:
      v:
        unit: V
        bands:
          - {{when: {{vin: {{high: 12, comparator: GELE}}}}, low: 3.2, high: 3.4}}
          - {{when: {{vin: {{low: 12, high: 36, comparator: GTLE}}}}, low: 3.1, high: 3.5}}
  - name: swept
    test: {_RAIL}
    sweeps: [{{vin: [9, 12, 24]}}]
  - name: warm
    sequence: warm
  - name: idle
    test: {_RAIL}
  - name: last
    test: {_RAIL}
"""
WARM = f"""\
steps:
  - name: soak
    test: {_RAIL}
    limits:
      i: {{high: 0.3, unit: A}}
"""
PROFILES = {
    "a": """\
sequence: seq
test_phase: production
steps:
  rail: {limits: {v: {low: 3, high: 3.5, unit: V}}}
  ref: {limits: {ref: {low: 0, high: 9}}}
  swept: {sweeps: [{vin: [9]}]}
  warm/soak: {limits: {i: {high: 0.055, unit: A}}}
""",
    "b": """\
sequence: seq
steps:
  rail: {params: {load: 2}}
  banded: {limits: {v: {low: 3.2, high: 3.3, unit: V}}}
  last: {skip: no fixture}
""",
    "c": "sequence: seq\nsteps:\n  rail: {retry: nope}\n",
}


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def made(profiles: dict[str, str] = PROFILES) -> Workspace:
        files = {
            "testerkit.yaml": "name: demo\nphases:\n  production: {}\n",
            "tests/test_board.py": TESTS,
            "sequences/seq.yaml": SEQUENCE,
            "sequences/warm.yaml": WARM,
        }
        files |= {f"profiles/{name}.yaml": text for name, text in profiles.items()}
        ws = _project(tmp_path, files)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(session, "workspace", lambda _root: ws)
        return ws

    return made


def _marked(user: User, marker: str) -> ui.element:
    (element,) = user.find(marker=marker).elements
    return element


def _cell(user: User, step: str, column: str) -> str:
    """The words of a cell, without the mark that takes their place where there is no room."""
    return " ".join(t for t in _texts(_marked(user, f"cmp-{step}-{column}")) if t != "●")


def _struck(element: ui.element) -> list[str]:
    return [
        t
        for e in element.descendants()
        if e.tag == "s"
        for t in _texts(e) or [str(getattr(e, "text", ""))]
    ]


async def _compare(user: User, query: str = "") -> None:
    _open(user)
    await user.open(f"/sequences/seq/edit?tab=compare{query}")
    await user.should_see("Whole run", retries=50)
    await user.should_not_see("counting vectors", retries=50)


async def test_compare_has_a_row_for_each_step_and_a_column_for_each_profile(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        await _compare(user)
        assert _cell(user, "rail", "sequence") == "3 to 4 V, ≤ 0.2 A"
        # the words are those of the profile's own tab
        for name, step in (("a", "rail"), ("b", "banded")):
            tab = data.Sequence(ws, "seq", data.Project(ws, "seq"), layer=name)
            (change,) = [c for c in tab.changes if c.step == step and c.field == "limits"]
            assert _cell(user, step, name) == change.now
        assert _cell(user, "idle", "a") == "·"
        assert "tk-same" in _marked(user, "cmp-row-idle").classes
        assert "tk-same" not in _marked(user, "cmp-row-rail").classes
        assert _cell(user, "settings", "a") == "production"


async def test_compare_says_what_a_skip_a_sweep_a_param_bands_and_a_call_change(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user)
        assert _cell(user, "rail", "b") == "load 2"
        assert _cell(user, "last", "b") == "skipped: no fixture"
        assert _cell(user, "swept", "sequence") == "3 vectors"
        assert _cell(user, "swept", "a") == "1 vector"
        assert _cell(user, "banded", "sequence") == "2 bands, 2 vectors"
        assert _cell(user, "banded", "b") == "3.2 to 3.3 V"
        assert _cell(user, "warm", "a") == "soak: i ≤ 0.055 A"
        # a limit the call overrides changes nothing
        assert _cell(user, "ref", "a") == "·"
        assert "tk-same" in _marked(user, "cmp-row-ref").classes


async def test_compare_says_that_a_profile_does_not_load(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user)
        assert _cell(user, "settings", "c") == "does not load"
        assert _cell(user, "rail", "c") == ""
        assert "retry" in _marked(user, "cmp-settings-c").props["title"]


async def test_the_panel_lists_the_layers_of_the_picked_step(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user, "&select=s|rail")
        assert _texts(_marked(user, "layer-v-this-step")) == ["this step", "3 to 4 V"]
        assert _texts(_marked(user, "layer-v-a")) == ["a", "3 to 3.5 V"]
        await user.should_see("Changing the sequence's value also changes b.")
        await user.should_see("Edit")


async def test_the_panel_strikes_a_limit_without_effect(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user, "&select=s|ref")
        line = _marked(user, "layer-ref-a")
        assert _struck(line) == ["0 to 9"]
        assert "no effect: set in the call" in _texts(line)


async def test_the_panel_has_a_tab_for_loops_and_one_for_other_settings(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user, "&select=s|swept")
        assert _texts(_marked(user, "layer-Vectors-sequence")) == ["sequence", "3", "3 vectors"]
        assert _texts(_marked(user, "layer-vin-a")) == ["a", "9"]
        assert _texts(_marked(user, "layer-v-this-step")) == ["this step", "no limit yet"]
        await user.open("/sequences/seq/edit?tab=compare&select=s|rail")
        await user.should_see("Properties 1", retries=50)
        assert _texts(_marked(user, "layer-load-sequence")) == ["sequence", "1"]
        assert _texts(_marked(user, "layer-load-b")) == ["b", "2"]


async def test_the_sequence_tab_takes_the_tables_place(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user)
        _click_tab(user, "Sequence")
        await user.should_see("Add to the sequence", retries=50)
        await user.should_not_see(marker="cmp-table", retries=50)


async def test_a_layer_line_leads_to_the_step_on_its_tab(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user, "&select=s|rail")
        _press(user, "Open rail in a")
        await user.should_see("What a changes", retries=50)
        assert _marked(user, "tab lim").props["aria-selected"] == "true"


async def test_edit_leads_to_the_step_on_the_sequence_tab(page) -> None:
    page()
    async with user_simulation(root=_root) as user:
        await _compare(user, "&select=s|swept")
        _press(user, "Edit")
        await user.should_see("Add to the sequence", retries=50)
        assert _marked(user, "tab swp").props["aria-selected"] == "true"


async def test_compare_shows_what_is_not_saved_yet(page) -> None:
    ws = page()
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?profile=a&select=s|rail")
        await user.should_see("What a changes", retries=50)
        _type(user, "rail v high", "3.7")
        assert ws.changed()
        _click_tab(user, "Compare")
        await user.should_see("3 to 3.7 V", retries=50)


async def test_more_profiles_than_fit_are_marks(page) -> None:
    body = "sequence: seq\nsteps:\n  rail: {limits: {v: {low: 3, high: 3.5, unit: V}}}\n"
    page({f"p{n}": body for n in range(10)})
    async with user_simulation(root=_root) as user:
        await _compare(user)
        assert {"tk-gt3", "tk-gt6"} <= set(_marked(user, "cmp-table").classes)
        # the words and the mark are both there; the width picks one
        assert _texts(_marked(user, "cmp-rail-p9")) == ["3 to 3.5 V", "●"]


async def test_without_a_profile_there_is_no_compare(page) -> None:
    page({})
    async with user_simulation(root=_root) as user:
        _open(user)
        await user.open("/sequences/seq/edit?tab=compare")
        await user.should_see("Add to the sequence", retries=50)
        await user.should_not_see("Compare")
