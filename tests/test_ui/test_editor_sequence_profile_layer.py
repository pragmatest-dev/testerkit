"""A profile's tab of the sequence editor: the sequence with that profile laid over it."""

from __future__ import annotations

from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from testerkit.config_errors import ConfigError
from testerkit.editing import Workspace
from testerkit.execution.profile_steps import Layer
from testerkit.models.names_and_units import project_root_for
from testerkit.models.sequence import SequenceConfig
from testerkit.store import load_profile, load_sequence
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import editor, profile_layer, readings
from testerkit.ui.pages.sequences import editor_data as data
from tests.test_execution.test_profile_layer import (
    PROFILES,
    STATION,
    TABLE_BUCK,
    TABLE_MID,
    TABLE_TESTS,
    TABLE_WARM,
)


def _project(root: Path, files: dict[str, str]) -> Workspace:
    for name, text in ({"testerkit.yaml": "name: demo\n"} | files).items():
        path = root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Workspace(root)


def _table(root: Path, body: str = "") -> Workspace:
    return _project(
        root,
        {
            "stations/bench.yaml": STATION,
            "tests/test_rail.py": TABLE_TESTS,
            "sequences/buck.yaml": TABLE_BUCK,
            "sequences/mid.yaml": TABLE_MID,
            "sequences/warm.yaml": TABLE_WARM,
            "profiles/p.yaml": f"sequence: buck\n{body}\n",
        },
    )


def _seq(ws: Workspace, id: str = "buck", layer: str = "") -> data.Sequence:
    return data.Sequence(ws, id, data.Project(ws, id), layer=layer)


def test_a_profile_tab_shows_what_the_layer_makes(tmp_path: Path) -> None:
    ws = _table(tmp_path)
    profile_file, file = tmp_path / "profiles/p.yaml", tmp_path / "sequences/buck.yaml"
    differ = []
    for body in PROFILES:
        profile_file.write_text(f"sequence: buck\n{body}\n", encoding="utf-8")
        with project_root_for(profile_file):
            try:
                made = Layer(load_profile(profile_file), "p").top(load_sequence(file))
            except ConfigError:
                made = None
        shown = _seq(ws, layer="p")
        if made is None:
            if not shown.error or shown.rows:
                differ.append((body, "shows rows for a profile the layer refuses"))
            continue
        read = SequenceConfig.model_validate({**shown.all, "id": "buck"})
        # a skip is not laid over: the run resolves it, and so does the page
        skip = {key: {"__all__": {"skip"}} for key in ("setup", "main", "cleanup")}
        if shown.error or read.model_dump(exclude=skip) != made.sequence.model_dump(exclude=skip):
            differ.append((body, shown.error or "differs"))
    assert differ == []


ASKS = """\
steps:
  - name: ask
    prompt: Fit the board.
  - name: rail
    test: tests/test_board.py::test_rail
    limits: {v: {low: 3, high: 4}}
  - name: other
    test: tests/test_board.py::test_rail
    sweeps: [{load: {linear: {start: 1, stop: 3, count: 3}}}]
"""
BOARD = """\
def test_rail(verify, load=1):
    verify("v", 3.3)
"""


def _board(root: Path, profile: str, sequence: str = ASKS, **files: str) -> Workspace:
    return _project(
        root,
        {
            "tests/test_board.py": BOARD,
            "sequences/seq.yaml": sequence,
            "profiles/p.yaml": f"sequence: seq\n{profile}",
        }
        | files,
    )


def test_an_untouched_step_is_shown_as_the_file_has_it(tmp_path: Path) -> None:
    ws = _board(tmp_path, "steps:\n  rail: {limits: {v: {high: 5}}}\n")
    base, shown = _seq(ws, "seq"), _seq(ws, "seq", "p")
    assert shown.steps["ask"] == {"name": "ask", "prompt": "Fit the board."}
    assert shown.steps["other"] == base.steps["other"]
    assert shown.steps["rail"]["test"] == "tests/test_board.py::test_rail"
    assert base.steps["rail"]["limits"]["v"] == {"low": 3, "high": 4}


