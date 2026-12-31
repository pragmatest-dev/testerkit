"""A profile's tab judges an entry by what a run does: the markers of the test lie beneath."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from nicegui.testing import user_simulation

from testerkit.editing import Workspace
from testerkit.ui.editor import session
from testerkit.ui.pages.sequences import (
    compare,
    history_ui,
    profile_edit,
    profile_layer,
    profile_ui,
    readings,
    sweeps,
)
from testerkit.ui.pages.sequences import editor_data as data
from tests.test_ui.test_editor_profile_page import _open
from tests.test_ui.test_editor_sequence_profile_layer import _project, _root

TESTS = """\
import pytest


@pytest.mark.testerkit_retry(max_retries=2, delay_seconds=0.5)
@pytest.mark.testerkit_sweeps([{"vin": [5, 12]}])
@pytest.mark.testerkit_connections(["a", "b"])
@pytest.mark.testerkit_mocks([{"target": "dmm.read", "return_value": 1}])
@pytest.mark.testerkit_limits(v={"low": 3, "high": 4, "unit": "V"})
def test_marked(verify, vin):
    verify("v", 3.3)


def test_plain(verify, vin=12, load=1):
    verify("v", 3.3)


@pytest.mark.skip(reason="not yet")
def test_off(verify):
    verify("v", 3.3)


@pytest.mark.testerkit_retry(max_retries=1 + 1)
def test_computed(verify):
    verify("v", 3.3)
"""
_AT = "tests/test_board.py::test_"
SEQUENCE = f"""\
steps:
  - name: marked
    test: {_AT}marked
  - name: plain
    test: {_AT}plain
    params: {{load: 1}}
  - name: "off"
    test: {_AT}off
  - name: computed
    test: {_AT}computed
  - name: skipped
    test: {_AT}plain
    skip: not today
  - name: needs
    test: {_AT}plain
    requires: [skipped]