def test_a_past_reading_is_judged_by_the_limit_of_the_tab(tmp_path: Path) -> None:
    ws = _board(tmp_path, "steps:\n  rail: {limits: {v: {low: 3.2, high: 3.4}}}\n")
    base, shown = _seq(ws, "seq"), _seq(ws, "seq", "p")
    bounds = [s.rows["rail"].measures[0].bound for s in (base, shown)]
    assert [(b.low, b.high) for b in bounds if b] == [(3, 4), (3.2, 3.4)]


def test_an_unsaved_change_of_the_sequence_shows_on_the_profile_tab(tmp_path: Path) -> None:
    ws = _board(tmp_path, "steps:\n  rail: {on_fail: stop}\n")
    data.Editor(_seq(ws, "seq")).set("rail", "description", "the rail")
    shown = _seq(ws, "seq", "p")
    assert shown.steps["rail"]["description"] == "the rail"
    assert shown.steps["rail"]["on_fail"] == "stop"


def _changes(ws: Workspace, id: str = "seq") -> list[tuple[str, str, str, str, str]]:
    return [(c.step, c.label, c.was, c.now, c.note) for c in _seq(ws, id, "p").changes]


def test_each_entry_is_one_change_with_what_it_was(tmp_path: Path) -> None:
    profile = (
        "on_fail: stop\nsteps:\n  rail:\n    limits: {v: {low: 3.2, high: 4}}\n"
        "    retry: {max_retries: 2}\n"
    )
    assert _changes(_board(tmp_path, profile)) == [
        ("", "on fail", "continue", "stop", ""),
        ("rail", "v", "3 to 4", "3.2 to 4", ""),
        ("rail", "retry", "no", "2", ""),
    ]


def test_an_entry_that_changes_nothing_says_so(tmp_path: Path) -> None:
    profile = "steps:\n  rail: {limits: {v: {low: 3, high: 4}}}\n  other: {params: {load: 2}}\n"
    assert [(c[0], c[4]) for c in _changes(_board(tmp_path, profile))] == [
        ("rail", "same as the sequence"),
        ("other", ""),
    ]


def test_a_param_the_sequence_sweeps_has_no_effect_and_says_why(tmp_path: Path) -> None:
    swept = "params: {load: 1}\nsweeps: [{load: [1, 2]}]\n" + ASKS
    ws = _board(tmp_path, "params: {load: 2}\n", swept)
    [(_, label, _, _, note)] = _changes(ws)
    assert (label, note) == ("load", "no effect: the sequence sweeps it")


def test_a_skipped_step_takes_those_that_need_it(tmp_path: Path) -> None:
    sequence = ASKS + "  - {name: last, test: tests/test_board.py::test_rail, requires: [rail]}\n"
    ws = _board(tmp_path, "steps:\n  rail: {skip: true}\n", sequence)
    rows = _seq(ws, "seq", "p").rows
    skipped = [rows[name].skipped for name in ("rail", "last", "other")]
    assert skipped == [True, True, False]
    assert [c.text for c in rows["last"].chips][:1] == ["skipped with rail"]


def test_the_tabs_name_the_profiles_of_this_sequence_with_their_changes(tmp_path: Path) -> None:
    ws = _board(
        tmp_path,
        "steps:\n  rail: {on_fail: stop, limits: {v: {high: 5}, w: {high: 1}}}\n",
        **{
            "testerkit.yaml": "name: demo\ndefault_profile: p\n",
            "profiles/away.yaml": "sequence: nothing\n",
        },
    )
    found = profile_layer.profile_tabs(ws, "seq")
    assert [(t.name, t.count, t.default) for t in found] == [("p", 3, True)]

    (tmp_path / "profiles/bad.yaml").write_text("sequence: seq\nwrong_key: 1\n", encoding="utf-8")
    found = profile_layer.profile_tabs(ws, "seq")
    assert [(t.name, t.default) for t in found] == [("bad", False), ("p", True)]
    broken = _seq(ws, "seq", "bad")
    assert "wrong_key" in broken.error and not broken.rows