"""


def _ws(root: Path, profile: str = "") -> Workspace:
    return _project(
        root,
        {
            "tests/test_board.py": TESTS,
            "sequences/seq.yaml": SEQUENCE,
            "profiles/p.yaml": f"sequence: seq\n{profile}",
        },
    )


def _laid(ws: Workspace, layer: str = "p") -> data.Sequence:
    return data.Sequence(ws, "seq", data.Project(ws, "seq"), layer=layer)


def _edit(ws: Workspace) -> profile_edit.ProfileEditor:
    return profile_edit.ProfileEditor(_laid(ws))


def _entry(ws: Workspace, step: str) -> dict:
    return ws.content("profile", "p").get("steps", {}).get(step, {})


def _count(ws: Workspace) -> int:
    (tab,) = profile_layer.profile_tabs(ws, "seq")
    return tab.count


def test_no_retry_over_a_marker_is_written(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _edit(ws).retry("marked", "0")
    assert _entry(ws, "marked") == {"retry": {"max_retries": 0, "delay_seconds": 0.5}}
    assert _count(ws) == 1
    (change,) = _laid(ws).changes
    assert (change.was, change.now, change.note) == ("2", "no", "")
    # picking what the code has takes it back, delay and all
    _edit(ws).retry("marked", "2")
    assert _entry(ws, "marked") == {}


def test_a_retry_of_the_code_is_shown(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    base = data.Sequence(ws, "seq", data.Project(ws, "seq"))
    (chip,) = [c for c in base.rows["marked"].chips if c.key == "retry"]
    assert (chip.text, chip.title) == ("retry 2×", "test code")
    assert data.options(base, "marked", "retry")[1][""] == "2 (test code)"


@pytest.mark.parametrize(
    "entry", ["sweeps: []", "retry: null", "connections: []", "mocks: []", "limits: {v: null}"]
)
def test_an_entry_over_a_marker_is_a_change(tmp_path: Path, entry: str) -> None:
    ws = _ws(tmp_path, f"steps:\n  marked:\n    {entry}\n")
    assert _count(ws) == 1
    assert [c.note for c in _laid(ws).changes] == [""]


def test_what_the_code_states_is_the_same(tmp_path: Path) -> None:
    ws = _ws(
        tmp_path,
        "steps:\n  marked:\n"
        "    retry: {max_retries: 2, delay_seconds: 0.5}\n"
        "    sweeps: [{vin: [5, 12]}]\n"
        "    connections: [a, b]\n",
    )
    assert _count(ws) == 0


def test_a_marker_that_cannot_be_read_is_not_claimed_to_be_the_same(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "steps:\n  computed:\n    retry: {max_retries: 0}\n")
    assert _count(ws) == 1


def test_running_a_step_the_code_skips_is_a_change(tmp_path: Path) -> None:
    ws = _ws(tmp_path, 'steps:\n  "off": {skip: false}\n')
    assert _count(ws) == 1


@pytest.mark.parametrize("typed", ["true", "1.0", '"1"'])
def test_a_value_of_another_type_is_a_change(tmp_path: Path, typed: str) -> None:
    ws = _ws(tmp_path)
    _edit(ws).param("plain", "load", typed)
    assert repr(_entry(ws, "plain")["params"]["load"]) != repr(1)
    assert _count(ws) == 1
    assert repr(_laid(ws).steps["plain"]["params"]["load"]) != repr(1)


def test_a_param_over_a_sweep_of_the_code(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "steps:\n  marked:\n    params: {vin: 4}\n")
    shown = _laid(ws)
    assert sweeps.loops(shown, "marked") == []
    base = data.Sequence(ws, "seq", data.Project(ws, "seq"))
    column = compare.Column(name="p", sequence=shown)
    state = compare.State()
    (group,) = [g for g in compare.panel(base, [column], state, "marked") if g.key == "swp"]
    vin = next(b for b in group.blocks if b.heading == "vin")
    assert [line.who for line in vin.lines] == ["sequence", "p"]
    assert vin.follow.startswith("Every profile has its own")


@pytest.mark.parametrize(
    ("profile", "cell"),
    [("", "·"), ("steps:\n  skipped: {skip: false}\n", "runs")],
)
def test_compare_of_a_step_skipped_with_another(tmp_path: Path, profile: str, cell: str) -> None:
    ws = _ws(tmp_path, profile)
    base = data.Sequence(ws, "seq", data.Project(ws, "seq"))
    columns = [compare.Column(name="p", sequence=_laid(ws))]
    rows = compare.lines(base, columns, compare.State(), "")
    row = next(r for r in rows if r.step == "needs")
    assert (row.sequence, row.cells[0].words) == ("skipped with skipped", cell)


def test_compare_of_a_step_a_profile_skips_with_another(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "steps:\n  marked: {skip: later}\n  plain: {requires: [marked]}\n")
    base = data.Sequence(ws, "seq", data.Project(ws, "seq"))
    columns = [compare.Column(name="p", sequence=_laid(ws))]
    rows = compare.lines(base, columns, compare.State(), "")
    row = next(r for r in rows if r.step == "plain")
    assert row.sequence != "skipped with marked"
    assert row.cells[0].words.startswith("skipped with marked")


@pytest.mark.parametrize(
    ("text", "said"),
    [(None, "does not exist"), ("sequence: [\n", "does not load")],
)
async def test_a_default_profile_that_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str | None, said: str
) -> None:
    ws = _ws(tmp_path)
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndefault_profile: gone\n", "utf-8")
    if text is not None:
        (tmp_path / "profiles/gone.yaml").write_text(text, "utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(session, "workspace", lambda _root: ws)
    for tab in ("", "?profile=p", "?tab=compare"):
        async with user_simulation(root=_root) as user:
            _open(user)
            await user.open(f"/sequences/seq/edit{tab}")
            await user.should_see(said, retries=50)
            await user.should_see("gone", retries=50)
            await user.should_see(marker="file-note")  # the strip, not a line over the rows
            await user.should_see("testerkit.yaml", retries=50)
            await user.should_see("skipped with skipped", retries=50)


def test_the_default_profile_is_not_listed_as_its_own_old_value(tmp_path: Path) -> None:
    ws = _ws(tmp_path, "steps:\n  plain:\n    params: {vin: 4}\n")
    (tmp_path / "testerkit.yaml").write_text("name: demo\ndefault_profile: p\n", "utf-8")
    (change,) = _laid(ws).changes
    assert change.was == "12"


@pytest.mark.parametrize(("units", "said"), [(1, "in the last unit."), (2, "in the last 2 units.")])
def test_a_count_of_units(units: int, said: str) -> None:
    found = readings.Judged.model_construct(marks=[1.0, 2.0], unit="V", units=[None] * units)
    assert history_ui._range_line(found).endswith(said)


def test_a_count_stays_when_a_profile_takes_the_last_loop_away() -> None:
    row: Any = SimpleNamespace(loops=False)
    before: Any = SimpleNamespace(loops=True)
    one: Any
    three: Any
    one, three = (SimpleNamespace(total=n, levels=[], terms=[]) for n in (1, 3))
    chip = data.layer_count(row, before, one, three, pending=False, broken=False, base_broken=False)
    assert chip is not None
    assert (chip.text, chip.was) == ("1 vector", "3 vectors")


def test_an_empty_profile_marks_no_step_as_changed(tmp_path: Path) -> None:
    editor = SimpleNamespace(sequence=_laid(_ws(tmp_path)))
    assert profile_ui.ProfileView.changed_steps(editor) == set()  # type: ignore[arg-type]


def test_a_skip_of_the_code_is_shown(tmp_path: Path) -> None:
    ws = _ws(tmp_path, 'steps:\n  "off": {skip: false}\n')
    base = data.Sequence(ws, "seq", data.Project(ws, "seq"))
    assert base.rows["off"].skipped
    assert not _laid(ws).rows["off"].skipped


def _sequence_edit(ws: Workspace) -> data.Editor:
    return data.Editor(data.Sequence(ws, "seq", data.Project(ws, "seq")))


def _step(ws: Workspace, name: str) -> dict:
    return next(s for s in ws.content("sequence", "seq")["steps"] if s["name"] == name)


def test_no_connections_over_a_marker_is_written_on_the_sequence_tab(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _sequence_edit(ws).listed("marked", "connections", ["a"])
    _sequence_edit(ws).listed("marked", "connections", [])
    assert _step(ws, "marked")["connections"] == []


def test_no_connections_over_nothing_takes_the_key_out(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    _sequence_edit(ws).listed("plain", "connections", ["a"])
    _sequence_edit(ws).listed("plain", "connections", [])
    assert "connections" not in _step(ws, "plain")


@pytest.mark.parametrize("bulk", [False, True])
def test_a_retry_on_the_sequence_tab_keeps_the_delay_of_the_marker(
    tmp_path: Path, bulk: bool
) -> None:
    ws = _ws(tmp_path)
    if bulk:
        _sequence_edit(ws).retry_all(["marked"], "5")
    else:
        _sequence_edit(ws).retry("marked", "5")
    assert _step(ws, "marked")["retry"] == {"max_retries": 5, "delay_seconds": 0.5}