def test_an_entry_that_is_the_same_as_the_sequence_is_not_counted(tmp_path: Path) -> None:
    profile = (
        "on_fail: continue\nsteps:\n  rail: {limits: {v: {low: 3, high: 4}}, on_error: stop}\n"
        "  other: {params: {load: 2}, description: spare}\n"
    )
    ws = _board(tmp_path, profile)
    [tab] = profile_layer.profile_tabs(ws, "seq")
    notes = [(c[1], c[4]) for c in _changes(ws)]
    assert [name for name, note in notes if not note] == ["load", "description"]
    assert [name for name, note in notes if note] == ["on fail", "v", "on error"]
    assert tab.count == 2


def test_a_step_change_over_a_setting_of_the_whole_profile_is_a_change(tmp_path: Path) -> None:
    ws = _board(tmp_path, "on_fail: stop\nsteps:\n  rail: {on_fail: continue}\n")
    assert [c[4] for c in _changes(ws)] == ["", ""]


def test_a_retry_that_drops_the_delay_is_a_change(tmp_path: Path) -> None:
    sequence = ASKS.replace(
        "    limits:", "    retry: {max_retries: 2, delay_seconds: 1}\n    limits:"
    )
    ws = _board(tmp_path, "steps:\n  rail: {retry: {max_retries: 2}}\n", sequence)
    assert [c[4] for c in _changes(ws)] == [""]


def test_the_sequence_tab_does_not_lay_the_default_profile_over_the_sequence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws = _board(tmp_path, _NARROW, **_DEFAULT)
    monkeypatch.setattr(profile_layer, "lay", None)
    sequence = _seq(ws, "seq")
    assert [sequence.own_line(name) for name in sequence.rows] == ["", "Own limit: p", ""]


@pytest.mark.parametrize(
    ("entry", "line"),
    [
        ("limits: {v: {high: 5}}", "Own limit: p"),
        ("sweeps: [{load: [1, 2]}]", "Own sweep: p"),
        ("params: {load: 2}, on_fail: stop", "Own param, on fail: p"),
        ("limits: {v: {low: 3, high: 4}}", ""),
    ],
)
def test_the_sequence_tab_says_where_the_default_profile_changes_a_step(
    tmp_path: Path, entry: str, line: str
) -> None:
    ws = _board(
        tmp_path,
        f"steps:\n  rail: {{{entry}}}\n",
        **{"testerkit.yaml": "name: demo\ndefault_profile: p\n"},
    )
    sequence = _seq(ws, "seq")
    assert sequence.own_line("rail") == line
    assert sequence.own_line("ask") == ""
    assert sequence.rows["rail"].measures[0].line.startswith("v: 3 to 4")


# -- the page ------------------------------------------------------------------------------

_DEFAULT = {"testerkit.yaml": "name: demo\ndefault_profile: p\n"}
_NARROW = "steps:\n  rail: {limits: {v: {low: 3.2, high: 3.4}}}\n"


def _root() -> None:
    ui.sub_pages({})


def _fire(user: User, element: ui.element) -> None:
    assert user.client is not None
    for listener in list(element._event_listeners.values()):
        if listener.type == "click":
            user.client.handle_event({"id": element.id, "listener_id": listener.id, "args": {}})


def _texts(element: ui.element) -> list[str]:
    return [str(t) for c in element.descendants() if (t := getattr(c, "text", ""))]


def _click_tab(user: User, label: str) -> None:
    for tab in user.find(kind=ui.element).elements:
        if "tk-tab" in tab.classes and label in _texts(tab):
            _fire(user, tab)
            return
    raise AssertionError(f"no tab {label}")


def _selected(user: User) -> list[str]:
    return [
        _texts(tab)[0]
        for tab in user.find(kind=ui.element).elements
        if "tk-tab" in tab.classes and tab.props.get("aria-selected") == "true"
    ]


def _cell(user: User, marker: str) -> list[str]:
    (cell,) = user.find(marker=marker).elements
    return _texts(cell)


def _typed(user: User, label: str) -> str:
    """What the field of a cell holds."""
    assert user.client is not None
    (field,) = [
        e
        for e in user.client.elements.values()
        if isinstance(e, ui.input) and e.props.get("aria-label") == label
    ]
    return field.value


def _fields(user: User) -> list[str]:
    assert user.client is not None
    return [
        e.props.get("aria-label", "")
        for e in user.client.elements.values()
        if isinstance(e, ui.input)
    ]


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def made(profile: str, **files: str) -> Workspace:
        ws = _board(tmp_path, profile, **files)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(session, "workspace", lambda _root: ws)
        monkeypatch.setattr(readings, "past_readings", lambda *_: {})
        return ws

    return made


async def test_changing_tabs_keeps_the_picked_step_and_the_tab_of_the_panel(page) -> None:
    page(_NARROW, **_DEFAULT)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Own limit: p ›", retries=50)
        assert "rail v low" in _fields(user)
        assert "3" in [e.value for e in user.find(ui.input).elements]
        (limits,) = user.find(marker="tab lim").elements
        _fire(user, limits)

        _click_tab(user, "p")
        await user.should_see("What p changes")
        assert _selected(user)[0] == "p"
        assert limits_open(user)
        assert (_cell(user, "rail v low"), _typed(user, "rail v low")) == (["3"], "3.2")
        assert (_cell(user, "rail v high"), _typed(user, "rail v high")) == (["4"], "3.4")
        assert "Delete" not in [b.props.get("aria-label") for b in user.find(ui.button).elements]

        _click_tab(user, "Sequence")
        await user.should_see("Own limit: p ›")
        assert limits_open(user)
        assert "rail v high" in _fields(user)


def limits_open(user: User) -> bool:
    (tab,) = user.find(marker="tab lim").elements
    return tab.props["aria-selected"] == "true"


async def test_an_unsaved_change_shows_on_the_profile_tab(page) -> None:
    ws = page(_NARROW, **_DEFAULT)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?select=s|rail")
        await user.should_see("Own limit: p ›", retries=50)
        data.Editor(_seq(ws, "seq")).limit_value("rail", "v", "high", "7")
        _click_tab(user, "p")
        await user.should_see("What p changes")
        assert (_cell(user, "rail v high"), _typed(user, "rail v high")) == (["7"], "3.4")


async def test_a_profile_tab_has_a_bar_that_opens_the_list_of_changes(page) -> None:
    page(_NARROW)
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit")
        await user.should_see("Whole sequence", retries=50)
        assert not _list_bar(user)
        _click_tab(user, "p")
        await user.should_see("1 change in p")
        assert _list_bar(user)
        _click_tab(user, "Sequence")
        await user.should_see("Whole sequence")
        assert not _list_bar(user)


def _list_bar(user: User) -> bool:
    """Whether the note is the one that shows its button also beside no column."""
    assert user.client is not None
    return any("tk-has-list" in e.classes for e in user.client.elements.values())


async def test_a_broken_profile_does_not_close_the_page(page) -> None:
    page("steps:\n  rail: {limits: 5}\n")
    async with user_simulation(root=_root) as user:
        ui.page("/sequences/{sequence_id}/edit")(editor.sequence_editor_page)
        await user.open("/sequences/seq/edit?profile=p")
        await user.should_see("steps.rail.limits", retries=50)
        assert _selected(user)[0] == "p"
        _click_tab(user, "Sequence")
        await user.should_see("Whole sequence")


def test_a_changed_limit_of_a_called_step_reads_as_limits_do(tmp_path: Path) -> None:
    ws = _table(
        tmp_path, "steps:\n  warm/soak: {limits: {i_idle: {high: 0.055, unit: A}, v: null}}"
    )
    changed = {c.name: c.now for c in _seq(ws, layer="p").changes}
    assert changed == {"i_idle": "≤ 0.055 A", "v": "recorded, not judged"}
